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

The traced invocation records native JSON-RPC requests and responses in `native-trace.jsonl`. The observed 20 native calls and two discovery requests reused one initialized native session across the context boundaries. Context re-entry is not evidence of a newly spawned process. At the end of the recorded local invocation, no trial native or tracer process remained. The traced replay exclusively creates native-trace.jsonl and refuses an existing trace file. It never appends to a previous file. Use a fresh extracted directory for every traced invocation.

The C ABI and Merkle tools were discovered but not invoked. This is a Windows client/tool compatibility test, not model-driven agent performance, a latency or token benchmark, general reliability, or external adoption evidence. The project and these materials are AI-assisted.

## Trace proxy regression checks

The proxy separates supervision from blocking output. Two daemon workers perform raw byte I/O with unbuffered native-child pipes. Main monitors forwarding failures, completed response drainage and native exit. On a parsing or logging failure, it cleans up only its held native child without joining a writer blocked by caller output backpressure: terminate, wait up to one second, then kill and wait up to three seconds. Immediately after child creation, a cleanup scope covers setup, allocation, platform-specific pipe setup and worker startup. Native launch itself runs inside the cleanup scope, with an initially absent child guarded during cleanup. For the CLI default SIGINT handler, Ctrl+C is deferred across child creation and local handle binding, then the original handler is restored before a pending interrupt is raised inside cleanup protection. Ignored or custom SIGINT handlers are left unchanged. A synchronized startup gate lets each worker claim its pipe before touching its descriptor. Cleanup closes that gate, reaps the owned child and closes only unclaimed pipe objects; a late-starting worker exits without accessing a descriptor cleanup owns. Workers avoid standard-stream Python buffered locks. The trace destination must not already exist. It is created once with exclusive-create flags, no-follow where available and a regular-file check. All records use that retained descriptor, so subsequent path replacement cannot redirect logging to another file. Existing user files are never unlinked or overwritten. Diagnostic stderr is best-effort nonblocking, with its original blocking flag restored in `finally`.

Input admission and completion share a condition. Already admitted parsing, trace writes and stdin closure resolve before native status is returned. Completion closes admission under the same lock, so new input processing cannot begin afterward. A worker waiting for future caller bytes permits native exit. Fatal failures take priority over waiting for admitted work.

A native child may half-close stdin while still producing responses. Expected peer-close ends native writes while complete frames already read in the admitted chunk are still parsed and traced; no further caller read is accepted. Request trace entries are input observations. `forwarding="attempted"` marks frames selected for a native write; `forwarding="not-attempted-peer-closed"` marks frames logged without another write after peer close. Correlated native responses establish completed calls. On Windows, child stdin uses synchronous [Win32 WriteFile](https://learn.microsoft.com/en-us/windows/win32/api/fileapi/nf-fileapi-writefile#pipes) from its first write to distinguish explicit peer-close errors 109, 232 and 233 from other failures. Failed payloads are not retried.

Normal output drains completely before completion. Native response EOF is physically forwarded to a caller that may keep input open until then. Ordinary exit codes, including 7, are preserved. POSIX signal N maps to conventional `128 + N`, so SIGTERM maps to 143. Windows exit-status handling is unchanged.

The standard-library suite uses real Python children and pipes, without LangChain packages or a native executable:

```powershell
$ErrorActionPreference = 'Stop'
py -3.13 -O -B test_trace_proxy.py
if ($LASTEXITCODE -ne 0) { throw 'Trace proxy regression failed' }
```

Thirty-eight cases cover trace destinations and write failures, malformed input/output, EOF ordering, native exit and signal status, shared stderr state, output backpressure, half-close drainage and input admission. Real `os.write` wrappers delay trace writes until after native exit, checking both completion and delayed failure. The success case includes two complete input frames in one write and verifies that the second frame remains traced after the first native write finds peer-close. Native stdout EOF is confirmed by a fixture readiness marker before its observation deadline.

The suite also verifies full 2 MiB fixture response drainage after the caller pauses reading for 1.5 seconds, and bounded failure after malformed input while both actual caller output pipes are full. Large frames belong to Python proxy fixtures, not an H0 MCP frame-capacity claim. Two additional fault injections raise an exception or KeyboardInterrupt immediately after a real child becomes ready, checking that the proxy reaps that held child and closes its pipe objects before fixture cleanup. Six worker-start cases inject an exception or interruption before the first or second worker starts, or interrupt after a real worker enters its raw read. They check unclaimed-pipe closure and preservation of active-worker descriptors. The current Linux WSL suite passed all 38 cases. Windows passed eight targeted file-safety and frame-limit cases; a complete Windows run of the current suite has not been measured locally. Required native CI results provide the separate full Windows verification. The actual Windows LangChain SDK trace separately passed all 20 reference comparisons. Tests use no PID-based cleanup. Linux results cover proxy tests only; SDK interoperability remains Windows-only.

Both directions use incremental bytearray framing with a maximum of 4 MiB of wire JSON payload per frame, excluding its LF delimiter. A final frame at EOF has the same payload limit. Complete frames are processed as they arrive, so many valid frames may exceed 4 MiB in total. Oversized unterminated input or output fails through owned-child cleanup. This proxy limit does not establish the native H0 server's frame capacity. Boundary, aggregate-frame, path-substitution and actual trace-descriptor write-failure regressions use Python fixtures.

On normal completion or failure before any worker claims a descriptor, the retained trace descriptor is closed explicitly. On fatal failure with active raw workers, CLI process teardown closes process-owned descriptors; cleanup does not close and reuse an active worker's descriptor. This script is a process wrapper, not an embeddable resource-lifetime API.

## Official references

- [LangChain MCPAdapter](https://docs.langchain.com/oss/python/langchain/mcp)
- [Connection lifecycle and protocol eras](https://docs.langchain.com/oss/python/langchain/mcp/connections)
- [H0 MCP release and checksums](https://github.com/h0lang/h0-mcp/releases/tag/v0.1.1)
