"""Standard-library reference for the defined benchmark contract, not a full MCP server."""
import base64
import binascii
import hashlib
import json
import sys

CONTRACT = __H0_BENCH_CONTRACT__
CAPS = CONTRACT["decoded_UTF8_caps"]

class ArgumentError(Exception):
    pass

def argument(arguments, name, tool):
    if not isinstance(arguments, dict) or name not in arguments:
        raise ArgumentError("Missing " + name)
    value = arguments[name]
    if not isinstance(value, str):
        raise ArgumentError("Expected " + name + " string")
    raw = value.encode("utf-8")
    if len(raw) > CAPS[tool]:
        label = {"input": "Input", "source": "Source", "fields": "Fields"}[name]
        raise ArgumentError(f"{label} exceeds {CAPS[tool]} UTF-8 bytes")
    return raw

def merkle(raw):
    root = hashlib.sha256(b"H0ROOT\0")
    count = 0
    for original in raw.split(b"\n"):
        line = original.strip(b" \t\r")
        if not line or line[:1] in (b"#", b">"):
            continue
        root.update(hashlib.sha256(b"H0SEC\0" + line).digest())
        count += 1
    return f"root {root.hexdigest()} sections={count}"

def cabi(raw):
    tokens = raw.decode("utf-8").split(",")
    if any(token.strip(" \t\r\n") not in ("1", "2", "4", "8") for token in tokens):
        raise ArgumentError("Expected widths 1,2,4,8")
    if len(tokens) > 64:
        raise ArgumentError("Too many fields (maximum 64)")
    offset, alignment, offsets = 0, 1, []
    for token in tokens:
        width = int(token.strip(" \t\r\n"))
        alignment = max(alignment, width)
        offset = (offset + width - 1) & -width
        offsets.append(offset)
        offset += width
    size = (offset + alignment - 1) & -alignment
    return "size=" + str(size) + " offsets=[" + ",".join(map(str, offsets)) + "]"

def decode_base64(raw):
    try: decoded = base64.b64decode(raw, validate=True)
    except (ValueError, binascii.Error): raise ArgumentError("Expected canonical standard Base64")
    if base64.b64encode(decoded) != raw: raise ArgumentError("Expected canonical standard Base64")
    if len(decoded) > 16384: raise ArgumentError("Decoded input exceeds 16384 bytes")
    try: return decoded.decode("utf-8")
    except UnicodeDecodeError: raise ArgumentError("Decoded bytes must be valid UTF-8")

def tool_call(params):
    if not isinstance(params, dict):
        raise ArgumentError("Missing params")
    if "name" not in params:
        raise ArgumentError("Missing tool name")
    name = params["name"]
    if not isinstance(name, str):
        raise ArgumentError("Invalid tool name")
    if name not in CAPS:
        raise ArgumentError("Unknown tool")
    key = "source" if name == "h0_merkle_root" else "fields" if name == "h0_cabi_layout" else "input"
    raw = argument(params.get("arguments"), key, name)
    if name == "h0_sha256": text = hashlib.sha256(raw).hexdigest()
    elif name == "h0_base64": text = base64.b64encode(raw).decode("ascii")
    elif name == "h0_base64_decode": text = decode_base64(raw)
    elif name == "h0_merkle_root": text = merkle(raw)
    else: text = cabi(raw)
    return {"content": [{"type": "text", "text": text}]}

def emit(value):
    sys.stdout.buffer.write((json.dumps(value, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
    sys.stdout.buffer.flush()

for raw in sys.stdin.buffer:
    raw = raw.removesuffix(b"\n")
    if not raw: continue
    if len(raw) > 65536:
        emit({"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}})
        continue
    try:
        req = json.loads(raw, parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))
    except (ValueError, UnicodeDecodeError):
        emit({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
        continue
    if not isinstance(req, dict) or req.get("jsonrpc") != "2.0" or not isinstance(req.get("method"), str):
        emit({"jsonrpc": "2.0", "id": req.get("id") if isinstance(req, dict) else None,
              "error": {"code": -32600, "message": "Invalid Request"}})
        continue
    if "id" not in req: continue
    reply = {"jsonrpc": "2.0", "id": req["id"]}
    method = req["method"]
    try:
        if method == "initialize": reply["result"] = CONTRACT["initialize_result"]
        elif method == "ping": reply["result"] = {}
        elif method == "tools/list": reply["result"] = {"tools": CONTRACT["tools"]}
        elif method == "tools/call": reply["result"] = tool_call(req.get("params"))
        else: reply["error"] = {"code": -32601, "message": "Method not found"}
    except ArgumentError as error:
        reply["error"] = {"code": -32602, "message": str(error)}
    emit(reply)
