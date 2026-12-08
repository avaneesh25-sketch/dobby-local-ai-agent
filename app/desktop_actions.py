import json

import httpx
from ollama import ResponseError


async def run_desktop_command(session, llm, prompt):
    command = prompt.strip().lower()
    if command not in {"/status", "/resources"}:
        return None
    result = await session.call_tool("get_system_status", arguments={})
    if result.isError:
        raise RuntimeError(result.content[0].text)
    reading = result.structuredContent or json.loads(result.content[0].text)
    status = (
        f"CPU: {reading['cpu_percent']}%. RAM: {reading['ram_percent']}% used "
        f"({reading['available_ram_gb']} GB available of {reading['total_ram_gb']} GB)."
    )

    if command == "/status":
        return status

    try:
        processes = await llm.ps()
    except (ConnectionError, httpx.HTTPError, ResponseError):
        return status + "\nOllama model usage is unavailable."
    if not processes.models:
        return status + "\nOllama has no loaded models."
    models = [
        f"{process.model}: {process.size_vram / 1024**3:.2f} GiB VRAM"
        if process.size_vram is not None else f"{process.model}: VRAM unavailable"
        for process in processes.models
    ]
    return status + "\nOllama model usage:\n" + "\n".join(models)
