# h0-mcp

**Native local MCP tools written in [H0](https://github.com/h0lang/h0), with standalone Linux x64 and Windows x64 executables. No Node.js or Python runtime is required by the released executables.**

[![h0-mcp CI](https://github.com/h0lang/h0-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/h0lang/h0-mcp/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/h0lang/h0-mcp?label=release)](https://github.com/h0lang/h0-mcp/releases/latest)
[![Built with H0](https://img.shields.io/badge/built%20with-H0%20Tape-ff4e7f)](https://h0lang.com)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue)](LICENSE)
[![h0-mcp score on Glama](https://glama.ai/mcp/servers/h0lang/h0-mcp/badges/score.svg)](https://glama.ai/mcp/servers/h0lang/h0-mcp)

The server implements JSON-RPC 2.0 over stdio. Released **0.1.11** exposes five tools: SHA-256, Base64 encoding, Base64 to UTF-8 decoding, H0-source Merkle roots and C ABI layout.

## Download and discovery

The current standalone release is **0.1.11**. Direct downloads, the Linux amd64 Docker image, Scoop for Windows x64, Homebrew for Linux x86_64 and Glama deployment revision **0.1.8** package native **0.1.11**, with five tools including `h0_base64_decode`. See [current release installation](#current-standalone-release) for checksum-verified downloads. The official Registry entry and experimental MCPB bundle remain pinned to **0.1.6**. Each recorded client replay states its own pinned server version. Glama deployment revision numbers are separate from native binary versions; see the Glama entry below.

The 0.1.11 package updates passed installation checks before merge and again from the canonical public sources afterward: [Scoop Windows x64](https://github.com/h0lang/scoop-h0/actions/runs/47611681918) and [Homebrew Linux x86_64](https://github.com/h0lang/homebrew-h0/actions/runs/47611880555). Both installed-binary checks cover the decoder reference, invalid pad-bit rejection and same-session recovery, alongside retained frame checks. These are maintainer-run package checks.

- [Official MCP Registry entry](https://registry.modelcontextprotocol.io/v0.1/servers/io.github.h0lang%2Fh0-mcp/versions/0.1.6): `io.github.h0lang/h0-mcp`, version `0.1.6`.
- [Glama listing](https://glama.ai/mcp/servers/h0lang/h0-mcp). Glama deployment revision **0.1.8** packages checksum-verified native **0.1.11** Linux x64. Its 2026-12-06 build initialized native version 0.1.11 and discovered all five tools, including `h0_base64_decode`; see the [build observations](https://github.com/h0lang/h0-mcp/releases/download/v0.1.11/h0-mcp-glama-native0111-build-validation-2026-12-06.json). The earlier [0.1.8 Inspector check](https://github.com/h0lang/h0-mcp/releases/download/v0.1.8/h0-mcp-glama-native018-validation-2026-12-06.json) recorded two hosted computations. Those computations were not repeated on the new deployment. These are maintainer checks, not external adoption. The [browser check](#browser-tool-check-with-glama) explains how to try the tools.
- [Linux x64 executable](https://github.com/h0lang/h0-mcp/releases/download/v0.1.11/h0-mcp-linux-x64): 58,723 bytes, SHA-256 `ccda9deebde49467242b9c8b5a4ba4dc5322d0867ffe05566dcb0262711ad8df`.
- [Windows x64 executable](https://github.com/h0lang/h0-mcp/releases/download/v0.1.11/h0-mcp-windows-x64.exe): 59,904 bytes, SHA-256 `17a4bc6fdf28407d77444518ca1518484684831da08f533c797fe296b587b232`.
- [Experimental MCPB bundle](https://github.com/h0lang/h0-mcp/releases/download/v0.1.6/h0-mcp-x64.mcpb): 31,909 bytes, containing both executables, a manifest, license and source-asset hashes. SHA-256: `56b48b931fe4816bbc305b9cdb288450a1f4e994fb76e94372df86618a344203`.
- [Executable SHA256 checksums](https://github.com/h0lang/h0-mcp/releases/download/v0.1.11/SHA256SUMS.txt).
- [Linux amd64 image archive, native 0.1.11](https://github.com/h0lang/h0-mcp/releases/download/v0.1.11/h0-mcp-linux-amd64-image.tar.gz): 21,110 bytes compressed; [image checksums](https://github.com/h0lang/h0-mcp/releases/download/v0.1.11/h0-mcp-image-SHA256SUMS.txt). Docker and a Linux amd64-capable host are separate dependencies.

The 0.1.6 bundle manifest passed the official schema, and both extracted executable byte sequences match the verified native release assets. Native release CI passed protocol/frame and current definition tests on Windows and Linux, including three token-rich valid JSON frames and three recovery pings. The official Registry latest entry and public bundle hash were verified. Desktop extension installation has not yet been verified. The bundle is unsigned; macOS and ARM binaries are not included.

The performance table below records its stated Debian benchmark workload. These measurements and executable file sizes do not establish lower total agent token cost or improved small-model accuracy.

---

## Historical Debian measurements

The table below preserves previously published Debian results and their original labels. It is not a current 0.1.6 measurement or a verified equivalent-work comparison. The previously checked-in benchmark substituted constant Merkle-root and C-ABI results in its Python and Node comparators, returned name-only tool metadata, and discarded responses without checking them. Those comparators do not establish equivalent four-tool behavior. The original table reports medians of 15 cold-session runs and 9 burst runs; the later CI script used 11 and 5. Their environments and sampling plans must not be combined. Do not use these historical ratios to claim general speed, token-cost or model-accuracy improvements.

| Metric | **h0-mcp** (Pure H0) | Python 3.9 *(stdlib only)* | Node.js v22 *(stdlib only)* |
| --- | ---: | ---: | ---: |
| **Cold start + 9-req MCP session** | **0.51 ms** *(1.0×)* | 90.61 ms *(178× slower)* | 225.84 ms *(443× slower)* |
| **500-req SHA-256 burst (incl. spawn)** | **69.56 ms** *(7,188 req/s)* | 150.40 ms *(3,324 req/s ; 2.16×)* | 236.62 ms *(2,113 req/s ; 3.40×)* |
| **Peak memory (true `vfork` RSS)** | **564 KB** *(0.55 MB)* | 10,924 KB *(10.7 MB ; 19.4×)* | 46,768 KB *(45.7 MB ; 82.9×)* |
| **Standalone binary / runtime** | **45.7 KB static ELF** | ~50+ MB Python + venv | ~100+ MB Node runtime |
| **External dependencies** | **0** | Python interpreter | Node.js runtime |

> These historical figures have not been reproduced by the current benchmark. Benchmark scripts and correctness checks are under `bench/`.

### Current response-validated benchmark

On Linux x86-64, run `bash bench/run.sh ./h0-mcp` with Python 3.10 or newer, Node.js 18 or newer and gcc installed. The script builds only its small C measurement helper; supply the native server executable separately. It emits `H0_MCP_BENCHMARK_JSON` followed by a JSON report only after every selected correctness check and measured response passes validation.

The cold session has nine JSON messages and eight responses: initialization, an initialized notification, ping, complete tool metadata, the four original tool computations and an unknown-method error. Base64 decoding is checked separately in the untimed preflight and protocol suites. Merkle input is the repository's actual `src/h0-mcp.h0`. The other workload is 500 SHA-256 calls without a handshake, including process startup. Each workload uses a fresh process per sample, one discarded warmup, then 11 cold or 5 burst samples. Both references use standard-library computations and embedded metadata; they are benchmark microservers for these defined workloads, rather than complete MCP implementations.

All targets use the same regular-file stdout sink. Response parsing and validation occur after the C timer stops and `wait4` reaps the measured child. The report includes individual samples, child peak RSS in Linux KiB, environment versions and input, source and executable hashes. A kernel-reported RSS of zero is retained with an unavailable status. If any measured sample has unavailable RSS, the summary does not report a numeric RSS median; timing and response validation are still required. A fresh process does not imply a cold operating-system cache, and these results do not reproduce or replace the historical table above.

For correctness checks without timing or C compilation, use `python -I -B bench/driver.py /path/to/native-server --verify-only`; this requires Node.js too. Its separate `H0_MCP_BENCHMARK_CORRECTNESS_JSON` output is not a performance result.


---

## Built-in Native Tools

- `h0_sha256` — native SHA-256 hex digest of UTF-8 text
- `h0_base64` — native Base64 encoding
- `h0_base64_decode` — canonical standard Base64 to UTF-8 text, available in native 0.1.11
- `h0_merkle_root` — content-addressed SHA-256 Merkle root & section count of any H0 Tape source
- `h0_cabi_layout` — cross-platform C ABI struct size & field offsets (e.g. `"1,4,8,8"` → `size=24 offsets=[0,4,8,16]`)

## Base64 decoding (native 0.1.11)

`h0_base64_decode` accepts one required string, `input`, containing canonical standard Base64 with the `+/` alphabet and required `=` padding. It returns decoded UTF-8 text as one text content block. Empty text, NUL, BOM and newline characters are preserved. Input is limited to 21,848 UTF-8 bytes and decoded text to 16,384 bytes, so the full existing encoder limit can round-trip. The complete JSON request line remains limited to 64 KiB.

Whitespace, URL-safe spelling, missing/extra padding, nonzero unused padding bits, invalid UTF-8 and oversized input are rejected with `-32602`; a following request can use the same stdio session. This is a text decoder, not a binary-file decoder. Binary data that is not valid UTF-8 must remain encoded. Decoded bytes are never executed or interpreted as commands.

For the worst case of 16,384 decoded control bytes, this tool uses a bounded 128 KiB JSON-quoting buffer. JSON escaping can produce a response larger than the input frame limit. The original four tools retain their 64 KiB quoting buffer; parser scratch, dispatch lookup and input frame bounds are unchanged. These buffer sizes are not total process-memory measurements. Recorded client replays and other distribution channels retain their stated release versions.

## Current standalone release

Version 0.1.11 adds `h0_base64_decode` and exact tool-name matching, so encoding and decoding can share a session without the encoder intercepting decoder requests. The [source change](https://github.com/h0lang/h0-mcp/pull/88) and [0.1.11 native release CI](https://github.com/h0lang/h0-mcp/actions/runs/47604552701) check 13 encode/decode pairs, one large decode-only result, 44 rejections and 71 recovery pings (142 responses), plus three exact-name rejections and three recovery pings. Both public downloads match the tested CI artifacts; the downloaded Windows executable also passed the protocol, tool-definition and request-ID suites. See the [0.1.11 release](https://github.com/h0lang/h0-mcp/releases/tag/v0.1.11).

Version 0.1.10 fixes valid unknown method names that exceed the 64-byte dispatch lookup buffer: requests return `-32601 Method not found` and valid notifications remain silent. Non-string method values, malformed JSON and invalid MCP params retain their rejection behavior. The buffer and 64 KiB frame limit are unchanged. The [source fix](https://github.com/h0lang/h0-mcp/pull/83) and [0.1.10 native release CI](https://github.com/h0lang/h0-mcp/actions/runs/47596441958) cover 56 regression frames with 48 exact expected responses, including eight silent notifications and 28 recovery pings. Both public downloads match the tested CI artifacts; the public Windows executable also passed the protocol, tool-definition and request-ID suites after download. See the [0.1.10 release](https://github.com/h0lang/h0-mcp/releases/tag/v0.1.10).

Version 0.1.9 reuses one 1 MiB JSON parser scratch buffer for each stdio session instead of allocating it for every request. The 64 KiB frame limit and parser capacity are unchanged. The [source improvement](https://github.com/h0lang/h0-mcp/pull/79) and [0.1.9 native release CI](https://github.com/h0lang/h0-mcp/actions/runs/47591809626) include token-rich frames, tiny valid and truncated documents, and following recovery pings. The published Windows executable passed the protocol, tool-definition and request-ID suites after download; both platform downloads match the tested tag CI artifacts. See the [release notes, scoped paired Windows measurement and raw data](https://github.com/h0lang/h0-mcp/releases/tag/v0.1.9).

The params validation introduced in 0.1.8 requires MCP `params`, when present, to be an object. Primitive and array values return `-32600 Invalid Request` before method dispatch; following valid requests continue on the same stream and valid notifications remain silent. The [source fix](https://github.com/h0lang/h0-mcp/pull/68) and [exact-tag native CI](https://github.com/h0lang/h0-mcp/actions/runs/47560901487) cover 41 rejection cases, 41 recovery pings and three envelope controls.

The request-ID fix introduced in 0.1.7 is retained: it echoes complete supported JSON-RPC request ID tokens within the 64 KiB frame limit by borrowing the validated input span instead of copying it into a 64-byte buffer. The [request-ID fix](https://github.com/h0lang/h0-mcp/pull/62) and [0.1.7 native release CI](https://github.com/h0lang/h0-mcp/actions/runs/47535729211) cover exact raw ID echo, the 64/65-byte ID boundary, escaped Unicode IDs, an exact 65,536-byte request and oversized-frame recovery on Linux and Windows. The fixed 1 MiB JSON token scratch capacity introduced in 0.1.6 is retained and reused for the session. This is a scratch-storage bound, not a total process-memory bound. The release tests include an exact 65,536-byte valid JSON frame before LF, followed by a recovery ping. C ABI width-list validation from 0.1.5 is retained: unsupported widths and malformed field lists return -32602 instead of silently skipping bytes. Use comma-separated widths 1, 2, 4 or 8. Space, tab, line feed and carriage return may surround tokens; empty fields and other characters are invalid. The 64-field and 256 decoded-byte limits remain. JSON-RPC version/method validation from 0.1.4 is retained. Run these commands in a fresh directory. Each recorded client replay states its own pinned server version.

Linux x64:

```sh
curl -fLO https://github.com/h0lang/h0-mcp/releases/download/v0.1.11/h0-mcp-linux-x64 &&
curl -fLO https://github.com/h0lang/h0-mcp/releases/download/v0.1.11/SHA256SUMS.txt &&
sha256sum --ignore-missing -c SHA256SUMS.txt &&
chmod +x h0-mcp-linux-x64
```

Windows x64, using PowerShell 7:

```powershell
& {
    $ErrorActionPreference = 'Stop'
    Invoke-WebRequest 'https://github.com/h0lang/h0-mcp/releases/download/v0.1.11/h0-mcp-windows-x64.exe' -OutFile 'h0-mcp-windows-x64.exe'
    $expectedSha256 = '17a4bc6fdf28407d77444518ca1518484684831da08f533c797fe296b587b232'
    if ((Get-FileHash -LiteralPath '.\h0-mcp-windows-x64.exe' -Algorithm SHA256).Hash -ne $expectedSha256) {
        throw 'H0 MCP 0.1.11 checksum mismatch'
    }
    Write-Output 'H0 MCP 0.1.11 checksum verified'
}
```

Use the verified executable's absolute path as your client's stdio command. Client configuration and runtimes remain separate from this native binary. The published benchmark table above retains its previously recorded values; it has not been refreshed for 0.1.11.

### Current Linux amd64 image archive

The downloadable 0.1.11 Docker-save archive is 21,110 bytes, SHA-256 `b9baa376539ef7a3a61b813cdd65eacbeecec6552365776050e6d62da2b1ba6d`. Docker and a host with Linux amd64 support are required separately. Run in a fresh directory; the checksum check must succeed before loading or starting the image:

```sh
curl -fLO https://github.com/h0lang/h0-mcp/releases/download/v0.1.11/h0-mcp-linux-amd64-image.tar.gz &&
curl -fLO https://github.com/h0lang/h0-mcp/releases/download/v0.1.11/h0-mcp-image-SHA256SUMS.txt &&
sha256sum -c h0-mcp-image-SHA256SUMS.txt &&
docker load --input h0-mcp-linux-amd64-image.tar.gz &&
docker run --rm -i --network none --read-only --cap-drop ALL --security-opt no-new-privileges h0-mcp:0.1.11
```

The [main image producer CI run](https://github.com/h0lang/h0-mcp/actions/runs/47607961627) checked out [source b0758ae](https://github.com/h0lang/h0-mcp/tree/b0758ae6440202b6851d364f155ab17b41c13d5e), ran the protocol, request-ID and exact tool-definition suites through the restricted Docker wrapper, and verified the exported image configuration. The tool-definition suite checked the decoder references, rejections and exact-name dispatch. The request-ID suite also retained the long-method regression: eight unknown-method cases, eight silent notifications, 12 invalid controls and 28 recovery pings. The public archive bytes match the tested CI artifact. The process reads JSON-RPC on stdin and requires no published port or host-directory mount.

## Install a released executable

The commands in this section retain v0.1.1 for the version-pinned client replay guides. For v0.1.11, use [current release installation](#current-standalone-release).

Choose the commands for your operating system and run them in a directory where you want to keep the server. The released executables require x64 Windows or Linux; macOS and ARM are not supported by these downloads.

Linux x64:

```sh
curl -fLO https://github.com/h0lang/h0-mcp/releases/download/v0.1.1/h0-mcp-linux-x64 &&
curl -fLO https://github.com/h0lang/h0-mcp/releases/download/v0.1.1/SHA256SUMS.txt &&
sha256sum --ignore-missing -c SHA256SUMS.txt &&
chmod +x h0-mcp-linux-x64
```

Continue only if the checksum command reports `h0-mcp-linux-x64: OK` and exits successfully.

Windows x64, using PowerShell:

```powershell
Invoke-WebRequest https://github.com/h0lang/h0-mcp/releases/download/v0.1.1/h0-mcp-windows-x64.exe -OutFile h0-mcp-windows-x64.exe
$expectedSha256 = '444a2aaec0d013dc9a0292710c1d04762b06ca7e2ba5aff5b9414874170a2fe1'
if ((Get-FileHash .\h0-mcp-windows-x64.exe -Algorithm SHA256).Hash -ne $expectedSha256) { throw 'H0 MCP checksum mismatch' }
```

The Windows checksum is pinned to this release. The release also publishes [SHA256SUMS.txt](https://github.com/h0lang/h0-mcp/releases/download/v0.1.1/SHA256SUMS.txt) for both executables.

## Browser tool check with Glama

The hosted route uses Glama's sandbox and proxy, separately from the native executable. It requires no local H0 installation and does not use model chat. The H0 maintainer verified this path on 2026-12-06. The two Inspector computations below were recorded with native 0.1.8, not the separately numbered Glama deployment revision 0.1.8. The newer deployment uses native 0.1.11; its build verified initialization and five-tool discovery, without repeating those hosted computations.

1. Open the [Glama Base64 tool page](https://glama.ai/mcp/servers/h0lang/h0-mcp/tools/h0_base64). Choose **Try in Browser**, then **Start Inspector**. Sign in if prompted.
2. In the tools list (recorded as **Tools (4)** on native 0.1.8), select `h0_base64`, enter `H0!` in `input`, and choose **Execute**. The result is `SDAh`.
3. Select `h0_sha256`, enter that `SDAh` result in `input`, and choose **Execute**. Expect `91f0770bac659f829857647edd36cfabe2c4f193b50eb4390e16ad3eb646ddb2`.
4. Choose **Disconnect** when finished. Glama manages the sandbox server's lifetime; persistent hosting is a separate option.

Use the sample text for this check. The Inspector displays the proxy's Streamable HTTP connection; the native server communicates with that proxy over stdio. The recorded path verified discovery and these two explicit calls, without evaluating model behavior or production availability.

## First use and setup help

New to the server? The [Windows Inspector walkthrough](examples/inspector/README.md) takes you from a checksum-verified download to your first tool calls, before connecting a model.

If you complete a useful task or get stuck, [share your first-use result or ask for setup help](https://github.com/h0lang/h0-mcp/issues/new?template=first-use.yml). Describe what you wanted to do, what happened, and your client or installation source if known. A small redacted result or error can help us reproduce a problem. Reporting is optional and public; omit credentials and private inputs.

## Connect an MCP client

The server communicates through stdin and stdout. An interactive launch waits for MCP messages; it does not open a browser or listen on a network port.

### Recorded client replays

Choose a client example for its recorded environment. These are H0-owned tests, not framework endorsements or evidence of outside adoption. Client runtimes and dependencies are separate from the native server. Follow each guide for pinned versions, setup and limitations.

| Client | Recorded scope | Guide |
| --- | --- | --- |
| Google ADK | Windows x64 SDK tool calls, no model | [ADK replay](examples/google-adk/native_stdio_trial.py) and [setup below](#google-adk) |
| LangChain (Python) | Windows x64 adapter/tool calls, no model | [LangChain guide](examples/langchain/README.md) |
| Go MCP SDK | Windows x64 SDK calls and child-process checks, no model | [Go SDK guide](examples/go-sdk/README.md) |
| LangChain.js | Windows x64 converted-tool calls, no model | [LangChain.js guide](examples/langchain-js/README.md) |
| LangChain4j | Windows x64 native 0.1.11, 35 reference/error/recovery outcomes across two sessions; Java 17 and 21, no model | [LangChain4j guide](examples/langchain4j/README.md) |
| Official C# MCP SDK | Windows x64 native 0.1.11, SDK 2.4.1 and .NET 9 runtime, 35 reference/error/recovery outcomes across two clients; legacy protocol, no model | [C# SDK guide and locked replay](examples/csharp-sdk/README.md) |
| Official Kotlin MCP SDK | Windows x64 native 0.1.11, SDK 0.16.0 and JDK 21; 28 initialization, discovery, reference/error/recovery observations; no model, Linux or Android execution | [Browsable source and result](https://gist.github.com/h0lang/039b253b0a9df09e0f8d5c33f2912af7) and [runnable source ZIP](https://github.com/h0lang/h0-mcp/releases/download/v0.1.11/h0-mcp-kotlin-sdk-0160-windows-replay-20261207.zip) |
| Eino MCP adapter | Published adapter v0.0.9 with Eino v0.6.0, Go 1.24.13 and Windows x64 native 0.1.11; 35 original-adapter outcomes, legacy protocol, no model | [Eino guide and locked replay](examples/eino/README.md) |
| Pydantic AI | Windows x64 toolset calls, no model; separate Linux x64 companion | [Windows guide](examples/pydantic-ai/README.md) and [Linux scope](examples/pydantic-ai/LINUX.md) |
| Vercel AI SDK | Windows x64 converted-tool calls, no model | [Vercel AI SDK guide](examples/vercel-ai-sdk/README.md) |
| LlamaIndex | Windows x64 FunctionTool calls, no model | [LlamaIndex guide](examples/llamaindex/README.md) |
| OpenAI Agents SDK | Windows x64 direct SDK calls and a separate prompt-guided local-model task | [OpenAI Agents guide](examples/openai-agents/README.md) |
| OpenHands SDK | Windows x64 SDK tool bridge, 18 reference calls and owned-child lifecycle checks, no model | [OpenHands guide](examples/openhands-sdk/README.md) |
| Haystack MCPToolset | Windows x64 direct tool calls, six Base64/SHA-256 reference checks, no Agent or Pipeline | [Pinned setup and runnable example](https://github.com/deepset-ai/haystack/discussions/14072) |
| Grafana agento11y SDK | Windows x64 MCP calls wrapped manually in six local SDK spans; no model or Cloud ingest | [Recorded fixture ZIP](https://github.com/h0lang/h0-mcp/releases/download/v0.1.1/h0-agento11y-native-span-fixture-windows-x64-2026-12-04.zip) |
| Microsoft Agent Framework | Windows x64 direct MCPStdioTool and registered FunctionTool calls, twelve reference checks, no model | [Agent Framework guide](examples/microsoft-agent-framework/README.md) |
| MCP Inspector CLI | Windows x64 Inspector 2.18.0 with H0 MCP 0.1.8: ten selected protocol/tool checks, no model | [Checksum-verified first use and recorded scope](examples/inspector/README.md) |
| mcp-agent | Windows x64 gen_client and Agent.call_tool, twelve Base64/SHA-256 reference checks, no model | [Pinned setup and runnable replay](examples/mcp-agent/README.md) |
| CrewAI | Windows x64 synchronous MCPServerAdapter calls, all four tools, sixteen reference checks and two native capacity rejections, no model | [CrewAI setup](#crewai) |
| Langroid | Windows x64 generated ToolMessage calls, four tools, fourteen reference/error calls and same-session recovery, no model | [Langroid replay guide](examples/langroid/README.md) |

The Grafana fixture uses agento11y 0.23.0 with generation transport disabled and an in-memory span exporter. Its ZIP includes the script, dependency pins and recorded results; SHA-256: `0ece0edd541042de35a3b86143d788c4c3a8749412620eb356ef4a2265486b10`. This tests explicit manual span recording around MCP calls, not automatic client instrumentation. Haystack setup and results are in the linked project discussion; the checks cover direct MCPToolset invocation, not an Agent or Pipeline run.

The OpenAI Agents final-format revision recorded two local-model attempts: one failed and one succeeded. It does not establish a reliability rate or unprompted tool selection. SDK-only rows do not establish agent/model behavior. The separate Goose section below records its local-model trial.

### Claude Code and GitHub Copilot CLI

After [verifying the released executable](#current-standalone-release), run the commands for your installed client from the directory containing the executable. Both examples register the server in your user configuration so it is available across projects.

Windows x64 (PowerShell)

```powershell
$h0Mcp = (Resolve-Path '.\h0-mcp-windows-x64.exe').Path

# Claude Code
claude mcp add --scope user --transport stdio h0-native -- "$h0Mcp"
claude mcp get h0-native

# GitHub Copilot CLI
copilot mcp add h0-native -- "$h0Mcp"
copilot mcp get h0-native
```

Linux x64

```sh
h0_mcp="$(pwd -P)/h0-mcp-linux-x64"

# Claude Code
claude mcp add --scope user --transport stdio h0-native -- "$h0_mcp"
claude mcp get h0-native

# GitHub Copilot CLI
copilot mcp add h0-native -- "$h0_mcp"
copilot mcp get h0-native
```

In a client session, ask it to use `h0_base64` with the input `H0!`. The expected result is `SDAh`. See the client guides for available settings. [Claude Code MCP guide](https://code.claude.com/docs/en/mcp) [GitHub Copilot CLI MCP guide](https://docs.github.com/en/copilot/how-tos/copilot-cli/customize-copilot/add-mcp-servers)

### GitHub Copilot in VS Code

With Copilot selected as the session target, run **MCP: Add Server** from the Command Palette. Select **Command (stdio)**, enter the absolute path to the verified executable, name it `h0-native`, and select **Global**, then **Copilot Global**. Use the Base64 example above to check the connection. [VS Code MCP guide](https://code.visualstudio.com/docs/agent-customization/mcp-servers)

### Goose

Goose can start the released executable as a stdio extension. Use an existing Goose provider configuration with a model that supports tool calls.

Windows x64 (PowerShell 7.3 or later)

```powershell
$PSNativeCommandArgumentPassing = 'Standard'
$h0Mcp = (Resolve-Path '.\h0-mcp-windows-x64.exe').Path
$extension = 'h0native:"{0}"' -f $h0Mcp
goose run --no-profile --with-extension $extension --text 'Use h0_base64 to encode H0! and return the tool result.'
```

The expected Base64 result is `SDAh`. The `--no-profile` option loads only the specified H0 extension for this run.

The verified local configuration used Goose 1.61.1, Qwen3-4B Q4_K_M, llama.cpp b12925 Vulkan, and an RTX 4070 SUPER on Windows x64. Qwen3 completed a Base64 call and a second trial that passed the Base64 result into the SHA-256 tool. Native MCP requests and responses were recorded, and the final checksum matched Python's hashlib. This covers those tasks on that configuration.

Download the [Windows replay kit](https://github.com/h0lang/h0-mcp/releases/download/v0.1.1/h0-goose-local-trial-windows-x64.zip) and [SHA-256 checksums](https://github.com/h0lang/h0-mcp/releases/download/v0.1.1/h0-goose-trial-SHA256SUMS.txt) for the runner and setup instructions. The [two-tool call record](https://github.com/h0lang/h0-mcp/releases/download/v0.1.1/h0-goose-qwen3-base64-sha256-record.json) includes the exact prompt and expected checksum. Model and executable downloads are separate.

Qwen2.5-Coder 3B did not complete the same Base64 operation in the tested setup. Select a tool-capable model and verify its actual calls. The [Goose integration discussion](https://github.com/aaif-goose/goose/discussions/13996) contains the trial details and welcomes first-use reports.

### Google ADK

The [ADK interoperability trial](examples/google-adk/native_stdio_trial.py) connects `McpToolset` to the released executable. It discovers all four tools and checks 12 direct Base64 and SHA-256 calls against Python reference results. It uses no model API or credentials.

The tested setup is Windows x64, Python 3.13.14, Google ADK 2.15.1 and MCP 2.3.0. From the repository root, after verifying the released Windows executable:

```powershell
py -3.13 -m venv .adk-venv
.\.adk-venv\Scripts\python.exe -B -m pip install --no-compile -r .\examples\google-adk\requirements.txt
.\.adk-venv\Scripts\python.exe -B .\examples\google-adk\native_stdio_trial.py (Resolve-Path '.\h0-mcp-windows-x64.exe').Path
```

The expected final output is `Four tools discovered; 12 reference comparisons passed`. The pinned requirements record the tested Windows Python environment. A [replay ZIP with a launcher and the unchanged native server](https://github.com/h0lang/h0-mcp/releases/download/v0.1.1/h0-adk-replay-windows-x64-2026-12-03-r2.zip) and its [SHA-256 checksum](https://github.com/h0lang/h0-mcp/releases/download/v0.1.1/h0-adk-replay-r2-SHA256SUMS.txt) are also available. Its launcher was verified from a fresh virtual environment; Python client dependencies are downloaded during setup.

This checks the ADK tool wrapper and native stdio boundary. It does not establish model-driven agent behavior, Linux ADK compatibility, production reliability or external adoption. The Merkle-root and C-ABI-layout tools were discovered but not invoked in this trial. The server implements MCP protocol 2024-11-05 and reports `serverInfo.version` 1.0.0; its release package tag is v0.1.1. See the [ADK discussion](https://github.com/google/adk-python/discussions/8487) for the original test and scope.

### CrewAI

The [CrewAI replay ZIP](https://github.com/h0lang/h0-mcp/releases/download/v0.1.5/h0-crewai-1.15.49-windows-x64-replay-2026-12-05.zip) contains the executed scripts, dependency pins, complete call records and unchanged H0 MCP 0.1.5 Windows x64 executable. Download and extract it, then follow its included README to create a Python 3.12 environment and run the bounded replay. The archive is 31,264 bytes; SHA-256: `32a707e741c6edbd2ed7311518470d5d526f3dae1679090098a718eca7b66b73`.

With CrewAI 1.15.49, crewai-tools 1.15.49, mcpadapt 0.1.20 and MCP SDK 1.30.0, the synchronous adapter passed sixteen reference comparisons across SHA-256, Base64, Merkle root and C ABI layout. Two oversized calls raised native JSON-RPC error `-32602`, and a normal call succeeded after each rejection; those two recovery calls are included in the sixteen comparisons. The owned native child exited after context closure.

This is a project-run Windows adapter fixture with zero model requests and no `Crew.kickoff()` invocation. Python and CrewAI dependencies are separate from the 53,248-byte server. Linux and model-driven CrewAI behavior remain untested by this replay.

### LangChain

The [LangChain replay](examples/langchain/README.md) uses the current `langchain.mcp.MCPAdapter` with an explicit FastMCP `mode="legacy"` stdio client. On Windows x64 with Python 3.13.14, LangChain 1.5.2, FastMCP 4.2.6 and MCP 2.3.0, it discovered all four tools and passed 20 Base64/SHA-256 reference comparisons in each normal and optimized traced invocation. It also called retained tools after context exit and after adapter re-entry; the native trace reused one initialized session across those boundaries.

The replay pins the tested dependencies because `langchain.mcp` is a beta API. It requires Python and client packages separately from the 49,152-byte server executable. No model or paid API is used. This verifies Windows adapter/tool compatibility, not model-driven behavior, performance, general reliability or external adoption. ABI-layout and Merkle-root tools were discovered only. See the replay for download verification, commands and scope.

### Go MCP SDK

The [Go SDK replay](examples/go-sdk/README.md) uses the official MCP Go SDK v1.2.0 with the released Windows x64 server. On Windows with Go 1.27.4, both the initial invocation and the supplied PowerShell replay passed 24 Base64/SHA-256 reference comparisons, 12 pings and two fresh native sessions. Each owned child was reaped after session closure. The Windows CI job builds and executes the same replay.

This tests the SDK directly. LocalAGI references the same SDK version, but its application and agent lifecycle were not tested. Go, SDK dependencies and the compiled client are separate from the 49,152-byte server; no model or paid API is needed for the replay.

### Other stdio clients

For clients using the `mcpServers` JSON format, set an absolute path to the executable. This is a configuration fragment to merge with the client's existing server settings, rather than a replacement for the entire settings file:

```json
{
  "mcpServers": {
    "h0-native": {
      "command": "/absolute/path/to/h0-mcp-linux-x64"
    }
  }
}
```

On Windows, use a JSON-escaped path such as `"D:\\Tools\\h0-mcp\\h0-mcp-windows-x64.exe"`. Clients with another configuration format need the same executable path as their stdio server command. After connecting to native 0.1.11, check that the client lists the five tools documented above. Older pinned releases and client replays expose their recorded four-tool set. Desktop-client installation has not yet been verified.

## Build from source

Building from source requires the H0 toolchain and its build prerequisites. The released executables above do not require a local compiler installation.

```sh
git clone https://github.com/h0lang/h0.git
git clone https://github.com/h0lang/h0-mcp.git
cd h0-mcp
../h0/h0 build src/h0-mcp.h0 -o h0-mcp
# Windows: ..\h0\h0.cmd build src\h0-mcp.h0 -o h0-mcp.exe
```

Use the resulting executable path in your client's stdio configuration. A JSON example is also available in [examples/claude_desktop_config.json](examples/claude_desktop_config.json).

## Optional Linux x64 container

The v0.1.1 baseline [prebuilt image archive](https://github.com/h0lang/h0-mcp/releases/download/v0.1.1/h0-mcp-linux-amd64-image.tar.gz) is 19,185 bytes compressed. Docker itself is not included. This option requires Docker with Linux amd64 support.

```sh
curl -fLO https://github.com/h0lang/h0-mcp/releases/download/v0.1.1/h0-mcp-linux-amd64-image.tar.gz &&
curl -fLO https://github.com/h0lang/h0-mcp/releases/download/v0.1.1/h0-mcp-image-SHA256SUMS.txt &&
sha256sum -c h0-mcp-image-SHA256SUMS.txt &&
docker load --input h0-mcp-linux-amd64-image.tar.gz &&
docker run --rm -i --network none --read-only --cap-drop ALL --security-opt no-new-privileges h0-mcp:0.1.1
```

Alternatively, build the verified v0.1.5 container from source revision `9f0b7f2e4313772d1161977c04ecb0c1cdff20f2`. It wraps the released Linux x64 executable, pinned by SHA256, in a scratch image running as UID 65532. The v0.1.5 Git tag predates this Dockerfile update; use the pinned source below:

```sh
docker build --platform linux/amd64 -t h0-mcp:0.1.5 https://github.com/h0lang/h0-mcp.git#9f0b7f2e4313772d1161977c04ecb0c1cdff20f2
docker run --rm -i --network none --read-only --cap-drop ALL --security-opt no-new-privileges h0-mcp:0.1.5
```

The [v0.1.5 Docker Catalog validation run](https://github.com/h0lang/h0-mcp/actions/runs/47406088859) built this pinned source, checked the 51,551-byte executable against its release hash, called all four tools and verified their metadata before generating a catalog. The [Docker Catalog submission](https://github.com/docker/mcp-registry/pull/8052) still awaits Docker team approval.

The process reads MCP JSON-RPC messages on stdin and writes responses to stdout. No port or host-directory mount is needed for these four local tools. The container CI runs the existing protocol and malformed-frame tests against this launch command. Container setup through a desktop MCP client has not yet been verified.

## Contributing

Build the native executable, then run the protocol, tool-definition and request-ID suites from the repository root:

```sh
python -B tests/test-protocol.py /absolute/path/to/h0-mcp
python -B tests/test-tool-definitions.py /absolute/path/to/h0-mcp
python -B tests/test-request-ids.py /absolute/path/to/h0-mcp
```

On Windows, pass the path to `h0-mcp.exe`. Python 3 is a contributor test dependency; the released server executable does not require it. The shared protocol suite covers the four original tool computations and five-tool discovery on native 0.1.11, notification silence, unknown methods, invalid IDs, oversized frames and recovery. The tool-definition suite adds the Base64 decoder references, rejections and exact-name checks; the request-ID suite checks raw ID echo and frame boundaries. Use `--expected-version 0.1.10` with the tool-definition script only when intentionally checking that historical four-tool binary. The source server uses a fixed 1 MiB JSON token scratch buffer for its inclusive 64 KiB request-frame limit; this is scratch storage, not a total process-memory bound. Valid token-rich requests, including an exactly 65,536-byte frame, are checked with same-session recovery pings.

See [AI review and automatic integration](.github/AI_REVIEW.md) for the native checks, independent merge-snapshot validation and local-worker setup. Include a concrete reproduction and the relevant protocol test result with a contribution.

## License

Apache 2.0 — part of the [Project H0](https://h0lang.com) native ecosystem.
