import asyncio
import base64
import hashlib
import sys
from google.adk.tools.mcp_tool.mcp_toolset import McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams
from mcp import StdioServerParameters

async def main():
    toolset = McpToolset(connection_params=StdioConnectionParams(
        server_params=StdioServerParameters(command=sys.argv[1], args=[]),
        timeout=15,
    ))
    try:
        tools = {t.name: t for t in await toolset.get_tools()}
        assert set(tools) == {
            "h0_base64", "h0_sha256", "h0_merkle_root", "h0_cabi_layout"
        }
        for value in ["", "H0!", "native backend", "123456789",
                      "line1\nline2", '\uD55C\uAE00 "quoted" \\ path']:
            for name, expected in [
                ("h0_base64", base64.b64encode(value.encode()).decode()),
                ("h0_sha256", hashlib.sha256(value.encode()).hexdigest()),
            ]:
                result = await tools[name].run_async(
                    args={"input": value}, tool_context=None
                )
                assert result.get("isError") is False, result
                assert result["content"] == [
                    {"type": "text", "text": expected}
                ], result
        print("Four tools discovered; 12 reference comparisons passed")
    finally:
        await toolset.close()

asyncio.run(main())
