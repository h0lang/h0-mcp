"""Offline process controls for checksum-before-compile and timeout diagnostics."""
import hashlib
import json
import os
from pathlib import Path
import sys

from replay import resolve_verify_compile, run


def main():
    root = Path(sys.argv[1]).resolve()
    root.mkdir(parents=True, exist_ok=False)
    env = {k: os.environ[k] for k in ['SystemRoot', 'WINDIR', 'PATH', 'COMSPEC'] if k in os.environ}
    env.update(TEMP=str(root), TMP=str(root), PYTHONDONTWRITEBYTECODE='1')
    helper = root / 'controlled_build_tool.py'
    helper.write_text('''import pathlib, sys
root = pathlib.Path(sys.argv[1])
args = sys.argv[2:]
if any(arg.endswith(':build-classpath') for arg in args):
    (root / 'project/classpath.txt').write_text(str(root / 'runtime.jar'), encoding='utf-8')
    print('resolved')
elif args[-1:] == ['compile']:
    if '-Dmaven.compiler.proc=none' not in args:
        raise SystemExit('annotation processing not explicitly disabled')
    (root / 'compile-executed.txt').write_text('compiled', encoding='utf-8')
    print('compiled')
else:
    raise SystemExit('unexpected controlled command')
''', encoding='utf-8')
    records = []
    for name, payload in [('matching', b'good jar'), ('tampered', b'bad! jar')]:
        work = root / name
        project = work / 'project'
        project.mkdir(parents=True)
        (work / 'runtime.jar').write_bytes(payload)
        manifest = work / 'manifest.json'
        manifest.write_text(json.dumps([{'name': 'runtime.jar', 'bytes': 8,
            'sha256': hashlib.sha256(b'good jar').hexdigest()}]), encoding='utf-8')
        command = [sys.executable, '-I', '-B', str(helper), str(work)]
        try:
            jars = resolve_verify_compile(command, project, env, work, manifest)
        except RuntimeError as error:
            if name != 'tampered' or 'classpath differs' not in str(error):
                raise
            assert not (work / 'compile-executed.txt').exists()
            assert (work / 'resolve.stdout').read_bytes().strip() == b'resolved'
            records.append({'case': name, 'compile_executed': False, 'checksum_mismatch_rejected': True})
        else:
            assert name == 'matching' and jars == [str(work / 'runtime.jar')]
            assert (work / 'compile-executed.txt').read_text() == 'compiled'
            records.append({'case': name, 'compile_executed': True, 'processing_disabled_flag_required': True})
    prefix = root / 'timed-out'
    code = "import sys,time; sys.stdout.buffer.write(b'partial stdout\\n'); sys.stdout.flush(); sys.stderr.buffer.write(b'partial stderr\\n'); sys.stderr.flush(); time.sleep(30)"
    try:
        run([sys.executable, '-I', '-B', '-c', code], root, env, prefix, timeout=2)
    except RuntimeError as error:
        assert 'timed out' in str(error)
        assert prefix.with_suffix('.stdout').read_bytes() == b'partial stdout\n'
        assert prefix.with_suffix('.stderr').read_bytes() == b'partial stderr\n'
        records.append({'case': 'timeout', 'both_partial_logs_preserved': True})
    else:
        raise AssertionError('Timeout control unexpectedly completed')
    proof = {'passed': True, 'controls': records,
             'scope': 'Controlled resolver/compiler subprocess fixture plus a real Python timeout; not a Maven supply-chain sandbox or native SDK replay.'}
    (root / 'controls.json').write_text(json.dumps(proof, indent=2), encoding='utf-8')
    print(json.dumps(proof))


if __name__ == '__main__':
    main()
