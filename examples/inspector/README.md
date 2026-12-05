# MCP Inspector CLI

Inspect H0's tool schemas and make a first tool call before connecting a model. The current recorded environment is Windows x64, Node 24.22.3, Inspector 2.18.0 and H0 MCP 0.1.8. The released server is 53,248 bytes and needs no Node or Python runtime. Inspector itself requires Node: `^22.23.4 || ^24.22.1 || >=26.12.1`.

## First use on Windows

Use a fresh directory on D: and PowerShell 7.3 or later with `node` and `npm` available. This block downloads and verifies the pinned executable before running it, installs the pinned client with package scripts disabled, discovers the four tools, and calls Base64 and SHA-256. No local H0 compilation is required.

```powershell
& {
    $ErrorActionPreference = 'Stop'
    $PSNativeCommandArgumentPassing = 'Standard'
    $PSNativeCommandUseErrorActionPreference = $false
    if (Test-Path -LiteralPath '.\h0-mcp-windows-x64.exe') {
        throw 'Use a fresh directory to avoid replacing an existing executable'
    }
    Invoke-WebRequest 'https://github.com/h0lang/h0-mcp/releases/download/v0.1.8/h0-mcp-windows-x64.exe' -OutFile 'h0-mcp-windows-x64.exe'
    $expectedSha256 = '1bbe0b4ed654054534f65154d98b41fe4da528f25b4785c833b133cd14cc6886'
    if ((Get-FileHash -LiteralPath '.\h0-mcp-windows-x64.exe' -Algorithm SHA256).Hash -ne $expectedSha256) {
        throw 'H0 MCP 0.1.8 checksum mismatch'
    }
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

    npm install --prefix $inspectorRoot --ignore-scripts --no-audit --no-fund --save-exact @modelcontextprotocol/inspector@2.18.0
    if ($LASTEXITCODE -ne 0) { throw 'Inspector installation failed' }
    $inspectorCli = Join-Path $inspectorRoot 'node_modules\@modelcontextprotocol\inspector\clients\launcher\build\index.js'

    node $inspectorCli --cli $h0Mcp --method tools/list
    if ($LASTEXITCODE -ne 0) { throw 'Tool discovery failed' }

    node $inspectorCli --cli $h0Mcp --method tools/call --tool-name h0_base64 --tool-arg 'input=H0!'
    if ($LASTEXITCODE -ne 0) { throw 'Base64 call failed' }

    node $inspectorCli --cli $h0Mcp --method tools/call --tool-name h0_base64 --tool-args-json '{"input":""}'
    if ($LASTEXITCODE -ne 0) { throw 'Empty-input call failed' }

    node $inspectorCli --cli $h0Mcp --method tools/call --tool-name h0_sha256 --tool-arg 'input=SDAh'
    if ($LASTEXITCODE -ne 0) { throw 'SHA-256 call failed' }
}
```

Continue only if the whole block finishes without an error. The tool inventory contains `h0_sha256`, `h0_base64`, `h0_merkle_root` and `h0_cabi_layout`. The three tool responses, in order, contain these text values:

```json
{"content":[{"type":"text","text":"SDAh"}]}
{"content":[{"type":"text","text":""}]}
{"content":[{"type":"text","text":"91f0770bac659f829857647edd36cfabe2c4f193b50eb4390e16ad3eb646ddb2"}]}
```

These commands use the CLI's default result output. `--format json` uses a different output envelope. Keep `--tool-args-json` for the empty string: an empty `--tool-arg input=` is not equivalent. PowerShell's `Standard` native argument passing preserves the quoted JSON when invoking `node`.

Each command creates a separate stdio connection and disconnects after its method finishes. This does not register H0 in a desktop client. The setup places npm cache and Inspector state under `.h0-inspector` and selects an in-memory secret store. These environment settings apply to the current PowerShell session. This local server needs no OAuth credentials.

## Recorded checks

The [0.1.8 public raw record](https://github.com/h0lang/h0-mcp/releases/download/v0.1.8/h0-mcp-inspector-2.18.0-validation-2026-12-06.json) contains ten selected traced CLI checks: initialization, four-tool discovery, six valid Base64/SHA-256/C ABI results and two expected input rejections. Invalid C ABI width `3` and numeric Base64 input return CLI exit code `5` and JSON-RPC code `-32602`. Five valid computations were compared with Python's standard library; one C ABI layout was checked against the explicit fixed example. A separate direct Base64 call also passed without the Python recording proxy. Merkle computation was not tested.

The ten traced checks used ten fresh native processes, so they do not prove recovery within one session. This is H0-maintainer verification, not an Inspector endorsement or evidence of outside adoption. Web UI, HTTP transport, model behavior, general protocol conformance and other operating systems were not tested.

The first-use block above was separately replayed from a fresh directory with Node 24.22.3 and npm 12.2.3. Tool discovery and all three response values were checked. The traced record and this replay are separate observations.

### Historical replay

The [earlier 0.1.1 record](https://github.com/h0lang/h0-mcp/releases/download/v0.1.1/h0-inspector-cli-record-2026-12-04.json) used Inspector 2.17.0 and recorded tool discovery plus six Base64/SHA-256 checks. It preserves its initial empty-argument failure and resolution. Its SHA-256 is `6c7bd5f16650c40aa9da8dfe400badb3c773d26612b97cd1fd8f6f5092bfe5e1`; it is not a 0.1.8 result.

[Official pinned CLI guide](https://github.com/modelcontextprotocol/inspector/blob/20660ba5501e9a2637f46301782fdb4c595cad7e/clients/cli/README.md)
