"""Trace a JSON-lines child without tying supervision to caller backpressure."""
import json
import os
import queue
import signal
import stat
import subprocess
import sys
import threading


def write_all(fd, data):
    view = memoryview(data)
    while view:
        count = os.write(fd, view)
        if count <= 0:
            raise OSError('Raw write made no progress')
        view = view[count:]


def best_effort_error(error):
    # Never let a full diagnostic pipe prevent failure cleanup or process exit.
    try:
        previous = os.get_blocking(2)
    except (AttributeError, OSError):
        return
    try:
        try:
            os.set_blocking(2, False)
        except (AttributeError, OSError):
            return
        try:
            os.write(2, ('trace proxy failed: '+type(error).__name__+': '+str(error)+'\n').encode('utf-8',errors='backslashreplace')[:1024])
        except OSError:
            pass
    finally:
        # POSIX file-description flags may be shared with the caller's pipe.
        try:
            os.set_blocking(2, previous)
        except (AttributeError, OSError):
            pass


def stop_child(process):
    if process.poll() is None:
        try:
            process.terminate()
        except ProcessLookupError:
            pass
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)


def main(argv):
    if len(argv) < 2:
        raise ValueError('Expected executable and trace destination')
    binary, destination, *child_args = argv
    if os.name == 'nt':
        import msvcrt
        msvcrt.setmode(0, os.O_BINARY)
        msvcrt.setmode(1, os.O_BINARY)
    flags = os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, 'O_NONBLOCK', 0) | getattr(os, 'O_BINARY', 0)

    def open_trace():
        fd = os.open(destination, flags, 0o600)
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            raise ValueError('Trace destination must be a regular file')
        return fd

    os.close(open_trace())
    ownership_lock = threading.Lock()
    startup_allowed = True
    pipe_owners = {'stdin': False, 'stdout': False}
    process = None
    interrupt_pending = False
    previous_sigint = signal.getsignal(signal.SIGINT)
    defer_default_interrupt = previous_sigint is signal.default_int_handler

    def defer_sigint(signum, frame):
        nonlocal interrupt_pending
        interrupt_pending = True

    try:
        # Preserve ignored/custom SIGINT handlers. For the CLI default, defer
        # Ctrl+C until Popen has returned and its owned child is bound locally.
        if defer_default_interrupt:
            signal.signal(signal.SIGINT, defer_sigint)
        try:
            process = subprocess.Popen([binary, *child_args], stdin=subprocess.PIPE,
                                       stdout=subprocess.PIPE, bufsize=0)
        finally:
            if defer_default_interrupt:
                signal.signal(signal.SIGINT, previous_sigint)
        if interrupt_pending:
            raise KeyboardInterrupt('Interrupted during native child launch')
        log_lock = threading.Lock()
        fatal = threading.Event()
        response_done = threading.Event()
        input_condition = threading.Condition()
        accepting_input = True
        input_state = 'starting'
        failures = queue.SimpleQueue()

        def fail(error):
            failures.put(error)
            fatal.set()
            with input_condition:
                input_condition.notify_all()

        def log(direction, message, forwarding=None):
            entry = {'process_id': os.getpid(), 'direction': direction, 'message': message}
            if forwarding is not None:
                entry['forwarding'] = forwarding
            line = json.dumps(entry, ensure_ascii=True).encode()+b'\n'
            with log_lock:
                fd = open_trace()
                try:
                    write_all(fd, line)
                finally:
                    os.close(fd)

        if os.name == 'nt':
            import ctypes
            import errno
            from ctypes import wintypes
            import msvcrt
            # Use the documented Win32 result on this pipe from the first write.
            # The CRT can otherwise collapse peer half-close into generic EINVAL.
            kernel = ctypes.WinDLL('kernel32', use_last_error=True)
            write_file = kernel.WriteFile
            write_file.argtypes = [wintypes.HANDLE, wintypes.LPCVOID, wintypes.DWORD,
                                   ctypes.POINTER(wintypes.DWORD), wintypes.LPVOID]
            write_file.restype = wintypes.BOOL
            input_handle = wintypes.HANDLE(msvcrt.get_osfhandle(process.stdin.fileno()))

            def write_input(data):
                offset = 0
                while offset < len(data):
                    chunk = data[offset:offset+65536]
                    buffer = ctypes.create_string_buffer(chunk)
                    written = wintypes.DWORD()
                    if not write_file(input_handle, buffer, len(chunk), ctypes.byref(written), None):
                        code = ctypes.get_last_error()
                        if code in (109, 232, 233):
                            raise BrokenPipeError(errno.EPIPE, f'Native stdin peer closed (Win32 {code})')
                        raise ctypes.WinError(code)
                    if not written.value:
                        raise OSError('Native stdin write made no progress')
                    offset += written.value
        else:
            def write_input(data):
                write_all(process.stdin.fileno(), data)

        def send(line, forward=True):
            # Request records describe admitted input, not confirmed native delivery.
            log('request', json.loads(line),
                forwarding='attempted' if forward else 'not-attempted-peer-closed')
            if not forward:
                return False
            try:
                write_input(line)
            except BrokenPipeError:
                # Peer stdin half-close ends only input forwarding. It may still be
                # producing responses, so supervision must await drainage and exit.
                return False
            return True

        def forward_input():
            nonlocal input_state
            try:
                pending = b''
                while not fatal.is_set():
                    with input_condition:
                        if not accepting_input:
                            return
                        input_state = 'waiting'
                        input_condition.notify_all()
                    chunk = os.read(0, 65536)
                    with input_condition:
                        if not accepting_input:
                            return
                        # Admission precedes parsing/logging. All complete frames
                        # in this accepted chunk resolve before the state can wait.
                        input_state = 'processing'
                    if not chunk:
                        if pending:
                            send(pending)
                        break
                    pending += chunk
                    peer_closed = False
                    while b'\n' in pending:
                        line, pending = pending.split(b'\n', 1)
                        if not send(line+b'\n', forward=not peer_closed):
                            peer_closed = True
                    if peer_closed:
                        # Resolve all complete frames already admitted in this
                        # chunk, but accept no more caller bytes after peer close.
                        return
            except Exception as error:
                fail(error)
            finally:
                with input_condition:
                    input_state = 'closing'
                    input_condition.notify_all()
                try:
                    process.stdin.close()
                except BrokenPipeError:
                    pass
                except Exception as error:
                    fail(error)
                with input_condition:
                    input_state = 'done'
                    input_condition.notify_all()

        def forward_output():
            try:
                pending = b''
                while True:
                    chunk = os.read(process.stdout.fileno(), 65536)
                    if not chunk:
                        if pending:
                            log('response', json.loads(pending))
                            write_all(1, pending)
                        break
                    pending += chunk
                    while b'\n' in pending:
                        line, pending = pending.split(b'\n', 1)
                        log('response', json.loads(line))
                        write_all(1, line+b'\n')
                # All responses have drained. Physically release the caller's read
                # pipe before waiting for a child that may still need caller EOF.
                fd = os.open(os.devnull, os.O_WRONLY | getattr(os, 'O_BINARY', 0))
                try:
                    os.dup2(fd, 1)
                finally:
                    os.close(fd)
            except Exception as error:
                fail(error)
            finally:
                response_done.set()

        # Raw daemon I/O never holds Python's standard-stream buffered locks. Main
        # must not join a writer blocked on a caller that stopped reading.
        def run_worker(pipe, target):
            with ownership_lock:
                if not startup_allowed:
                    return
                pipe_owners[pipe] = True
            target()

        threading.Thread(target=run_worker, args=('stdin', forward_input), daemon=True).start()
        threading.Thread(target=run_worker, args=('stdout', forward_output), daemon=True).start()
        while True:
            if fatal.is_set():
                raise RuntimeError('I/O forwarding failed') from failures.get()
            status = process.poll()
            if status is not None and response_done.is_set():
                with input_condition:
                    # Closing admission and observing input state are atomic.
                    # A blocked caller read must not delay native exit, whereas
                    # accepted parsing/logging/closing must resolve first.
                    accepting_input = False
                    if input_state in ('waiting', 'done'):
                        if fatal.is_set():
                            continue
                        return 128-status if os.name == 'posix' and status < 0 else status
                    input_condition.wait(timeout=0.01)
            fatal.wait(timeout=0.01)
    finally:
        with ownership_lock:
            # A late-starting worker must not touch a pipe cleanup owns.
            startup_allowed = False
            unowned = [name for name, claimed in pipe_owners.items() if not claimed]
        if process is not None:
            try:
                stop_child(process)
            finally:
                for name in unowned:
                    try:
                        getattr(process, name).close()
                    except OSError:
                        pass
        # Active I/O workers retain their descriptors until worker/process
        # teardown, avoiding reuse races with an in-flight raw syscall.


if __name__ == '__main__':
    try:
        status = main(sys.argv[1:])
    except KeyboardInterrupt as error:
        best_effort_error(error)
        status = 130
    except Exception as error:
        best_effort_error(error)
        status = 1
    sys.exit(status)
