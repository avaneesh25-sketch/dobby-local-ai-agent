import asyncio
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]

async def main():

    server = StdioServerParameters(
        command=sys.executable,
        cwd=str(ROOT),
        args=[
            str(ROOT / "mcp_servers" /
                "second_master_server.py")
        ]
    )

    async with stdio_client(server) as (r, w):
        async with ClientSession(r, w) as session:

            await session.initialize()

            print("Second Master MCP connected!")

            tools = await session.list_tools()

            print("\nAvailable tools:")

            for tool in tools.tools:
                print("-", tool.name)

            result = await session.call_tool(
                "ping",
                arguments={}
            )

            print("\nPing response:")
            print(result.model_dump_json(indent=2))
            if result.isError or result.structuredContent != {
                "status": "ok",
                "server": "dobby-second-master",
            }:
                raise RuntimeError("Dobby returned an unexpected ping result")

if __name__ == "__main__":
    asyncio.run(main())
