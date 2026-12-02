# LangChain native MCP replay (Windows x64)

This model-free interoperability check uses the current `langchain.mcp.MCPAdapter` and the unchanged public H0 MCP v0.1.1 executable. The server executable alone is 49,152 bytes. Python and the LangChain, FastMCP and MCP client dependencies are separately required; 49,152 bytes is not the size of the client environment.

Tested on Windows x64 with Python 3.13.14, LangChain 1.5.2, langchain-core 1.8.5, FastMCP 4.2.6 and MCP 2.3.0. `langchain.mcp` is a beta API and emits `LangChainBetaWarning`; the replay pins the tested packages. No model, model credentials, paid API, or cloud agent is used.

## Run

Change into `examples/langchain` in a checkout, or use the extracted replay directory. These PowerShell commands keep temporary and package-cache files beneath that directory.

```powershell
$ErrorActionPreference = 'Stop'
$null = New-Item -ItemType Directory -Force tmp, pipcache, 'Native binary with spaces'
$env:TEMP = (Resolve-Path .\tmp).Path
$env:TMP = $env:TEMP
$env:PIP_CACHE_DIR = (Resolve-Path .\pipcache).Path
$env:LANGCHAIN_TRACING_V2 = 'false'
$env:LANGSMITH_TRACING = 'false'
$env:OTEL_SDK_DISABLED = 'true'
py -3.13 -m venv .venv
if ($LASTEXITCODE -ne 0) { throw 'Python 3.13 environment creation failed' }
& .\.venv\Scripts\python.exe -B -m pip install -r requirements-lock.txt
if ($LASTEXITCODE -ne 0) { throw 'Dependency installation failed' }
Invoke-WebRequest 'https://github.com/h0lang/h0-mcp/releases/download/v0.1.1/h0-mcp-windows-x64.exe' -OutFile '.\Native binary with spaces\h0-mcp.exe'
$binary = (Resolve-Path '.\Native binary with spaces\h0-mcp.exe').Path
if ((Get-FileHash -LiteralPath $binary -Algorithm SHA256).Hash -ine '444a2aaec0d013dc9a0292710c1d04762b06ca7e2ba5aff5b9414874170a2fe1') { throw 'Binary SHA-256 mismatch' }
& .\.venv\Scripts\python.exe -B trial.py --binary $binary
if ($LASTEXITCODE -ne 0) { throw 'Direct replay failed' }
& .\.venv\Scripts\python.exe -O -B trial.py --trace --binary $binary
if ($LASTEXITCODE -ne 0) { throw 'Optimized traced replay failed' }
```

The executable is downloaded separately and is not included in this kit. Each command requires a successful exit and reports `"passed": true` and `"reference_comparisons_passed": 20`. The runner checks the binary size and SHA-256 again.

## What is checked

The runner constructs an explicit stdio transport and a FastMCP client with `mode="legacy"`, then passes that client into `MCPAdapter`. This selects H0's initialize-handshake protocol era. The native server negotiated MCP `2024-11-05`; its `serverInfo.version` is `1.0.0`, distinct from package release tag `v0.1.1`. Default auto-mode compatibility was not measured in this trial.

The adapter discovers four tools. Eight fixed inputs exercise Base64 and SHA-256, including empty text, ASCII, Unicode, control characters and 4,096 UTF-8 bytes. The actual adapted LangChain tools are called through `ainvoke`, and results are compared with Python `base64` and `hashlib` using explicit exceptions that remain active under `-O`. Sixteen comparisons run inside the discovery context, two through retained tools after context exit, and two after explicitly re-entering the adapter: 20 comparisons per invocation, 40 across the two commands.

The traced invocation records native JSON-RPC requests and responses in `native-trace.jsonl`. The observed 20 native calls and two discovery requests reused one initialized native session across the context boundaries. Context re-entry is not evidence of a newly spawned process. At the end of the recorded local invocation, no trial native or tracer process remained. Trace files append if a replay is run again; use a fresh extracted directory to obtain a standalone trace.

The C ABI and Merkle tools were discovered but not invoked. This is a Windows client/tool compatibility test, not model-driven agent performance, a latency or token benchmark, general reliability, or external adoption evidence. The project and these materials are AI-assisted.

## R8 trace-proxy regression checks

R8 separates supervision from blocking output. Two daemon workers perform raw byte I/O with unbuffered native-child pipes. Main monitors forwarding failures, completed response drainage and native exit. On a parsing or logging failure, main cleans up only its held native child without joining a writer blocked by caller output backpressure: terminate, wait up to one second, then kill and wait up to three seconds. Workers do not use standard-stream Python buffered locks. Trace destinations must be regular files. Diagnostic stderr is raw and best-effort nonblocking, with its original blocking flag restored in `finally` because POSIX inherited descriptors may share that flag with the caller.

A native child may half-close its stdin while still producing responses. Expected peer-close ends only input forwarding; it is not a fatal event and starts no forced-exit deadline. The supervisor still waits for response drainage and the native exit code. On Windows, child stdin uses synchronous [Win32 WriteFile](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-writefile#pipes) from its first write because the CRT can collapse half-close to generic EINVAL. Only explicit Win32 peer-close codes 109, 232 and 233 are treated as BrokenPipe. Other errors remain failures; failed payloads are not retried. Other raw streams and POSIX child input use `os.write`.

Normal output drains completely before completion. After native response EOF, the output worker physically redirects its stdout descriptor to the null device, exposing EOF to a caller that may keep input open until then. Ordinary exit codes, including 7, are preserved. POSIX signal N maps to conventional `128 + N`, so SIGTERM maps to 143; the proxy does not re-send that signal to itself. Windows exit-status handling and the SDK runner are unchanged.

The standard-library regression runner starts real Python children and pipes, without LangChain packages or a native executable:

```powershell
$ErrorActionPreference = 'Stop'
py -3.13 -O -B test_trace_proxy.py
if ($LASTEXITCODE -ne 0) { throw 'Trace proxy regression failed' }
```

Seventeen cases retain the earlier destination, logging, malformed-input/output, EOF, native-exit, signal, shared-stderr-state and backpressure checks. They verify complete 2 MiB fixture response drainage, including a peer-stdin-half-close case where two 1 MiB frames remain pending and the caller deliberately waits 1.5 seconds before reading. Both full frames and exit 7 must survive. Another case fills both actual caller output pipe capacities, then requires failure exit after malformed input without reading either stream. Large frames belong to Python proxy fixtures, not an H0 MCP frame-capacity claim.

Windows passed fourteen cases and skipped three POSIX-only cases. Linux WSL passed all seventeen proxy cases. The preserved R7 proxy failed the new half-close case by terminating with 1 instead of preserving the pending responses and native exit 7. R8 passed a fresh actual SDK trace run with all 20 reference comparisons. Tests do not use PID-based cleanup. Linux results cover only proxy tests; actual LangChain SDK interoperability remains Windows-only.

## Official references

- [LangChain MCPAdapter](https://docs.langchain.com/oss/python/langchain/mcp)
- [Connection lifecycle and protocol eras](https://docs.langchain.com/oss/python/langchain/mcp/connections)
- [H0 MCP release and checksums](https://github.com/h0lang/h0-mcp/releases/tag/v0.1.1)
