import asyncio
from contextlib import asynccontextmanager, suppress
import sys
from pathlib import Path

from mcp.server.fastmcp import FastMCP

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

from model_routing import pending_questions, record_guidance

import task_inbox

@asynccontextmanager
async def lifespan(_server):
    worker = asyncio.create_task(task_inbox.work())
    try:
        yield {}
    finally:
        worker.cancel()
        with suppress(asyncio.CancelledError):
            await worker


mcp = FastMCP("Dobby Second Master", lifespan=lifespan)


@mcp.tool(annotations={"destructiveHint": False, "openWorldHint": False, "idempotentHint": True})
def submit_task(prompt: str, request_id: str) -> dict[str, str]:
    """Queue a plan-only task. Supply a UUID and reuse it if retrying the same request."""
    return task_inbox.submit_task(prompt, request_id)


@mcp.tool(annotations={"readOnlyHint": True, "openWorldHint": False})
def get_task_status(task_id: str) -> dict[str, str | None]:
    """Read the state and available result of a previously submitted task."""
    return task_inbox.get_task_status(task_id)


@mcp.tool(annotations={"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False})
def ping() -> dict[str, str]:
    """Verify that the Dobby Second Master MCP server is reachable."""
    return {"status": "ok", "server": "dobby-second-master"}


@mcp.tool(annotations={"readOnlyHint": True, "openWorldHint": False})
def get_pending_questions() -> dict[str, list[dict[str, int | str]]]:
    """Read Dobby's unanswered requests for guidance."""
    return {"questions": pending_questions()}


@mcp.tool(annotations={"destructiveHint": False, "openWorldHint": False})
def send_guidance(question_id: int, guidance: str) -> dict[str, bool]:
    """Record a text reply to a pending question. This does not execute actions."""
    return {"recorded": record_guidance(question_id, guidance)}


if __name__ == "__main__":
    mcp.run(transport="stdio")

