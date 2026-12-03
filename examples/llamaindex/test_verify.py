import copy
import json
from pathlib import Path
import sys
from verify import verify

def mutate(report, path, value):
    target = report
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value

if __name__ == '__main__':
    baseline = json.loads(Path(sys.argv[1]).read_bytes())
    if verify(baseline) != 48:
        raise RuntimeError('Baseline failed')
    cases = [
        (['passed'], False), (['versions', 'mcp'], '2.0.0'),
        (['reference_comparisons'], 47), (['contexts'], baseline['contexts'][:3]),
        (['native_sha256_after'], '0' * 64), (['model_calls'], 1),
        (['network_attempts'], ['socket.connect']),
        (['contexts', 0, 'number'], True),
        (['contexts', 1, 'number'], 1),
        (['contexts', 0, 'context_exit_completed'], False),
        (['contexts', 0, 'initialization', 'protocolVersion'], '2026-07-28'),
        (['contexts', 0, 'initialization', 'serverInfo', 'name'], 'other'),
        (['contexts', 0, 'native_discovery', 'tools'], []),
        (['contexts', 0, 'converted_tools', 0, 'function', 'name'], 'other'),
        (['contexts', 0, 'comparisons', 0, 'expected'], 'wrong'),
        (['contexts', 0, 'comparisons', 0, 'input_utf8_bytes'], 1),
        (['contexts', 0, 'comparisons', 0, 'raw_mcp', 'content', 0, 'text'], 'wrong'),
        (['contexts', 0, 'comparisons', 0, 'output', 'is_error'], True),
        (['contexts', 0, 'comparisons', 0, 'output', 'raw_input', 'kwargs', 'input'], 'wrong'),
        (['contexts', 0, 'comparisons', 0, 'output', 'raw_output', 'is_error'], True),
        (['contexts', 0, 'comparisons', 0, 'output', 'blocks', 0, 'text'], 'wrong'),
        (['contexts', 0, 'comparisons', 1], baseline['contexts'][0]['comparisons'][0]),
    ]
    for path, value in cases:
        candidate = copy.deepcopy(baseline)
        mutate(candidate, path, value)
        try:
            verify(candidate)
        except (KeyError, TypeError, ValueError, IndexError, StopIteration):
            continue
        raise RuntimeError('Malformed report accepted: ' + repr(path))
    print(json.dumps({'passed': True, 'negative_controls_rejected': len(cases), 'SDK_or_model_executed': False}))
