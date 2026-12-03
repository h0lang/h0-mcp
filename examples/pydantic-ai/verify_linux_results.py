"""Recompute native outputs with checks that remain active under Python -O."""
import argparse
import base64
import hashlib
import json
from pathlib import Path

CASES = ['', 'H0 native', 'line1\nline2\r\tend', '한글 😀 "quoted" \\ path', 'zero\0byte', 'H0' * 2048]
NATIVE_SHA256 = '69d1e325ceaa4b49588b798302ba50594794fee0301a4a6ab43ca2e341fb9421'
TOOLS = ['h0_base64', 'h0_cabi_layout', 'h0_merkle_root', 'h0_sha256']


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def verify(path: Path) -> int:
    report = json.loads(path.read_text(encoding='utf-8-sig'))
    require(report['passed'] is True and report['model_requests_allowed'] is False, 'Replay/model guard status mismatch')
    require(report['native_bytes'] == 47647 and report['native_sha256'] == NATIVE_SHA256, 'Native release mismatch')
    require(report['versions']['pydantic-ai-slim'] == '2.78.0', 'Pydantic AI version mismatch')
    require(report['versions']['fastmcp-slim'] == '4.2.5' and report['versions']['mcp'] == '2.3.0', 'Transport SDK version mismatch')
    modes = report['requested_modes']
    require(modes in [['legacy'], ['auto'], ['legacy', 'auto']], 'Invalid requested mode inventory')
    expected_contexts = {(mode, number) for mode in modes for number in [1, 2]}
    require(len(report['sessions']) == len(expected_contexts), 'Incomplete SDK context inventory')
    expected_comparisons = 24 * len(modes)
    require(report['reference_comparisons'] == expected_comparisons, 'Wrong fixed comparison total')
    require(report['ping_checks'] == 12 * len(modes), 'Wrong fixed ping total')
    count = 0
    contexts = set()
    for session in report['sessions']:
        key = (session['mode'], session['session'])
        require(key in expected_contexts and key not in contexts, 'Unexpected or duplicate SDK context')
        contexts.add(key)
        require(session['protocol_version'] == '2024-11-05', 'Legacy protocol mismatch')
        require(session['server']['name'] == 'h0-mcp' and session['server']['version'] == '1.0.0', 'Native server identity mismatch')
        require(sorted(tool['name'] for tool in session['tools']) == TOOLS, 'Native tool inventory mismatch')
        require(session['ping_checks'] == 6 and session['client_disconnected'] is True and session['transport_close_completed'] is True, 'SDK health/lifecycle mismatch')
        require(len(session['comparisons']) == 12, 'Incomplete per-context comparisons')
        for number, row in enumerate(session['comparisons']):
            value = CASES[number // 2]
            data = value.encode('utf-8')
            name = 'h0_sha256' if number % 2 else 'h0_base64'
            expected = hashlib.sha256(data).hexdigest() if number % 2 else base64.b64encode(data).decode()
            require(row == {'tool': name, 'input': value, 'input_utf8_bytes': len(data), 'expected': expected, 'actual': expected}, f'Reference mismatch at {key}/{number}')
            count += 1
    require(contexts == expected_contexts, 'Missing requested SDK context')
    require(count == expected_comparisons, 'Incomplete recomputed reference total')
    return count


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('results', nargs='+', type=Path)
    args = parser.parse_args()
    total = sum(verify(path) for path in args.results)
    print(json.dumps({'passed': True, 'result_files': len(args.results), 'independent_reference_comparisons': total}))
