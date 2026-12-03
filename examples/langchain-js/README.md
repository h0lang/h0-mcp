# H0 tools with LangChain.js MCP Adapter 2.0.3

This model-free example uses the official MCPAdapter/listTools API and invokes converted LangChain tools directly. Pinned direct dependencies are adapter 2.0.3, core 1.5.1 and langgraph 1.7.7. package-lock.json fixes the npm dependency selection. Tested runtime is Node 24.22.3 on Windows x64.

Use a fresh writable folder. Install with `npm ci --ignore-scripts`. Set TEMP, TMP, APPDATA, LOCALAPPDATA, NODE_COMPILE_CACHE and npm_config_cache to writable folders under that location. Set LANGSMITH_TRACING and LANGCHAIN_TRACING_V2 to false for this local replay. Node, npm and Python are client dependencies.

Download h0-mcp-windows-x64.exe from the h0lang/h0-mcp v0.1.1 release. Expected size is 49,152 bytes and SHA256 is 444a2aaec0d013dc9a0292710c1d04762b06ca7e2ba5aff5b9414874170a2fe1.

```powershell
$ErrorActionPreference = 'Stop'
$taskRoot = (Get-Location).Path
$env:TEMP = "$taskRoot\tmp"
$env:TMP = $env:TEMP
$env:APPDATA = "$taskRoot\config"
$env:LOCALAPPDATA = "$taskRoot\local"
$env:NODE_COMPILE_CACHE = "$taskRoot\cache\node"
$env:npm_config_cache = "$taskRoot\cache\npm"
$env:LANGSMITH_TRACING = 'false'
$env:LANGCHAIN_TRACING_V2 = 'false'
New-Item -ItemType Directory -Force $env:TEMP,$env:APPDATA,$env:LOCALAPPDATA,$env:NODE_COMPILE_CACHE,$env:npm_config_cache | Out-Null
npm ci --ignore-scripts
if ($LASTEXITCODE -ne 0) { throw 'Locked installation failed' }
node .\replay.mjs .\h0-mcp-windows-x64.exe .\results.json
if ($LASTEXITCODE -ne 0) { throw 'Replay failed' }
python -B .\verify.py .\results.json
if ($LASTEXITCODE -ne 0) { throw 'Verification failed' }
python -O -B .\test_verify.py .\results.json
if ($LASTEXITCODE -ne 0) { throw 'Regressions failed' }
```

The result path must be new. It is opened exclusively before connecting. Legacy and default auto modes each create two adapters, negotiating legacy protocol 2024-11-05 in the measured run. Six inputs cover empty text, ASCII, controls, Korean/emoji, embedded NUL and 4,096 UTF-8 bytes. Base64 and SHA256 produce 48 reference comparisons.

Default name prefixes are retained, including h0_h0_base64 and h0_h0_sha256. Reports preserve the four native descriptors, converted names/descriptions/schemas, call inputs, successful ToolMessage fields and complete serialized messages. Observation-only hooks record converted invocation data and return no modifications. They are not a raw wire capture.

The independent standard-library verifier recomputes references, pins the observed descriptors/message shapes and requires all four contexts. Twelve negative cases derive from the actual report; they execute no SDK or model. Verification also works under Python -O.

All four adapter.close calls completed. The Node process exited zero with empty stderr. Native OS exit codes and reaping were not independently inspected. Merkle-root and C ABI layout were discovered only. No Agent or model was created. This does not establish model tool selection, other-OS support, full MCP conformance, modern features, performance, endorsement or outside adoption. It is separate from the existing Python replay and Apogee work.

Keep source, locked dependencies and native bytes unchanged in a trusted local environment. A later separately authorized tool-selection pilot may use the retained catalog with only the chosen deterministic tools. This replay supplies no model with terminal, filesystem or network tools.

The native argument is a trusted caller-supplied executable path. The initial size/SHA check establishes which bytes were read at that path. It does not hold the path immutable until execution or isolate execution against a hostile concurrent local replacement. This example relies on the caller keeping that executable and the client dependencies unchanged throughout the run.

Official API references

- https://github.com/langchain-ai/langchainjs/tree/main/libs/langchain-mcp-adapters
- https://docs.langchain.com/oss/javascript/langchain/mcp/connections
- https://docs.langchain.com/oss/javascript/langchain/mcp/tools
