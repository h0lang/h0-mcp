# Microsoft Agent Framework native MCP replay

This H0-owned example checks the published `agent-framework-core==1.26.0` SDK with the released h0-mcp v0.1.1 Windows x64 server. It discovers all four tools, then checks SHA-256 and Base64 for empty text, `H0!` and Korean/emoji text with a newline. Six comparisons use `MCPStdioTool.call_tool`; six use the registered `FunctionTool.invoke` wrappers. Python standard-library results are the references.

The recorded environment is Windows x64, Python 3.13.14, MCP 2.3.0 and Tenacity 9.1.4. The 49,152-byte native server requires no Python runtime, but this client replay requires Python and the pinned packages in `requirements-lock.txt`. It needs no model API key. No Agent or Conversation is created, and no model-driven tool choice, Cloud service, Linux compatibility, production reliability or upstream endorsement is verified. The Merkle-root and ABI-layout tools are discovered but not called.

## Run

Use a fresh writable working directory containing this guide, `replay.py` and `requirements-lock.txt`. In PowerShell:

```powershell
$ErrorActionPreference = 'Stop'
$env:TEMP = Join-Path (Get-Location) 'runtime-tmp'
$env:TMP = $env:TEMP
$env:PIP_CACHE_DIR = Join-Path (Get-Location) 'pip-cache'
$env:PYTHONDONTWRITEBYTECODE = '1'
New-Item -ItemType Directory -Path $env:TEMP -Force | Out-Null
py -3.13 -B -m venv .venv
if ($LASTEXITCODE -ne 0) { throw 'Environment creation failed' }
& .\.venv\Scripts\python.exe -B -m pip install --no-compile -r requirements-lock.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
Invoke-WebRequest 'https://github.com/h0lang/h0-mcp/releases/download/v0.1.1/h0-mcp-windows-x64.exe' -OutFile h0-mcp.exe
& .\.venv\Scripts\python.exe -B -O replay.py (Resolve-Path .\h0-mcp.exe).Path proof.json
if ($LASTEXITCODE -ne 0) { throw 'Native SDK replay failed' }
```

The script checks the pinned executable SHA-256 before starting it. `proof.json` must not already exist. On success it records the dependency versions, tool inventory and all twelve input/reference/result comparisons, and prints `Four tools discovered; twelve SDK reference comparisons passed.` Checks use explicit exceptions and remain active with Python optimization enabled. The SDK connection is enclosed in its asynchronous context manager, with a 60-second overall operation deadline and a 15-second SDK request timeout.

A minimal install of the core package plus MCP initially failed because Tenacity was absent. The lock file includes it, as required by the SDK's MCP subscription recovery path. With MCP 2.3.0 the tested run also emitted a ping deprecation warning; the twelve comparisons still completed. This is a check of the released H0 server's legacy stdio interaction with these pinned client versions, not full support for every modern MCP capability.

The script clears `OTEL_` variables in its own process. It does not configure an exporter or model provider. This is not an OS network sandbox or a native-process network trace.

Official SDK source: https://github.com/microsoft/agent-framework/tree/main/python/packages/core

Recorded successful optimized run: [h0-microsoft-agent-framework-stdio-record-2026-12-04.json](https://github.com/h0lang/h0-mcp/releases/download/v0.1.1/h0-microsoft-agent-framework-stdio-record-2026-12-04.json). SHA-256: `5c6400105550630673efd4f9c3cf5713a0403b80761328fc8cc65fb7775e9b9d`. This is a project-run record, not external adoption.
