"""Download verified build/native artifacts and run a model-free Java MCP replay."""
import argparse, hashlib, json, os, pathlib, shutil, subprocess, urllib.request, zipfile

from fixture_cases import write_fixtures

ROOT = pathlib.Path(__file__).resolve().parent
MAVEN_URL = 'https://archive.apache.org/dist/maven/maven-3/3.9.16/binaries/apache-maven-3.9.16-bin.zip'
MAVEN_SHA512 = 'ed41650d42485cfc243fad22158caf9cbb5dc408ce7a09ddb94dd42a019de929ca43065bfa450612cf12bf78b5cafa3884b96c090de326ff590448c933454af3'
NATIVE_URL = 'https://github.com/h0lang/h0-mcp/releases/download/v0.1.11/h0-mcp-windows-x64.exe'
NATIVE_SHA256 = '17a4bc6fdf28407d77444518ca1518484684831da08f533c797fe296b587b232'


def need(condition, message):
    if not condition:
        raise RuntimeError(message)


def download(url, path, algorithm, expected):
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(url, timeout=60) as response:
        data = response.read()
    need(hashlib.new(algorithm, data).hexdigest() == expected, 'Download digest mismatch: ' + path.name)
    path.write_bytes(data)


def run(command, cwd, env, prefix, timeout=240):
    try:
        result = subprocess.run(command, cwd=cwd, env=env, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired as error:
        prefix.with_suffix('.stdout').write_bytes(error.stdout or b'')
        prefix.with_suffix('.stderr').write_bytes(error.stderr or b'')
        raise RuntimeError('Command timed out; inspect ' + str(prefix)) from error
    prefix.with_suffix('.stdout').write_bytes(result.stdout)
    prefix.with_suffix('.stderr').write_bytes(result.stderr)
    need(result.returncode == 0, 'Command failed; inspect ' + str(prefix))


def resolve_verify_compile(command, project, env, work, manifest):
    run(command + ['org.apache.maven.plugins:maven-dependency-plugin:3.8.1:build-classpath',
                   '-Dmdep.outputFile=classpath.txt'], project, env, work / 'resolve')
    jars = (project / 'classpath.txt').read_text(encoding='utf-8').strip().split(';')
    actual = {pathlib.Path(p).name: {'bytes': pathlib.Path(p).stat().st_size,
              'sha256': hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()} for p in jars}
    expected = {p['name']: {'bytes': p['bytes'], 'sha256': p['sha256']}
                for p in json.loads(manifest.read_bytes())}
    need(len(jars) == len(actual) and actual == expected, 'Resolved runtime classpath differs from the verified manifest')
    run(command + ['-Dmaven.compiler.proc=none', 'compile'], project, env, work / 'build')
    return jars


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('work_directory', help='A new writable directory, on D: in this project workspace')
    args = parser.parse_args()
    need(os.name == 'nt', 'This measured replay targets Windows x64 only')
    work = pathlib.Path(args.work_directory).resolve()
    work.mkdir(parents=True, exist_ok=False)
    configured = os.environ.get('JAVA_HOME')
    javac = pathlib.Path(configured) / 'bin/javac.exe' if configured else pathlib.Path(shutil.which('javac') or '')
    need(javac.is_file(), 'An existing JDK with javac on PATH or JAVA_HOME is required')
    java_home = javac.resolve().parent.parent
    java = java_home / 'bin/java.exe'
    need(java.is_file(), 'JDK java.exe missing')
    for name in ['tmp', 'home', 'project', 'tools']:
        (work / name).mkdir()
    fixture_path = work / 'fixtures.json'
    write_fixtures(fixture_path)
    project = work / 'project'
    shutil.copyfile(ROOT / 'pom.xml', project / 'pom.xml')
    source = project / 'src/main/java/H0Replay.java'
    source.parent.mkdir(parents=True)
    shutil.copyfile(ROOT / 'src/main/java/H0Replay.java', source)
    download(MAVEN_URL, work / 'maven.zip', 'sha512', MAVEN_SHA512)
    with zipfile.ZipFile(work / 'maven.zip') as archive:
        target = (work / 'tools').resolve()
        for name in archive.namelist():
            need((target / name).resolve().is_relative_to(target), 'Unsafe archive member')
        archive.extractall(target)
    binary = work / 'native tools 한글/h0-mcp.exe'
    binary.parent.mkdir()
    download(NATIVE_URL, binary, 'sha256', NATIVE_SHA256)
    need(binary.stat().st_size == 59904, 'Wrong native size')
    settings = work / 'settings.xml'
    settings.write_text('<settings xmlns="http://maven.apache.org/SETTINGS/1.2.0"><interactiveMode>false</interactiveMode></settings>', encoding='utf-8')
    env = {k: os.environ[k] for k in ['SystemRoot', 'WINDIR', 'PATH', 'COMSPEC'] if k in os.environ}
    env.update(JAVA_HOME=str(java_home), TEMP=str(work / 'tmp'), TMP=str(work / 'tmp'),
               USERPROFILE=str(work / 'home'), MAVEN_USER_HOME=str(work / 'home'), MAVEN_SKIP_RC='true')
    maven = work / 'tools/apache-maven-3.9.16'
    boots = list((maven / 'boot').glob('plexus-classworlds-*.jar'))
    need(len(boots) == 1, 'Unexpected Maven launcher inventory')
    command = [str(java), '-XX:-UsePerfData', '-Djava.io.tmpdir=' + str(work / 'tmp'),
               '-Duser.home=' + str(work / 'home'), '-Dfile.encoding=UTF-8', '-classpath', str(boots[0]),
               '-Dclassworlds.conf=' + str(maven / 'bin/m2.conf'), '-Dmaven.home=' + str(maven),
               '-Dlibrary.jansi.path=' + str(maven / 'lib/jansi-native'),
               '-Dmaven.multiModuleProjectDirectory=' + str(project),
               'org.codehaus.plexus.classworlds.launcher.Launcher', '-B', '-ntp',
               '-s', str(settings), '-Dmaven.repo.local=' + str(work / 'm2')]
    jars = resolve_verify_compile(command, project, env, work, ROOT / 'runtime-jars.json')
    cp = str(project / 'target/classes') + ';' + ';'.join(jars)
    result_file = work / 'results.json'
    run([str(java), '-XX:-UsePerfData', '-Djava.io.tmpdir=' + str(work / 'tmp'),
         '-Duser.home=' + str(work / 'home'), '-Dfile.encoding=UTF-8', '-cp', cp, 'H0Replay',
         str(binary), str(fixture_path), str(result_file)], work, env, work / 'replay')
    report = json.loads(result_file.read_bytes())
    fixtures = json.loads(fixture_path.read_bytes())
    wanted = {f['label']: f for name in ['positive', 'negative', 'recovery', 'reconnect'] for f in fixtures[name]}
    need(report['passed'] is True and report['checks'] == len(report['rows']) == len(wanted) == 35, 'Incomplete replay')
    need(len({r['label'] for r in report['rows']}) == 35 and len(report['sessions']) == 2, 'Missing cases or session')
    for row in report['rows']:
        fixture = wanted[row['label']]
        need(row['passed'] is True and row['tool'] == fixture['tool'], 'Wrong tool or status')
        if 'expected' in fixture:
            need(row['result'] == fixture['expected'], 'Output reference mismatch')
        else:
            need(row['error_type'] == 'dev.langchain4j.exception.ToolArgumentsException', 'Unexpected error mapping')
    need([r['async'] for r in report['rows'] if r['label'] == 'fresh-async-sha'] == [True], 'Async case missing')
    need(report['native_sha256'] == NATIVE_SHA256 and report['model_calls'] == 0, 'Wrong native/model metadata')
    print(json.dumps({'passed': True, 'checks': 35, 'sessions': 2, 'runtime_jars_verified': len(jars),
                      'model_calls': 0, 'results': str(result_file)}))


if __name__ == '__main__':
    main()
