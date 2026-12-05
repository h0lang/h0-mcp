"""Exercise a real Linux FUSE mount; no model, API key or H0 compiler required."""
import argparse
import base64
import hashlib
import json
import os
import re
import signal
import sys
from pathlib import Path
import subprocess
import time

parser = argparse.ArgumentParser()
parser.add_argument('--driver', required=True, type=Path)
parser.add_argument('--native', required=True, type=Path)
parser.add_argument('--mount', required=True, type=Path)
parser.add_argument('--output', required=True, type=Path)
args = parser.parse_args()
driver, native, mount, out = (p.resolve() for p in (args.driver, args.native, args.mount, args.output))
assert os.name == 'posix' and Path('/proc').is_dir()
assert driver.is_file() and native.is_file() and not mount.exists()
assert hashlib.sha256(native.read_bytes()).hexdigest() == '71e4899573a31ff1a8680c546a2ca6fec4e7ef853c2e1c13e286ffbc5de2ede9'
assert native.stat().st_size == 51729
mount.mkdir()
out.mkdir(exist_ok=False)

def save(name, value):
    with (out / name).open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)
        stream.write('\n')

def mounted():
    # Read the kernel table without statting an unresponsive FUSE path.
    target = os.fsencode(mount)
    for line in Path('/proc/self/mountinfo').read_bytes().splitlines():
        fields = line.split()
        if len(fields) > 6:
            point = re.sub(rb'\\([0-7]{3})', lambda m: bytes([int(m[1], 8)]), fields[4])
            if point == target:
                return True
    return False


def run_bounded(command, *, input=None, timeout=20):
    child = subprocess.Popen(command, stdin=subprocess.PIPE if input is not None else subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True)
    try:
        stdout, stderr = child.communicate(input=input, timeout=timeout)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        # A bound also applies to pipe draining; daemon cleanup still runs if it expires.
        stdout, stderr = child.communicate(timeout=5)
        raise subprocess.TimeoutExpired(command, timeout, output=stdout, stderr=stderr)
    return subprocess.CompletedProcess(command, child.returncode, stdout, stderr)

def native_children(pid):
    candidates = set()
    for childlist in Path(f'/proc/{pid}/task').glob('*/children'):
        try:
            candidates.update(map(int, childlist.read_text().split()))
        except FileNotFoundError:
            continue
    found = []
    for child in candidates:
        try:
            if Path(os.readlink(f'/proc/{child}/exe')).resolve() == native:
                found.append(child)
        except FileNotFoundError:
            continue
    return sorted(found)

command = [str(driver), 'mount', 'stdio://', str(mount), '--', str(native)]
save('mount-intent.json', {'command': command, 'source_commit': '48b359f59fb58b7d679594d42dadaa205fd2e62c', 'native_version': '0.1.8'})
records = []
server_pids = []
failure = None
cleanup = {}
with (out / 'daemon.stdout.log').open('xb') as stdout, (out / 'daemon.stderr.log').open('xb') as stderr:
    process = subprocess.Popen(command, stdout=stdout, stderr=stderr)
    try:
        deadline = time.monotonic() + 30
        while not mounted():
            assert process.poll() is None, f'mcpfs exited before mount: {process.returncode}'
            assert time.monotonic() < deadline, 'Actual FUSE mount did not become ready'
            time.sleep(0.2)
        server_pids = native_children(process.pid)
        assert len(server_pids) == 1, server_pids
        probe_code = "import json,os,sys; from pathlib import Path; p=Path(sys.argv[1]); print(json.dumps({'read_only': bool(os.statvfs(p).f_flag & os.ST_RDONLY), 'tools': sorted(x.name for x in (p/'tools').iterdir())}))"
        probe = run_bounded([sys.executable, '-c', probe_code, str(mount)], timeout=10)
        assert probe.returncode == 0 and not probe.stderr
        discovery = json.loads(probe.stdout)
        assert discovery['read_only']
        names = discovery['tools']
        assert names == ['h0_base64', 'h0_cabi_layout', 'h0_merkle_root', 'h0_sha256'], names
        save('discovery.json', {'tools': names, 'driver_pid': process.pid, 'native_server_pids': server_pids, 'read_only_mount': True})

        def invoke(label, argv, expected=None, payload=None, error=False, contains=None):
            assert process.poll() is None and native_children(process.pid) == server_pids
            input_bytes = None if payload is None else (json.dumps(payload, ensure_ascii=False) + '\n').encode()
            result = run_bounded([str(x) for x in argv], input=input_bytes, timeout=20)
            for suffix, raw in [('stdout', result.stdout), ('stderr', result.stderr)]:
                with (out / (label + '.' + suffix + '.bin')).open('xb') as stream:
                    stream.write(raw)
            record = {'label': label, 'command': [str(x) for x in argv], 'returncode': result.returncode,
                      'stdout_sha256': hashlib.sha256(result.stdout).hexdigest(), 'stderr_sha256': hashlib.sha256(result.stderr).hexdigest(),
                      'stdout': result.stdout.decode(), 'stderr': result.stderr.decode(), 'native_server_pids_before': server_pids,
                      'native_server_pids_after': native_children(process.pid)}
            if input_bytes is not None:
                with (out / (label + '.input.json')).open('xb') as stream:
                    stream.write(input_bytes)
                record['input_sha256'] = hashlib.sha256(input_bytes).hexdigest()
            records.append(record)
            save(label + '.json', record)
            assert record['native_server_pids_after'] == server_pids and process.poll() is None
            if error:
                assert result.returncode != 0 and b'-32602' in result.stdout + result.stderr, record
            else:
                assert result.returncode == 0 and not result.stderr, record
                if expected is not None:
                    assert result.stdout == expected, record
                if contains is not None:
                    assert contains in result.stdout, record

        tools = mount / 'tools'
        invoke('catalog-search', [mount / 'search', '--tools', 'Base64'], b'tools/h0_base64\n')
        invoke('base64-help', [tools / 'h0_base64', '--help'], contains=b'h0_base64')
        invoke('sha256-named', [tools / 'h0_sha256', '--input', 'H0'], hashlib.sha256(b'H0').hexdigest().encode())
        invoke('base64-named', [tools / 'h0_base64', '--input', 'H0!'], b'SDAh')
        invoke('base64-empty', [tools / 'h0_base64', '--input='], b'')
        text = '한글😀\na\tb'
        invoke('base64-stdin-unicode', [tools / 'h0_base64'], base64.b64encode(text.encode()), {'input': text})
        invoke('cabi-named', [tools / 'h0_cabi_layout', '--fields', '1,4,8,8'], b'size=24 offsets=[0,4,8,16]')
        # Frozen 0.1.8 native reference from the recorded Catalog run, not an independent Merkle algorithm oracle.
        invoke('merkle-named', [tools / 'h0_merkle_root', '--source', '0checksum 0\n'], b'root fbf275bdaa0f4a46568fc9ee0681d26638c9747c879b43ec6df1f5fdc7787618 sections=1')
        invoke('cabi-invalid-width', [tools / 'h0_cabi_layout', '--fields', '1,3'], error=True)
        invoke('cabi-after-error', [tools / 'h0_cabi_layout'], b'size=24 offsets=[0,4,8,16]', {'fields': '1,4,8,8'})
        invoke('base64-capacity', [tools / 'h0_base64'], payload={'input': 'x' * 16385}, error=True)
        invoke('base64-after-error', [tools / 'h0_base64', '--input', 'hello'], b'aGVsbG8=')
        save('tool-results.json', {'selected_checks_passed': True, 'checks': records, 'same_native_server_pid': server_pids[0]})
    except BaseException as exc:
        failure = exc
        save('failure.json', {'type': type(exc).__name__, 'message': str(exc), 'driver_returncode': process.poll()})
    finally:
        unmount = None
        unmount_timed_out = False
        unmount_error = None
        try:
            if mounted():
                unmount = run_bounded(['fusermount3', '-u', '--', str(mount)], timeout=15)
        except (subprocess.TimeoutExpired, OSError) as exc:
            unmount_timed_out = isinstance(exc, subprocess.TimeoutExpired)
            unmount_error = {'type': type(exc).__name__, 'message': str(exc)}
        forced = False
        try:
            returncode = process.wait(timeout=10)
        except subprocess.TimeoutExpired:
            forced = True
            process.terminate()
            try:
                returncode = process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                returncode = process.wait(timeout=5)
        remaining = []
        deadline = time.monotonic() + 2
        while True:
            remaining = [pid for pid in server_pids if Path(f'/proc/{pid}/exe').exists()]
            if not remaining or time.monotonic() >= deadline:
                break
            time.sleep(0.05)
        cleanup = {'unmount_error': unmount_error, 'unmount_timed_out': unmount_timed_out, 'native_server_pids_remaining': remaining, 'unmount_returncode': None if unmount is None else unmount.returncode,
                   'unmount_stdout': '' if unmount is None else unmount.stdout.decode(),
                   'unmount_stderr': '' if unmount is None else unmount.stderr.decode(),
                   'mounted_after_cleanup': mounted(), 'driver_returncode': returncode, 'forced_driver_stop': forced}
        save('cleanup.json', cleanup)
if failure is not None:
    raise failure
assert cleanup['unmount_error'] is None and not cleanup['unmount_timed_out'], cleanup
assert cleanup['unmount_returncode'] == 0 and not cleanup['mounted_after_cleanup']
assert cleanup['driver_returncode'] == 0 and not cleanup['forced_driver_stop'], cleanup
assert not cleanup['native_server_pids_remaining'], cleanup
save('summary.json', {'passed': True, 'platform': 'linux/amd64', 'actual_FUSE_mount': True,
                     'mcpfs_source': '48b359f59fb58b7d679594d42dadaa205fd2e62c', 'H0_MCP_version': '0.1.8',
                     'native_sha256': hashlib.sha256(native.read_bytes()).hexdigest(), 'discovered_tools': 4,
                     'selected_checks': len(records), 'same_native_process_verified': True, 'clean_unmount_verified': True,
                     'QEMU_or_virtiofs_tested': False, 'Windows_mcpfs_tested': False, 'OpenAI_endorsement_or_external_use': False})
print('H0 MCP 0.1.8: REAL MCPFS FUSE DISCOVERY, 12 SELECTED CHECKS AND SAME-PROCESS ERROR RECOVERY PASSED!')
