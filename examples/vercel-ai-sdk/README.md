# H0 native stdio tools with Vercel AI SDK MCP 2.0.109

This example connects the real `@ai-sdk/mcp` client to H0's released Windows x64 native server. It discovers four tools and executes Base64 and SHA-256 through the SDK's converted `tools[name].execute` functions. No model, agent or paid API is used. Node.js is a client dependency; the H0 server executable itself does not require Node or Python.

Tested with Node.js 24.22.3 and `@ai-sdk/mcp` 2.0.109 on Windows x64. Client dependencies are pinned in package-lock.json. Each protocol mode creates two separate clients and checks six inputs against two tools, for 48 comparisons across four clients. Inputs include empty text, ASCII, control characters, Korean and emoji, an embedded NUL and 4,096 UTF-8 bytes.

The default discovery mode first sends `server/discover`, receives the native server's method-not-found response, and falls back to `initialize`. The explicit legacy mode disables discovery. Both negotiate protocol 2024-11-05. The native package release is v0.1.1; its reported server identity version is 1.0.0. Merkle-root and C ABI tools are discovered only.

## Run on Windows x64

Use Node.js 22 or later, npm, and Python 3.10 or later for independent verification and regression checks. Extract these files to a writable project folder. Download `h0-mcp-windows-x64.exe` from the [v0.1.1 release](https://github.com/h0lang/h0-mcp/releases/tag/v0.1.1) into that folder. The replay checks the 49,152-byte image against SHA-256 `444a2aaec0d013dc9a0292710c1d04762b06ca7e2ba5aff5b9414874170a2fe1` before connecting.

Open PowerShell in the example folder. These settings keep npm and runtime working files local to the chosen folder:

```powershell
$ErrorActionPreference = 'Stop'
$taskRoot = (Get-Location).Path
if (Test-Path -LiteralPath "$taskRoot\results.json") { throw 'Choose a fresh result path before running' }
$env:TEMP = "$taskRoot\tmp"
$env:TMP = $env:TEMP
$env:APPDATA = "$taskRoot\config"
$env:LOCALAPPDATA = "$taskRoot\local"
$env:NODE_COMPILE_CACHE = "$taskRoot\cache\node"
$env:npm_config_cache = "$taskRoot\cache\npm"
$env:npm_config_prefix = "$taskRoot\npm-prefix"
New-Item -ItemType Directory -Force $env:TEMP,$env:APPDATA,$env:LOCALAPPDATA,$env:NODE_COMPILE_CACHE,$env:npm_config_cache | Out-Null
npm ci --ignore-scripts
if ($LASTEXITCODE -ne 0) { throw 'Locked dependency installation failed' }
node .\replay.mjs .\h0-mcp-windows-x64.exe .\results.json
if ($LASTEXITCODE -ne 0) { throw 'SDK replay failed' }
python -B .\verify.py .\results.json
if ($LASTEXITCODE -ne 0) { throw 'Independent verification failed' }
python -O -B .\test_verify.py .\results.json
if ($LASTEXITCODE -ne 0) { throw 'Verifier regressions failed' }
node .\test_replay.mjs .\results.json
if ($LASTEXITCODE -ne 0) { throw 'Converted-result regressions failed' }
```

The result path must be new. The replay writes UTF-8 JSON directly and uses exclusive file creation. Keep the executable and example files unchanged during execution. The small transport wrapper observes the documented SDK transport interface; SDK packages and native wire messages are not rewritten. The result records sent requests, received responses and converted tool results. SDK schema conversion supplies `isError: false` when the native response omits that optional field.

The replay itself requires converted isError to be exactly boolean false before recording any comparison. Its shared boundary helper is exercised with captured real SDK results rather than a mocked SDK. The standard-library Python verifier rejects duplicate JSON keys and non-JSON numeric constants before checking every expected input, recomputes Base64/SHA-256 independently of the server, requires exact observed request/notification/response envelope field sets and ordering in the original handshake/call traffic, and requires the observed fixed result shapes: native content with an optional boolean-false isError, and converted content plus exactly boolean-false isError. Both contents must equal the independently computed text result; unobserved metadata fields are rejected. It rejects missing sessions, matching-but-wrong expected/actual values, altered negotiation and the wrong native release. It pins initialize request protocolVersion 2025-11-25, empty capabilities and clientInfo ai-sdk-mcp-client 1.0.0. Discovery metadata is pinned to observed protocolVersion 2026-07-28, empty client capabilities and the same identity. It requires the complete observed legacy initialize result, including tools capability and server identity, plus the exact method-not-found fallback. The tool-list request must match the observed initial request with no params, and its response must omit nextCursor, as observed for this complete single-page inventory. The complete four observed tool descriptors, including their inputSchema type, properties and required arguments, must match exactly. These are checks of this pinned replay, not general protocol conformance. It also works with `python -O -B`. Run `python -B test_verify.py results.json` to check the real baseline and five mutations independently in all four sessions (20 negative cases): reordered negotiation, an initialized notification with an ID and invented reply, a missing request ID, a response with a method, and a response with both result and error. Another 15 raw JSON negative cases reject conflicting duplicate flags/response IDs/request methods and NaN/Infinity/-Infinity. Another 20 negative cases reject unobserved top-level request/response fields, including response params. Another 64 negative cases reject unobserved structuredContent fields in wire/converted results or converted results alone, including nested boolean/number and integer/float mismatches that the old dictionary equality accepted. Another 160 negative cases independently alter each of the four descriptors, covering missing/null/empty inputSchema, schema type/properties/required arguments, description and extra fields. Another 16 negative cases reject request cursors, unexpected empty request params, and nonempty or empty response nextCursor fields. Another 70 negative cases mutate initialize parameters, discovery metadata, fallback details and matching wire/stored initialize responses. Run `node test_replay.mjs results.json` for 48 real converted-result fixtures, 192 old-predicate invalid-flag acceptances, 240 strict-flag rejections and 48 altered-content rejections without starting the SDK or native server. The Python regressions retain their inputs under `.verify-regression-work` beside the script.

## Scope

The regression script also rejects 32 invalid result-flag cases: boolean true, a string, integer zero and null, each placed in matching wire/converted results or only the converted result, independently in all four sessions. A successful wire result may omit `isError` or use exactly boolean false; the converted SDK result must use exactly boolean false.

All four `client.close()` calls completed in the measured run, and the Node replay exited 0 with empty stderr. Native child exit codes and OS-level reaping were not independently inspected. This is local stdio interoperability, not a production HTTP deployment, full MCP conformance, modern protocol-feature coverage, model performance, token savings, framework endorsement or outside adoption. Other operating systems and dependency versions are not established by this test.
