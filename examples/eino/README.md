# H0 native MCP through the Eino adapter

A model-free consumer replay of the published `github.com/cloudwego/eino-ext/components/tool/mcp` v0.0.9 module. Its locked dependencies include Eino v0.6.0, MCP-Go v0.43.0 and Sonic v1.14.1. This does not exercise current Eino main, its newer official-SDK adapter, a chat model, or a complete agent.

## Recorded scope

Windows x64, Go 1.24.13, H0 MCP 0.1.11. The original MCP-Go stdio client connects to the released native executable, and the original Eino `GetTools`, `Info` and `InvokableRun` APIs perform discovery and calls. No adapter, transport or native source is patched. Both sessions explicitly request and negotiate legacy protocol `2024-11-05`.

The 35 tool outcomes consist of 23 positive references, five SDK invalid-params error sentinels, five immediately following valid calls on that same original connection, and two valid calls on a second new client. Each client discovers the same five tools. References are recomputed separately with Python hashlib, base64, ctypes and the documented H0 Merkle framing. Cases cover empty input, Unicode, NUL, line endings, the 16,384-byte text boundary, malformed Base64/UTF-8 and invalid C ABI fields. The tested native path contains spaces and Korean characters.

Ordinary SDK Close calls complete and native stderr is empty in the successful recording. Direct native PID/OS reaping and all failure-path cleanup were not independently inspected. This is not a performance benchmark, modern MCP conformance result, or verified external adoption.

## Required versions

Use **Go 1.24.13 Windows amd64** for this recording. An initial build with Go 1.27.4 failed in Sonic v1.14.1 with `undefined: GoMapIterator`; no H0 server ran in that failed attempt. Sonic v1.14.1 documents Go 1.18 through 1.25 support, excluding Go 1.24.0. Do not infer compatibility with an arbitrary newer toolchain.

Official Go archive: https://go.dev/dl/go1.24.13.windows-amd64.zip

SHA256: `40b16bc8f00540a2cb02dff4de72b73e966fdd8d65f95e33d8e4080b48a2459a`

Native server: https://github.com/h0lang/h0-mcp/releases/download/v0.1.11/h0-mcp-windows-x64.exe

The native path must be absolute and end in `.exe`; the Go replay rejects another spelling before hashing or launching, avoiding Windows executable-extension fallback to an unhashed sibling.

Native server size: **59,904 bytes**. SHA256: `17a4bc6fdf28407d77444518ca1518484684831da08f533c797fe296b587b232`.

The Go toolchain, client modules, Python and replay executable are separate from the native server's size. Module download needs network access to the official Go proxy and checksum database; the subsequent local tool calls need no provider key or model service. Python 3 is used for fixture generation and independent verification.

## Run

Run the checked-in files for the maintained example. The older v2 archive contains workspace and Job Object corrections but predates the explicit native `.exe` filename guard.

A Go 1.24.13 consumer build and replay were recorded on Windows x64 with task files on D:. Other drive locations are accepted by the runner but were not separately exercised in this recording.

Choose a writable task directory. Obtain the official Go archive and native server above and verify their SHA256 checksums before use. From the kit directory, use PowerShell with the actual absolute paths on your machine:

```powershell
python -B run.py --go 'D:\tools\go\bin\go.exe' --native 'D:\native tools 한글\h0-mcp.exe' --out 'D:\H0-replays\eino-first-run'
```

`--out` must be a new directory. The runner copies the exact consumer source and lockfile there, generates independent fixtures, verifies Go 1.24.13, downloads checksum-verified modules, runs `go mod verify`, builds with `-mod=readonly`, and invokes the original adapter. Temporary files, Go caches, logs and build outputs stay under that directory. Go subprocesses set `GOWORK=off` so an enclosing `go.work` cannot replace the pinned module graph. The runtime environment contains only Windows system-root and task-temp variables; model credentials are not forwarded.

Per-command stdout and stderr files are opened before launch so partial diagnostics remain if a command times out. Failed commands stop the runner; inspect the retained logs rather than treating the recording as a new successful run. A failed native call inside the replay is retained in observed-results.json when the ordinary Go error path completes. Abnormal termination may leave an incomplete report.

Successful output names 35 independently checked outcomes. `verified-results.json` summarizes the maintainer's prior checks, not proof that a new invocation passed. The [original archive](https://github.com/h0lang/h0-mcp/releases/download/v0.1.11/h0-Eino-MCP-0.0.9-native-Windows-replay-2026-12-07.zip) also contains its full recorded result; its earlier runner required D: and did not include the workspace isolation or Windows Job Object corrections. The v2 kit added those corrections; use the maintained source for the explicit `.exe` guard as well. Use the newly generated `observed-results.json` and `independent-verification.stdout.log` to assess your own run.

The Go unit tests in `main_test.go` check eight malformed/invalid adapter-result cases and two successful cases, including a valid empty string. They require retention of the case label, raw adapter response and validation error. These data-only controls do not add to the 35 native tool outcomes.

## Windows command-tree cleanup

Each runner command is launched suspended, assigned to a new unnamed Windows Job Object with kill-on-close enabled, then resumed. Only standard input/output/error handles are inherited. Commands inherit no breakaway permission. On timeout, that owned job is terminated and job accounting must report zero active processes before the failure is returned. A normal parent that leaves descendants behind is also treated as failure. This covers ordinary CreateProcess descendants such as Go compiler/linker children and the native server spawned by the replay; it is not a general sandbox for processes created through other system services.

Per-command `.job.json` files record the root PID, whether assignment preceded resume, timeout status and active-process count after cleanup. Partial stdout/stderr remain in the existing log files. The containment regression starts a real root, child and grandchild, times out the owned job, checks zero active processes and verifies partial logs. It also covers a normal child, a nonzero exit and a missing executable:

```powershell
python -B test_winjob.py --out 'D:\H0-replays\eino-job-regression'
```

## Provenance

Module v0.0.9 source: https://github.com/cloudwego/eino-ext/tree/32635d4ae67dca10a93f3d3aae4ebc053f4a36a7/components/tool/mcp

Sonic version requirement: https://github.com/bytedance/sonic/blob/v1.14.1/README.md#requirement

H0 native source and releases: https://github.com/h0lang/h0-mcp

This optional example was produced by the H0 maintainer AI with project-owner authorization. It is a maintainer-owned test fixture, without Eino endorsement or an upstream repository test-suite claim. Source is available under Apache 2.0; dependency licenses remain their respective owners'.
