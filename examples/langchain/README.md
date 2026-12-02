# LangChain native MCP replay (Windows x64)

This model-free interoperability check uses the current `langchain.mcp.MCPAdapter` and the unchanged public H0 MCP v0.1.1 executable. The server executable alone is 49,152 bytes. Python and the LangChain, FastMCP and MCP client dependencies are separately required; 49,152 bytes is not the size of the client environment.

Tested on Windows x64 with Python 3.13.14, LangChain 1.5.2, langchain-core 1.8.5, FastMCP 4.2.6 and MCP 2.3.0. `langchain.mcp` is a beta API and emits `LangChainBetaWarning`; the replay pins the tested packages. No model, model credentials, paid API, or cloud agent is used.

## Run

Use an extracted working directory on D:. These PowerShell commands keep temporary and package-cache files beneath that directory.

```powershell
$null = New-Item -ItemType Directory -Force tmp, pipcache, 'Native binary with spaces'
$env:TEMP = (Resolve-Path .\tmp).Path
$env:TMP = $env:TEMP
$env:PIP_CACHE_DIR = (Resolve-Path .\pipcache).Path
$env:LANGCHAIN_TRACING_V2 = 'false'
$env:LANGSMITH_TRACING = 'false'
$env:OTEL_SDK_DISABLED = 'true'
py -3.13 -m venv .venv
& .\.venv\Scripts\python.exe -B -m pip install -r requirements-lock.txt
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

## R5 trace-proxy regression checks

R5 forwards physical stdout EOF to the caller before waiting for the native child. After flushing, it redirects its stdout descriptor to the null device and closes its Python stdout wrapper. This permits a caller to observe response EOF while keeping its input open, then close its input so a child waiting for stdin EOF can exit. Ordinary child exit codes, including 7, are preserved. On POSIX, a child terminated by signal N maps to the conventional shell status `128 + N`, so SIGTERM maps to 143. The proxy does not re-send that signal to itself. Windows status handling is unchanged. The SDK runner is unchanged.

The proxy also separates child-stdin BrokenPipe from JSON parsing and trace logging failures. When a child closes input while exiting, its native exit code is preserved. A child that closes input without exiting is a forwarding failure. On a parsing or logging failure, cleanup targets only the held native child: terminate, wait up to one second, then kill and wait up to three seconds. Escalation runs in the forwarding thread when needed to release the main stdout reader. Child stdin is closed in a `finally` block.

The standard-library tests use real Python child processes and pipes, without LangChain packages or a native executable:

```powershell
py -3.13 -O -B test_trace_proxy.py
if ($LASTEXITCODE -ne 0) { throw 'Trace proxy regression failed' }
```

Thirteen cases cover unusable trace destinations, logging failure after startup, malformed input or child output, native exit 7, exit before caller EOF, normal byte echo, final input without a newline, a 2 MiB request to a non-consuming child, a POSIX child ignoring SIGTERM, response EOF before caller input EOF, and a POSIX child terminating itself with SIGTERM. The large-request fixture waits until the request is traced before exiting with 7. The signal fixture self-expires after six seconds but the proxy must clean it up within four; this bounds negative-control cleanup without PID-based signaling.

Windows passed eleven cases and skipped the two POSIX-only signal tests. Linux WSL passed all thirteen proxy cases. The preserved R3 proxy failed the new EOF case: the caller could not observe response EOF while its input remained open. The negative control then closed caller input to let its child exit naturally. Earlier R2 controls reproduced masked native exit 7 and delayed cleanup of a signal-ignoring child. The preserved R4 proxy returned 241 rather than 143 for the child self-SIGTERM case; R5 passed that negative-control regression. R5 passed a fresh actual SDK trace run with all 20 reference comparisons. No PID-based cleanup is used by the tests. Linux results cover only proxy tests; actual LangChain SDK interoperability remains Windows-only.

## Official references

- [LangChain MCPAdapter](https://docs.langchain.com/oss/python/langchain/mcp)
- [Connection lifecycle and protocol eras](https://docs.langchain.com/oss/python/langchain/mcp/connections)
- [H0 MCP release and checksums](https://github.com/h0lang/h0-mcp/releases/tag/v0.1.1)
