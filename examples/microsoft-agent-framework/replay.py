"""Project-run Windows x64 Microsoft Agent Framework MCP replay; no model."""
import asyncio
import base64
import hashlib
import importlib.metadata
import json
import os
from pathlib import Path
import sys

for key in list(os.environ):
    if key.startswith('OTEL_'):
        del os.environ[key]

from agent_framework import MCPStdioTool

EXPECTED_BINARY = '444a2aaec0d013dc9a0292710c1d04762b06ca7e2ba5aff5b9414874170a2fe1'
EXPECTED_TOOLS = {'h0_sha256', 'h0_base64', 'h0_merkle_root', 'h0_cabi_layout'}


def text_result(value):
    if not isinstance(value, list) or len(value) != 1:
        raise RuntimeError('Expected exactly one SDK Content result')
    text = getattr(value[0], 'text', None)
    if not isinstance(text, str):
        raise RuntimeError('Expected SDK text content')
    return text


async def run(binary):
    calls = []
    async with MCPStdioTool(
        name='h0-native-fixture', command=str(binary),
        load_prompts=False, request_timeout=15,
    ) as server:
        functions = {function.name: function for function in server.functions}
        if set(functions) != EXPECTED_TOOLS:
            raise RuntimeError(f'Unexpected SDK tool inventory: {sorted(functions)}')
        for route in ('call_tool', 'function_invoke'):
            for text in ('', 'H0!', 'release \uD55C\uAE00 \U0001F916\n'):
                data = text.encode('utf-8')
                for name, expected in (
                    ('h0_base64', base64.b64encode(data).decode('ascii')),
                    ('h0_sha256', hashlib.sha256(data).hexdigest()),
                ):
                    if route == 'call_tool':
                        value = await server.call_tool(name, input=text)
                    else:
                        value = await functions[name].invoke(arguments={'input': text})
                    actual = text_result(value)
                    if actual != expected:
                        raise RuntimeError(f'{route}/{name}: reference mismatch')
                    calls.append({'route': route, 'name': name, 'input': text, 'expected': expected, 'actual': actual})
    return calls


def main():
    output = Path(sys.argv[2])
    if output.exists():
        raise FileExistsError('Choose a new proof path; an existing result will not be replaced')
    binary = Path(sys.argv[1]).resolve()
    digest = hashlib.sha256(binary.read_bytes()).hexdigest()
    if digest != EXPECTED_BINARY:
        raise RuntimeError('Expected the pinned Windows x64 h0-mcp v0.1.1 binary')
    calls = asyncio.run(asyncio.wait_for(run(binary), timeout=60))
    if len(calls) != 12:
        raise RuntimeError('Expected twelve reference comparisons')
    report = {
        'platform': sys.platform, 'python': sys.version.split()[0],
        'versions': {name: importlib.metadata.version(name) for name in ('agent-framework-core', 'mcp', 'tenacity')},
        'native_binary_sha256': digest, 'native_binary_bytes': binary.stat().st_size,
        'tools_discovered': sorted(EXPECTED_TOOLS), 'calls': calls,
        'model_driven': False, 'external_adoption': False,
        'agent_or_conversation_run_verified': False,
    }
    with output.open('x', encoding='utf-8') as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
        handle.write('\n')
    print('Four tools discovered; twelve SDK reference comparisons passed.')


if __name__ == '__main__':
    main()
