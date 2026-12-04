# mcp-agent native stdio fixture

This example connects LastMile AI's `mcp-agent` framework to the released Windows x64 H0 MCP server. It discovers all four tools, then compares twelve Base64 and SHA-256 results with Python's standard library: six through `gen_client` and six through `Agent.call_tool`. Inputs include an empty string, `H0!`, and Korean text with an emoji and newline.

The recorded environment is Windows x64, Python 3.13.14, mcp-agent 0.2.6 and MCP SDK 1.30.0. Only the two top-level packages are pinned here; transitive dependencies are not a complete lockfile. The framework and its Python dependencies are separate from the native H0 server. No model is attached, and no provider key is needed.

## Run from a fresh environment

First [download and verify the Windows x64 v0.1.1 executable](../../README.md#install-a-released-executable). Keep its release name `h0-mcp-windows-x64.exe` in the repository root. Start PowerShell in that root on your working drive. The following block requires the `python3.13.exe` command and keeps the new environment, cache, home and temporary files under `examples/mcp-agent/.work`. If your Python 3.13 installation uses a different command, set `$python313` to its executable path instead of the `Get-Command` line below; keep the version check.

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $work = Join-Path (Get-Location).Path 'examples\mcp-agent\.work'
    $env:TEMP = Join-Path $work 'temp'
    $env:TMP = $env:TEMP
    $env:PIP_CACHE_DIR = Join-Path $work 'pip-cache'
    $env:HOME = Join-Path $work 'home'
    $env:USERPROFILE = $env:HOME
    $env:APPDATA = Join-Path $work 'appdata'
    $env:LOCALAPPDATA = Join-Path $work 'localappdata'
    $env:PYTHONDONTWRITEBYTECODE = '1'
    $env:PYTHONIOENCODING = 'utf-8'
    $env:OTEL_SDK_DISABLED = 'true'
    $env:DO_NOT_TRACK = '1'
    foreach ($path in @($work, $env:TEMP, $env:PIP_CACHE_DIR, $env:HOME, $env:APPDATA, $env:LOCALAPPDATA)) {
        New-Item -ItemType Directory -Force -Path $path | Out-Null
    }
    $python313 = (Get-Command python3.13.exe -ErrorAction Stop).Source
    & $python313 -B -c "import sys; sys.exit(0 if sys.version_info[:2] == (3, 13) else 1)"
    if ($LASTEXITCODE -ne 0) { throw 'Python 3.13 is required' }
    & $python313 -B -m venv (Join-Path $work 'venv')
    if ($LASTEXITCODE -ne 0) { throw 'Virtual environment creation failed' }
    $python = Join-Path $work 'venv\Scripts\python.exe'
    & $python -B -m pip install --no-compile --only-binary=:all: -r .\examples\mcp-agent\requirements.txt
    if ($LASTEXITCODE -ne 0) { throw 'Client installation failed' }
    $replay = (Resolve-Path '.\examples\mcp-agent\replay.py').Path
    $binary = (Resolve-Path '.\h0-mcp-windows-x64.exe').Path
    Push-Location $work
    try {
        & $python -B -O $replay $binary
        if ($LASTEXITCODE -ne 0) { throw 'Reference replay failed' }
    } finally {
        Pop-Location
    }
}
```

The final line reports `"passed": true`, `"checks": 12`, `"framework": "0.2.6"` and `"mcp": "1.30.0"`. The block writes `trial-result.json` under `examples/mcp-agent/.work` and restores the repository-root working directory afterward. The script uses explicit exceptions, including under `-O`. Its 60-second async deadline allows normal context cleanup when a call times out. The script verifies the released executable's SHA-256 before creating a connection.

The environment settings apply to this PowerShell session. Use a fresh session for unrelated work afterward. Start from a fresh directory without a `.env` file or provider credentials; the example also passes explicit framework settings with usage telemetry and tracing disabled.

## Version and tool names matter

A fresh mcp-agent 0.2.6 install initially resolved MCP SDK 2.3.0, then failed importing `mcp.server.fastmcp` before any H0 call. The explicit `mcp==1.30.0` pin is part of this tested recipe.

The configured server name is `h0`. Direct sessions call `h0_base64` and `h0_sha256`; `Agent.list_tools()` exposes `h0_h0_base64` and `h0_h0_sha256`. The replay checks the entire namespaced inventory and uses those exact Agent names. Its first unprefixed Agent call failed and is preserved in the public record.

## Recorded scope

The [public reference record and embedded replay](https://github.com/h0lang/h0-mcp/releases/download/v0.1.1/h0-mcp-agent-reference-record-2026-12-04.json) includes inputs, outputs, package and executable hashes, and both initial setup failures. Record SHA-256: `133a1a4f8c5140c7d4a09cadddadc122598ca4ca17058169572b58abcf6340f7`. The final recorded trial exited successfully with empty stderr and no matching native server process remaining afterward.

This is an H0-maintainer integration test, not a framework endorsement or external adoption. ABI layout and Merkle root were discovered only. Linux, other Python versions, hosted services, model behavior, performance and complete protocol conformance were not tested by this example.

[Official mcp-agent MCP guide](https://docs.mcp-agent.com/mcp-agent-sdk/mcp/overview) | [Upstream client source at the inspected revision](https://github.com/lastmile-ai/mcp-agent/blob/f62d849350816588b1c6294e7914bbe4d8b84072/src/mcp_agent/mcp/gen_client.py)
