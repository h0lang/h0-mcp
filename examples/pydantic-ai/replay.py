"""Real Pydantic AI MCPToolset calls, without an Agent or model request."""
import os
import sys

sys.dont_write_bytecode = True

import argparse
import asyncio
import base64
import hashlib
import importlib.metadata
import json
import platform
import tempfile
from pathlib import Path

NATIVE_SHA256 = '444a2aaec0d013dc9a0292710c1d04762b06ca7e2ba5aff5b9414874170a2fe1'
CASES = ['', 'H0 native', 'line1\nline2\r\tend', '한글 😀 "quoted" \\ path', 'zero\0byte', 'H0' * 2048]
TOOLS = ['h0_base64', 'h0_cabi_layout', 'h0_merkle_root', 'h0_sha256']


def configure_work(root: Path) -> Path:
    root = root.resolve()
    root.mkdir(parents=True, exist_ok=True)
    for name, folder in [('TEMP', 'tmp'), ('TMP', 'tmp'), ('APPDATA', 'config'), ('LOCALAPPDATA', 'local'), ('XDG_CACHE_HOME', 'cache')]:
        path = root / folder
        path.mkdir(exist_ok=True)
        os.environ[name] = str(path)
    os.environ['PYTHONDONTWRITEBYTECODE'] = '1'
    os.environ['LOGFIRE_SEND_TO_LOGFIRE'] = 'false'
    tempfile.tempdir = os.environ['TEMP']
    return root


async def session(binary: Path, mode: str, number: int) -> dict:
    from fastmcp import Client
    from fastmcp.client.transports import StdioTransport
    from pydantic_ai.mcp import MCPToolset

    transport = StdioTransport(command=str(binary), args=[], cwd=str(binary.parent), keep_alive=False)
    client = Client(transport, mode=mode, cache=False, timeout=15, init_timeout=15)
    toolset = MCPToolset(client, prefer_tasks=False, cache_tools=False, tool_error_behavior='error')
    result = {'mode': mode, 'session': number, 'comparisons': [], 'ping_checks': 0}
    try:
        async with asyncio.timeout(60):
            async with toolset:
                tools = await toolset.list_tools()
                if sorted(tool.name for tool in tools) != TOOLS:
                    raise AssertionError('Unexpected native tool discovery')
                result['tools'] = [tool.model_dump(mode='json', by_alias=True, exclude_none=True) for tool in tools]
                result['protocol_version'] = client.protocol_version
                result['server'] = client.server_info.model_dump(mode='json')
                if client.protocol_version != '2024-11-05':
                    raise AssertionError('Unexpected protocol for the pinned released server')
                for value in CASES:
                    if not await client.ping():
                        raise AssertionError('SDK ping failed')
                    result['ping_checks'] += 1
                    data = value.encode('utf-8')
                    for name, expected in [('h0_base64', base64.b64encode(data).decode()), ('h0_sha256', hashlib.sha256(data).hexdigest())]:
                        actual = await toolset.direct_call_tool(name, {'input': value})
                        if not isinstance(actual, str) or actual != expected:
                            raise AssertionError(f'{name} returned a nonmatching reference')
                        result['comparisons'].append({'tool': name, 'input': value, 'input_utf8_bytes': len(data), 'expected': expected, 'actual': actual})
        result['client_disconnected'] = not client.is_connected()
        if not result['client_disconnected']:
            raise AssertionError('SDK context remained connected')
    finally:
        await transport.close()
    result['transport_close_completed'] = True
    return result


async def run(binary: Path, modes: list[str]) -> dict:
    from pydantic_ai import models

    with binary.open('rb') as stream:
        image = stream.read(49153)
    if binary.suffix.lower() != '.exe' or len(image) != 49152 or hashlib.sha256(image).hexdigest() != NATIVE_SHA256:
        raise ValueError('Use the exact released Windows x64 .exe')
    versions = {name: importlib.metadata.version(name) for name in ['pydantic-ai-slim', 'fastmcp-slim', 'mcp', 'mcp-types', 'pydantic']}
    if versions['pydantic-ai-slim'] != '2.78.0' or versions['fastmcp-slim'] != '4.2.5' or versions['mcp'] != '2.3.0':
        raise ValueError('Install the frozen requirements-lock.txt')
    report = {'passed': False, 'requested_modes': list(modes), 'python': platform.python_version(), 'platform': platform.platform(), 'versions': versions, 'native_bytes': len(image), 'native_sha256': NATIVE_SHA256, 'sessions': [], 'scope': 'Direct MCPToolset API only; no Agent, model, performance, token-savings, Linux or outside-adoption test'}
    with models.override_allow_model_requests(False):
        report['model_requests_allowed'] = models.ALLOW_MODEL_REQUESTS
        for mode in modes:
            for number in [1, 2]:
                report['sessions'].append(await session(binary, mode, number))
    report['reference_comparisons'] = sum(len(s['comparisons']) for s in report['sessions'])
    report['ping_checks'] = sum(s['ping_checks'] for s in report['sessions'])
    report['passed'] = True
    return report


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--binary', type=Path, required=True)
    parser.add_argument('--work-root', type=Path, default=Path(__file__).resolve().parent / '.h0-replay-work')
    parser.add_argument('--mode', choices=['legacy', 'auto', 'both'], default='legacy')
    args = parser.parse_args()
    configure_work(args.work_root)
    binary = args.binary.resolve(strict=True)
    modes = ['legacy', 'auto'] if args.mode == 'both' else [args.mode]
    report = asyncio.run(run(binary, modes))
    print(json.dumps(report, ensure_ascii=True, indent=2))


if __name__ == '__main__':
    main()
