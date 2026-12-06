"""Source-native request-ID regression; historical container protocol tests stay separate."""
import json
from pathlib import Path
import subprocess
import sys


if not __debug__:
    raise RuntimeError("Request-ID regression requires assertions")


def check_long_id_frames(binary):
    """Echo complete raw ID tokens, preserve bounds, and recover in one process."""
    frames, checks = [], []

    def add(identifier, method="ping", params=None, outcome="ping"):
        # identifier is already a JSON token: retain its exact original spelling.
        token = identifier.encode("utf-8")
        message = b'{"jsonrpc":"2.0","id":' + token
        message += b',"method":' + json.dumps(method).encode("utf-8")
        if params is not None:
            message += b',"params":' + json.dumps(params).encode("utf-8")
        message += b"}"
        assert len(message) <= 65536
        assert json.loads(message)["id"] == json.loads(token)
        frames.append(message)
        checks.append((token, outcome))

    def correlation_id(index):
        value = "12345678-1234-1234-1234-123456789abc|abcdef01-2345-6789-abcd-" + f"{index:012x}"
        token = json.dumps(value)
        assert len(value) == 73 and len(token.encode()) == 75
        return token

    add(correlation_id(1), "initialize", {"protocolVersion": "2024-11-05", "capabilities": {},
                               "clientInfo": {"name": "long-id-ci", "version": "1"}}, "initialize")
    for size in (62, 63):
        identifier = json.dumps("A" * size)
        assert len(identifier.encode()) == size + 2
        add(identifier)
    add(correlation_id(2))
    add(r'"quote\" slash\\ unicode\uD55C\uAE00\ud83d\ude00"')
    add(json.dumps('quote" slash\\ 한글😀', ensure_ascii=False))
    add('""')
    add("0")
    add(correlation_id(3), "tools/list", outcome="tools")
    add(correlation_id(4), "unknown_method", outcome="method_error")
    add(correlation_id(5), "tools/call", {"name": "no_such_tool", "arguments": {}}, "tool_error")
    # The ID itself occupies almost the entire inclusive frame, without padding.
    empty = b'{"jsonrpc":"2.0","id":"","method":"ping"}'
    add(json.dumps("N" * (65536 - len(empty))))
    assert len(frames[-1]) == 65536 and len(checks[-1][0]) > 65000
    # One byte beyond the existing frame limit must reject without echoing its ID.
    frames.append(frames[-1][:-1] + b" " + frames[-1][-1:])
    assert len(frames[-1]) == 65537 and json.loads(frames[-1])["method"] == "ping"
    checks.append((b"null", "frame_error"))
    add('"recovered"')
    accepted_ids = [json.loads(token) for token, outcome in checks if outcome != "frame_error"]
    assert len(accepted_ids) == len(set(accepted_ids)), "Accepted request IDs must be unique"
    result = subprocess.run([str(Path(binary).resolve())], input=b"\n".join(frames) + b"\n",
                            capture_output=True, timeout=20, check=True,
                            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    assert not result.stderr, result.stderr
    lines = result.stdout.splitlines()
    assert len(lines) == len(checks), (len(lines), len(checks))
    server_version = None
    for line, (token, outcome) in zip(lines, checks):
        assert line.startswith(b'{"jsonrpc":"2.0","id":' + token + b","), line[:200]
        response = json.loads(line)
        assert response["jsonrpc"] == "2.0" and response["id"] == json.loads(token)
        if outcome == "ping":
            assert response == {"jsonrpc": "2.0", "id": json.loads(token), "result": {}}, response
        elif outcome == "initialize":
            assert response["result"]["serverInfo"]["name"] == "h0-mcp", response
            server_version = tuple(map(int, response["result"]["serverInfo"]["version"].split(".")))
        elif outcome == "tools":
            assert server_version is not None
            expected_names = {"h0_sha256", "h0_base64", "h0_merkle_root", "h0_cabi_layout"}
            if server_version >= (0, 1, 11): expected_names.add("h0_base64_decode")
            tools = response["result"]["tools"]
            assert len(tools) == len(expected_names) and {tool["name"] for tool in tools} == expected_names, response
        else:
            code = {"method_error": -32601, "tool_error": -32602, "frame_error": -32600}[outcome]
            assert type(response["error"]["code"]) is int and response["error"]["code"] == code, response
    print("ALL LONG JSON-RPC ID ECHO, 64/65-BYTE BOUNDARY, 64-KIB FRAME AND RECOVERY TESTS PASSED!")


if __name__ == "__main__":
    check_long_id_frames(sys.argv[1] if len(sys.argv) > 1 else "./h0-mcp")
