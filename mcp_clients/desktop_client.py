import asyncio
import sys
from pathlib import Path
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]

async def main():

    server = StdioServerParameters(
        command=sys.executable,
        args=[str(ROOT / "mcp_servers" / "desktop_server.py")]
    )

    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write) as session:

            await session.initialize()
            print("Connected to Dobby MCP Server!")

            tools = await session.list_tools()

            print("\nAvailable tools:")
            for tool in tools.tools:
                print(tool.name, "-", tool.description)

            result = await session.call_tool(
                "get_system_status",
                arguments={}
            )

            print("\nTool response:")
            print(result.model_dump_json(indent=2))

if __name__ == "__main__":
    asyncio.run(main())
