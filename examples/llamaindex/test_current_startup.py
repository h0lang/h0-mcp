"""Check failed-report capture before native execution, with no SDK dependency."""
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parent


def check(output_directory):
    output_directory.mkdir(parents=True, exist_ok=False)
    fake = output_directory / 'fake-sdk' / 'mcp'
    fake.mkdir(parents=True)
    (fake / '__init__.py').write_text(
        "import socket\nsocket.getaddrinfo('invalid.test', 443)\n", encoding='utf-8')
    udp = output_directory / 'fake-udp-sdk' / 'mcp'
    udp.mkdir(parents=True)
    (udp / '__init__.py').write_text(
        "import socket\nwith socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s: s.sendto(b'probe', ('127.0.0.1', 9))\n", encoding='utf-8')
    cases = [
        ('missing-sdk', '', 'ModuleNotFoundError', []),
        ('guarded-sdk-import',
         'sys.path.insert(0, sys.argv[3])\n', 'RuntimeError', ['socket.getaddrinfo']),
        ('guarded-sdk-udp',
         'sys.path.insert(0, sys.argv[3])\n', 'RuntimeError', ['socket.sendto']),
        ('event-loop-failure',
         "import asyncio\ndef fail(): raise RuntimeError('injected loop failure')\nasyncio.new_event_loop = fail\n",
         'RuntimeError', []),
    ]
    rows = []
    for name, setup, error_type, attempts in cases:
        report = output_directory / (name + '.json')
        wrapper = "import sys, runpy\n" + setup + (
            "script, report = sys.argv[1:3]\n"
            "sys.argv = [script, sys.executable, report]\n"
            "runpy.run_path(script, run_name='__main__')\n")
        command = [sys.executable, '-I', '-S', '-B', '-c', wrapper,
                   str(ROOT / 'replay_current.py'), str(report), str(udp.parent if name == 'guarded-sdk-udp' else fake.parent)]
        environment = os.environ.copy()
        # The missing-SDK control must ignore a supplied import shadow.
        environment['PYTHONPATH'] = str(fake.parent)
        result = subprocess.run(command, capture_output=True, timeout=20, env=environment)
        if result.returncode == 0:
            raise RuntimeError('Expected startup failure: ' + name)
        data = json.loads(report.read_bytes())
        if data['passed'] is not False or data['error']['type'] != error_type or data['network_attempts'] != attempts:
            raise RuntimeError('Failed startup was not captured correctly: ' + name)
        if name in ('guarded-sdk-import', 'guarded-sdk-udp') and 'outside this local replay' not in data['error']['message']:
            raise RuntimeError('SDK network attempt was not blocked by the audit guard')
        if name == 'event-loop-failure' and data['error']['message'] != 'injected loop failure':
            raise RuntimeError('Wrong event-loop initialization failure')
        rows.append({'case': name, 'failed_report_captured': True, 'native_executed': False})
    return rows


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('Usage: python -B test_current_startup.py NEW_OUTPUT_DIRECTORY')
    print(json.dumps({'passed': True, 'cases': check(Path(sys.argv[1]).resolve())}))
