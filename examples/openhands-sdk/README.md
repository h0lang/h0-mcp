# OpenHands SDK stdio replay

This example connects the published OpenHands SDK 1.66.0 to the official h0-mcp v0.1.1 Windows x64 executable. It uses OpenHands `create_mcp_tools`, `MCPToolDefinition.action_from_arguments` and `MCPToolExecutor` through the normal SDK tool invocation path. It does not implement another MCP transport.

The SDK discovers four tools. The replay exercises `h0_base64` and `h0_sha256` against fixed empty-string, `abc` and `H0!` references. Three independent connections produce 18 checked calls. A separate negative run first validates the canonical empty-input Base64 result, then deliberately expects an incorrect value and must exit 1. An unexpected native payload produces the distinct `Native reference mismatch` failure. Both runs require exactly one observed native child per cycle, all children exiting zero and being reaped: three cycles for positive, one for negative. Each child's clean exit is verified after its SDK context closes and before the next cycle can start. A missing child in a started cycle, nonzero exit or forced child cleanup produces `Owned native child lifecycle verification failed`, which cannot count as the intended reference failure. Cleanup acts only on this replay's observed child processes.

This is a deterministic tool-bridge test. It creates no Agent, Conversation or model, requires no model API key, and makes no model API calls. It does not establish model tool selection, autonomous agent behavior, performance superiority or upstream endorsement. The two other tools are discovered and their schemas adapted; this example does not execute them.

## Tested platform and pins

During active SDK execution, SIGINT is recorded immediately and becomes a keyboard interrupt at the next protected checkpoint around discovery or tool invocation. An active SDK call may return or time out before that checkpoint. Cancellation exits 130 with an incomplete, failing proof. Failed lifecycle checks remain recorded. Native creation finishes registering its child before cleanup proceeds. Cleanup and the initial proof writer, including its close, keep recording SIGINT without throwing out of the finalization path. After cleanup and exclusive proof creation, the CLI seals its terminal decision, ignores further SIGINT during final shutdown, and publishes the final proof through its retained owned descriptor. Pending cancellation produces a failing proof and exit 130. The process observer is restored. Standalone observer use and failures before terminal sealing restore the exact prior SIGINT handler; the completed CLI keeps shutdown sealed until its process exits.

The terminal decision follows the completed cleanup attempt, including a failed termination attempt. A cleanup failure produces a failing proof with observed live PIDs, exit states and cleanup error types. A process that the operating system would not terminate may survive this failed replay. Cancellation recorded before sealing exits 130; an already sealed lifecycle failure exits 1 and ignores later SIGINT. Success continues to require every expected native child to exit zero and be reaped.

- Windows x64 with Python 3.13.14
- `openhands-sdk==1.66.0`, with all tested client dependencies pinned in `requirements.txt`
- h0-mcp v0.1.1 Windows x64, 49,152 bytes
- Native executable SHA-256: `444a2aaec0d013dc9a0292710c1d04762b06ca7e2ba5aff5b9414874170a2fe1`

The h0-mcp executable needs no language runtime. The OpenHands client example requires Python and the listed SDK dependencies. Linux and macOS have not been validated by this example. The runner reads and validates the input executable once, stages those verified bytes in its owned output directory, and holds Windows locks denying writes, deletion and replacement throughout every SDK launch and child cleanup. The proof reports the verified snapshot digest, not a later read of the original input path.

## Run in PowerShell

Use a writable working directory and enter this example's directory. The output directories must be new. The script creates `proof.json` exclusively and fails if that entry already exists. The following commands place temporary files and pip caches under the current directory.

```powershell
$ErrorActionPreference = 'Stop'
foreach ($outputPath in @('.\positive-output', '.\negative-output')) {
  if (Test-Path -LiteralPath $outputPath) { throw 'Replay output already exists; choose a fresh working directory' }
}
$env:TEMP = Join-Path (Get-Location) 'runtime-tmp'
$env:TMP = $env:TEMP
$env:TMPDIR = $env:TEMP
$env:PIP_CACHE_DIR = Join-Path (Get-Location) 'pip-cache'
$env:PYTHONDONTWRITEBYTECODE = '1'
New-Item -ItemType Directory -Path $env:TEMP -Force | Out-Null
py -3.13 -B -m venv .venv
if ($LASTEXITCODE -ne 0) { throw 'SDK environment creation failed' }
& .\.venv\Scripts\python.exe -B -m pip install --no-compile -r requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'SDK installation failed' }
& .\.venv\Scripts\python.exe -B -m pip check
if ($LASTEXITCODE -ne 0) { throw 'SDK dependency check failed' }

curl.exe --disable --fail --location --proto '=https' --proto-redir '=https' `
  'https://github.com/h0lang/h0-mcp/releases/download/v0.1.1/h0-mcp-windows-x64.exe' `
  --output h0-mcp.exe
if ($LASTEXITCODE -ne 0) { throw 'Native download failed' }
if ((Get-Item .\h0-mcp.exe).Length -ne 49152 -or `
    (Get-FileHash .\h0-mcp.exe -Algorithm SHA256).Hash.ToLowerInvariant() -ne `
    '444a2aaec0d013dc9a0292710c1d04762b06ca7e2ba5aff5b9414874170a2fe1') {
  throw 'Native release checksum or size differs'
}

& .\.venv\Scripts\python.exe -O -B .\replay.py --server .\h0-mcp.exe --output .\positive-output
if ($LASTEXITCODE -ne 0) { throw 'Positive replay failed' }
$nativeExitPreference = Get-Variable -Name PSNativeCommandUseErrorActionPreference -ErrorAction SilentlyContinue
$hadNativeExitPreference = $null -ne $nativeExitPreference
$priorNativeExitPreference = if ($hadNativeExitPreference) { $nativeExitPreference.Value } else { $null }
try {
  $PSNativeCommandUseErrorActionPreference = $false
  & .\.venv\Scripts\python.exe -O -B .\replay.py --server .\h0-mcp.exe --output .\negative-output --negative
  $negativeExit = $LASTEXITCODE
}
finally {
  if ($hadNativeExitPreference) { $PSNativeCommandUseErrorActionPreference = $priorNativeExitPreference }
  else { Remove-Variable -Name PSNativeCommandUseErrorActionPreference -ErrorAction SilentlyContinue }
}
if ($negativeExit -ne 1) { throw 'Negative control did not exit 1' }

$positive = Get-Content .\positive-output\proof.json -Raw | ConvertFrom-Json
$negative = Get-Content .\negative-output\proof.json -Raw | ConvertFrom-Json
if (-not $positive.passed -or -not $positive.completed -or `
    -not $positive.finalization_complete -or -not $positive.terminal_shutdown_sigint_sealed -or `
    $positive.calls.Count -ne 18 -or `
    -not $positive.cleanup.lifecycle_verified -or $positive.cleanup.expected_cycles -ne 3 -or `
    -not $positive.cleanup.boundary_checks_verified -or `
    -not $positive.cleanup.all_observed_children_exit_zero -or `
    -not $positive.cleanup.all_observed_children_reaped) { throw 'Positive proof differs' }
if ($negative.passed -or -not $negative.finalization_complete -or `
    -not $negative.terminal_shutdown_sigint_sealed -or $negative.calls.Count -ne 1 -or `
    $negative.error.message -ne 'Intentional reference mismatch' -or `
    -not $negative.calls[0].canonical_matched -or `
    $negative.calls[0].canonical_expected -ne '' -or `
    $negative.calls[0].actual -ne $negative.calls[0].canonical_expected -or `
    $negative.calls[0].expected -ne 'INTENTIONAL_WRONG_REFERENCE' -or `
    $negative.calls[0].matched -or `
    -not $negative.cleanup.lifecycle_verified -or $negative.cleanup.expected_cycles -ne 1 -or `
    -not $negative.cleanup.boundary_checks_verified -or `
    -not $negative.cleanup.all_observed_children_exit_zero -or `
    -not $negative.cleanup.all_observed_children_reaped) { throw 'Negative proof differs' }
```

The positive run prints `PASS` only after all reference checks and SDK contexts finish. The negative run prints `FAIL: Intentional reference mismatch`; that failure is expected. An earlier reference failure retains its original diagnostic when every cycle that started closed cleanly, while the incomplete positive run still fails its full-run requirements. An actual child lifecycle failure takes precedence and cannot count as the intended negative control. An interrupted replay cannot mark an incomplete reference run as passing and reports exit 130 when the interrupt reaches the CLI handler. Each owned output directory contains `proof.json` and runtime directories. The JSON records SDK module names and hashes, completion state, fixed inputs, actual observations, adapted schemas and native child exit states without machine-local filesystem paths.

The replay redirects its process-local runtime/profile/cache settings into the explicit output directory and disables telemetry configuration. Its audit hook rejects non-loopback `socket.connect` events and counts only those rejections. Windows Proactor `ConnectEx` and native connection paths are outside this hook's coverage, so it does not provide complete network isolation. It does not change persistent machine settings. The subprocess observer records owned native PIDs while leaving the real SDK/FastMCP transport intact. Validation uses explicit exceptions and remains active with Python optimization enabled.

## Upstream references

- [OpenHands MCP integration guide](https://docs.openhands.dev/sdk/guides/mcp)
- [Published SDK 1.66.0](https://pypi.org/project/openhands-sdk/1.66.0/)
- [OpenHands 1.66.0 MCP tool implementation](https://github.com/OpenHands/software-agent-sdk/blob/v1.66.0/openhands-sdk/openhands/sdk/mcp/tool.py)
- [h0-mcp release v0.1.1](https://github.com/h0lang/h0-mcp/releases/tag/v0.1.1)

This example is maintained in the H0 repository. It adds no vendor-specific code or server dependency to OpenHands.

## Discovery and publication guards

Discovery validates the original list length, the definition/executor types and unique names before constructing a name lookup. An extra duplicate cannot be hidden by dictionary replacement.

Cancellation has one explicit commit point after the provisional proof writer closes and before final proof serialization. A pending SIGINT at that point produces a failed proof and a cancelled return. Signals received while serializing the committed final proof do not change that decision. CLI execution keeps SIGINT ignored for terminal shutdown; a direct callable invocation restores the caller's previous handler when its observer exits. The committed proof describes that replay decision, not the surrounding caller's later work or signals.

Run `python -B test_replay_guards.py` and `python -O -B test_replay_guards.py` from this directory for 29 standard-library guard tests. They use explicit unit doubles for tool definitions/executors, invoke the registered Python signal callback directly, and exercise real provisional/final proof files in a managed temporary directory. They do not import OpenHands, send operating-system signals, launch native children or run a model. Set TEMP and TMP to your chosen task-local directory before running them.

The 18-reference native SDK run described above predates this guard revision; its source was [a395b17](https://github.com/h0lang/h0-mcp/tree/a395b17c7f168c9fec3347ee893387b7d07f92d6/examples/openhands-sdk). The guard revision was checked independently with these unit regressions, without repeating the native SDK replay. Repository native and merge-snapshot CI test the server; they do not execute this OpenHands example. This distinction must remain explicit when reporting the current example's verification scope.

Runtime configuration is scoped to the replay: touched environment values and unset states, plus the logging disable threshold, are restored on success and exceptions. Python audit hooks cannot be removed; this hook is deactivated when the replay exits, so it does not continue rejecting the caller's connections. The unit controls emit CPython audit events without creating sockets or making network connections, and check both successful and exceptional restoration.

The SIGINT observer stays installed through runtime teardown, and cancellation is committed only after environment/logging restoration. Report publication first writes and syncs a provisional failed proof, then writes and syncs a separate owned pending file before atomic replacement of `proof.json`. A failed candidate sync, failed replacement or zero-length write leaves the provisional failure canonical. Unit controls inject those failures and a callback during environment restoration. The teardown unit supplies a synthetic execution return rather than importing an SDK. Atomic replacement describes this local same-directory publication operation, not a power-loss durability guarantee or protection against hostile changes by another local process.

When cancellation is committed before a candidate write/sync/replacement error, publication raises KeyboardInterrupt and retains the CLI cancellation exit path (130), while the canonical provisional proof remains failed. Two combined-failure unit controls check cancellation followed by candidate fsync or replacement failure.

A deferred cancellation is also preserved if the initial provisional open/write/sync fails before sealing. The publication wrapper covers all publication stages, with separate initial-sync controls for ordinary failure and pending cancellation.

The outer runtime boundary also preserves recorded cancellation if SDK imports, source hashing or initialization raises before a proof is available. Settings are restored before that decision is propagated. Without pending cancellation, the original exception is preserved. Two initialization-failure unit controls check these distinct outcomes without importing the SDK.

The observer imports the Windows asyncio launch module before instrumentation, temporarily wraps both subprocess.Popen and asyncio.windows_utils.Popen, and restores both original class objects after each invocation. The Windows unit control uses process doubles to check a preloaded module, both dispatch paths and repeat-invocation restoration; no process is launched. CLI progress text is flushed before proof publication, so an output error cannot occur after committing a passing proof through that print. Exit status and the canonical proof, rather than a progress line, determine success. Output errors combined with pending cancellation retain the cancellation path.
