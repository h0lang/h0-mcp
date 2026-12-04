"""Check current source-build metadata; historical releases use test-protocol.py."""
import runpy
import sys
from pathlib import Path

session = runpy.run_path(str(Path(__file__).with_name("test-protocol.py")))["session"]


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


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "./h0-mcp")
