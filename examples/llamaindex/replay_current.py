"""Actual LlamaIndex McpToolSpec conversion and FunctionTool calls; no model."""
import asyncio
import base64
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import platform
import sys


def require(value, message):
    if not value:
        raise RuntimeError(message)


# The SDK replay does not need network access. Fail visibly if it tries it.
network_attempts = []
def audit(event, args):
    if event in ('socket.connect', 'socket.connect_ex', 'socket.sendto', 'socket.getaddrinfo',
                 'socket.gethostbyname', 'socket.gethostbyaddr', 'socket.getnameinfo'):
        network_attempts.append(event)
        raise RuntimeError('Network access is outside this local replay: ' + event)

NATIVE_SHA = '17a4bc6fdf28407d77444518ca1518484684831da08f533c797fe296b587b232'
VERSIONS = {'llama-index-tools-mcp': '0.7.0', 'llama-index-core': '0.14.26', 'mcp': '2.3.0'}
INPUTS = ['', 'H0 native', 'line1\nline2\r\tend', '한글 😀 "quoted" \\ path', 'zero\0byte', 'H0' * 2048]
NAMES = ['h0_base64', 'h0_base64_decode', 'h0_cabi_layout', 'h0_merkle_root', 'h0_sha256']


async def run(native, report):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from mcp.types import CallToolResult
    from llama_index.tools.mcp import McpToolSpec

    require(platform.system() == 'Windows' and platform.machine().lower() in ('amd64', 'x86_64'), 'Measured platform is Windows x64')
    require(sys.version_info[:2] == (3, 12), 'The selected wheel lock targets Python 3.12')
    for name, expected in VERSIONS.items():
        require(importlib.metadata.version(name) == expected, 'Unexpected SDK version: ' + name)
    image = native.read_bytes()
    require(len(image) == 59904 and hashlib.sha256(image).hexdigest() == NATIVE_SHA, 'Unexpected native image')
    report.update(versions=VERSIONS, python=platform.python_version(), platform='Windows x64',
        native_bytes=len(image), native_sha256=NATIVE_SHA, model_calls=0, contexts=[],
        scope='Actual McpToolSpec conversion and FunctionTool.acall over MCP SDK stdio ClientSession. No BasicMCPClient convenience wrapper, Agent, model, performance benchmark, full MCP conformance, OS process-reaping proof, endorsement or outside adoption.')
    for number in range(1, 5):
        context = {'number': number, 'comparisons': [], 'context_exit_completed': False}
        report['contexts'].append(context)
        params = StdioServerParameters(command=str(native), args=[], env={
            'TEMP': os.environ['TEMP'], 'TMP': os.environ['TMP']})
        async with stdio_client(params) as streams:
            async with ClientSession(*streams, read_timeout_seconds=15.0) as session:
                initialized = await session.initialize()
                context['initialization'] = initialized.model_dump(mode='json', by_alias=True, exclude_none=True)
                require(initialized.server_info.name == 'h0-mcp', 'Wrong server identity')
                discovery = await session.list_tools()
                context['native_discovery'] = discovery.model_dump(mode='json', by_alias=True, exclude_none=True)
                require(sorted(tool.name for tool in discovery.tools) == NAMES, 'Wrong native inventory')
                spec = McpToolSpec(client=session, include_resources=False)
                tools = await spec.to_tool_list_async()
                require(sorted(tool.metadata.name for tool in tools) == NAMES, 'Wrong converted inventory')
                context['converted_tools'] = [tool.metadata.to_openai_tool() for tool in tools]
                for value in INPUTS:
                    for name in ('h0_base64', 'h0_sha256', 'h0_base64_decode'):
                        tool = next(t for t in tools if t.metadata.name == name)
                        data = value.encode('utf-8')
                        expected = base64.b64encode(data).decode('ascii') if name == 'h0_base64' else hashlib.sha256(data).hexdigest()
                        argument = base64.b64encode(data).decode('ascii') if name == 'h0_base64_decode' else value
                        if name == 'h0_base64_decode':
                            expected = value
                        output = await tool.acall(input=argument)
                        require(not output.is_error and output.tool_name == name, 'Converted tool failed')
                        raw = output.raw_output
                        require(isinstance(raw, CallToolResult), 'Missing actual MCP CallToolResult')
                        require(raw.is_error is not True and len(raw.content) == 1 and raw.content[0].type == 'text', 'Invalid raw tool result')
                        require(raw.content[0].text == expected, 'Reference mismatch')
                        context['comparisons'].append({'tool': name, 'input': value,
                            'input_utf8_bytes': len(data), 'actual_argument': argument, 'expected': expected,
                            'output': output.model_dump(mode='json'),
                            'raw_mcp': raw.model_dump(mode='json', by_alias=True, exclude_none=True)})
        context['context_exit_completed'] = True
    report['native_sha256_after'] = hashlib.sha256(native.read_bytes()).hexdigest()
    require(report['native_sha256_after'] == NATIVE_SHA, 'Native image changed')
    report['network_attempts'] = network_attempts
    report['reference_comparisons'] = sum(len(c['comparisons']) for c in report['contexts'])
    require(report['reference_comparisons'] == 72 and not network_attempts, 'Incomplete local replay')


if __name__ == '__main__':
    require(len(sys.argv) == 3, 'Usage: replay.py NATIVE_EXE NEW_REPORT_JSON')
    report = {'passed': False, 'native_release': '0.1.11', 'historical_fixture_replaced': False}
    with Path(sys.argv[2]).open('x', encoding='utf-8') as handle:
        try:
            # Prepare Windows asyncio's wake-up socketpair before the guard,
            # while retaining a failed report if initialization itself fails.
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            sys.addaudithook(audit)
            with asyncio.Runner(loop_factory=lambda: loop) as runner:
                runner.run(run(Path(sys.argv[1]).resolve(strict=True), report))
            report['passed'] = True
        except BaseException as error:
            report['error'] = {'type': type(error).__name__, 'message': str(error)}
            report['network_attempts'] = network_attempts
            raise
        finally:
            json.dump(report, handle, ensure_ascii=False, indent=2)
            handle.write('\n')
    print(json.dumps({'passed': report['passed'], 'reference_comparisons': report['reference_comparisons'], 'model_calls': 0}))
