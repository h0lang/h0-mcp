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

After checks and runtime teardown, the positive run prints `Checks complete; publishing proof.json` before publication. Success requires exit 0 and a canonical `proof.json` with `passed=true`; the progress line is not a success verdict. The negative run prints `FAIL: Intentional reference mismatch`; that failure is expected. An earlier reference failure retains its original diagnostic when every cycle that started closed cleanly, while the incomplete positive run still fails its full-run requirements. An actual child lifecycle failure takes precedence and cannot count as the intended negative control. An interrupted replay cannot mark an incomplete reference run as passing and reports exit 130 when the interrupt reaches the CLI handler. Each owned output directory contains `proof.json` and runtime directories. The JSON records SDK module names and hashes, completion state, fixed inputs, actual observations, adapted schemas and native child exit states without machine-local filesystem paths.

The replay redirects its process-local runtime/profile/cache settings into the explicit output directory and disables telemetry configuration. Its audit hook rejects non-loopback `socket.connect` events and counts only those rejections. Windows Proactor `ConnectEx` and native connection paths are outside this hook's coverage, so it does not provide complete network isolation. It does not change persistent machine settings. The subprocess observer records owned native PIDs while leaving the real SDK/FastMCP transport intact. Validation uses explicit exceptions and remains active with Python optimization enabled.

## Upstream references

- [OpenHands MCP integration guide](https://docs.openhands.dev/sdk/guides/mcp)
- [Published SDK 1.66.0](https://pypi.org/project/openhands-sdk/1.66.0/)
- [OpenHands 1.66.0 MCP tool implementation](https://github.com/OpenHands/software-agent-sdk/blob/v1.66.0/openhands-sdk/openhands/sdk/mcp/tool.py)
- [h0-mcp release v0.1.1](https://github.com/h0lang/h0-mcp/releases/tag/v0.1.1)

This example is maintained in the H0 repository. It adds no vendor-specific code or server dependency to OpenHands.

## Discovery, runtime and proof guards

Discovery checks the original list count, actual definition/executor types and unique names before constructing a lookup. Extra duplicate definitions cannot disappear through dictionary replacement.

Runtime configuration is scoped to the replay. Environment values and unset states, the logging disable threshold and Python's cached tempfile directory are restored on success and exceptions. The connection audit hook is deactivated on exit; Python does not support removing an installed hook. The observer imports the Windows asyncio module before wrapping both subprocess.Popen and asyncio.windows_utils.Popen, then restores both original class objects after each invocation.

SIGINT protection includes runtime teardown. A single cancellation cutoff follows settings restoration and the provisional proof writer's close, before final serialization. Recorded cancellation produces failure and the CLI cancellation code 130. Callbacks during committed final serialization do not change that decision. Callable use restores the caller's previous handler when the observer exits; terminal CLI use keeps SIGINT ignored for shutdown. The committed proof describes the replay decision, not the caller's later work or signals.

The canonical proof remains a synced provisional failure while a separate owned pending file is written and synced. Atomic same-directory replacement publishes the final report. Candidate write/sync/replacement failures leave the provisional failure canonical. A progress-output failure after evidence collection is published as a failed proof; recorded cancellation still publishes the cancellation error and exits 130. If initialization fails before evidence is available, a proof cannot be constructed. Pending cancellation is checked after observer teardown and preserved across initial publication, initialization and later file failures, including callbacks arriving while the previous handler is being restored. Progress output is written directly to the stdout file descriptor before publication, and stderr diagnostics are best-effort, so unavailable output does not turn a saved success into an output-error failure or change a cancellation code. This is not a power-loss durability or hostile-local-process isolation guarantee.

Run `python -B test_replay_guards.py` and `python -O -B test_replay_guards.py` from this directory for 35 standard-library tests. Set TEMP and TMP to a writable task-local directory first. The tests use tool/process doubles, synthetic execution returns and directly invoked signal callbacks. They exercise real proof files and CPython audit events without sockets, H0 native children, SDK imports, OS signals or models. One unit test starts a standard-library Python child twice, closes its stdout pipe before allowing execution, and checks a canonical failed proof together with ordinary failure exit 1 or cancellation exit 130, without a shutdown override to 120. That child uses a synthetic execution result; it does not run the OpenHands SDK or H0 server. Coverage includes duplicate inventory, publication/cancellation timing, file/output failures, restoration after exceptions, initialized/uninitialized tempfile caches and repeated Windows observer use. The Windows observer test is skipped on other operating systems.

The 18-reference native SDK run described above predates this guard revision; its source was [a395b17](https://github.com/h0lang/h0-mcp/tree/a395b17c7f168c9fec3347ee893387b7d07f92d6/examples/openhands-sdk). Current guard tests ran on Windows with Python 3.10.7 in normal and optimized modes. They do not rerun that SDK trial or establish compatibility with another SDK/runtime combination. Repository native and merge-snapshot CI test the server, not this OpenHands fixture.
