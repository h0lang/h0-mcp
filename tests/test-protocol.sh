#!/usr/bin/env bash
set -euo pipefail
BIN="${1:-./h0-mcp}"

tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT

cat > "$tmp/req.jsonl" <<'EOF'
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"ci","version":"1.0"}}}
{"jsonrpc":"2.0","method":"notifications/initialized"}
{"jsonrpc":"2.0","id":2,"method":"ping"}
{"jsonrpc":"2.0","id":3,"method":"tools/list"}
{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"h0_sha256","arguments":{"input":"H0"}}}
{"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"h0_base64","arguments":{"input":"H0!"}}}
{"jsonrpc":"2.0","id":6,"method":"tools/call","params":{"name":"h0_merkle_root","arguments":{"source":">+1\n0 a\\b\"Hi\\n\" :wr\ta\n"}}}
{"jsonrpc":"2.0","id":7,"method":"tools/call","params":{"name":"h0_cabi_layout","arguments":{"fields":"1,4,8,8"}}}
{"jsonrpc":"2.0","id":8,"method":"unknown_method"}
{"jsonrpc":"2.0","id":9,"method":"tools/call","params":{"name":"no_such_tool","arguments":{}}}
EOF

"$BIN" < "$tmp/req.jsonl" > "$tmp/res.jsonl"
python3 - "$tmp/res.jsonl" <<'PY'
import json, sys
lines = open(sys.argv[1], encoding="utf-8").read().strip().splitlines()
assert len(lines) == 9, f"expected 9 responses (notification silent), got {len(lines)}"
res = [json.loads(ln) for ln in lines]
assert res[0]["result"]["serverInfo"]["name"] == "h0-mcp"
assert res[1]["result"] == {}
assert len(res[2]["result"]["tools"]) == 4
assert res[3]["result"]["content"][0]["text"] == "ed6acec445a90ea20ab22cba018e3b88a56d437ff574f0158ac1d18fa6385033"
assert res[4]["result"]["content"][0]["text"] == "SDAh"
assert res[5]["result"]["content"][0]["text"].startswith("root ") and "sections=1" in res[5]["result"]["content"][0]["text"]
assert res[6]["result"]["content"][0]["text"] == "size=24 offsets=[0,4,8,16]"
assert res[7]["error"]["code"] == -32601
assert res[8]["error"]["code"] == -32602
print("ALL 9 MCP JSON-RPC 2.0 PROTOCOL TESTS PASSED!")
PY

python3 - "$BIN" <<'PY'
import json, subprocess, sys
payload = (
    '{"jsonrpc":"2.0","id":{"bad":1},"method":"ping"}\n'
    + '{"jsonrpc":"2.0","id":1,"method":"ping","pad":"' + ('A' * 70000) + '"}\n'
    + '{"jsonrpc":"2.0","id":"ok","method":"ping"}\n'
).encode("utf-8")
out = subprocess.check_output([sys.argv[1]], input=payload).decode("utf-8").strip().splitlines()
assert len(out) == 3, f"expected 3 responses, got {len(out)}"
r = [json.loads(x) for x in out]
assert r[0]["error"]["code"] == -32600
assert r[1]["error"]["code"] == -32600
assert r[2]["id"] == "ok" and r[2]["result"] == {}
print("ALL MCP FRAME & ID VALIDATION TESTS PASSED!")
PY
