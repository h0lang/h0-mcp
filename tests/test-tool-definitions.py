"""Check current source-build metadata; historical releases use test-protocol.py."""
import runpy
import sys
import json
import subprocess
import hashlib
import ctypes
from pathlib import Path

session = runpy.run_path(str(Path(__file__).with_name("test-protocol.py")))["session"]


def utf8_session(binary, messages):
    payload = "\n".join(json.dumps(message, ensure_ascii=False) for message in messages) + "\n"
    result = subprocess.run([str(Path(binary).resolve())], input=payload.encode("utf-8"),
                            capture_output=True, timeout=20, check=True,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert not result.stderr, result.stderr
    return [json.loads(line) for line in result.stdout.splitlines()]


def check_cabi_field_limits(binary):
    """Compare accepted layouts with the host C ABI and reject capacity overflow."""
    messages = [{"jsonrpc": "2.0", "id": 700, "method": "initialize", "params": {
        "protocolVersion": "2024-11-05", "capabilities": {},
        "clientInfo": {"name": "cabi-capacity-test", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"}]
    expected = [(700, None, "initialize")]
    types = {1: ctypes.c_uint8, 2: ctypes.c_uint16, 4: ctypes.c_uint32, 8: ctypes.c_uint64}
    positive = [[1], [1] * 64, [8] * 64, [1] * 63 + [8], [1, 2, 4, 8] * 16]
    cases = []
    for widths in positive:
        structure = type("CabiReference", (ctypes.Structure,), {
            "_fields_": [(f"field_{index}", types[width]) for index, width in enumerate(widths)]})
        offsets = [getattr(structure, f"field_{index}").offset for index in range(len(widths))]
        value = f"size={ctypes.sizeof(structure)} offsets=[" + ",".join(map(str, offsets)) + "]"
        cases.append((widths, value, "result"))
    for widths in [[1] * 65, [8] * 64 + [1], [1] * 128]:
        cases.append((widths, "Too many fields (maximum 64)", "error"))
    cases.append(([1] * 129, "Fields exceeds 256 UTF-8 bytes", "error"))
    identifier = 701
    for widths, value, kind in cases:
        messages.append({"jsonrpc": "2.0", "id": identifier, "method": "tools/call",
                         "params": {"name": "h0_cabi_layout", "arguments": {"fields": ",".join(map(str, widths))}}})
        expected.append((identifier, value, kind))
        messages.append({"jsonrpc": "2.0", "id": identifier + 1, "method": "ping"})
        expected.append((identifier + 1, None, "ping"))
        identifier += 2
    responses = utf8_session(binary, messages)
    assert len(responses) == len(expected) == 19
    for response, (identifier, value, kind) in zip(responses, expected):
        assert response["id"] == identifier, response
        if kind == "initialize":
            assert "serverInfo" in response["result"], response
        elif kind == "ping":
            assert response.get("result") == {} and "error" not in response, response
        elif kind == "error":
            assert response.get("error") == {"code": -32602, "message": value}, response
        else:
            assert "error" not in response, response
            assert response["result"]["content"] == [{"type": "text", "text": value}], response
    print("ALL 5 C ABI REFERENCES, 4 CAPACITY REJECTIONS AND 9 RECOVERY PINGS PASSED!")



def check_jsonrpc_envelopes(binary):
    """Reject invalid envelopes without executing methods; preserve notification silence."""
    cases = []
    missing = object()
    for value in [missing, None, "1.0", "2.1", "", 2, True, False, [], {}]:
        for has_id in [False, True]:
            obj = {"method": "ping"}
            if has_id:
                obj["id"] = 800 + len(cases)
            if value is not missing:
                obj["jsonrpc"] = value
            cases.append((obj, obj.get("id"), "error"))
    for method in [missing, None, 5, True, [], {}]:
        for has_id in [False, True]:
            obj = {"jsonrpc": "2.0"}
            if has_id:
                obj["id"] = 800 + len(cases)
            if method is not missing:
                obj["method"] = method
            cases.append((obj, obj.get("id"), "error"))
    for obj in [None, 7, True, "ping"]:
        cases.append((obj, None, "error"))
    cases.append(({"jsonrpc":"2.0", "method":"notifications/initialized"}, None, "silent"))
    cases.append(({"jsonrpc":"2.0", "method":"unknown-notification"}, None, "silent"))
    cases.append(({"jsonrpc":"2.0", "id":"quoted\"id", "method":"ping"}, "quoted\"id", "ping"))
    cases.append(({"jsonrpc":"2.0", "id":0, "method":"ping", "ignored":{"jsonrpc":"1.0","method":5}}, 0, "ping"))
    messages, expected = [], []
    for i, (obj, identifier, kind) in enumerate(cases):
        messages.append(obj)
        if kind != "silent":
            expected.append((identifier, kind))
        messages.append({"jsonrpc":"2.0", "id":1800+i, "method":"ping"})
        expected.append((1800+i,"ping"))
    responses = utf8_session(binary, messages)
    assert len(responses) == len(expected), (len(responses),len(expected))
    for response, (identifier, kind) in zip(responses, expected):
        assert response["id"] == identifier, response
        if kind == "error":
            assert response.get("error") == {"code":-32600,"message":"Invalid Request"} and "result" not in response, response
        else:
            assert response.get("result") == {} and "error" not in response, response
    # Escaped keys and version values are decoded before comparison.
    payload = r'{"jsonr\u0070c":"2\u002e0","id":1900,"m\u0065thod":"ping"}' + "\n"
    result = subprocess.run([str(Path(binary).resolve())],input=payload.encode(),capture_output=True,timeout=10,check=True)
    assert not result.stderr and json.loads(result.stdout) == {"jsonrpc":"2.0","id":1900,"result":{}}, result.stdout
    print("ALL 36 INVALID ENVELOPES, 5 VALID ENVELOPES AND 40 RECOVERY PINGS PASSED!")



def check_cabi_width_syntax(binary):
    """Reject unsupported widths and malformed lists; compare valid layouts to ctypes."""
    invalid = ["", "16", "32", "64", "128", "abc1", "1,,4", ",1", "1,",
               "1 4", "1\n4", "1,0,4", "-1", "1.2", "3", "0", "1,16,8",
               "1;4", "1\x004", "１,4", "1,４", "1,4x", " " * 256,
               "1" + "😀" * 63 + "   ", "1,  ", "  ,1", "\v1", "1\f"]
    valid = [[1], [2], [4], [8], [1,4,8,8], [8,1,2,4], [2,1,8,4,1]]
    formatted = [(" 1 , 4,8 , 8 ", [1,4,8,8]), ("1\t,\n2,\r4", [1,2,4]),
                 ("1" + " " * 255, [1]), (" " * 255 + "8", [8])]
    messages, expected = [], []
    c_types = {1:ctypes.c_uint8, 2:ctypes.c_uint16, 4:ctypes.c_uint32, 8:ctypes.c_uint64}
    for value in invalid:
        ident = 2200 + len(messages)
        messages.append({"jsonrpc":"2.0", "id":ident, "method":"tools/call",
                         "params":{"name":"h0_cabi_layout", "arguments":{"fields":value}}})
        expected.append((ident, None))
        messages.append({"jsonrpc":"2.0", "id":ident+1, "method":"ping"})
        expected.append((ident+1, "ping"))
    for field_text, widths in [( ",".join(map(str, w)), w) for w in valid] + formatted:
        structure = type("WidthSyntaxReference", (ctypes.Structure,), {
            "_fields_": [(f"f{i}",c_types[w]) for i,w in enumerate(widths)]})
        offsets = [getattr(structure, f"f{i}").offset for i in range(len(widths))]
        value = f"size={ctypes.sizeof(structure)} offsets=[" + ",".join(map(str,offsets)) + "]"
        ident = 2200 + len(messages)
        messages.append({"jsonrpc":"2.0", "id":ident, "method":"tools/call",
                         "params":{"name":"h0_cabi_layout", "arguments":{"fields":field_text}}})
        expected.append((ident, value))
        messages.append({"jsonrpc":"2.0", "id":ident+1, "method":"ping"})
        expected.append((ident+1, "ping"))
    responses = utf8_session(binary, messages)
    assert len(responses) == len(expected) == 78
    for response,(ident,value) in zip(responses,expected):
        assert response["id"] == ident, response
        if value is None:
            assert response.get("error") == {"code":-32602,"message":"Expected widths 1,2,4,8"}, response
            assert "result" not in response, response
        elif value == "ping":
            assert response.get("result") == {} and "error" not in response, response
        else:
            assert response.get("result",{}).get("content") == [{"type":"text","text":value}], response
            assert "error" not in response, response
    print("ALL 28 INVALID WIDTH LISTS, 11 C ABI REFERENCES AND 39 RECOVERY PINGS PASSED!")


def check_token_rich_frames(binary):
    """Valid token-rich JSON through the inclusive frame limit must recover."""
    frames, expected = [], []
    for index, count in enumerate([1100, 21000, 32000]):
        identifier = 4000 + index * 2
        message = {"jsonrpc": "2.0", "id": identifier, "method": "ping",
                   "ignored": [0] * count}
        if count == 32000:
            frame = json.dumps(message, separators=(",", ":")).encode("utf-8")
            assert len(frame) < 65536, len(frame)
            frame += b" " * (65536 - len(frame))
            assert len(frame) == 65536
        else:
            frame = json.dumps(message, ensure_ascii=False).encode("utf-8")
            assert len(frame) < 65536, len(frame)
            if count == 21000:
                assert len(frame) >= 60000, len(frame)
        assert json.loads(frame) == message, "Serialized frame is not the intended valid JSON"
        frames.extend([frame, json.dumps({"jsonrpc": "2.0", "id": identifier + 1,
                                         "method": "ping"}).encode("utf-8")])
        expected.extend([identifier, identifier + 1])
    result = subprocess.run([str(Path(binary).resolve())], input=b"\n".join(frames) + b"\n",
                            capture_output=True, timeout=20, check=True,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert not result.stderr, result.stderr
    responses = [json.loads(line) for line in result.stdout.splitlines()]
    assert responses == [{"jsonrpc": "2.0", "id": identifier, "result": {}}
                         for identifier in expected], responses
    print("ALL 3 TOKEN-RICH VALID FRAMES AND 3 RECOVERY PINGS PASSED!")


def main(binary):
    responses = session(binary, [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2024-11-05", "capabilities": {},
            "clientInfo": {"name": "source-definition-test", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    ])
    assert len(responses) == 2 and responses[1]["id"] == 2
    assert responses[0]["result"]["serverInfo"]["version"] == "0.1.5"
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
    cabi = next(tool for tool in tools if tool["name"] == "h0_cabi_layout")
    fields = cabi["inputSchema"]["properties"]["fields"]
    assert fields["type"] == "string" and "64" in fields["description"] and "256" in fields["description"]
    assert "UTF-8" in fields["description"] and fields["examples"] == ["1,4,8,8", "8"]
    assert "Space, tab, line feed and carriage return" in fields["description"]
    check_cabi_field_limits(binary)
    check_cabi_width_syntax(binary)
    check_jsonrpc_envelopes(binary)
    check_token_rich_frames(binary)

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
    for value in ["1" + " " * 255, " " * 255 + "8"]:
        assert len(value.encode("utf-8")) == 256
        calls.append(("h0_cabi_layout", {"fields": value}, "size=" + ("1" if value.startswith("1") else "8") + " offsets=[0]"))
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
