"""Execute README guards with owned native success/exit17 controls."""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--work-root', type=Path, default=Path(__file__).resolve().parent / '.test-work' / 'recipe')
    args = parser.parse_args()
    root = args.work_root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix='recipe-', dir=root))
    readme = Path(__file__).with_name('README.md').read_text(encoding='utf-8')
    recipe = re.search(r'```powershell\n(.*?)```', readme, re.S).group(1)
    recipe = recipe.replace("$taskRoot = (Get-Location).Path", '$taskRoot = $env:H0_RECIPE_ROOT')
    recipe = recipe.replace('& "$taskRoot\\.venv\\Scripts\\python.exe"', 'Invoke-RecipePython')
    prefix = """
$ErrorActionPreference='Stop'
$PSNativeCommandUseErrorActionPreference=$false
$script:stage=0
function Invoke-OwnedStep {
    $script:stage++
    $code=0
    if ($script:stage -eq [int]$env:H0_RECIPE_FAIL) { $code=17 }
    & $env:H0_RECIPE_PYTHON -B -c "import sys; print('owned partial replay output') if int(sys.argv[1]) == 3 else None; sys.exit(int(sys.argv[2]))" $script:stage $code
    $actual=$LASTEXITCODE
    if ($actual -ne $code) { throw 'Owned native fixture returned an unexpected exit' }
    $global:LASTEXITCODE=$actual
}
function py { Invoke-OwnedStep }
function Invoke-RecipePython { Invoke-OwnedStep }
"""
    suffix = """
} catch { $caught=$_.Exception.Message }
@{stage=$script:stage;caught=$caught;result_exists=(Test-Path -LiteralPath (Join-Path $env:H0_RECIPE_ROOT 'result.json'))} | ConvertTo-Json -Compress
"""
    records = []
    for failure in [1, 2, 3, 4]:
        scenario = work / ('failure-' + str(failure))
        environment = dict(os.environ, H0_RECIPE_ROOT=str(scenario), H0_RECIPE_FAIL=str(failure), H0_RECIPE_PYTHON=sys.executable)
        program = prefix + '\n$caught=$null\ntry {\n' + recipe + suffix
        result = subprocess.run(['pwsh', '-NoProfile', '-Command', program], env=environment, capture_output=True, timeout=30)
        require(result.returncode == 0, result.stderr.decode('utf-8', errors='replace'))
        data = json.loads(result.stdout)
        require(data['stage'] == failure and data['caught'], 'README continued after a native failure')
        if failure <= 3:
            require(not data['result_exists'], 'Failed replay output was published')
        records.append({'failure_stage': failure, **data})
    # Removing the actual guards reproduces the earlier replay failure being
    # masked by later successful commands and result-file publication.
    legacy = re.sub(r"(?m)^if \(\$LASTEXITCODE -ne 0\) \{ throw '[^']+' \}\n", '', recipe)
    environment = dict(os.environ, H0_RECIPE_ROOT=str(work/'old-negative'), H0_RECIPE_FAIL='3', H0_RECIPE_PYTHON=sys.executable)
    result = subprocess.run(['pwsh', '-NoProfile', '-Command', prefix+'\n$caught=$null\ntry {\n'+legacy+suffix], env=environment, capture_output=True, timeout=30)
    require(result.returncode == 0, 'Old negative fixture did not run')
    old = json.loads(result.stdout)
    require(old['stage'] == 4 and old['caught'] is None and old['result_exists'], 'Old recipe negative control did not reproduce masked failure')
    receipt = {'passed': True, 'guarded_failures': records, 'old_negative': old, 'work': str(work)}
    (work/'receipt.json').write_text(json.dumps(receipt, indent=2)+'\n')
    print(json.dumps(receipt))


if __name__ == '__main__':
    main()
