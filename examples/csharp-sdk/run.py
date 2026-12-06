"""Build the locked consumer and run with all new files under the chosen D: folder."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from fixture_cases import write_fixtures
from verify import verify

project = Path(__file__).resolve().parent
native = Path(sys.argv[1]).resolve()
scratch = Path(sys.argv[2]).resolve()
if os.name != 'nt' or project.drive.upper() != 'D:' or scratch.drive.upper() != 'D:':
    raise RuntimeError('This recorded replay requires Windows and a project/scratch location on D:')
payload = native.read_bytes()
if len(payload) != 59904 or hashlib.sha256(payload).hexdigest() != '17a4bc6fdf28407d77444518ca1518484684831da08f533c797fe296b587b232':
    raise RuntimeError('Native release checksum differs before execution')
scratch.mkdir(parents=True, exist_ok=False)
env = dict(os.environ)
for key, name in {'TEMP': 'tmp', 'TMP': 'tmp', 'DOTNET_CLI_HOME': 'dotnet-home',
                  'NUGET_PACKAGES': 'nuget-packages', 'NUGET_HTTP_CACHE_PATH': 'nuget-http',
                  'NUGET_PLUGINS_CACHE_PATH': 'nuget-plugins', 'NUGET_SCRATCH': 'nuget-scratch'}.items():
    directory = scratch / name
    directory.mkdir(exist_ok=True)
    env[key] = str(directory)
env.update(DOTNET_CLI_TELEMETRY_OPTOUT='1', DOTNET_SKIP_FIRST_TIME_EXPERIENCE='1', DOTNET_NOLOGO='1')
fixture_path = scratch / 'fixtures.json'
write_fixtures(fixture_path)
commands = [
    ['dotnet', 'restore', str(project / 'H0Replay.csproj'), '--locked-mode', '--source', 'https://api.nuget.org/v3/index.json'],
    ['dotnet', 'build', str(project / 'H0Replay.csproj'), '--no-restore', '--configuration', 'Release'],
    ['dotnet', str(project / 'bin/Release/net9.0/H0Replay.dll'), str(native), str(fixture_path), str(scratch / 'results.json')],
]
for index, command in enumerate(commands):
    with (scratch / (str(index) + '.stdout')).open('xb') as stdout, (scratch / (str(index) + '.stderr')).open('xb') as stderr:
        try:
            result = subprocess.run(command, cwd=project, env=env, stdout=stdout, stderr=stderr, timeout=120)
        except subprocess.TimeoutExpired as error:
            raise RuntimeError('Command timed out; partial stdout/stderr retained: ' + str(index)) from error
    if result.returncode:
        raise RuntimeError('Command failed; see stdout/stderr files: ' + str(index))
proof = verify(scratch / 'results.json')
(scratch / 'verification.json').write_bytes((json.dumps(proof, indent=2) + '\n').encode())
print(json.dumps(proof, indent=2))
