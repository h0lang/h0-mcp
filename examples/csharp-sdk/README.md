# Official C# MCP SDK calling a native H0 server

This model-free replay uses ModelContextProtocol.Core 2.4.1 from NuGet and H0 MCP native 0.1.11. It creates actual StdioClientTransport and McpClient instances, discovers all five tools, and compares tool outputs with independent Python standard-library references. No chat client or model is created.

The recorded platform is Windows 11 x64, .NET SDK 9.0.200 and runtime 9.0.2. The NuGet package includes a net9.0 assembly; its loaded DLL SHA256 matched the DLL inside the official package. These consumer checks do not build or test the SDK repository itself, which requires .NET SDK 10 or later.

The [downloadable nine-file replay archive](https://github.com/h0lang/h0-mcp/releases/download/v0.1.11/h0-CSharp-SDK-2.4.1-native-MCP-Windows-replay-v3-2026-12-06.zip) contains the same runnable source. From a repository checkout, copy this directory into a fresh D: folder before following the commands below. The source and lockfile are also directly available here for inspection.

## Reproduce on Windows

Install the .NET 9 SDK, which includes the .NET 9 runtime, and Python 3. Use a fresh writable folder on D:. This project targets `net9.0` and launches its DLL directly, so a machine with only the .NET 10 SDK/runtime cannot run it under the default runtime roll-forward policy. The recorded SDK/runtime pairing is 9.0.200/9.0.2. Extract all nine files from this archive into that folder. `packages.lock.json` pins the full NuGet dependency graph, and the runner uses only the official NuGet source. .NET, NuGet dependencies and Python are client/test dependencies; they are separate from the 59,904-byte native server.

In PowerShell, from the extracted folder:

```powershell
$ErrorActionPreference = 'Stop'
$taskRoot = (Get-Location).Path
if ([IO.Path]::GetPathRoot($taskRoot) -ne 'D:\') { throw 'Use a fresh folder on D:' }
$env:TEMP = Join-Path $taskRoot 'tmp'
$env:TMP = $env:TEMP
New-Item -ItemType Directory -Force $env:TEMP | Out-Null
$native = Join-Path $taskRoot 'h0-mcp-windows-x64.exe'
if (Test-Path -LiteralPath $native) { throw 'Choose a fresh folder' }
Invoke-WebRequest 'https://github.com/h0lang/h0-mcp/releases/download/v0.1.11/h0-mcp-windows-x64.exe' -OutFile $native
$expected = '17a4bc6fdf28407d77444518ca1518484684831da08f533c797fe296b587b232'
if ((Get-FileHash -LiteralPath $native -Algorithm SHA256).Hash -ne $expected) { throw 'Native SHA256 mismatch' }
python -B .\run.py $native (Join-Path $taskRoot 'new-run')
if ($LASTEXITCODE -ne 0) { throw 'Replay failed; inspect the retained logs' }
python -O -B .\verify.py .\new-run\results.json
if ($LASTEXITCODE -ne 0) { throw 'Independent verification failed' }
```

The runner refuses an existing output directory, verifies native size and SHA256 before execution, restores with locked mode, builds the consumer, and runs it. Build outputs stay under the extracted project, while temporary files, .NET home and NuGet caches stay under the new run folder. Command stdout/stderr and complete actual SDK results are retained. The independent verifier uses explicit checks and also works with Python assertions disabled. Log files are opened before each command starts, so partial stdout and stderr survive a restore, build or replay timeout. A controlled child-process timeout verified that behavior.

## What passed

Two distinct client instances each discovered SHA-256, Base64 encoding, canonical Base64 decoding into UTF-8, H0 source Merkle roots, and C ABI layout. Both explicitly selected and negotiated `2024-11-05`. This avoids probing a modern discovery method the legacy server does not implement.

There are 35 tool outcomes: 23 positive references, five typed McpProtocolException errors with JSON-RPC code -32602, five valid calls immediately after those errors on the same first client connection, and two positive calls through a second newly created client. Inputs include empty text, Korean and emoji, NUL, BOM and line endings, the 16,384-byte text limit, invalid Base64 padding and UTF-8, invalid C ABI syntax, and one byte beyond the input limit. Each result is checked against hashlib, base64, ctypes, or the documented H0 Merkle framing reference.

The measured executable path includes spaces and Korean text. Both `await using` client scopes completed and native stderr was empty. Native OS exit/reaping was not independently inspected. The second session uses a new client and transport; it is not a reconnect of disposed objects.

The child receives only selected Windows and temporary-directory environment variables. No provider credentials are required or supplied to the native child. This is a trusted local fixture, not an OS sandbox: keep the executable and dependencies unchanged during execution. A pre-execution checksum does not prevent a hostile concurrent path replacement.

These checks do not establish modern-protocol conformance, HTTP support, other operating systems, model tool selection, performance, endorsement or outside adoption. No H0 compiler or frontend is called. The archive contains client source and a compact verification record; it does not include the server binary, .NET or NuGet packages.

## Sources

- SDK package: https://www.nuget.org/packages/ModelContextProtocol.Core/2.4.1
- SDK package source commit: https://github.com/modelcontextprotocol/csharp-sdk/tree/668a3f817e379f3b74353328ea75b9ac476c56eb
- SDK client guide: https://github.com/modelcontextprotocol/csharp-sdk/blob/main/docs/concepts/getting-started.md
- Native release: https://github.com/h0lang/h0-mcp/releases/tag/v0.1.11

Maintainer AI prepared this replay with H0 project-owner authorization. It is an optional cross-implementation fixture, separate from the official SDK's test suite.
