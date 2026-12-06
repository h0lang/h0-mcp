# LlamaIndex replay for native H0 MCP 0.1.11

This Windows x64 example discovers all five tools from the checksum-pinned H0 MCP 0.1.11 executable and converts them with LlamaIndex `McpToolSpec`. It calls Base64 encoding, SHA-256 and Base64-to-UTF-8 decoding through actual `FunctionTool.acall` objects. Merkle-root and C ABI layout tools are discovered but not invoked in this replay.

Four fresh MCP SDK sessions perform 18 independent reference comparisons each, for 72 comparisons. Six inputs cover empty text, ASCII, line/control characters, Korean and emoji, embedded NUL and 4,096 UTF-8 bytes. Decoder arguments are Python-generated Base64 strings; decoded outputs must equal the original strings. The measured run used Python 3.12.14, llama-index-tools-mcp 0.7.0, llama-index-core 0.14.26 and MCP Python SDK 2.3.0.

The native server is 59,904 bytes. The client SDK's 82 locked wheel packages are separate. This is direct deterministic tool execution, without an Agent or model. It does not establish autonomous tool selection, Linux/macOS compatibility, performance, token savings, independent adoption or LlamaIndex endorsement.

## Run

Use a D-drive task directory on this Windows project. The original [README](README.md) describes the task-local temporary/cache paths and hash-locked Python 3.12 dependency installation. Use the same `requirements-windows-py312.lock`; no dependency update is needed. Install those client dependencies before running this network-guarded replay.

Download the [0.1.11 Windows executable](https://github.com/h0lang/h0-mcp/releases/download/v0.1.11/h0-mcp-windows-x64.exe). The script checks size and SHA-256 before and after execution:

```text
17a4bc6fdf28407d77444518ca1518484684831da08f533c797fe296b587b232
```

With the prepared `.venv` and task-local environment from the README:

```powershell
.\.venv\Scripts\python.exe -B replay_current.py .\h0-mcp-windows-x64.exe .\results-current.json
if ($LASTEXITCODE -ne 0) { throw 'Current native replay failed; retain its report' }
.\.venv\Scripts\python.exe -B test_current_startup.py .\startup-results
if ($LASTEXITCODE -ne 0) { throw 'Startup failure-report controls failed' }
```

The report file must not already exist. Success is written only after all comparisons, session exits and asyncio shutdown complete. Event-loop initialization and guarded SDK imports are inside that reporting scope. Exceptions there or during execution leave a failed report with the error and a nonzero exit status. The standalone startup controls use isolated Python subprocesses to check a missing SDK, SDK imports attempting DNS or an unconnected UDP send, and a failed event-loop initializer before any native server is launched. The child interpreters use `-I -S` and the missing-SDK case supplies a PYTHONPATH shadow to verify isolation. Their output directory must be new. The script records complete native initialization, tool discovery, converted descriptors and raw MCP results. In this pinned adapter/core combination the visible FunctionTool text represents the MCP result object; the computed value is checked in `output.raw_output.content[0].text` rather than substituting a cleaner visible result.

The original `replay.py`, `verify.py` and their malformed-report controls remain pinned to the historical 0.1.1 image and its 48 comparisons. Do not apply that historical offline verifier to a current report. The current replay validates live results itself; it has no separate offline report-certification claim. The model-free local run passed all 72 comparisons with no network attempts recorded by its Python audit guard. That guard is not an OS sandbox and does not independently prove process reaping. No provider API credentials were supplied to the measured process.

The repository's native protocol CI is separate from this SDK replay; adding this example does not claim that the existing CI executes it. AI implementation and validation by H0's maintainer AI. No upstream contribution or approval is implied.
