# H0 Native Tools with Pydantic AI 2.78.0

This example uses the real Pydantic AI MCPToolset API to discover and call H0's released Windows x64 stdio server. No Agent or model is instantiated. Model requests are disabled with Pydantic AI's override_allow_model_requests(False).

A separately hash-locked [Linux x64 companion](LINUX.md) uses the same published session function with a Linux native-image guard. The Windows procedure and wheel hashes below remain specific to Windows.

Tested client distributions are pydantic-ai-slim 2.78.0 with the MCP extra, FastMCP-slim 4.2.5 and MCP 2.3.0, on Python 3.13.14 and Windows x64. Pydantic AI's published compatibility bound selects FastMCP below 4.2.6. The 52 client-side dependency versions and selected Windows/Python 3.13 wheel hashes are frozen in requirements-lock.txt.

## What the replay does

For each selected negotiation mode it creates two separate Client/MCPToolset contexts, discovers four tools, performs twelve Base64/SHA256 comparisons per context and six health-check pings per context. The six inputs cover empty text, ASCII, line/control characters, Korean/emoji, an embedded NUL and 4,096 UTF-8 bytes.

The initial measured run passed 48 comparisons and 24 pings across legacy and auto modes. Both modes negotiated MCP 2024-11-05 with the released H0 server. The package release is v0.1.1; the server's protocol identity reports version 1.0.0. Merkle-root and C ABI tools were discovered only.

SDK context disconnection and transport.close completion are checked. Native process exit codes and OS-level reaping are not separately inspected. This Windows fixture does not test Linux; use the companion's separate results and scope. Modern 2026-07-28 protocol features, task execution, agent/model behavior, performance, token savings and outside adoption were not tested.

## Run on Windows

Extract these source files to any writable Windows folder. Place the downloaded h0-mcp-windows-x64.exe in that folder, then open PowerShell there. Install 64-bit Python 3.13. The frozen wheel hashes target the tested Windows/Python 3.13 environment. In PowerShell, set task-local temporary/configuration/cache locations before creating or installing the environment:

```powershell
$ErrorActionPreference = 'Stop'
$taskRoot = (Get-Location).Path
$env:TEMP = "$taskRoot\tmp"
$env:TMP = $env:TEMP
$env:APPDATA = "$taskRoot\config"
$env:LOCALAPPDATA = "$taskRoot\local"
$env:PIP_CACHE_DIR = "$taskRoot\cache\pip"
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:PIP_DISABLE_PIP_VERSION_CHECK = '1'
$env:PIP_CONFIG_FILE = 'NUL'
New-Item -ItemType Directory -Force $env:TEMP,$env:APPDATA,$env:LOCALAPPDATA,$env:PIP_CACHE_DIR | Out-Null
py -3.13 -B -m venv "$taskRoot\.venv"
if ($LASTEXITCODE -ne 0) { throw 'Virtual environment creation failed' }
& "$taskRoot\.venv\Scripts\python.exe" -B -m pip install --index-url https://pypi.org/simple --cache-dir $env:PIP_CACHE_DIR --require-hashes --only-binary=:all: -r "$taskRoot\requirements-lock.txt"
if ($LASTEXITCODE -ne 0) { throw 'Hash-locked installation failed' }
$replayOutput = @(& "$taskRoot\.venv\Scripts\python.exe" -B "$taskRoot\replay.py" --binary "$taskRoot\h0-mcp-windows-x64.exe" --mode both)
if ($LASTEXITCODE -ne 0) { throw 'Native SDK replay failed' }
$replayOutput | Set-Content -LiteralPath "$taskRoot\result.json" -Encoding utf8
& "$taskRoot\.venv\Scripts\python.exe" -B "$taskRoot\verify_results.py" "$taskRoot\result.json"
if ($LASTEXITCODE -ne 0) { throw 'Independent result verification failed' }
```

Download the native executable from https://github.com/h0lang/h0-mcp/releases/tag/v0.1.1. The replay requires its exact 49,152-byte size and SHA256 444a2aaec0d013dc9a0292710c1d04762b06ca7e2ba5aff5b9414874170a2fe1. The command accepts an absolute .exe path, including paths with spaces. Runtime temporary/configuration/cache folders default to .h0-replay-work beside replay.py; --work-root selects another writable Windows path. The default is independent of the caller working directory.

Use --mode legacy for the explicit legacy handshake (the default) or --mode auto to test FastMCP's default negotiation. This is a direct native executable transport, with no mock SDK, wire rewrite, model API or paid service.

The 49,152-byte size applies only to the H0 server. Python, Pydantic AI and its client dependencies are separate. Our measured Windows runs used D: for all project, temporary and cache files. Other drive letters were not tested. Installed client libraries, source files, native image and cache contents are trusted for this controlled replay; no protection against hostile concurrent replacement is claimed.

## API references

Current MCP client guide: https://pydantic.dev/docs/ai/mcp/client/
API reference: https://pydantic.dev/docs/ai/api/pydantic-ai/mcp/
The current MCPToolset API replaces the older MCPServerStdio examples. This source uses a prebuilt FastMCP Client and the public list_tools/direct_call_tool methods without a model run.

Prepared with AI assistance and maintainer authorization. Source license: Apache License 2.0.

The verifier requires exactly two complete contexts for a single requested mode or four for both, with fixed call/ping totals. Its explicit checks remain active under Python -O. Counterexamples can be checked with python -B test_verifier.py result.json; the README native-failure guards can be checked with python -B test_recipe.py on Windows with PowerShell 7 installed.
