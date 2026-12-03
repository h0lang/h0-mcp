"""Stdlib checks of this fixed replay, not general MCP conformance."""
import base64
import hashlib
import json
from pathlib import Path
import re
import sys

SHA = '444a2aaec0d013dc9a0292710c1d04762b06ca7e2ba5aff5b9414874170a2fe1'
INPUTS = ['', 'H0 native', 'line1\nline2\r\tend', '한글 😀 "quoted" \\ path', 'zero\0byte', 'H0' * 2048]
NAMES = ['h0_base64', 'h0_cabi_layout', 'h0_merkle_root', 'h0_sha256']


def need(value, message):
    if not value:
        raise ValueError(message)


def inventory(tools):
    need(sorted(t['name'] for t in tools) == NAMES, 'Wrong tool inventory')
    for tool in tools:
        need(type(tool['description']) is str, 'Malformed tool description')


def events(records, expected):
    need(len(records) == 2 * len(expected), 'Wrong SDK event count')
    for index, (name, value, text) in enumerate(expected):
        request, response = records[2 * index:2 * index + 2]
        need(type(request.get('id')) is int and request == {'kind': 'request', 'id': 2 * index, 'name': name, 'arguments': {'input': value}}, 'Wrong SDK tool request or order')
        need(response['kind'] == 'response' and type(response['id']) is int and response['id'] == request['id'], 'Wrong SDK response identity')
        result = response['result']
        need(result.get('isError', False) is False and result['content'] == [{'type': 'text', 'text': text}], 'Wrong actual SDK MCP response')


def verify(report):
    need(report['passed'] is True and 'error' not in report, 'Replay failed')
    need(report['versions'] == {'openai-agents': '0.26.2', 'openai': '3.63.0', 'mcp': '2.3.0'}, 'Wrong SDK versions')
    need(type(report['python']) is str and re.fullmatch(r'3\.12\.(0|[1-9][0-9]*)', report['python']) is not None, 'Wrong Python ABI')
    need(type(report['native_bytes']) is int and report['native_bytes'] == 49152 and report['native_sha256'] == SHA, 'Wrong native image')
    need(len(report['direct']) == 2, 'Wrong direct context count')
    expected = [(name, value, base64.b64encode(value.encode('utf-8')).decode('ascii') if name == 'h0_base64' else hashlib.sha256(value.encode('utf-8')).hexdigest()) for value in INPUTS for name in ('h0_base64', 'h0_sha256')]
    for number, context in enumerate(report['direct'], 1):
        need(type(context['number']) is int and context['number'] == number and context['closed'] is True, 'Incomplete direct context')
        inventory(context['inventory'])
        events(context['events'], expected)
        need(len(context['comparisons']) == 12, 'Wrong comparison count')
        for comparison, (name, value, text) in zip(context['comparisons'], expected):
            need(comparison == {'name': name, 'input': value, 'expected': text, 'actual': {'type': 'text', 'text': text}}, 'Wrong FunctionTool comparison')
    agent = report['agent']
    if agent is not None:
        need(agent['closed'] is True and agent['tool_choice'] == 'default-auto' and agent['tool_filter'] is None, 'Incomplete or filtered agent run')
        inventory(agent['inventory'])
        need(3 <= len(agent['provider_requests']) <= 5, 'Wrong provider request count')
        for request in agent['provider_requests']:
            need(sorted(request['tool_names']) == NAMES and request['tool_choice'] in ('auto', 'omitted'), 'Provider did not receive the full unforced four-tool menu')
        digest = hashlib.sha256(b'SDAh').hexdigest()
        events(agent['events'], [('h0_base64', 'H0!', 'SDAh'), ('h0_sha256', 'SDAh', digest)])
        need(type(agent['final_output']) is str, 'Model final answer must be a JSON string')
        def unique_object(pairs):
            value = {}
            for key, item in pairs:
                need(key not in value, 'Duplicate JSON answer key')
                value[key] = item
            return value
        answer = json.loads(agent['final_output'], object_pairs_hook=unique_object)
        need(answer == {'base64': 'SDAh', 'sha256': digest}, 'Wrong exact model final answer')
    return {'direct_references': 24, 'model_native_calls': 2 if agent is not None else 0}


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('Usage: python -B verify.py REPORT.json')
    print(json.dumps({'passed': True, **verify(json.loads(Path(sys.argv[1]).read_bytes()))}))
