"""Exercise the verifier CLI with actual recorded results and corrupt copies."""
import argparse
import copy
import json
import subprocess
import sys
import tempfile
from pathlib import Path


def require(condition, message):
    if not condition:
        raise RuntimeError(message)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('result', type=Path)
    parser.add_argument('--verifier', type=Path, default=Path(__file__).with_name('verify_results.py'))
    parser.add_argument('--work-root', type=Path, default=Path(__file__).resolve().parent / '.test-work' / 'verifier')
    args = parser.parse_args()
    root = args.work_root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix='verifier-', dir=root))
    valid = json.loads(args.result.read_text(encoding='utf-8-sig'))
    require(valid['requested_modes'] == ['legacy', 'auto'], 'Supply an actual complete both-mode result')
    cases = {'valid-both': (valid, True)}
    for mode in ['legacy', 'auto']:
        subset = copy.deepcopy(valid)
        subset.update(requested_modes=[mode], sessions=[s for s in subset['sessions'] if s['mode'] == mode], reference_comparisons=24, ping_checks=12)
        cases['valid-' + mode] = (subset, True)
    empty = copy.deepcopy(valid)
    empty.update(sessions=[], reference_comparisons=0, ping_checks=0)
    cases['empty'] = (empty, False)
    incomplete = copy.deepcopy(valid)
    incomplete.update(sessions=[s for s in incomplete['sessions'] if s['mode'] == 'legacy'], reference_comparisons=24, ping_checks=12)
    cases['incomplete-requested-both'] = (incomplete, False)
    wrong = copy.deepcopy(valid)
    wrong['sessions'][0]['comparisons'][0].update(expected='matching-but-wrong', actual='matching-but-wrong')
    cases['wrong-reference'] = (wrong, False)
    wrong_native = copy.deepcopy(valid)
    wrong_native['native_sha256'] = '0' * 64
    cases['wrong-native'] = (wrong_native, False)
    model_enabled = copy.deepcopy(valid)
    model_enabled['model_requests_allowed'] = True
    cases['model-enabled'] = (model_enabled, False)
    results = []
    for name, (value, should_pass) in cases.items():
        path = work / (name + '.json')
        path.write_text(json.dumps(value), encoding='utf-8')
        for optimized in [False, True]:
            command = [sys.executable, '-B'] + (['-O'] if optimized else []) + [str(args.verifier.resolve(strict=True)), str(path)]
            result = subprocess.run(command, capture_output=True, timeout=30)
            require((result.returncode == 0) == should_pass, f'{name} optimized={optimized}: unexpected verifier exit {result.returncode}')
            if not should_pass:
                require(b'ValueError:' in result.stderr, 'Invalid report failed for an unrelated reason')
            results.append({'case': name, 'optimized': optimized, 'exit_code': result.returncode, 'expected_pass': should_pass})
    receipt = {'passed': True, 'cases': results, 'work': str(work)}
    (work / 'receipt.json').write_text(json.dumps(receipt, indent=2) + '\n')
    print(json.dumps(receipt))


if __name__ == '__main__':
    main()
