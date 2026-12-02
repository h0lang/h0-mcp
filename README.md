# h0-mcp

**Native local MCP tools written in [H0](https://github.com/h0lang/h0), with standalone Linux x64 and Windows x64 executables. No Node.js or Python runtime is required by the released executables.**

[![h0-mcp CI](https://github.com/h0lang/h0-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/h0lang/h0-mcp/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/h0lang/h0-mcp?label=release)](https://github.com/h0lang/h0-mcp/releases/latest)
[![Built with H0](https://img.shields.io/badge/built%20with-H0%20Tape-ff4e7f)](https://h0lang.com)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue)](LICENSE)

The server implements JSON-RPC 2.0 over stdio and exposes four tools: SHA-256, Base64, Merkle roots for H0 source and C ABI layout calculation.

## Download and discovery

- [Official MCP Registry entry](https://registry.modelcontextprotocol.io/v0.1/servers/io.github.h0lang%2Fh0-mcp/versions/0.1.1): `io.github.h0lang/h0-mcp`, version `0.1.1`.
- [Linux x64 executable](https://github.com/h0lang/h0-mcp/releases/download/v0.1.1/h0-mcp-linux-x64): 47,647 bytes.
- [Windows x64 executable](https://github.com/h0lang/h0-mcp/releases/download/v0.1.1/h0-mcp-windows-x64.exe): 49,152 bytes.
- [Experimental MCPB bundle](https://github.com/h0lang/h0-mcp/releases/download/v0.1.1/h0-mcp-x64.mcpb): 29,547 bytes, containing both executables, a manifest, license and source-asset hashes.
- [Executable SHA256 checksums](https://github.com/h0lang/h0-mcp/releases/download/v0.1.1/SHA256SUMS.txt).

The bundle manifest passed the official schema. Nine Windows protocol responses, oversized-frame and invalid-ID handling, and the extracted Windows manifest command were tested. Desktop extension installation has not yet been verified. The bundle is unsigned; macOS and ARM binaries are not included.

The performance table below records its stated Debian benchmark workload. These measurements and executable file sizes do not establish lower total agent token cost or improved small-model accuracy.

---

## Measured Benchmarks (Identical 4-Tool MCP Server ; Debian Linux x86-64)

Even compared against **zero-SDK** Node.js and Python servers (no `@modelcontextprotocol/sdk`, no `fastmcp`, no `node_modules` or `pip` overhead). Wall time (median of 15 runs for cold session, 9 for burst) and true peak memory (`ru_maxrss`) are measured directly via a tiny C `vfork`+`wait4` harness so no parent runtime memory inflates child RSS.

| Metric | **h0-mcp** (Pure H0) | Python 3.9 *(stdlib only)* | Node.js v22 *(stdlib only)* |
| --- | ---: | ---: | ---: |
| **Cold start + 9-req MCP session** | **0.51 ms** *(1.0×)* | 90.61 ms *(178× slower)* | 225.84 ms *(443× slower)* |
| **500-req SHA-256 burst (incl. spawn)** | **69.56 ms** *(7,188 req/s)* | 150.40 ms *(3,324 req/s ; 2.16×)* | 236.62 ms *(2,113 req/s ; 3.40×)* |
| **Peak memory (true `vfork` RSS)** | **564 KB** *(0.55 MB)* | 10,924 KB *(10.7 MB ; 19.4×)* | 46,768 KB *(45.7 MB ; 82.9×)* |
| **Standalone binary / runtime** | **45.7 KB static ELF** | ~50+ MB Python + venv | ~100+ MB Node runtime |
| **External dependencies** | **0** | Python interpreter | Node.js runtime |

> Reproduce with one command: `bash bench/run.sh ./h0-mcp`

---

## Built-in Native Tools

- `h0_sha256` — native SHA-256 hex digest of UTF-8 text
- `h0_base64` — native Base64 encoding
- `h0_merkle_root` — content-addressed SHA-256 Merkle root & section count of any H0 Tape source
- `h0_cabi_layout` — cross-platform C ABI struct size & field offsets (e.g. `"1,4,8,8"` → `size=24 offsets=[0,4,8,16]`)

## 30-Second Setup (Claude Desktop / Cursor / Codex / Antigravity)

```sh
git clone https://github.com/h0lang/h0.git
git clone https://github.com/h0lang/h0-mcp.git
cd h0-mcp
../h0/h0 build src/h0-mcp.h0 -o h0-mcp
# Windows: ..\h0\h0.cmd build src\h0-mcp.h0 -o h0-mcp.exe
```

Add to your `mcp_config.json` ([examples/claude_desktop_config.json](examples/claude_desktop_config.json)):

```json
{
  "mcpServers": {
    "h0-native": {
      "command": "/absolute/path/to/h0-mcp"
    }
  }
}
```

## Optional Linux x64 container

The Dockerfile wraps the released v0.1.1 Linux x64 executable, pinned by SHA256, in a scratch image running as UID 65532. This option requires Docker with Linux amd64 support.

```sh
docker build --platform linux/amd64 -t h0-mcp:0.1.1 .
docker run --rm -i --network none --read-only --cap-drop ALL --security-opt no-new-privileges h0-mcp:0.1.1
```

The process reads MCP JSON-RPC messages on stdin and writes responses to stdout. No port or host-directory mount is needed for these four local tools. The container CI runs the existing protocol and malformed-frame tests against this launch command. A manual main-branch workflow can attach a tested image archive and its checksum to the native release.

## License

Apache 2.0 — part of the [Project H0](https://h0lang.com) native ecosystem.
