"""Exercise owned child/grandchild containment without a compiler or native server."""
import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from winjob import run

SCRIPT = str(Path(__file__).resolve())


def require(value, message):
    if not value:
        raise RuntimeError(message)


def tree(role, out):
    (out / (role + '.pid')).write_text(str(os.getpid()), encoding='ascii')
    if role in ['root', 'child']:
        next_role = 'child' if role == 'root' else 'grandchild'
        subprocess.Popen([sys.executable, '-B', SCRIPT, '--role', next_role, '--out', str(out)])
    print(role + ' stdout retained', flush=True)
    print(role + ' stderr retained', file=sys.stderr, flush=True)
    time.sleep(60)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--role', choices=['root', 'child', 'grandchild'])
    args = parser.parse_args()
    out = args.out.resolve()
    if args.role:
        tree(args.role, out)
        return
    out.mkdir(exist_ok=False)
    temp = out / 'tmp'
    temp.mkdir()
    env = {k: v for k, v in os.environ.items() if k.upper() in ['SYSTEMROOT', 'WINDIR']}
    env.update(TEMP=str(temp), TMP=str(temp))
    observations = []

    def case(label, command, timeout):
        with (out / (label + '.stdout')).open('xb') as stdout, (out / (label + '.stderr')).open('xb') as stderr:
            result = run(command, cwd=out, env=env, stdout=stdout, stderr=stderr, timeout=timeout)
        observations.append(dict(label=label, **asdict(result)))
        require(result.assigned_before_resume and result.active_processes_after_cleanup == 0, 'Incomplete job containment')
        return result

    r = case('ordinary-child', [sys.executable, '-B', '-c',
        'import subprocess,sys; p=subprocess.Popen([sys.executable,"-B","-c","print(123)"]); p.wait(); print(456)'], 20)
    require(r.returncode == 0 and not r.timed_out and b'123' in (out / 'ordinary-child.stdout').read_bytes(), 'Ordinary child run failed')
    r = case('nonzero', [sys.executable, '-B', '-c', 'import sys; print("out",flush=True); print("err",file=sys.stderr,flush=True); sys.exit(7)'], 20)
    require(r.returncode == 7 and not r.timed_out, 'Nonzero status not preserved')
    r = case('timeout-tree', [sys.executable, '-B', SCRIPT, '--role', 'root', '--out', str(out)], 6)
    require(r.timed_out and r.returncode == 124, 'Timeout did not terminate the job')
    pids = [int((out / (name + '.pid')).read_text(encoding='ascii')) for name in ['root', 'child', 'grandchild']]
    require(len(set(pids)) == 3 and r.root_pid == pids[0], 'Three-process tree did not start')
    for name in ['root', 'child', 'grandchild']:
        require((name + ' stdout retained').encode() in (out / 'timeout-tree.stdout').read_bytes(), 'Partial stdout missing')
        require((name + ' stderr retained').encode() in (out / 'timeout-tree.stderr').read_bytes(), 'Partial stderr missing')
    try:
        case('missing-executable', [str(out / 'missing.exe')], 2)
    except OSError:
        observations.append({'label': 'missing-executable', 'expected_launch_error': True})
    else:
        raise RuntimeError('Missing executable was launched')
    proof = {'passed': True, 'observations': observations, 'timeout_tree_PIDs': pids,
             'root_child_grandchild_started': True, 'timeout_job_active_processes_after_cleanup': 0,
             'partial_stdout_and_stderr_retained': True, 'H0_compiler_native_or_model_calls': 0}
    (out / 'verification.json').write_text(json.dumps(proof, indent=2), encoding='utf-8')
    print(json.dumps(proof, indent=2))


if __name__ == '__main__':
    main()
