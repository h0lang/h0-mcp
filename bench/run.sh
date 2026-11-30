#!/usr/bin/env bash
set -euo pipefail
BIN="${1:-./h0-mcp}"

python3 - "$BIN" <<'PY'
import os, statistics, subprocess, sys, tempfile, time

H0 = sys.argv[1]
node_srv = r"""
const crypto = require('crypto'), readline = require('readline');
const rl = readline.createInterface({ input: process.stdin, crlfDelay: Infinity });
rl.on('line', (line) => {
  if (!line.trim()) return;
  const req = JSON.parse(line);
  if (req.id === undefined) return;
  const ok = (r) => process.stdout.write(JSON.stringify({jsonrpc:'2.0',id:req.id,result:r})+'\n');
  if (req.method === 'initialize') return ok({protocolVersion:'2024-11-05',capabilities:{tools:{}},serverInfo:{name:'node-mcp',version:'1.0.0'}});
  if (req.method === 'ping') return ok({});
  if (req.method === 'tools/list') return ok({tools:[{name:'h0_sha256'},{name:'h0_base64'},{name:'h0_merkle_root'},{name:'h0_cabi_layout'}]});
  if (req.method === 'tools/call') {
    const n = req.params?.name, a = req.params?.arguments || {};
    const t = n === 'h0_sha256' ? crypto.createHash('sha256').update(a.input||'').digest('hex') : n === 'h0_base64' ? Buffer.from(a.input||'').toString('base64') : 'size=24 offsets=[0,4,8,16]';
    return ok({content:[{type:'text',text:t}]});
  }
  process.stdout.write(JSON.stringify({jsonrpc:'2.0',id:req.id,error:{code:-32601,message:'Method not found'}})+'\n');
});
"""
py_srv = r"""
import sys, json, hashlib, base64
for line in sys.stdin:
    line = line.strip()
    if not line: continue
    req = json.loads(line)
    if "id" not in req: continue
    rid, m = req["id"], req.get("method")
    def ok(r): sys.stdout.write(json.dumps({"jsonrpc":"2.0","id":rid,"result":r})+"\n"); sys.stdout.flush()
    if m == "initialize": ok({"protocolVersion":"2024-11-05","capabilities":{"tools":{}},"serverInfo":{"name":"py-mcp","version":"1.0.0"}})
    elif m == "ping": ok({})
    elif m == "tools/list": ok({"tools":[{"name":"h0_sha256"},{"name":"h0_base64"},{"name":"h0_merkle_root"},{"name":"h0_cabi_layout"}]})
    elif m == "tools/call":
        p = req.get("params", {}); n = p.get("name"); a = p.get("arguments", {})
        t = hashlib.sha256((a.get("input","")).encode()).hexdigest() if n == "h0_sha256" else base64.b64encode((a.get("input","")).encode()).decode() if n == "h0_base64" else "size=24 offsets=[0,4,8,16]"
        ok({"content":[{"type":"text","text":t}]})
    else:
        sys.stdout.write(json.dumps({"jsonrpc":"2.0","id":rid,"error":{"code":-32601,"message":"Method not found"}})+"\n"); sys.stdout.flush()
"""

with tempfile.TemporaryDirectory() as td:
    nf = os.path.join(td, "srv.js"); open(nf, "w").write(node_srv)
    pf = os.path.join(td, "srv.py"); open(pf, "w").write(py_srv)
    session9 = "\n".join([
        '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2024-11-05","capabilities":{},"clientInfo":{"name":"bench","version":"1.0"}}}',
        '{"jsonrpc":"2.0","method":"notifications/initialized"}',
        '{"jsonrpc":"2.0","id":2,"method":"ping"}',
        '{"jsonrpc":"2.0","id":3,"method":"tools/list"}',
        '{"jsonrpc":"2.0","id":4,"method":"tools/call","params":{"name":"h0_sha256","arguments":{"input":"H0"}}}',
        '{"jsonrpc":"2.0","id":5,"method":"tools/call","params":{"name":"h0_base64","arguments":{"input":"H0!"}}}',
        '{"jsonrpc":"2.0","id":6,"method":"tools/call","params":{"name":"h0_merkle_root","arguments":{"source":">+1\\n0 a\\\\b\\"Hi\\\\n\\" :wr\\ta\\n"}}}',
        '{"jsonrpc":"2.0","id":7,"method":"tools/call","params":{"name":"h0_cabi_layout","arguments":{"fields":"1,4,8,8"}}}',
        '{"jsonrpc":"2.0","id":8,"method":"no_such_method"}',
    ]).encode() + b"\n"
    burst500 = "\n".join(
        f'{{"jsonrpc":"2.0","id":{i},"method":"tools/call","params":{{"name":"h0_sha256","arguments":{{"input":"payload-{i:04d}-benchmark-string"}}}}}}'
        for i in range(1, 501)
    ).encode() + b"\n"

    def meas(cmd, payload, runs=11):
        subprocess.run(cmd, input=payload, stdout=subprocess.DEVNULL, check=True)
        ts = []
        for _ in range(runs):
            t0 = time.perf_counter()
            subprocess.run(cmd, input=payload, stdout=subprocess.DEVNULL, check=True)
            ts.append((time.perf_counter() - t0) * 1000.0)
        return statistics.median(ts)

    has_node = subprocess.run(["sh", "-c", "command -v node"], stdout=subprocess.DEVNULL).returncode == 0
    targets = [("h0-mcp", [H0]), ("Python 3", ["python3", pf])] + ([("Node.js", ["node", nf])] if has_node else [])
    print(f"h0-mcp binary: {os.path.getsize(H0):,} B ({os.path.getsize(H0)/1024:.1f} KB)")
    print("\n=== Cold-Start + 9-Request MCP Session ===")
    base = None
    for n, c in targets:
        m = meas(c, session9)
        if base is None: base = m
        print(f"  {n:10s} | {m:7.2f} ms ({m/base:5.1f}x)")
    print("\n=== 500-Request SHA-256 Burst ===")
    base = None
    for n, c in targets:
        m = meas(c, burst500, runs=5)
        if base is None: base = m
        print(f"  {n:10s} | {m:7.2f} ms ({m/base:5.1f}x) | {500/(m/1000):8.0f} req/s")
PY
