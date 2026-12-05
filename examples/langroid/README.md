# Langroid generated ToolMessage replay

This example checks the original Langroid 0.70.7 `FastMCPClient` and its generated `ToolMessage.call_tool_async` against the released H0 MCP 0.1.6 Windows x64 server. The recorded client uses CPython 3.12.14, FastMCP/fastmcp-slim 3.4.10 and MCP SDK 1.30.0.

The script, fixtures and 180-package hash lock in this directory are byte-identical to the separately executed public replay. The H0 source fixture is the 7,592-byte source pinned for that replay, rather than a request to compile this repository.

## Setup and execution

Use the [complete replay ZIP](https://github.com/h0lang/h0-mcp/releases/download/v0.1.6/h0-mcp-0.1.6-langroid-toolmessages-replay-windows-x64-2026-12-05.zip) for the full environment preparation and command sequence. Verify its SHA256 before extraction:

```text
b63d0dff5f531bd8df2c7992fec6162d717e93b07be1cd8803050024f7d2d5fd
```

The ZIP supplies two maintainer-built pure Python wheels, their original source distributions and license/provenance records. The remaining 178 wheels come from the official index through the complete hash lock. `requirements.lock` alone is insufficient for a PyPI-only installation: the exact Halo 0.0.31 and wget 3.2 wheels are supplied in the ZIP's `vendor-wheels` directory. The wheels are locally built artifacts, not official upstream binary releases.

Follow the ZIP README's clean, allowlisted parent-process instructions before importing Langroid. They include dedicated temporary/profile/cache paths, omitted provider credentials, supported `PYTHON_DOTENV_DISABLED=1` and `LANGROID_MCP_CONNECT_RETRIES=1` settings, an absolute known-nonexistent `FASTMCP_ENV_FILE`, a dedicated `FASTMCP_HOME` and the checksum-verified tokenizer cache preseed. Python isolation does not disable the pinned venv's two reviewed `.pth` startup hooks.

After preparing that environment, the script accepts absolute Windows paths through `--native`, `--fixtures` and `--work`; the output directory must not already exist. To run the repository copy, use this directory's `trial.py` and `fixtures` with that prepared interpreter and the verified native executable. The archive also contains a ready-to-review copy of these files and decoded results.

The H0 server is 53,248 bytes and needs neither Python nor Node. The separate Python client graph contains 180 wheels totaling 121,038,295 bytes. This example makes no small-full-stack or memory claim.

## Recorded checks

- Four complete native tool definitions match; four generated model projections are checked separately. Full generated schemas are recorded without claiming every native string constraint is preserved.
- Four missing-required-field controls are local model validation and make no native call.
- Fourteen generated-tool calls yield twelve exact text results and two typed native `-32602` errors. The cases cover empty, ASCII and Unicode SHA-256/Base64, the public H0 source Merkle root and C ABI layouts. Each native error is followed by a successful call on the same original client and Session.

The client initially configures `persist_connection=True` and the supported stdio `keep_alive=False` option. The ordinary async close completed and cleared the client context. The transport may suppress disconnect exceptions; native PID/OS exit and all failure-path cleanup were not independently observed. Recorded zero-duration values are retained without performance interpretation.

The archive preserves the initial private run and a separate execution of the public path-only source using the verified installed graph. A subsequent owner-run check executed the archive README's complete PowerShell download/install block unchanged in a fresh allowlisted parent process and a new isolated venv. It downloaded the released native executable, tokenizer data and the 178 official-index wheels, used the two supplied wheels, and passed the dependency check. All 180 client package versions and 16,035 audited package files matched the previously reviewed graph; bootstrap pip was checked separately.

The fresh installation then passed the same fourteen native calls, including twelve independently calculated text results and two typed errors followed by same-session recovery. Four full native definitions, separate generated-model projections and four local missing-field controls were also verified. The [clean-install validation record](clean-install-validation-2026-12-05.json) identifies the public archive, unchanged recipe and decoded result by SHA256. Two preparation errors before the recipe began and a verifier package-count correction were preserved locally; the product recipe ran once.

All these checks are owner-run Windows amd64 component tests with zero model calls; no ChatAgent, full-agent, CLI, ARM/Linux, token-saving, endorsement or outside-adoption result is established. The clean parent environment was supplied by the local harness as required by the manual instructions; the public recipe does not supply an automatic sanitizer. Normal close observations retain the native PID/OS-exit limitation above.

The local `.gitattributes` keeps the four hash-sensitive files byte-stable across Git checkout line-ending settings. Native server CI and this recorded Langroid runtime evidence have separate scopes.
