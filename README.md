# h0-mcp

**A 45.7 KB zero-dependency native MCP (Model Context Protocol) JSON-RPC 2.0 server written in pure [H0](https://github.com/h0lang/h0) — 0.51 ms cold-start session, 564 KB peak RAM (82.9× less than Node.js).**

[![h0-mcp CI](https://github.com/h0lang/h0-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/h0lang/h0-mcp/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/h0lang/h0-mcp?label=release)](https://github.com/h0lang/h0-mcp/releases/latest)
[![Built with H0](https://img.shields.io/badge/built%20with-H0%20Tape-ff4e7f)](https://h0lang.com)
[![License](https://img.shields.io/badge/license-Apache%202.0-blue)](LICENSE)

Stop distributing 100–150 MB Node.js or Python environments just to expose local tools to **Claude Desktop, Cursor, Codex, or Antigravity**. `h0-mcp` implements RFC-8259 JSON-RPC 2.0 over stdio in ~5 KB of pure H0 Tape and compiles with **zero external dependencies** into a single **45.7 KB static Linux ELF64** or **47.0 KB Windows PE** executable.

> Prebuilt Linux x64 and Windows x64 binaries are attached to [GitHub Releases](https://github.com/h0lang/h0-mcp/releases/latest).

---

## Measured Benchmarks (Identical 4-Tool MCP Server · Debian Linux x86-64)

Even compared against **zero-SDK** Node.js and Python servers (no `@modelcontextprotocol/sdk`, no `fastmcp`, no `node_modules` or `pip` overhead). Wall time (median of 15 runs for cold session, 9 for burst) and true peak memory (`ru_maxrss`) are measured directly via a tiny C `vfork`+`wait4` harness so no parent runtime memory inflates child RSS.

| Metric | **h0-mcp** (Pure H0) | Python 3.9 *(stdlib only)* | Node.js v22 *(stdlib only)* |
| --- | ---: | ---: | ---: |
| **Cold start + 9-req MCP session** | **0.51 ms** *(1.0×)* | 90.61 ms *(178× slower)* | 225.84 ms *(443× slower)* |
| **500-req SHA-256 burst (incl. spawn)** | **69.56 ms** *(7,188 req/s)* | 150.40 ms *(3,324 req/s · 2.16×)* | 236.62 ms *(2,113 req/s · 3.40×)* |
| **Peak memory (true `vfork` RSS)** | **564 KB** *(0.55 MB)* | 10,924 KB *(10.7 MB · 19.4×)* | 46,768 KB *(45.7 MB · 82.9×)* |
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
../h0/h0 build src/h0-mcp.h0 -o h0-mcp   # 45.7 KB static Linux ELF (Windows: ..\h0\h0.cmd build src\h0-mcp.h0 -o h0-mcp.exe)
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

## License

Apache 2.0 — part of the [Project H0](https://h0lang.com) native ecosystem.
