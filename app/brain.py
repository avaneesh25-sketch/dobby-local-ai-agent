from local_models import chat as local_chat

import asyncio
import sys
from pathlib import Path

from ollama import AsyncClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

ROOT = Path(__file__).resolve().parents[1]
from model_routing import HIGHER_MODEL, route_request
from desktop_actions import run_desktop_command

llm = AsyncClient(host="http://localhost:11434")

async def main():

    server = StdioServerParameters(
        command=sys.executable,
        args=[str(ROOT / "mcp_servers" / "desktop_server.py")]
    )

    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write) as session:

            await session.initialize()

            discovered = await session.list_tools()

            tools = [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description or "",
                        "parameters": tool.inputSchema
                    }
                }
                for tool in discovered.tools
                if tool.name == "get_system_status"
            ]

            print("Dobby is awake!")
            print("Type exit to quit.")

            while True:

                prompt = input("\nMaster: ")

                if prompt.lower().strip() == "exit":
                    break

                status = await run_desktop_command(session, llm, prompt)
                if status is not None:
                    print("\nDobby:", status)
                    continue

                immediate, model, request = route_request(prompt)
                if immediate is not None:
                    print("\nDobby:", immediate)
                    continue

                messages = [
                    {
                        "role": "system",
                        "content": (
                            "You are Dobby, a funny desktop assistant. "
                            "Use available tools for live system information. "
                            "Never invent system readings. "
                            "Keep replies short."
                        )
                    },
                    {"role": "user", "content": request}
                ]

                for step in range(3):

                    response = await local_chat(
                        llm,
                        model=model,
                        messages=messages,
                        tools=tools,
                        think=True if model == HIGHER_MODEL else None,
                        options={
                            "num_ctx": 4096 if model == HIGHER_MODEL else 2048,
                            "num_predict": 2048 if model == HIGHER_MODEL else 512,
                            "temperature": 0.2
                        }
                    )

                    messages.append(response.message)

                    if not response.message.tool_calls:
                        print("\nDobby:", response.message.content
                              or "No final answer generated.")
                        break

                    for call in response.message.tool_calls:

                        name = call.function.name
                        arguments = call.function.arguments

                        print("\n[MCP request]", name, arguments)

                        if name != "get_system_status" or arguments:
                            result_text = "Tool request rejected."
                        else:
                            result = await session.call_tool(
                                name,
                                arguments={}
                            )

                            result_text = result.model_dump_json()

                        print("[MCP response]", result_text)

                        messages.append({
                            "role": "tool",
                            "tool_name": name,
                            "content": result_text
                        })

                else:
                    print("Dobby: I need further guidance, Master.")

if __name__ == "__main__":
    asyncio.run(main())
