# Linux x64 companion

This direct Pydantic AI MCPToolset replay uses the unchanged `session()` function in `replay.py`, guarded by its published source SHA-256. `replay_linux.py` adds the Linux x64 release check and writes a new UTF-8 result file. It does not invoke the Windows-only `run()` function.

Tested on Alpine 3.24.0 x86_64 with Python 3.14.10 under WSL2. The WSL root filesystem, source, temporary files and caches were physically on D:. The 51 selected Linux/Python 3.14 wheel hashes in `requirements-linux-lock.txt` are separate from the Windows lock. Other Linux distributions, Python versions and architectures are not established by this replay.

Both negotiation modes, `legacy` and `auto`, each use two independent SDK contexts. Each context discovers four tools, checks twelve Base64/SHA-256 outputs and performs six pings. Expected total: 48 comparisons and 24 pings across four contexts. Merkle-root and C ABI tools are discovered only. Model requests are disabled; no Agent or model is created.

## Run

Use a fresh writable copy of this example on the tested Linux/Python environment. Keep `replay.py`, `replay_linux.py`, `verify_linux_results.py` and the Linux lock together. Run from that folder with Python 3.14 and curl available:

```sh
set -eu
task_root=$(pwd -P)
test ! -e .venv
test ! -e result-linux.json
mkdir -p tmp profile cache config local state
export HOME="$task_root/profile" TMPDIR="$task_root/tmp" TEMP="$task_root/tmp" TMP="$task_root/tmp"
export XDG_CACHE_HOME="$task_root/cache" XDG_CONFIG_HOME="$task_root/config" XDG_DATA_HOME="$task_root/local" XDG_STATE_HOME="$task_root/state"
export PIP_CACHE_DIR="$task_root/cache/pip" PIP_CONFIG_FILE=/dev/null PIP_DISABLE_PIP_VERSION_CHECK=1 PYTHONDONTWRITEBYTECODE=1 LOGFIRE_SEND_TO_LOGFIRE=false
python3 -B -m venv --copies .venv
.venv/bin/python -B -m pip install --index-url https://pypi.org/simple --require-hashes --only-binary=:all: -r requirements-linux-lock.txt
.venv/bin/python -B -m pip check
curl --fail --location --proto '=https' --output h0-mcp-linux-x64 https://github.com/h0lang/h0-mcp/releases/download/v0.1.1/h0-mcp-linux-x64
chmod +x h0-mcp-linux-x64
.venv/bin/python -B replay_linux.py --binary "$task_root/h0-mcp-linux-x64" --output "$task_root/result-linux.json" --work-root "$task_root/runtime"
.venv/bin/python -B verify_linux_results.py result-linux.json
.venv/bin/python -B -O verify_linux_results.py result-linux.json
.venv/bin/python -B test_verifier.py result-linux.json --verifier verify_linux_results.py
.venv/bin/python -B test_linux_source.py
```

The replay requires exactly 47,647 bytes and native SHA-256 `69d1e325ceaa4b49588b798302ba50594794fee0301a4a6ab43ca2e341fb9421` before executing the server. The package release is v0.1.1; its server identity version is 1.0.0. The unchanged shared session source requires SHA-256 `165457dbec7de907390bed3593a385a2ab49a4318411029c11c79653dcc7cca4`.

The loader reads the shared source once, verifies those bytes, then compiles and executes exactly those bytes. It does not use a source loader that can reuse a Python bytecode cache. The source regression reproduces an ordinary same-size/same-timestamp cache collision and checks that the verified loader ignores the cached implementation. It performs no SDK or model calls.

The standard-library verifier recomputes each expected output independently, requires the complete mode/session/input inventory, checks the native identity and fixed totals, and checks SDK disconnection/transport-close flags. Its checks stay active under Python `-O`. The regression command checks valid full/subset reports and rejects empty or incomplete inventories, matching-but-wrong outputs, the wrong native identity and enabled model requests, normally and with `-O`. The subset reports test verifier behavior; they are derived from the complete real run, not additional SDK executions. Keep installed libraries, sources, the native image and caches unchanged during this controlled replay; no protection against hostile concurrent replacement is claimed.

The native server needs no Python runtime, but this SDK client needs Python and its pinned dependencies. SDK close completion is checked; native OS exit status and reaping are not independently inspected. This is not a model-selection, modern protocol-feature, full MCP conformance, performance, token-saving, framework-endorsement or outside-adoption result.

Prepared with AI assistance and maintainer authorization. Source license: Apache License 2.0.
