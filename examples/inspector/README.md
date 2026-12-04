# MCP Inspector CLI

Use the official Inspector to inspect H0's tool schemas and call a tool before connecting a model. The recorded environment was Windows x64, Node 24.22.3 and Inspector 2.17.0. Node and the Inspector package are separate from the 49,152-byte H0 executable.

First [download and verify the Windows x64 v0.1.1 executable](../../README.md#install-a-released-executable). Start a fresh PowerShell 7.3 or later session in the directory containing `h0-mcp-windows-x64.exe`. The JSON argument examples below depend on PowerShell's `Standard` native argument passing.

```powershell
$PSNativeCommandArgumentPassing = 'Standard'
$h0Mcp = (Resolve-Path '.\h0-mcp-windows-x64.exe').Path
$inspectorRoot = Join-Path (Get-Location).Path '.h0-inspector'
$env:TEMP = Join-Path $inspectorRoot 'temp'
$env:TMP = $env:TEMP
$env:npm_config_cache = Join-Path $inspectorRoot 'npm-cache'
$env:npm_config_userconfig = Join-Path $inspectorRoot 'npm-user.conf'
$env:npm_config_globalconfig = Join-Path $inspectorRoot 'npm-global.conf'
$env:MCP_STORAGE_DIR = Join-Path $inspectorRoot 'storage'
$env:MCP_INSPECTOR_OAUTH_STATE_PATH = Join-Path $env:MCP_STORAGE_DIR 'oauth.json'
$env:MCP_CLIENT_CONFIG_PATH = Join-Path $env:MCP_STORAGE_DIR 'client.json'
$env:MCP_CATALOG_PATH = Join-Path $inspectorRoot 'catalog.json'
$env:MCP_INSPECTOR_LOG_DIR = Join-Path $inspectorRoot 'logs'
$env:MCP_INSPECTOR_SECRET_STORE = 'memory'
New-Item -ItemType Directory -Force -Path $env:TEMP | Out-Null

npm install --prefix $inspectorRoot --ignore-scripts --no-audit --no-fund --save-exact @modelcontextprotocol/inspector@2.17.0
if ($LASTEXITCODE -ne 0) { throw 'Inspector installation failed' }
$inspectorCli = Join-Path $inspectorRoot 'node_modules\@modelcontextprotocol\inspector\clients\launcher\build\index.js'

node $inspectorCli --cli $h0Mcp --format json --method tools/list
if ($LASTEXITCODE -ne 0) { throw 'Tool discovery failed' }

node $inspectorCli --cli $h0Mcp --format json --method tools/call --tool-name h0_base64 --tool-args-json '{"input":"H0!"}'
if ($LASTEXITCODE -ne 0) { throw 'Base64 call failed' }

node $inspectorCli --cli $h0Mcp --format json --method tools/call --tool-name h0_base64 --tool-args-json '{"input":""}'
if ($LASTEXITCODE -ne 0) { throw 'Empty-input call failed' }
```

The tool list contains `h0_sha256`, `h0_base64`, `h0_merkle_root` and `h0_cabi_layout`. The two Base64 results have this shape:

```json
{"result":{"content":[{"type":"text","text":"SDAh"}]}}
{"result":{"content":[{"type":"text","text":""}]}}
```

Inspector 2.17.0 rejects `--tool-arg input=` as an invalid parameter before a tool call. Use `--tool-args-json` to preserve an empty string. Each command creates its own stdio connection and disconnects after the method finishes. These commands do not register H0 in a desktop client's configuration.

The environment variables above place Inspector state and npm cache in the local `.h0-inspector` directory, and select an in-memory secret store. They apply to the current PowerShell session. No OAuth credentials are needed for this server.

## Recorded checks

The [public raw result record](https://github.com/h0lang/h0-mcp/releases/download/v0.1.1/h0-inspector-cli-record-2026-12-04.json) contains seven successful CLI invocations: tool discovery, then six Base64/SHA-256 calls covering an empty string, `H0!`, and `release 한글 🤖` followed by a newline. All six results matched Python's Base64 and SHA-256 reference implementations. The record also preserves the initial CLI argument failure and its resolution. SHA-256 of the published record: `6c7bd5f16650c40aa9da8dfe400badb3c773d26612b97cd1fd8f6f5092bfe5e1`.

Four tools were discovered; only Base64 and SHA-256 were called. This is an H0-maintainer CLI test on Windows, not an Inspector endorsement or evidence of outside adoption. Web UI, HTTP transport, model behavior, security properties and other operating systems were not tested.

[Official Inspector CLI guide](https://github.com/modelcontextprotocol/inspector/blob/2069a1a4d8c777360621f4c90c04017012bd5fae/clients/cli/README.md) | [Inspector environment variables](https://github.com/modelcontextprotocol/inspector/blob/2069a1a4d8c777360621f4c90c04017012bd5fae/docs/environment-variables.md)
