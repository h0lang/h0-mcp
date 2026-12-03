"""Small report-corruption controls; no SDK imports or model calls."""
import copy
import json
from pathlib import Path
import sys
from verify import verify, INPUTS, NAMES, SHA
import base64
import hashlib


def replace(report, path, value):
    target = report
    for item in path[:-1]:
        target = target[item]
    target[path[-1]] = value



def synthetic_report():
    # Test data exercises report validation, not a simulated model benchmark.
    tools = [{'name': name, 'description': 'Synthetic test descriptor'} for name in NAMES]
    report = {'passed': True, 'versions': {'openai-agents': '0.26.2', 'openai': '3.63.0', 'mcp': '2.3.0'}, 'python': '3.12.14', 'native_bytes': 49152, 'native_sha256': SHA, 'direct': []}
    def record(events, name, value, text):
        index = len(events)
        events.extend([{'kind': 'request', 'id': index, 'name': name, 'arguments': {'input': value}}, {'kind': 'response', 'id': index, 'result': {'content': [{'type': 'text', 'text': text}]}}])
    for number in (1, 2):
        context = {'number': number, 'closed': True, 'inventory': copy.deepcopy(tools), 'events': [], 'comparisons': []}
        for value in INPUTS:
            for name in ('h0_base64', 'h0_sha256'):
                text = base64.b64encode(value.encode('utf-8')).decode('ascii') if name == 'h0_base64' else hashlib.sha256(value.encode('utf-8')).hexdigest()
                record(context['events'], name, value, text)
                context['comparisons'].append({'name': name, 'input': value, 'expected': text, 'actual': {'type': 'text', 'text': text}})
        report['direct'].append(context)
    digest = hashlib.sha256(b'SDAh').hexdigest()
    agent = {'closed': True, 'tool_choice': 'default-auto', 'tool_filter': None, 'inventory': copy.deepcopy(tools), 'provider_requests': [{'tool_names': list(NAMES), 'tool_choice': 'omitted'} for _ in range(3)], 'events': [], 'final_output': json.dumps({'base64': 'SDAh', 'sha256': digest})}
    record(agent['events'], 'h0_base64', 'H0!', 'SDAh')
    record(agent['events'], 'h0_sha256', 'SDAh', digest)
    report['agent'] = agent
    return report

if __name__ == '__main__':
    baseline = json.loads(Path(sys.argv[1]).read_bytes()) if len(sys.argv) == 2 else synthetic_report()
    if verify(baseline) != {'direct_references': 24, 'model_native_calls': 2}:
        raise RuntimeError('Expected a model-plus-direct baseline')
    cases = [(['passed'], False), (['error'], None), (['native_bytes'], 49152.0),
             (['versions', 'openai-agents'], '0.0.0'),
             (['direct', 0, 'number'], True), (['direct', 0, 'closed'], False),
             (['direct', 0, 'inventory', 0, 'description'], {}),
             (['direct', 0, 'events', 0, 'id'], False),
             (['direct', 0, 'events', 1, 'id'], False),
             (['direct', 0, 'comparisons', 0, 'actual', 'text'], 'wrong'),
             (['agent', 'closed'], False),
             (['agent', 'provider_requests'], baseline['agent']['provider_requests'][:1]),
             (['agent', 'provider_requests'], baseline['agent']['provider_requests'][:2]), (['agent', 'tool_filter'], {}),
             (['agent', 'provider_requests', 0, 'tool_names'], ['h0_base64', 'h0_sha256']),
             (['agent', 'provider_requests', 0, 'tool_choice'], 'required'),
             (['agent', 'events', 2, 'arguments', 'input'], 'H0!'),
             (['agent', 'events', 3, 'result', 'content', 0, 'text'], 'wrong'),
             (['agent', 'events', 3, 'result', 'isError'], True),
             (['agent', 'final_output'], 'SDAh only'),
             (['agent', 'events'], baseline['agent']['events'][:2])]
    digest = hashlib.sha256(b'SDAh').hexdigest()
    cases.extend([(['agent', 'final_output'], json.dumps({'base64': 'SDAh', 'sha256': digest + 'f'})),
                  (['agent', 'final_output'], json.dumps({'base64': 'SDAhx', 'sha256': digest})),
                  (['agent', 'final_output'], 'The correct answer is not SDAh and not ' + digest),
                  (['agent', 'final_output'], '{"base64":"wrong","base64":"SDAh","sha256":"' + digest + '"}'),
                  (['agent', 'final_output'], json.dumps({'base64': 'SDAh', 'sha256': digest, 'correct': False}))])
    for path, value in cases:
        candidate = copy.deepcopy(baseline)
        replace(candidate, path, value)
        try:
            verify(candidate)
        except (KeyError, TypeError, ValueError, IndexError):
            continue
        raise RuntimeError('Malformed report accepted: ' + repr(path))
    candidate = copy.deepcopy(baseline)
    candidate['agent']['events'][1], candidate['agent']['events'][2] = candidate['agent']['events'][2], candidate['agent']['events'][1]
    try:
        verify(candidate)
    except (KeyError, TypeError, ValueError, IndexError):
        pass
    else:
        raise RuntimeError('Chain request preceding first response accepted')
    print(json.dumps({'passed': True, 'malformed_reports_rejected': len(cases) + 1, 'SDK_or_model_executed': False, 'baseline': 'supplied-report' if len(sys.argv) == 2 else 'synthetic-test-data'}))
