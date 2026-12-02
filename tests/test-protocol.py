"""Exercise the released stdio contract on Linux and Windows."""
import hashlib
import json
from pathlib import Path
import subprocess
import sys


def session(binary, messages):
    payload = "\n".join(json.dumps(message) for message in messages) + "\n"
    result = subprocess.run(
        [str(Path(binary).resolve())], input=payload.encode("utf-8"),
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20, check=True,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return [json.loads(line) for line in result.stdout.splitlines()]


def main(binary):
    messages = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2024-11-05", "capabilities": {},
            "clientInfo": {"name": "ci", "version": "1.0"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "ping"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
    ]
    calls = [
        ("h0_sha256", {"input": "H0"}),
        ("h0_base64", {"input": "H0!"}),
        ("h0_merkle_root", {"source": '>+1\n0 a\\b"Hi\\n" :wr\ta\n'}),
        ("h0_cabi_layout", {"fields": "1,4,8,8"}),
    ]
    for index, (name, arguments) in enumerate(calls, 4):
        messages.append({"jsonrpc": "2.0", "id": index, "method": "tools/call",
                         "params": {"name": name, "arguments": arguments}})
    messages.extend([
        {"jsonrpc": "2.0", "id": 8, "method": "unknown_method"},
        {"jsonrpc": "2.0", "id": 9, "method": "tools/call",
         "params": {"name": "no_such_tool", "arguments": {}}},
    ])
    responses = session(binary, messages)
    assert len(responses) == 9, "notifications must be silent"
    assert [response["id"] for response in responses] == list(range(1, 10))
    assert all(response["jsonrpc"] == "2.0" for response in responses)
    assert responses[0]["result"]["serverInfo"]["name"] == "h0-mcp"
    assert responses[1]["result"] == {}
    tools = responses[2]["result"]["tools"]
    assert len(tools) == len(calls)
    assert {tool["name"] for tool in tools} == {name for name, _ in calls}
    assert responses[3]["result"]["content"][0]["text"] == hashlib.sha256(b"H0").hexdigest()
    assert responses[4]["result"]["content"][0]["text"] == "SDAh"
    merkle = responses[5]["result"]["content"][0]["text"]
    assert merkle.startswith("root ") and "sections=1" in merkle
    assert responses[6]["result"]["content"][0]["text"] == "size=24 offsets=[0,4,8,16]"
    assert responses[7]["error"]["code"] == -32601
    assert responses[8]["error"]["code"] == -32602
    print("ALL 9 MCP JSON-RPC 2.0 PROTOCOL TESTS PASSED!")

    responses = session(binary, [
        {"jsonrpc": "2.0", "id": {"bad": 1}, "method": "ping"},
        {"jsonrpc": "2.0", "id": 1, "method": "ping", "pad": "A" * 70000},
        {"jsonrpc": "2.0", "id": "ok", "method": "ping"},
    ])
    assert len(responses) == 3
    assert responses[0]["error"]["code"] == -32600
    assert responses[1]["error"]["code"] == -32600
    assert responses[2]["id"] == "ok" and responses[2]["result"] == {}
    print("ALL MCP FRAME & ID VALIDATION TESTS PASSED!")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "./h0-mcp")
