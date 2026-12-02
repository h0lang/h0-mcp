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
        expected_tools = {
            "h0_base64", "h0_sha256", "h0_merkle_root", "h0_cabi_layout"
        }
        if set(tools) != expected_tools:
            raise RuntimeError(f"Unexpected tool inventory: {sorted(tools)}")
        for value in ["", "H0!", "native backend", "123456789",
                      "line1\nline2", '\uD55C\uAE00 "quoted" \\ path']:
            for name, expected in [
                ("h0_base64", base64.b64encode(value.encode()).decode()),
                ("h0_sha256", hashlib.sha256(value.encode()).hexdigest()),
            ]:
                result = await tools[name].run_async(
                    args={"input": value}, tool_context=None
                )
                if result.get("isError") is not False:
                    raise RuntimeError(f"Tool {name} returned an error: {result!r}")
                expected_content = [
                    {"type": "text", "text": expected}
                ]
                if result.get("content") != expected_content:
                    raise RuntimeError(f"Tool {name} returned an unexpected result: {result!r}")
        print("Four tools discovered; 12 reference comparisons passed")
    finally:
        await toolset.close()

asyncio.run(main())
