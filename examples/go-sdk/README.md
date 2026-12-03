# H0 native tools from the Go MCP SDK

Connect the official Go MCP SDK to H0's released Windows x64 stdio server. This source-only replay uses SDK v1.2.0, the version referenced by [LocalAGI at the inspected source revision](https://github.com/mudler/LocalAGI/blob/7aa0c8fea076722b277ca521038ae9f132d3f4d1/go.mod). It exercises the SDK directly. It does not run the LocalAGI application or a model.

## What was measured

On Windows x64 with Go 1.27.4, the runner opened two fresh native sessions and discovered four tools in each. Across those sessions, 24 Base64/SHA-256 calls matched Go standard-library references. A separate verifier recomputed all 24 results. Twelve pre-call ping requests succeeded, and both owned native children were reaped with exit status zero after session closure.

The six inputs cover empty text, ASCII, line breaks and control characters, Korean and emoji, an embedded NUL, and 4,096 UTF-8 bytes. Both sessions negotiated MCP `2024-11-05`. The native server reports version `1.0.0`; its package release tag is `v0.1.1`.

Merkle-root and C ABI layout tools were discovered only. LocalAGI's agent lifecycle, action schema conversion, reconnection and model behavior were not tested. Linux SDK compatibility, general reliability, performance, token savings and outside adoption were not measured.

## Run on Windows

Install Go 1.27.4 and 64-bit PowerShell 7.4 or later, then extract this archive to a writable Windows directory. The replay was tested on PowerShell 7.4.22/.NET 8.0.33 and PowerShell 7.6.9/.NET 10.0.14; older PowerShell releases were not validated. The script restores present environment values through the Windows API, preserving explicit empty strings on those runtimes. Its tiny native-call type is generated entirely in memory without an additional compiler or package. The module declares Go 1.26.0 as its minimum; this replay was executed using 1.27.4. The first build needs network access for the pinned Go modules. No model, model key or paid API is used.

Download `h0-mcp-windows-x64.exe` from the [public release](https://github.com/h0lang/h0-mcp/releases/tag/v0.1.1). The script verifies its exact size and SHA-256 before running it.

```powershell
.\replay.ps1 -Binary (Join-Path $PWD 'h0-mcp-windows-x64.exe')
```

Temporary files, module downloads, build cache and result files default to a fresh GUID directory beneath `.h0-go-sdk-replay-cache` beside `replay.ps1`, independently of your current working directory. Use `-CacheRoot` to choose a writable Windows parent directory; relative selections use your current PowerShell filesystem location. No D: drive or permission to create a drive-root directory is required. Each invocation creates new module, build and GOPATH directories; it never reuses an existing cache tree that could contain deeper junctions. This deliberately requires a cold build and fresh dependency downloads on every run. Caches, configuration and result files remain for inspection; Go manages its own transient compiler/client files. The script stops on a dependency, build, native process or reference-check failure and prints the result file path on success. It does not change your global Go configuration.

The Windows runner copies at most 49,153 source bytes into a fresh directory beneath the selected invocation folder, requires exactly 49,152 bytes and verifies the copy from a held read handle. Every resolved directory ancestor from the volume/share root through the selected folder, the fresh native directory and the native image stays open without write/delete sharing throughout both sessions. Missing directories are created exclusively with an already held handle; existing entries are never reused as fresh invocation/native directories. Only configured parent folders may resolve existing directory links, and their resolved ancestors are anchored before staging. Artifacts remain for inspection; cleanup closes handles and never removes a pathname that could belong to another process. These locks prevent ordinary concurrent modification and replacement during the replay; privileged interference and hostile changes to the trusted Go toolchain or module-cache contents are outside this boundary. Local report paths are convenient retained files, not a claim of protection after the invocation returns. Actual portability and ancestor-lock tests ran entirely in D: folders on Windows; other drives and network shares were not executed in this validation.

Before the replay, `replay.ps1` runs the permanent Windows regression tests. They reproduce the old mutable-path failure with an owned replacement executable, reject extensionless and oversized inputs, and verify that write, delete and file/directory rename attempts fail while two protected sessions complete. The source file may change after staging without changing the executed image.

The 49,152-byte measurement applies only to the native H0 server. Go, its SDK dependencies and the compiled replay client are separate. This archive includes source and a recorded result, not either executable.

The launcher disables Go workspace selection, clears inherited Go build flags and enables module mode before invoking Go. It redirects Windows user configuration and local application data to fresh invocation directories, clears an inherited telemetry-directory override and uses `go telemetry off` against that isolated configuration. It verifies Go's actual telemetry mode and directory, then restores the caller's original environment values and unset state on success or failure. Dependency selection therefore uses this replay module rather than an enclosing workspace or inherited `-modfile`/`-overlay` flags. This is a controlled replay environment, not a claim of protection against hostile modifications to the installed toolchain or module-cache contents.

## Files and provenance

The replay source includes `main.go`, platform-specific staging helpers, Windows regression tests, `go.mod`, `go.sum` and `replay.ps1`. The public script invokes the pinned Go command with `go run -mod=readonly -trimpath .`, then exclusively creates its JSON result. There is no separate launcher-owned executable build/reopen/launch handoff. The running client records its actual SDK, Go toolchain and target through `debug.ReadBuildInfo`. It writes and validates the same held stream, then emits those verified bytes in exactly one framed log report with source hashes and a result checksum before releasing its handles. CI validates that frame against the checked-out revision, source files and independently recomputed references. It publishes log evidence rather than reopening a result pathname for an Actions artifact. The retained local JSON is a convenience copy; it has no replacement protection after the script returns. A released replay archive also records its tested source hashes, results, verification scope and checksums; source and evidence must be considered at the archive's stated revision.

The source is distributed under Apache License 2.0; see `LICENSE`. H0 and this replay were prepared with AI assistance and maintainer authorization.

The client stdout is captured as raw bytes and strictly decoded as UTF-8 for validation, independently of the caller's console code page. Fresh invocation/cache directories are atomically created and locked with Windows FILE_CREATE directory semantics; existing directories and junctions are rejected instead of reused. Only the caller-selected CacheRoot may resolve existing directory links.

The installed Go toolchain, replay sources and Go-managed cache contents are trusted for compilation and execution. The launcher does not claim protection against hostile concurrent mutation of those contents or of Go's internal build/run handoff. Its explicit executable locks protect the checksum-verified native H0 server. The reference-environment JSON also uses exclusive CreateNew stream creation; retained files have no post-return replacement protection.

Redirected Go processes explicitly use the example directory as their working directory, so invoke replay.ps1 by its absolute path from another directory without changing the caller's location.

A compiled client invoked directly accepts `--work-root <folder>` before the native executable argument and otherwise uses `.h0-go-sdk-replay-cache` beside the client executable. The public `replay.ps1` recipe supplies its own fresh invocation folder explicitly. Both entry points retain the same native checksum, reference checks and session cleanup requirements.

CacheRoot must use the PowerShell FileSystem provider. Ancestor handles request traversal and attribute access without requiring directory listing permission; they retain the same read-only sharing restrictions. A real owned-directory ACL regression denies parent listing while retaining access to its writable child, reproduces the old GENERIC_READ failure, and verifies protected native sessions and PowerShell ancestor locks through a real selected junction under that parent. Configured links are resolved through an existing directory handle before the resolved ancestor chain is locked.

The resolved PowerShell CacheRoot must not contain a semicolon (`;`): Go interprets that character as a GOPATH list separator. This is checked before output creation, including when a configured directory link resolves to a target with a semicolon. Choose another writable CacheRoot if the extracted folder contains one. Other derived Go cache, temporary and user-configuration destinations are single paths; GOPATH is the derived path-list setting.

After preflight, the launcher anchors that resolved path directly and rejects any reparse point inserted before the walk. It does not resolve configured links a second time. It also checks each canonical directory name returned by a held handle for the Go path-list restriction before creating descendants. An owned late-junction regression reproduces the previous second-resolution redirect and requires rejection without target output.

The compiled client preserves the original one-argument executable-path form, including a relative filename beginning with a hyphen. The optional folder form is `trial.exe --work-root FOLDER PATH_TO_RELEASED_H0_MCP`; its final path is also literal. A regression builds the actual SDK client and completes both forms with the released native file named `-h0-mcp.exe`.
