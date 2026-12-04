"""Check current source-build metadata; historical releases use test-protocol.py."""
import runpy
import sys
import json
import subprocess
import hashlib
from pathlib import Path

session = runpy.run_path(str(Path(__file__).with_name("test-protocol.py")))["session"]


def utf8_session(binary, messages):
    payload = "\n".join(json.dumps(message, ensure_ascii=False) for message in messages) + "\n"
    result = subprocess.run([str(Path(binary).resolve())], input=payload.encode("utf-8"),
                            capture_output=True, timeout=20, check=True,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert not result.stderr, result.stderr
    return [json.loads(line) for line in result.stdout.splitlines()]


def main(binary):
    responses = session(binary, [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2024-11-05", "capabilities": {},
            "clientInfo": {"name": "source-definition-test", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    ])
    assert len(responses) == 2 and responses[1]["id"] == 2
    assert responses[0]["result"]["serverInfo"]["version"] == "0.1.2"
    tools = responses[1]["result"]["tools"]
    base64_tool = next(tool for tool in tools if tool["name"] == "h0_base64")
    parameter = base64_tool["inputSchema"]["properties"]["input"]
    assert parameter["type"] == "string" and parameter["description"]
    assert "16384" in parameter["description"] and "UTF-8" in parameter["description"]
    assert base64_tool["inputSchema"]["required"] == ["input"]
    assert "+/" in base64_tool["description"] and "padding" in base64_tool["description"]
    assert all(isinstance(value, str) for value in parameter["examples"])
    assert "" in parameter["examples"]
    print("CURRENT BASE64 TOOL DEFINITION CHECKS PASSED!")

    # Source-only: released historical binaries keep their existing error messages.
    # Interleave errors and ping in one process to check recovery and request IDs.
    messages = []
    expected = []
    for tool, parameter, limit in [
        ("h0_sha256", "input", 32768), ("h0_base64", "input", 16384),
        ("h0_merkle_root", "source", 32768), ("h0_cabi_layout", "fields", 256),
    ]:
        cases = [({}, f"Missing {parameter}"),
                 ({parameter: None}, f"Expected {parameter} string"),
                 ({parameter: 17}, f"Expected {parameter} string"),
                 ({parameter: []}, f"Expected {parameter} string"),
                 ({parameter: {}}, f"Expected {parameter} string"),
                 ({parameter: True}, f"Expected {parameter} string"),
                 ({parameter: "A" * (limit + 1)},
                  f"{parameter.capitalize()} exceeds {limit} UTF-8 bytes"),
                 ({parameter: "😀" * (limit // 4 + 1)},
                  f"{parameter.capitalize()} exceeds {limit} UTF-8 bytes")]
        for arguments, message in cases:
            identifier = len(messages) + 300
            messages.append({"jsonrpc": "2.0", "id": identifier, "method": "tools/call",
                             "params": {"name": tool, "arguments": arguments}})
            expected.append((identifier, message))
            messages.append({"jsonrpc": "2.0", "id": identifier + 1, "method": "ping"})
            expected.append((identifier + 1, None))
    responses = utf8_session(binary, messages)
    assert len(responses) == len(expected)
    for response, (identifier, message) in zip(responses, expected):
        assert response["id"] == identifier, response
        if message is None:
            assert response.get("result") == {} and "error" not in response, response
        else:
            assert response["error"] == {"code": -32602, "message": message}, response
    print("ALL 32 ARGUMENT DIAGNOSTICS AND 32 RECOVERY PINGS PASSED!")

    calls = []
    for value in ["A" * 32768, "😀" * 8192]:
        digest = hashlib.sha256(value.encode("utf-8")).hexdigest()
        calls.append(("h0_sha256", {"input": value}, digest))
        section = hashlib.sha256(b"H0SEC\0" + value.encode("utf-8")).digest()
        merkle = hashlib.sha256(b"H0ROOT\0" + section).hexdigest()
        calls.append(("h0_merkle_root", {"source": value}, f"root {merkle} sections=1"))
    for value in ["1" + " " * 255, "1" + "😀" * 63 + "   "]:
        assert len(value.encode("utf-8")) == 256
        calls.append(("h0_cabi_layout", {"fields": value}, "size=1 offsets=[0]"))
    responses = utf8_session(binary, [
        {"jsonrpc": "2.0", "id": index, "method": "tools/call",
         "params": {"name": tool, "arguments": arguments}}
        for index, (tool, arguments, _) in enumerate(calls, 500)])
    assert len(responses) == len(calls)
    for index, (response, (_, _, expected_text)) in enumerate(zip(responses, calls), 500):
        assert response["id"] == index and "error" not in response, response
        assert response["result"]["content"] == [{"type": "text", "text": expected_text}], response
    print("ALL 6 ADDITIONAL EXACT BYTE BOUNDARIES PASSED!")



if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "./h0-mcp")
