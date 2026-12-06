"""Exercise common stdio behavior and version-scoped contracts on both OSes."""
import base64
import hashlib
import json
import re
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
        expected.extend([{"jsonrpc": "2.0", "id": value, "result": {}}
                         for value in (identifier, identifier + 1)])
    # Tiny documents stress minimum allocation; truncated documents must recover.
    for index, frame in enumerate((b"0", b"{}", b"[]", b"{", b"[", b'"', b"-", b"true")):
        identifier = 4100 + index
        valid = frame in (b"0", b"{}", b"[]", b"true")
        code = -32600 if valid else -32700
        message = "Invalid Request" if valid else "Parse error"
        frames.extend([frame, json.dumps({"jsonrpc": "2.0", "id": identifier,
                                         "method": "ping"}).encode("utf-8")])
        expected.extend([{"jsonrpc": "2.0", "id": None,
                          "error": {"code": code, "message": message}},
                         {"jsonrpc": "2.0", "id": identifier, "result": {}}])
    result = subprocess.run([str(Path(binary).resolve())], input=b"\n".join(frames) + b"\n",
                            capture_output=True, timeout=20, check=True,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert not result.stderr, result.stderr
    responses = [json.loads(line) for line in result.stdout.splitlines()]
    assert len(frames) == len(expected) == 22
    assert responses == expected, responses
    print("ALL 3 TOKEN-RICH FRAMES, 8 TINY DOCUMENTS AND 11 RECOVERY PINGS PASSED!")


def check_argument_text_encodings(binary):
    """Decoded UTF-8 tool inputs must not depend on their JSON spelling."""
    if not __debug__:
        raise RuntimeError("Argument-text regression requires assertions")
    frames, expected = [], []
    identifier = 6000
    values = ["", "a\0b\n\t\r", "\x01\b\f\x1f", "\uD55c\uAE00\U0001f642",
              'quote" backslash\\ literal\\n\\u0041']
    for value in values:
        encoded = value.encode("utf-8")
        for ascii_only in (True, False):
            for tool in ("h0_sha256", "h0_base64"):
                message = {"jsonrpc": "2.0", "id": identifier, "method": "tools/call",
                           "params": {"name": tool, "arguments": {"input": value}}}
                frame = json.dumps(message, ensure_ascii=ascii_only,
                                   separators=(",", ":")).encode("utf-8")
                assert json.loads(frame) == message
                frames.append(frame)
                text = (hashlib.sha256(encoded).hexdigest() if tool == "h0_sha256"
                        else base64.b64encode(encoded).decode("ascii"))
                expected.append({"jsonrpc": "2.0", "id": identifier,
                                 "result": {"content": [{"type": "text", "text": text}]}})
                identifier += 1
            frames.append(json.dumps({"jsonrpc": "2.0", "id": identifier,
                                      "method": "ping"}).encode("utf-8"))
            expected.append({"jsonrpc": "2.0", "id": identifier, "result": {}})
            identifier += 1
    # The input and arguments names have equivalent Unicode-escaped spellings.
    for value in ("", "\0\n\uD55c\uAE00\U0001f642"):
        encoded = value.encode("utf-8")
        for tool in ("h0_sha256", "h0_base64"):
            message = {"jsonrpc": "2.0", "id": identifier, "method": "tools/call",
                       "params": {"name": tool, "arguments": {"input": value}}}
            frame = json.dumps(message, ensure_ascii=True, separators=(",", ":"))
            frame = frame.replace('"arguments":', '"argumen\\u0074s":')
            frame = frame.replace('"input":', '"inpu\\u0074":').encode("utf-8")
            assert json.loads(frame) == message
            frames.append(frame)
            text = (hashlib.sha256(encoded).hexdigest() if tool == "h0_sha256"
                    else base64.b64encode(encoded).decode("ascii"))
            expected.append({"jsonrpc": "2.0", "id": identifier,
                             "result": {"content": [{"type": "text", "text": text}]}})
            identifier += 1
            frames.append(json.dumps({"jsonrpc": "2.0", "id": identifier,
                                      "method": "ping"}).encode("utf-8"))
            expected.append({"jsonrpc": "2.0", "id": identifier, "result": {}})
            identifier += 1
    assert len(expected) == 38 and len({value["id"] for value in expected}) == 38
    assert all(len(frame) < 65536 for frame in frames)
    result = subprocess.run([str(Path(binary).resolve())], input=b"\n".join(frames) + b"\n",
                            capture_output=True, timeout=20, check=True,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert not result.stderr, result.stderr
    responses = [json.loads(line) for line in result.stdout.splitlines()]
    assert responses == expected, responses
    print("ALL 24 ARGUMENT-TEXT REFERENCES AND 14 RECOVERY PINGS PASSED!")


def check_wire_unicode(binary):
    """Reject malformed Unicode on the wire and preserve valid scalar boundaries."""
    frames, expected = [], []
    malformed = [
        b"\xc0\xaf", b"\xe0\x80\xaf", b"\xf0\x80\x80\xaf",  # overlong
        b"\xed\xa0\x80", b"\xf4\x90\x80\x80",  # surrogate / above U+10FFFF
        b"\xff", b"\x80", b"\xe2\x82", b"\xe2\x28\xa1",
        b"\\ud800", b"\\udc00", b"\\ud800\\u0061",  # unpaired escapes
    ]
    for value in malformed:
        for field in ("input", "id", "pad"):
            if field == "input":
                frame = (b'{"jsonrpc":"2.0","id":1,"method":"tools/call",'
                         b'"params":{"name":"h0_base64","arguments":{"input":"'
                         + value + b'"}}}')
            elif field == "id":
                frame = b'{"jsonrpc":"2.0","id":"' + value + b'","method":"ping"}'
            else:
                frame = b'{"jsonrpc":"2.0","id":1,"method":"ping","pad":"' + value + b'"}'
            frames.append(frame)
            expected.append({"jsonrpc": "2.0", "id": None,
                             "error": {"code": -32700, "message": "Parse error"}})
            identifier = 9000 + len(expected)
            frames.append(json.dumps({"jsonrpc": "2.0", "id": identifier,
                                      "method": "ping"}).encode("utf-8"))
            expected.append({"jsonrpc": "2.0", "id": identifier, "result": {}})
    assert len(expected) == 72
    # Boundaries on both sides of UTF-8 width changes and the surrogate gap.
    # Expected tool outputs come from Python's independent UTF-8/SHA/Base64 libraries.
    for scalar in (0, 0x7f, 0x80, 0x7ff, 0x800, 0xd7ff, 0xe000, 0xffff, 0x10000, 0x10ffff):
        value = chr(scalar)
        encoded = value.encode("utf-8")
        for ascii_only in (False, True):
            for tool in ("h0_sha256", "h0_base64"):
                identifier = 9000 + len(expected)
                message = {"jsonrpc": "2.0", "id": identifier, "method": "tools/call",
                           "params": {"name": tool, "arguments": {"input": value}}}
                frame = json.dumps(message, ensure_ascii=ascii_only).encode("utf-8")
                assert json.loads(frame) == message
                frames.append(frame)
                output = (hashlib.sha256(encoded).hexdigest() if tool == "h0_sha256"
                          else base64.b64encode(encoded).decode("ascii"))
                expected.append({"jsonrpc": "2.0", "id": identifier,
                                 "result": {"content": [{"type": "text", "text": output}]}})
    result = subprocess.run([str(Path(binary).resolve())], input=b"\n".join(frames) + b"\n",
                            capture_output=True, timeout=20, check=True,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert not result.stderr, result.stderr
    responses = [json.loads(line) for line in result.stdout.splitlines()]
    assert len(frames) == len(expected) == 112
    assert responses == expected, responses
    print("ALL 36 INVALID-UNICODE FRAMES, 36 RECOVERY PINGS AND 40 UTF-8 REFERENCES PASSED!")


def check_parameter_structures(binary):
    """Non-object MCP params are invalid requests; each rejection must recover."""
    messages, expected = [], []
    identifier = 7000
    for method in ("initialize", "ping", "tools/list", "tools/call", "unknown_method"):
        for value in (None, False, True, 0, -1, 1.5, "text", []):
            messages.append({"jsonrpc": "2.0", "id": identifier,
                             "method": method, "params": value})
            expected.append({"jsonrpc": "2.0", "id": identifier,
                             "error": {"code": -32600, "message": "Invalid Request"}})
            identifier += 1
            messages.append({"jsonrpc": "2.0", "id": identifier, "method": "ping"})
            expected.append({"jsonrpc": "2.0", "id": identifier, "result": {}})
            identifier += 1
    # These are MCP envelope controls, not complete method-schema checks.
    for parameters in ({}, {"_meta": {}}):
        messages.append({"jsonrpc": "2.0", "id": identifier,
                         "method": "ping", "params": parameters})
        expected.append({"jsonrpc": "2.0", "id": identifier, "result": {}})
        identifier += 1
    messages.append({"jsonrpc": "2.0", "method": "notifications/initialized",
                     "params": {}})
    messages.append({"jsonrpc": "2.0", "id": identifier, "method": "ping"})
    expected.append({"jsonrpc": "2.0", "id": identifier, "result": {}})
    identifier += 1
    # A malformed envelope without an id follows existing invalid-request handling.
    messages.append({"jsonrpc": "2.0", "method": "ping", "params": False})
    expected.append({"jsonrpc": "2.0", "id": None,
                     "error": {"code": -32600, "message": "Invalid Request"}})
    messages.append({"jsonrpc": "2.0", "id": identifier, "method": "ping"})
    expected.append({"jsonrpc": "2.0", "id": identifier, "result": {}})
    assert len(messages) == 86 and len(expected) == 85
    responses = session(binary, messages)
    assert responses == expected, responses
    print("ALL 41 NON-OBJECT-PARAM REJECTIONS, 41 RECOVERY PINGS AND 3 ENVELOPE CONTROLS PASSED!")


def check_method_names(binary):
    # Strings beyond the dispatch buffer remain valid method names.
    methods = [("", False), ("x" * 63, False), ("x" * 64, False),
               ("ping" + "x" * 61, False), ("x" * 4096, False),
               ("한" * 22, False), ("x" * 65, True), ("x" * 60000, False)]
    frames, expected = [], []
    identifier = 6000

    def encode(message, escaped=False):
        frame = json.dumps(message, ensure_ascii=True, separators=(",", ":"))
        if escaped:
            literal = json.dumps(message["method"])
            frame = frame.replace('"method":' + literal,
                                  '"method":"' + "\\u0078" * 65 + '"')
        assert json.loads(frame) == message
        raw = frame.encode("utf-8")
        assert len(raw) <= 65536
        return raw

    def recover():
        nonlocal identifier
        frames.append(encode({"jsonrpc": "2.0", "id": identifier, "method": "ping"}))
        expected.append({"jsonrpc": "2.0", "id": identifier, "result": {}})
        identifier += 1

    for method, escaped in methods:
        for mode in ("request", "notification", "invalid_params"):
            message = {"jsonrpc": "2.0", "method": method}
            if mode != "notification":
                message["id"] = identifier
            if mode == "invalid_params":
                message["params"] = []
            frames.append(encode(message, escaped))
            if mode != "notification":
                code, text = (-32601, "Method not found") if mode == "request" else (-32600, "Invalid Request")
                expected.append({"jsonrpc": "2.0", "id": identifier,
                                 "error": {"code": code, "message": text}})
            identifier += 1
            recover()
    for method in (None, False, 65):
        frames.append(encode({"jsonrpc": "2.0", "id": identifier, "method": method}))
        expected.append({"jsonrpc": "2.0", "id": identifier,
                         "error": {"code": -32600, "message": "Invalid Request"}})
        identifier += 1
        recover()
    frames.append(b'{"jsonrpc":"2.0","id":9999,"method":"' + b"x" * 65)
    expected.append({"jsonrpc": "2.0", "id": None,
                     "error": {"code": -32700, "message": "Parse error"}})
    recover()
    assert len(frames) == 56 and len(expected) == 48
    result = subprocess.run([str(Path(binary).resolve())], input=b"\n".join(frames) + b"\n",
                            capture_output=True, timeout=20, check=True,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert not result.stderr, result.stderr
    actual = [json.loads(line) for line in result.stdout.splitlines()]
    assert actual == expected, (actual, expected)
    print("ALL 8 UNKNOWN-METHOD CASES, 8 SILENT NOTIFICATIONS, 12 INVALID CONTROLS AND 28 RECOVERY PINGS PASSED!")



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
    version = responses[0]["result"]["serverInfo"]["version"]
    assert isinstance(version, str) and re.fullmatch(r"(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)", version), version
    server_version = tuple(map(int, version.split(".")))
    assert responses[1]["result"] == {}
    tools = responses[2]["result"]["tools"]
    expected_names = {name for name, _ in calls}
    if server_version >= (0, 1, 11): expected_names.add("h0_base64_decode")
    assert len(tools) == len(expected_names)
    assert {tool["name"] for tool in tools} == expected_names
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

    # Padding, standard alphabet, exact newline bytes and decoded byte limits.
    # The parameter limit counts UTF-8 bytes rather than Unicode characters.
    values = ["", "f", "fo", "foo", "foob", "fooba", "foobar",
              "line1\nline2\n", "한글😀\n", "😀", "𐿿", "A" * 16384, "😀" * 4096]
    messages = [{"jsonrpc": "2.0", "id": index, "method": "tools/call",
                 "params": {"name": "h0_base64", "arguments": {"input": value}}}
                for index, value in enumerate(values, 100)]
    responses = session(binary, messages)
    assert len(responses) == len(values)
    for index, (value, response) in enumerate(zip(values, responses), 100):
        expected = base64.b64encode(value.encode("utf-8")).decode("ascii")
        assert response["id"] == index and "error" not in response
        result = response["result"]
        assert result.get("isError") is not True
        assert result["content"] == [{"type": "text", "text": expected}]
    assert "+" in base64.b64encode("😀".encode()).decode()
    assert "/" in base64.b64encode("𐿿".encode()).decode()
    invalid = [{}, {"input": None}, {"input": 17},
               {"input": "A" * 16385}, {"input": "😀" * 4097}]
    responses = session(binary, [
        {"jsonrpc": "2.0", "id": index, "method": "tools/call",
         "params": {"name": "h0_base64", "arguments": arguments}}
        for index, arguments in enumerate(invalid, 200)])
    assert len(responses) == len(invalid)
    for index, response in enumerate(responses, 200):
        assert response["id"] == index and response["error"]["code"] == -32602
    print("ALL 13 BASE64 REFERENCES AND 5 INPUT REJECTIONS PASSED!")
    if server_version >= (0, 1, 9):
        check_method_names(binary)
    else:
        print("HISTORICAL BASELINE ONLY: long-method classification requires current source >= 0.1.9")
    check_argument_text_encodings(binary)
    check_wire_unicode(binary)
    if server_version >= (0, 1, 8):
        check_parameter_structures(binary)
    else:
        print("HISTORICAL BASELINE ONLY: primitive params rejection requires server >= 0.1.8")
    # Token-rich frame capacity is a new contract from 0.1.6 onward.
    # Historical released containers still run every common assertion above.
    if server_version >= (0, 1, 6):
        check_token_rich_frames(binary)
    else:
        print("HISTORICAL BASELINE ONLY: token-rich frame contract requires server >= 0.1.6")




if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "./h0-mcp")
