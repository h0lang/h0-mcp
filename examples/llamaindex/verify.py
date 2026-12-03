"""Offline checks of the measured report; no SDK, native code or model execution."""
import base64
import hashlib
import json
from pathlib import Path
import re
import sys

NATIVE_SHA = '444a2aaec0d013dc9a0292710c1d04762b06ca7e2ba5aff5b9414874170a2fe1'
VERSIONS = {'llama-index-tools-mcp': '0.7.0', 'llama-index-core': '0.14.26', 'mcp': '2.3.0'}
INPUTS = ['', 'H0 native', 'line1\nline2\r\tend', '한글 😀 "quoted" \\ path', 'zero\0byte', 'H0' * 2048]
NAMES = ['h0_base64', 'h0_cabi_layout', 'h0_merkle_root', 'h0_sha256']
PARAMETERS = {'h0_base64': 'input', 'h0_sha256': 'input',
              'h0_merkle_root': 'source', 'h0_cabi_layout': 'fields'}


def need(value, message):
    if not value:
        raise ValueError(message)


def verify(report):
    need(report['passed'] is True and 'error' not in report, 'Replay did not pass or recorded an error')
    need(report['versions'] == VERSIONS, 'Wrong SDK versions')
    need(isinstance(report['python'], str) and re.fullmatch(r'3\.12\.(0|[1-9][0-9]*)', report['python']) is not None and report['platform'] == 'Windows x64', 'Wrong Python wheel ABI or platform')
    need(type(report['native_bytes']) is int and report['native_bytes'] == 49152 and report['native_sha256'] == report['native_sha256_after'] == NATIVE_SHA, 'Wrong native image')
    need(type(report['model_calls']) is int and report['model_calls'] == 0, 'Model calls outside scope')
    need(report['network_attempts'] == [], 'Network attempt outside scope')
    need(len(report['contexts']) == 4, 'Wrong context count')
    count = 0
    for number, context in enumerate(report['contexts'], 1):
        need(type(context['number']) is int and context['number'] == number, 'Wrong context identity')
        need(context['context_exit_completed'] is True, 'Context exit incomplete')
        initial = context['initialization']
        need(type(initial) is dict and type(initial.get('capabilities')) is dict and initial == {
            'protocolVersion': '2024-11-05', 'capabilities': {'tools': {}},
            'serverInfo': {'name': 'h0-mcp', 'version': '1.0.0'}}, 'Wrong initialized server')
        native = context['native_discovery']['tools']
        converted = context['converted_tools']
        need(sorted(t['name'] for t in native) == NAMES, 'Wrong native inventory')
        need(sorted(t['function']['name'] for t in converted) == NAMES, 'Wrong converted inventory')
        for original in native:
            param = PARAMETERS[original['name']]
            need(original['inputSchema'] == {'type': 'object', 'properties': {param: {'type': 'string'}}, 'required': [param]}, 'Wrong native input schema')
        for tool in converted:
            original = next(t for t in native if t['name'] == tool['function']['name'])
            need(tool['type'] == 'function' and type(original['description']) is str and type(tool['function']['description']) is str and tool['function']['description'] == original['description'], 'Changed descriptor')
            param = PARAMETERS[original['name']]
            schema = tool['function']['parameters']
            need(schema == {'type': 'object', 'required': [param], 'properties': {param: {'description': '', 'title': param.title(), 'type': 'string'}}}, 'Wrong converted input schema')
        need(len(context['comparisons']) == 12, 'Wrong per-context call count')
        for index, (value, name) in enumerate((v, n) for v in INPUTS for n in ('h0_base64', 'h0_sha256')):
            item = context['comparisons'][index]
            raw_bytes = value.encode('utf-8')
            expected = base64.b64encode(raw_bytes).decode('ascii') if name == 'h0_base64' else hashlib.sha256(raw_bytes).hexdigest()
            need(item['input'] == value and item['tool'] == name and type(item['input_utf8_bytes']) is int and item['input_utf8_bytes'] == len(raw_bytes), 'Changed case or input length')
            need(item['expected'] == expected, 'Wrong independent reference')
            result = item['raw_mcp']
            need(result == {'content': [{'type': 'text', 'text': expected}], 'isError': False, 'resultType': 'complete'} and result['isError'] is False, 'Wrong raw MCP result')
            output = item['output']
            need(output['is_error'] is False and output['tool_name'] == name, 'Wrong converted result status')
            need(output['raw_input'] == {'args': [], 'kwargs': {'input': value}}, 'Wrong converted arguments')
            embedded = output['raw_output']
            need(embedded == {'meta': None, 'content': [{'type': 'text', 'text': expected, 'annotations': None, 'meta': None}], 'structured_content': None, 'is_error': False, 'result_type': 'complete'} and embedded['is_error'] is False, 'Wrong converted raw_output')
            # In this pinned adapter/core combination the visible text is a model
            # representation of CallToolResult, not the bare hash/Base64 value.
            text = "meta=None content=[TextContent(type='text', text=" + repr(expected) + ", annotations=None, meta=None)] structured_content=None is_error=False result_type='complete'"
            need(output['blocks'] == [{'block_type': 'text', 'text': text}], 'Wrong visible converted content')
            count += 1
    need(type(report['reference_comparisons']) is int and report['reference_comparisons'] == count == 48, 'Wrong total count')
    return count


if __name__ == '__main__':
    if len(sys.argv) != 2:
        raise SystemExit('Usage: python -B verify.py RESULTS_JSON')
    count = verify(json.loads(Path(sys.argv[1]).read_bytes()))
    print(json.dumps({'passed': True, 'independent_reference_comparisons': count, 'SDK_or_model_executed': False}))
