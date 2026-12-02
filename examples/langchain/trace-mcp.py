"""Trace a JSON-lines child without tying supervision to caller backpressure."""
import json
import os
import queue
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
    process = subprocess.Popen([binary, *child_args], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE, bufsize=0)
    log_lock = threading.Lock()
    fatal = threading.Event()
    response_done = threading.Event()
    input_done = threading.Event()
    failures = queue.SimpleQueue()

    def fail(error):
        failures.put(error)
        fatal.set()

    def log(direction, message):
        line = json.dumps({'process_id': os.getpid(), 'direction': direction,
                           'message': message}, ensure_ascii=True).encode()+b'\n'
        with log_lock:
            fd = open_trace()
            try:
                write_all(fd, line)
            finally:
                os.close(fd)

    def stop_child():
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

    def child_pipe_closed():
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            fail(RuntimeError('Child closed stdin without exiting'))

    def send(line):
        log('request', json.loads(line))
        try:
            write_all(process.stdin.fileno(), line)
        except BrokenPipeError:
            child_pipe_closed()
            return False
        return True

    def forward_input():
        try:
            pending = b''
            while not fatal.is_set():
                chunk = os.read(0, 65536)
                if not chunk:
                    if pending:
                        send(pending)
                    break
                pending += chunk
                while b'\n' in pending:
                    line, pending = pending.split(b'\n', 1)
                    if not send(line+b'\n'):
                        return
        except Exception as error:
            fail(error)
        finally:
            try:
                process.stdin.close()
            except BrokenPipeError:
                child_pipe_closed()
            except Exception as error:
                fail(error)
            input_done.set()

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
    completed = False
    try:
        threading.Thread(target=forward_input, daemon=True).start()
        threading.Thread(target=forward_output, daemon=True).start()
        while True:
            if fatal.is_set():
                raise RuntimeError('I/O forwarding failed') from failures.get()
            status = process.poll()
            if status is not None and response_done.is_set():
                input_done.wait(timeout=0.1)
                if fatal.is_set():
                    continue
                completed = True
                return 128-status if os.name == 'posix' and status < 0 else status
            fatal.wait(timeout=0.01)
    finally:
        if not completed:
            stop_child()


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
