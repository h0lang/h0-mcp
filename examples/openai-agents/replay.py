"""Windows native MCP conversion and an optional local model workflow."""
import argparse
import asyncio
import base64
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import sys
from urllib.parse import urlsplit

import httpx2
from openai import AsyncOpenAI
from agents import Agent, ModelSettings, OpenAIChatCompletionsModel, Runner, set_tracing_disabled
from agents.mcp import MCPServerStdio
from agents.mcp.util import MCPUtil
from agents.tool_context import ToolContext

NATIVE_SHA = '444a2aaec0d013dc9a0292710c1d04762b06ca7e2ba5aff5b9414874170a2fe1'
INPUTS = ['', 'H0 native', 'line1\nline2\r\tend', '한글 😀 "quoted" \\ path', 'zero\0byte', 'H0' * 2048]
PROMPT = 'Use the actual tools to perform exactly this workflow. First call h0_base64 with input="H0!". Wait for its real result. Then call h0_sha256 with input equal to that Base64 result, not the original text. After both actual tool results, return the Base64 string and the complete SHA-256 hex digest. Do not calculate the values yourself or substitute a different input. /no_think'


def require(value, message):
    if not value:
        raise RuntimeError(message)


class RecordingServer(MCPServerStdio):
    """Observe SDK call boundaries without changing transport or result objects."""
    def __init__(self, native, events):
        super().__init__(params={'command': str(native), 'args': [], 'env': {'TEMP': os.environ['TEMP'], 'TMP': os.environ['TMP']}}, name='h0-native', client_session_timeout_seconds=10, max_retry_attempts=0)
        self.events = events

    async def call_tool(self, tool_name, arguments, *, meta=None):
        call_id = len(self.events)
        self.events.append({'kind': 'request', 'id': call_id, 'name': tool_name, 'arguments': arguments})
        result = await super().call_tool(tool_name, arguments, meta=meta)
        self.events.append({'kind': 'response', 'id': call_id, 'result': result.model_dump(mode='json', by_alias=True, exclude_none=True)})
        return result


async def run(native, endpoint, model, report):
    require(platform.system() == 'Windows' and platform.machine().lower() in ('amd64', 'x86_64'), 'Measured scope is Windows x64')
    require(sys.version_info[:2] == (3, 12), 'The supplied dependency snapshot targets Python 3.12')
    image = native.read_bytes()
    require(len(image) == 49152 and hashlib.sha256(image).hexdigest() == NATIVE_SHA, 'Unexpected released native image')
    report.update(versions={n: importlib.metadata.version(n) for n in ('openai-agents', 'openai', 'mcp')}, python=platform.python_version(), native_bytes=len(image), native_sha256=NATIVE_SHA, direct=[], agent=None)
    for number in range(2):
        context = {'number': number + 1, 'events': [], 'comparisons': [], 'closed': False}
        report['direct'].append(context)
        async with RecordingServer(native, context['events']) as server:
            discovered = await server.list_tools()
            context['inventory'] = [t.model_dump(mode='json', by_alias=True, exclude_none=True) for t in discovered]
            converted = {t.name: MCPUtil.to_function_tool(t, server, convert_schemas_to_strict=True, failure_error_function=None) for t in discovered}
            for value in INPUTS:
                raw = value.encode('utf-8')
                for name in ('h0_base64', 'h0_sha256'):
                    arguments = json.dumps({'input': value}, ensure_ascii=True)
                    expected = base64.b64encode(raw).decode('ascii') if name == 'h0_base64' else hashlib.sha256(raw).hexdigest()
                    context_arg = ToolContext(context=None, tool_name=name, tool_call_id='direct-' + str(len(context['comparisons'])), tool_arguments=arguments)
                    actual = await converted[name].on_invoke_tool(context_arg, arguments)
                    require(actual == {'type': 'text', 'text': expected}, 'FunctionTool reference mismatch')
                    context['comparisons'].append({'name': name, 'input': value, 'expected': expected, 'actual': actual})
        context['closed'] = True
    if endpoint is not None:
        url = urlsplit(endpoint)
        require(url.scheme == 'http' and url.hostname == '127.0.0.1' and url.port is not None and not url.username and not url.password and url.path == '/v1' and not url.query and not url.fragment, 'Use a credential-free literal loopback http://127.0.0.1:PORT/v1 endpoint')
        agent_report = {'events': [], 'closed': False, 'prompt': PROMPT, 'model': model, 'tool_choice': 'default-auto', 'tool_filter': None, 'provider_requests': []}
        report['agent'] = agent_report
        async def observe_request(request):
            payload = json.loads(request.content)
            agent_report['provider_requests'].append({'tool_names': [t['function']['name'] for t in payload.get('tools', [])], 'tool_choice': payload.get('tool_choice', 'omitted')})
        async with httpx2.AsyncClient(trust_env=False, timeout=40, event_hooks={'request': [observe_request]}) as transport:
            async with AsyncOpenAI(base_url=endpoint, api_key='local-not-a-secret', max_retries=0, timeout=40, http_client=transport) as client:
                async with RecordingServer(native, agent_report['events']) as server:
                    agent_report['inventory'] = [t.model_dump(mode='json', by_alias=True, exclude_none=True) for t in await server.list_tools()]
                    agent = Agent(name='H0 local byte workflow', instructions='Use only the provided local native tools. Follow the requested sequence exactly and copy actual tool outputs. Your final answer must be only a JSON object with exactly two string fields, base64 and sha256. Use the actual tool results as their values; no other text.', mcp_servers=[server], model=OpenAIChatCompletionsModel(model=model, openai_client=client), model_settings=ModelSettings(temperature=0, max_tokens=512, parallel_tool_calls=False, extra_body={'chat_template_kwargs': {'enable_thinking': False}}))
                    result = await asyncio.wait_for(Runner.run(agent, PROMPT, max_turns=5), timeout=120)
                    agent_report['final_output'] = str(result.final_output)
        agent_report['closed'] = True
    require(hashlib.sha256(native.read_bytes()).hexdigest() == NATIVE_SHA, 'Native image changed')


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--native', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--endpoint')
    parser.add_argument('--model', default='Qwen3-4B-Q4_K_M.gguf')
    args = parser.parse_args()
    native = args.native.resolve(strict=True)
    set_tracing_disabled(True)
    report = {'passed': False}
    with args.output.open('x', encoding='utf-8') as handle:
        try:
            with asyncio.Runner() as runner:
                runner.run(run(native, args.endpoint, args.model, report))
            report['passed'] = True
            from verify import verify
            verify(report)
        except BaseException as error:
            report['passed'] = False
            report['error'] = {'type': type(error).__name__, 'message': str(error)}
            raise
        finally:
            json.dump(report, handle, ensure_ascii=True, indent=2)
            handle.write('\n')
    print(json.dumps({'passed': True, 'direct_references': 24, 'model_workflow': report['agent'] is not None}))


if __name__ == '__main__':
    main()
