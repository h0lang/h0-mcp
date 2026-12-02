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
        if process.poll() is None:
            try:
                process.terminate()
            except ProcessLookupError:
                pass

    def forward():
        try:
            pending = b''
            while True:
                chunk = os.read(sys.stdin.fileno(), 65536)
                if not chunk:
                    if pending:
                        log('request', json.loads(pending))
                        process.stdin.write(pending)
                        process.stdin.flush()
                    break
                pending += chunk
                while b'\n' in pending:
                    line, pending = pending.split(b'\n', 1)
                    log('request', json.loads(line))
                    process.stdin.write(line + b'\n')
                    process.stdin.flush()
        except Exception as error:
            failures.put(error)
            # A failed input/logging thread must release the stdout reader.
            stop_child()
        finally:
            try:
                process.stdin.close()
            except BrokenPipeError:
                # The child may have exited before consuming all input.
                pass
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
        status = process.wait()
        # If stdin reached EOF, collect its final close/logging failure. Do not
        # wait indefinitely when a child exits while the caller keeps stdin open.
        thread.join(timeout=1)
        if not failures.empty():
            raise RuntimeError('Input forwarding failed') from failures.get()
        completed = True
        return status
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
