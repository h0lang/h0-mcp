# OpenAI Agents SDK with H0 Native Tools

This first-party, AI-assisted Windows x64 example uses `MCPServerStdio` and real SDK `FunctionTool` calls. An optional `Agent` / `Runner` task uses a caller-provided local model endpoint. It is not an OpenAI endorsement or outside adoption report.

Tested versions are Python 3.12.14, openai-agents 0.26.2, OpenAI client 3.63.0 and MCP 2.3.0. The version-pinned dependency snapshot targets Windows Python 3.12; it is not a cross-platform or hash-locked environment. Python, client dependencies, the model server and model weights are separate from the 49,152-byte H0 executable. No model or binary is bundled here.

## Install and run without a model

Change into this example directory. Use PowerShell 7 and a writable working directory. The example requires fresh output filenames and never overwrites an existing report.

```powershell
$ErrorActionPreference = 'Stop'
$env:TEMP = Join-Path (Get-Location) '.tmp'
$env:TMP = $env:TEMP
$env:PIP_CACHE_DIR = Join-Path (Get-Location) '.pip-cache'
New-Item -ItemType Directory -Force $env:TEMP, $env:PIP_CACHE_DIR | Out-Null
py -3.12 -m venv .venv
if ($LASTEXITCODE -ne 0) { throw 'venv failed' }
.\.venv\Scripts\python.exe -B -m pip install -r requirements-windows-py312.txt
if ($LASTEXITCODE -ne 0) { throw 'dependency installation failed' }
Invoke-WebRequest 'https://github.com/h0lang/h0-mcp/releases/download/v0.1.1/h0-mcp-windows-x64.exe' -OutFile h0-mcp.exe
if ((Get-FileHash h0-mcp.exe -Algorithm SHA256).Hash.ToLowerInvariant() -ne '444a2aaec0d013dc9a0292710c1d04762b06ca7e2ba5aff5b9414874170a2fe1') { throw 'native checksum mismatch' }
.\.venv\Scripts\python.exe -O -B replay.py --native h0-mcp.exe --output direct-report.json
if ($LASTEXITCODE -ne 0) { throw 'direct replay failed' }
.\.venv\Scripts\python.exe -O -B verify.py direct-report.json
if ($LASTEXITCODE -ne 0) { throw 'report verification failed' }
```

Two fresh stdio contexts discover all four tools, convert them with `MCPUtil.to_function_tool`, and execute 24 Base64/SHA-256 reference comparisons. Inputs include empty text, ASCII, controls, Korean, emoji, NUL and 4,096 UTF-8 bytes. Merkle-root and C ABI layout are discovered, not invoked. The report records SDK call boundaries, not raw transport bytes or OS process-reaping proof.

MCP SDK 2.3.0 uses automatic protocol discovery. In the measured raw transport, its first `server/discover` probe receives H0's `-32601 Method not found`; the SDK then initializes successfully with protocol `2024-11-05`. No protocol-mode override was used. This is expected observed fallback, not support for the newer discovery method.

## Optional actual local model task

First start your own compatible model server on literal loopback. Server setup, model weights and their download are outside this example. The tested server was an existing llama.cpp build 12925 with Qwen3-4B-Q4_K_M.gguf, model SHA-256 `7485fe6f11af29433bc51cab58009521f205840f5b4ae3a32fa7f92e8534fdf5`, context 16,384, one slot, Jinja tool calling, seed 1337 and thinking disabled. No verified GPU claim is made.

With that existing server listening on your selected port:

```powershell
.\.venv\Scripts\python.exe -O -B replay.py --native h0-mcp.exe --endpoint http://127.0.0.1:8080/v1 --model Qwen3-4B-Q4_K_M.gguf --output agent-report.json
if ($LASTEXITCODE -ne 0) { throw 'local agent replay failed' }
.\.venv\Scripts\python.exe -O -B test_verify.py agent-report.json
if ($LASTEXITCODE -ne 0) { throw 'report controls failed' }
```

The endpoint must be credential-free HTTP on `127.0.0.1`, with a port and `/v1` path. The client uses a literal non-secret placeholder key, ignores HTTP proxy environment configuration and disables SDK tracing. It does not connect to a paid model API. The caller owns model-server startup and shutdown; the example does not stop existing services.

The actual agent receives all four tools without a filter or forced tool choice. Request hooks record the names actually offered to the local provider. The fixed prompt asks for `h0_base64(input="H0!")`, followed by `h0_sha256` of the real Base64 result. The measured task selected the two correct tools, used `SDAh` as the second input and returned an exact two-key JSON answer (`base64` and `sha256`) matching both reference values. Settings are temperature 0, up to 512 generated tokens per request, no client retries, at most five agent turns and a 120-second agent timeout.

This is one prompt-guided task success with a four-tool menu. It is not an independent tool-selection benchmark, a reliability estimate, a token or latency comparison, or evidence of external adoption. Linux, other models, arbitrary prompts, TLS, production isolation and full MCP conformance are outside the measured scope.

## Offline regression checks

`python -B test_verify.py` and `python -O -B test_verify.py` use explicitly synthetic test data and execute no SDK, native process or model. Supplying an actual agent report runs the same corruption controls against that report. Checks reject failed reports, incorrect values or IDs, incomplete contexts, a filtered or forced provider menu and a second request before its preceding response. Successful value comparisons alone do not mark the CLI successful: `passed` is set only after async resource and Runner shutdown, and any exception leaves an error report and nonzero process exit.

### Trial history and final-output validation

Earlier natural-language-answer prototypes and the initial source replay returned the two correct values; their original records and older verifier are preserved as diagnostics. They are not retrospectively treated as strict-JSON successes. During the final-format revision, the first attempt placed the JSON requirement in the user prompt: Base64 completed, but the next local model request failed with HTTP 500 while parsing generated tool-call arguments. Its report remains `passed=false` and the process exited nonzero. The second attempt restored the original byte-workflow user prompt and placed only the final JSON-format requirement in the system instructions. That attempt completed both native calls and returned the exact JSON values. The current source matches that second format attempt.

Thus the format-revision record is two attempts, one failure and one success, not a 1/1 success rate or a reliability benchmark. No further prompt search was performed after the second format attempt. The verifier parses the whole final answer as a JSON object with exactly `base64` and `sha256`, rejects duplicate keys, and compares the complete values. Overlong digests, extra fields and prose that merely mentions the correct values are rejected.
