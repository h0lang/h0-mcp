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
    for patch in ('3.12.0', '3.12.15'):
        candidate = copy.deepcopy(baseline)
        candidate['python'] = patch
        if verify(candidate) != 48:
            raise RuntimeError('Compatible Python metadata rejected')
    cases = [
        (['passed'], False), (['versions', 'mcp'], '2.0.0'),
        (['python'], '3.11.14'), (['python'], '3.13.0'),
        (['python'], '3.12'), (['python'], '3.12.14rc1'),
        (['python'], '3.12.14\n'), (['python'], 3.12),
        (['reference_comparisons'], 47), (['contexts'], baseline['contexts'][:3]),
        (['native_sha256_after'], '0' * 64), (['model_calls'], 1),
        (['network_attempts'], ['socket.connect']),
        (['contexts', 0, 'number'], True),
        (['contexts', 1, 'number'], 1),
        (['contexts', 0, 'context_exit_completed'], False),
        (['contexts', 0, 'initialization', 'protocolVersion'], '2026-07-28'),
        (['contexts', 0, 'initialization', 'serverInfo', 'name'], 'other'),
        (['contexts', 0, 'initialization'], {**baseline['contexts'][0]['initialization'], 'unexpected': True}),
        (['contexts', 0, 'initialization', 'capabilities'], None),
        (['contexts', 0, 'initialization', 'capabilities'], False),
        (['contexts', 0, 'initialization', 'capabilities'], []),
        (['contexts', 0, 'initialization', 'capabilities'], {}),
        (['contexts', 0, 'initialization', 'capabilities'], {'tools': False}),
        (['contexts', 0, 'initialization', 'capabilities'], {'tools': []}),
        (['contexts', 0, 'initialization', 'capabilities'], {'tools': {}, 'unexpected': {}}),
        (['native_bytes'], 49152.0),
        (['contexts', 0, 'comparisons', 0, 'input_utf8_bytes'], False),
        (['contexts', 0, 'comparisons', 0, 'input_utf8_bytes'], 0.0),
        (['contexts', 0, 'comparisons', 2, 'input_utf8_bytes'], float(len(baseline['contexts'][0]['comparisons'][2]['input'].encode('utf-8')))),
        (['contexts', 0, 'native_discovery', 'tools'], []),
        (['contexts', 0, 'converted_tools', 0, 'function', 'name'], 'other'),
        (['contexts', 0, 'comparisons', 0, 'expected'], 'wrong'),
        (['contexts', 0, 'comparisons', 0, 'input_utf8_bytes'], 1),
        (['contexts', 0, 'comparisons', 0, 'raw_mcp', 'content', 0, 'text'], 'wrong'),
        (['contexts', 0, 'comparisons', 0, 'output', 'is_error'], True),
        (['contexts', 0, 'comparisons', 0, 'output', 'raw_input', 'kwargs', 'input'], 'wrong'),
        (['contexts', 0, 'comparisons', 0, 'output', 'raw_output', 'is_error'], True),
        (['contexts', 0, 'comparisons', 0, 'output', 'raw_output', 'structured_content'], {'unexpected': 1}),
        (['contexts', 0, 'comparisons', 0, 'raw_mcp', 'structuredContent'], {'unexpected': 1}),
        (['contexts', 0, 'comparisons', 0, 'raw_mcp', 'structuredContent'], None),
        (['contexts', 0, 'comparisons', 0, 'raw_mcp', 'isError'], 0),
        (['contexts', 0, 'comparisons', 0, 'output', 'raw_output', 'is_error'], 0),
        (['contexts', 0, 'comparisons', 0, 'output', 'blocks', 0, 'text'], 'wrong'),
        (['contexts', 0, 'comparisons', 1], baseline['contexts'][0]['comparisons'][0]),
    ]
    for index, original in enumerate(baseline['contexts'][0]['native_discovery']['tools']):
        base = ['contexts', 0, 'native_discovery', 'tools', index]
        required = original['inputSchema']['required'][0]
        cases.extend([(base + ['inputSchema'], {}),
            (base + ['inputSchema', 'required'], []),
            (base + ['inputSchema', 'properties', required, 'type'], 'number')])
        converted_index = next(i for i, tool in enumerate(baseline['contexts'][0]['converted_tools']) if tool['function']['name'] == original['name'])
        converted_base = ['contexts', 0, 'converted_tools', converted_index, 'function', 'parameters']
        cases.extend([(converted_base + ['required'], []),
            (converted_base + ['properties', required, 'type'], 'number')])
    for path, value in cases:
        candidate = copy.deepcopy(baseline)
        mutate(candidate, path, value)
        try:
            verify(candidate)
        except (KeyError, TypeError, ValueError, IndexError, StopIteration):
            continue
        raise RuntimeError('Malformed report accepted: ' + repr(path))
    # Deleting a required native schema must fail as well as replacing it.
    for index in range(4):
        candidate = copy.deepcopy(baseline)
        del candidate['contexts'][0]['native_discovery']['tools'][index]['inputSchema']
        try:
            verify(candidate)
        except (KeyError, TypeError, ValueError, IndexError, StopIteration):
            continue
        raise RuntimeError('Missing native schema accepted')
    candidate = copy.deepcopy(baseline)
    del candidate['contexts'][0]['comparisons'][0]['output']['raw_output']['structured_content']
    try:
        verify(candidate)
    except (KeyError, TypeError, ValueError, IndexError, StopIteration):
        pass
    else:
        raise RuntimeError('Missing embedded structured-content field accepted')
    candidate = copy.deepcopy(baseline)
    del candidate['contexts'][0]['initialization']['capabilities']
    try:
        verify(candidate)
    except (KeyError, TypeError, ValueError, IndexError, StopIteration):
        pass
    else:
        raise RuntimeError('Missing initialization capabilities accepted')
    print(json.dumps({'passed': True, 'negative_controls_rejected': len(cases) + 6, 'compatible_patch_metadata_controls': 2, 'other_patch_interpreters_executed': False, 'SDK_or_model_executed': False}))
