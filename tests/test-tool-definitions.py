"""Check current source-build metadata; historical releases use test-protocol.py."""
import argparse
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


def check_base64_decode(binary):
    """Strict text decoding, full encoder-cap round trips, and same-session recovery."""
    import base64
    texts = ["", "f", "fo", "foo", "H0!", "line1\nline2\r\t", 'quote" slash\\',
             "한글🙂", "\ufeffBOM", "\0", "\x00\x01\x02\b\f\n\r\t\x1f",
             "A" * 16384, "😀" * 4096]
    messages, expected = [], []
    valid_count = error_count = 0
    def call(tool, args, value=None, error=None):
        nonlocal valid_count, error_count
        identifier = 6000 + len(messages)
        messages.append({"jsonrpc":"2.0", "id":identifier, "method":"tools/call",
                         "params":{"name":tool, "arguments":args}})
        expected.append((identifier, value, error))
        if error is None: valid_count += 1
        else: error_count += 1
        messages.append({"jsonrpc":"2.0", "id":identifier+1, "method":"ping"})
        expected.append((identifier+1, None, None))
    for text in texts:
        encoded = base64.b64encode(text.encode("utf-8")).decode("ascii")
        assert len(encoded) <= 21848 and base64.b64decode(encoded, validate=True).decode("utf-8") == text
        call("h0_base64", {"input":text}, encoded)
        call("h0_base64_decode", {"input":encoded}, text)
    # Encoding this raw text would exceed the unchanged 64 KiB JSON input frame.
    # Its compact Base64 input still fits and exercises the larger decode response.
    call("h0_base64_decode", {"input":base64.b64encode(b"\0" * 16384).decode("ascii")}, "\0" * 16384)
    invalid_base64 = ["A", "AA", "AAA", "Zg", "Zg=", "Zg===", "=Zg=", "Z=g=",
                      "Zm9v=", "Zm9v====", "Zh==", "Zm9=", "====", "A===",
                      "Zg==\n", " Zg==", "Zg== ", "Z g==", "Zg==\t", "Zg==\0",
                      "_w==", "-w==", "éA==", "💡", "AAAA===="]
    for text in invalid_base64:
        try:
            decoded = base64.b64decode(text.encode("utf-8"), validate=True)
            assert base64.b64encode(decoded).decode("ascii") != text, text
        except ValueError:
            pass
        call("h0_base64_decode", {"input":text}, error="Expected canonical standard Base64")
    invalid_utf8 = [b"\xff", b"\x80", b"\xc0\x80", b"\xe0\x80\x80", b"\xed\xa0\x80",
                    b"\xf4\x90\x80\x80", b"\xf0\x80\x80\x80", b"\xe2\x82", b"a\xffb"]
    for raw in invalid_utf8:
        try:raw.decode("utf-8")
        except UnicodeDecodeError:pass
        else:raise AssertionError("Invalid UTF-8 fixture is actually valid")
        call("h0_base64_decode", {"input":base64.b64encode(raw).decode("ascii")}, error="Decoded bytes must be valid UTF-8")
    for value in [{}, {"input":None}, {"input":23}, {"input":True}, {"input":[]}, {"input":{}}]:
        call("h0_base64_decode", value, error="Missing input" if not value else "Expected input string")
    call("h0_base64_decode", {"input":"A" * 21849}, error="Input exceeds 21848 UTF-8 bytes")
    call("h0_base64_decode", {"input":"😀" * 5463}, error="Input exceeds 21848 UTF-8 bytes")
    for raw in [b"A" * 16385, b"A" * 16386]:
        encoded = base64.b64encode(raw).decode("ascii")
        assert len(encoded) == 21848
        call("h0_base64_decode", {"input":encoded}, error="Decoded input exceeds 16384 bytes")
    responses = utf8_session(binary, messages)
    assert len(responses) == len(expected)
    for response, (identifier, value, error) in zip(responses, expected):
        assert response["id"] == identifier
        if error is not None:
            assert response.get("error") == {"code":-32602,"message":error} and "result" not in response, response
        elif value is None:
            assert response.get("result") == {} and "error" not in response, response
        else:
            assert "error" not in response
            assert response["result"]["content"] == [{"type":"text","text":value}], (identifier, len(value), repr(value[:80]), repr(response["result"]["content"])[:500])
    assert valid_count == 27 and error_count == 44 and len(responses) == 142
    exact_messages = []
    for index, name in enumerate(["h0_base64_extra", "h0_base64_decode_extra", "h0_base64_decod"]):
        exact_messages.extend([
            {"jsonrpc":"2.0", "id":8000+2*index, "method":"tools/call", "params":{"name":name, "arguments":{"input":"Zg=="}}},
            {"jsonrpc":"2.0", "id":8001+2*index, "method":"ping"}])
    exact_responses = utf8_session(binary, exact_messages)
    assert len(exact_responses) == 6
    for index, response in enumerate(exact_responses):
        assert response["id"] == 8000+index
        if index % 2 == 0:
            assert response.get("error") == {"code":-32602,"message":"Unknown tool"} and "result" not in response
        else:
            assert response.get("result") == {} and "error" not in response
    print("ALL 3 EXACT TOOL-NAME REJECTIONS AND 3 RECOVERY PINGS PASSED!")
    print("ALL 26 BASE64 ROUND-TRIP REFERENCES, 1 LARGE DECODE RESPONSE, 44 DECODE REJECTIONS AND 71 RECOVERY PINGS PASSED!")




def main(binary, expected_version="0.1.11"):
    responses = session(binary, [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2024-11-05", "capabilities": {},
            "clientInfo": {"name": "source-definition-test", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
    ])
    assert len(responses) == 2 and responses[1]["id"] == 2
    assert responses[0]["result"]["serverInfo"]["version"] == expected_version
    print(f"EXPECTED SERVER VERSION {expected_version} VERIFIED!")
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
    if tuple(map(int, expected_version.split("."))) >= (0, 1, 11):
        decoder = next(t for t in tools if t["name"] == "h0_base64_decode")
        assert "canonical" in decoder["description"] and "UTF-8" in decoder["description"]
        assert decoder["inputSchema"]["required"] == ["input"]
        assert "21848" in decoder["inputSchema"]["properties"]["input"]["description"]
        check_base64_decode(binary)
    check_cabi_field_limits(binary)
    check_cabi_width_syntax(binary)
    check_jsonrpc_envelopes(binary)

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
    parser = argparse.ArgumentParser()
    parser.add_argument("binary", nargs="?", default="./h0-mcp")
    parser.add_argument("--expected-version", choices=("0.1.7", "0.1.8", "0.1.9", "0.1.10", "0.1.11"), default="0.1.11")
    options = parser.parse_args()
    main(options.binary, options.expected_version)
