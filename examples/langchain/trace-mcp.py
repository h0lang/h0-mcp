"""Trace a JSON-lines stdio child and preserve its exit status.

Usage: trace-mcp.py EXECUTABLE TRACE_JSONL [CHILD_ARGUMENT ...]
"""
import json
import os
from pathlib import Path
import queue
import subprocess
import sys
import threading


def main(argv):
    if len(argv) < 2:
        raise ValueError('Expected executable and trace destination')
    binary, destination, *child_args = argv
    # Reject an unusable destination before starting a native child.
    with Path(destination).open('a', encoding='utf-8'):
        pass
    lock = threading.Lock()
    stop_lock = threading.Lock()
    failures = queue.SimpleQueue()
    process = subprocess.Popen([binary, *child_args], stdin=subprocess.PIPE,
                               stdout=subprocess.PIPE)

    def log(direction, message):
        with lock:
            with Path(destination).open('a', encoding='utf-8') as stream:
                stream.write(json.dumps({'process_id': os.getpid(),
                                         'direction': direction,
                                         'message': message}, ensure_ascii=True) + '\n')

    def stop_child():
        # This can run in the forwarding thread while main is reading stdout.
        # Complete escalation here so an ignored SIGTERM cannot pin that reader.
        with stop_lock:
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
        # A native process may close stdin while exiting nonzero. A BrokenPipe
        # from its stdin is not a parser/logging failure and must not mask status.
        try:
            process.wait(timeout=1)
        except subprocess.TimeoutExpired:
            failures.put(RuntimeError('Child closed stdin without exiting'))
            stop_child()

    def send(line):
        # Keep parser and trace-write exceptions distinct from child-pipe errors.
        log('request', json.loads(line))
        try:
            process.stdin.write(line)
            process.stdin.flush()
        except BrokenPipeError:
            child_pipe_closed()
            return False
        return True

    def forward():
        try:
            pending = b''
            while True:
                chunk = os.read(sys.stdin.fileno(), 65536)
                if not chunk:
                    if pending:
                        send(pending)
                    break
                pending += chunk
                while b'\n' in pending:
                    line, pending = pending.split(b'\n', 1)
                    if not send(line + b'\n'):
                        return
        except Exception as error:
            failures.put(error)
            stop_child()
        finally:
            try:
                process.stdin.close()
            except BrokenPipeError:
                child_pipe_closed()
            except Exception as error:
                failures.put(error)
                stop_child()

    thread = threading.Thread(target=forward, daemon=True)
    thread.start()
    completed = False
    try:
        for line in process.stdout:
            log('response', json.loads(line))
            sys.stdout.buffer.write(line)
            sys.stdout.buffer.flush()
        # Forward the physical stdout EOF before waiting for child shutdown.
        # The caller may keep its stdin open until it observes this EOF.
        sys.stdout.flush()
        with open(os.devnull, 'wb') as sink:
            os.dup2(sink.fileno(), sys.stdout.fileno())
        sys.stdout.close()
        status = process.wait()
        # If stdin reached EOF, collect its final close/logging failure. Do not
        # wait indefinitely when a child exits while the caller keeps stdin open.
        thread.join(timeout=1)
        if not failures.empty():
            raise RuntimeError('Input forwarding failed') from failures.get()
        completed = True
        # Popen uses negative signal numbers on POSIX. Expose the conventional
        # shell status instead of letting sys.exit(-N) wrap modulo 256.
        return 128 - status if os.name == 'posix' and status < 0 else status
    finally:
        if not completed:
            stop_child()
        try:
            process.wait(timeout=3)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=3)
        process.stdout.close()


if __name__ == '__main__':
    try:
        status = main(sys.argv[1:])
    except Exception as error:
        print(f'trace proxy failed: {type(error).__name__}: {error}', file=sys.stderr)
        status = 1
    sys.exit(status)
