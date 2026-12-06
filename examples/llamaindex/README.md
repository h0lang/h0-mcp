# H0 Native Tools through LlamaIndex McpToolSpec

This page preserves the historical native 0.1.1 fixture. For a separate, measured native 0.1.11 replay with five-tool discovery and 72 FunctionTool comparisons including Base64 decoding, see [the current-version replay](CURRENT.md). The historical files and verifiers below remain pinned.

This model-free Windows x64 fixture converts H0's four released MCP tools into real LlamaIndex FunctionTool objects and invokes Base64 and SHA-256 through FunctionTool.acall. It uses McpToolSpec 0.7.0, llama-index-core 0.14.26 and MCP Python SDK 2.3.0 on Python 3.12.14. Client SDK dependencies are separate from the 49,152-byte native server.

## Measured scope

Four fresh SDK stdio ClientSession contexts each perform twelve comparisons against Python's Base64 and SHA-256 reference implementations. Inputs cover empty text, ASCII, line and control characters, Korean and emoji, an embedded NUL and 4,096 UTF-8 bytes. The measured run passed all 48 comparisons. Merkle-root and C ABI layout tools are discovered only.

The package release is v0.1.1; the initialized server identifies as h0-mcp 1.0.0 and negotiates protocol 2024-11-05. Context exit completion is recorded. Native OS exit codes and process reaping are not independently inspected. This is not an Agent or BasicMCPClient convenience-wrapper test; it does not measure model behavior, Linux compatibility, modern protocol conformance, performance, token savings or outside adoption.

In this pinned adapter/core combination, FunctionTool's visible text block contains a representation of CallToolResult, rather than the bare computed value. Read the successful value from output.raw_output.content[0].text. The report and verifier preserve both forms; they do not substitute a cleaner visible result.

## Run on Windows x64

Use 64-bit Python 3.12. The selected wheel hashes target Windows/Python 3.12; the replay checks that major/minor version before executing the server. The verifier accepts final Python 3.12 patch-version metadata, while the measured native run remains specifically Python 3.12.14. Synthetic verifier metadata controls do not claim execution with another patch-level interpreter. Download [the released native image](https://github.com/h0lang/h0-mcp/releases/download/v0.1.1/h0-mcp-windows-x64.exe) and place it beside these files. Before installing, set task-local temporary and cache paths in PowerShell:

```powershell
$ErrorActionPreference = 'Stop'
$taskRoot = (Get-Location).Path
$env:TEMP = Join-Path $taskRoot 'tmp'
$env:TMP = $env:TEMP
$env:PIP_CACHE_DIR = Join-Path $taskRoot 'cache/pip'
$env:NLTK_DATA = Join-Path $taskRoot 'cache/nltk'
$env:XDG_CACHE_HOME = Join-Path $taskRoot 'cache'
$env:APPDATA = Join-Path $taskRoot 'config'
$env:LOCALAPPDATA = Join-Path $taskRoot 'local'
$env:PYTHONUTF8 = '1'
$env:PYTHONDONTWRITEBYTECODE = '1'
$env:OTEL_SDK_DISABLED = 'true'
New-Item -ItemType Directory -Force $env:TEMP,$env:PIP_CACHE_DIR,$env:NLTK_DATA,$env:APPDATA,$env:LOCALAPPDATA | Out-Null
py -3.12 -m venv .venv
if ($LASTEXITCODE -ne 0) { throw 'venv creation failed' }
.\.venv\Scripts\python.exe -B -m pip install --disable-pip-version-check --only-binary=:all: --require-hashes -r requirements-windows-py312.lock
if ($LASTEXITCODE -ne 0) { throw 'dependency installation failed' }
.\.venv\Scripts\python.exe -B replay.py .\h0-mcp-windows-x64.exe .\results.json
if ($LASTEXITCODE -ne 0) { throw 'native replay failed; retain its evidence' }
.\.venv\Scripts\python.exe -B test_network_guard.py
if ($LASTEXITCODE -ne 0) { throw 'network audit controls failed' }
py -3.12 -B verify.py results.json
if ($LASTEXITCODE -ne 0) { throw 'report verification failed' }
py -3.12 -B test_verify.py results.json
if ($LASTEXITCODE -ne 0) { throw 'negative controls failed' }
```

On this project, use a D-drive task directory for the checkout and all paths above. The replay checks the native image against SHA-256 `444a2aaec0d013dc9a0292710c1d04762b06ca7e2ba5aff5b9414874170a2fe1` before execution and after completion. This is a trusted caller's initial-file identity check, not a guarantee against hostile concurrent file replacement.

The report path must be new; an existing report is not overwritten. The script prepares Windows asyncio's standard wake-up socketpair before installing an audit hook that rejects subsequent socket connections and the CPython getaddrinfo, gethostbyname, gethostbyname_ex, gethostbyaddr and getnameinfo resolver APIs during SDK imports and replay. The separate test exercises these five resolver APIs plus connect and connect_ex; rejection occurs before lookup or connection. Dependency installation requires network access separately. This hook is a local observation guard, not an operating-system sandbox.

The SDK is invoked directly; no model or Agent is instantiated. The original measured process received a filtered environment without API credentials. Run this fixture in a clean environment when reproducing it. The offline verifier and its 80 malformed-report controls require only the Python standard library, perform no SDK or native execution, and also work with Python optimization enabled. The complete serialized initialization, including its tools capabilities, is checked. Native image size and input UTF-8 byte counts require exact integers. Native input schemas for all four tools and their converted required string parameters are checked. Both serialized raw-result forms must match the measured null/omitted structured-content representation as well as their visible value. Converted-schema controls locate tools by name, so independently reordered native and converted inventories remain valid inputs. Two additional synthetic patch-version metadata controls check that the verifier does not reject another final Python 3.12 patch version. The separate network-guard test imports the installed SDK only when launched as a standalone script; collecting its module does not install the hook or change the event loop. It does not launch a native server or model.

Development initially exposed two fixture mistakes: the first network guard rejected Python's own wake-up socketpair, and the second used obsolete camelCase SDK Python attributes. Those failed runs were retained separately; the corrected run uses the SDK's snake_case attributes. Neither failed run is counted among the 48 passing comparisons.

AI-assisted implementation and validation by Project H0 contributors. No LlamaIndex endorsement is implied.

A report passes only after asyncio.Runner shutdown succeeds. Reports containing an error field are rejected even if passed is true. Both native and converted descriptions must be strings.
