"""Build the pinned consumer and replay against an existing verified native server."""
import argparse
from dataclasses import asdict
import json
import os
from pathlib import Path
import shutil
import sys

from fixture_cases import write_fixtures
from winjob import run as run_contained


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--go', required=True, type=Path, help='Go 1.24.13 go.exe')
    parser.add_argument('--native', required=True, type=Path, help='H0 MCP 0.1.11 Windows x64 executable')
    parser.add_argument('--out', required=True, type=Path, help='New task directory for caches, logs and build outputs')
    args = parser.parse_args()
    go, native, out = args.go.resolve(), args.native.resolve(), args.out.resolve()
    if sys.platform != 'win32':
        raise ValueError('This recorded replay targets Windows x64.')
    if native.suffix.lower() != '.exe':
        raise ValueError('Use an explicit .exe native filename before verification and launch')
    if not go.is_file() or not native.is_file():
        raise FileNotFoundError('Both --go and --native must name existing files')
    out.mkdir(exist_ok=False)
    source = out / 'source'
    source.mkdir()
    package = Path(__file__).resolve().parent
    for name in ['go.mod', 'go.sum', 'main.go', 'fixture_cases.py', 'verify.py', 'winjob.py']:
        shutil.copyfile(package / name, source / name)
    write_fixtures(source / 'fixtures.json')
    temp = out / 'tmp'
    temp.mkdir()
    env = {k: v for k, v in os.environ.items() if k.upper() in {'SYSTEMROOT', 'WINDIR', 'COMSPEC'}}
    env.update(TEMP=str(temp), TMP=str(temp), GOTMPDIR=str(temp), GOENV='off', GOTOOLCHAIN='local', GOWORK='off',
               GOPATH=str(out / 'gopath'), GOMODCACHE=str(out / 'gopath/pkg/mod'),
               GOCACHE=str(out / 'gocache'), GOPROXY='https://proxy.golang.org',
               GOSUMDB='sum.golang.org', CGO_ENABLED='0',
               PATH=str(go.parent) + os.pathsep + str(Path(os.environ['SystemRoot']) / 'System32'))

    def call(label, command, call_env, timeout):
        with (out / (label + '.stdout.log')).open('xb') as stdout, (out / (label + '.stderr.log')).open('xb') as stderr:
            result = run_contained(command, cwd=source, env=call_env, stdout=stdout, stderr=stderr, timeout=timeout)
        (out / (label + '.job.json')).write_text(json.dumps(asdict(result), indent=2), encoding='utf-8')
        if result.timed_out or result.returncode:
            raise RuntimeError(f'{label} failed with exit {result.returncode}; see retained logs in {out}')

    call('go-version', [str(go), 'version'], env, 20)
    if 'go1.24.13 windows/amd64' not in (out / 'go-version.stdout.log').read_text():
        raise ValueError('Use the recorded Go 1.24.13 Windows amd64 toolchain')
    call('download', [str(go), 'mod', 'download'], env, 300)
    call('verify-modules', [str(go), 'mod', 'verify'], env, 60)
    executable = source / 'eino-replay.exe'
    call('build', [str(go), 'build', '-mod=readonly', '-trimpath', '-o', str(executable), '.'], env, 300)
    runtime_env = {k: v for k, v in env.items() if k.upper() in {'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP'}}
    results = out / 'observed-results.json'
    call('runtime', [str(executable), str(native), str(source / 'fixtures.json'), str(results)], runtime_env, 240)
    call('independent-verification', [sys.executable, '-B', str(source / 'verify.py'), str(results)], runtime_env, 30)
    print((out / 'independent-verification.stdout.log').read_text(encoding='utf-8'))


if __name__ == '__main__':
    main()
