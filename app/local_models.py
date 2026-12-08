"""Serialize local Ollama generation across Dobby processes on Windows."""

import asyncio
import errno
import msvcrt
from contextlib import asynccontextmanager
from pathlib import Path

ROUTER_MODEL = "qwen2.5:7b"
HIGHER_MODEL = "qwen3.5:9b-q4_K_M"
TURBO_CONTEXT = 2048
TURBO_KEEP_ALIVE = "2m"
DOBBY_MODELS = {ROUTER_MODEL, HIGHER_MODEL}

MODEL_LOCK = Path(__file__).resolve().parents[1] / ".ollama-generation.lock"


@asynccontextmanager
async def model_lock():
    # The OS releases the byte-range lock if the process exits.
    with MODEL_LOCK.open("a+b") as lock:
        while True:
            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except OSError as exc:
                if exc.errno not in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                    raise
                await asyncio.sleep(0.2)

        try:
            yield
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


async def unload_other_model(client, model):
    if model not in DOBBY_MODELS:
        return
    loaded = await client.ps()
    for process in loaded.models:
        if process.model in DOBBY_MODELS and process.model != model:
            await client.generate(model=process.model, keep_alive=0)


async def chat(client, *, model, keep_alive=0, **request):
    async with model_lock():
        await unload_other_model(client, model)
        return await client.chat(model=model, keep_alive=keep_alive, **request)


async def warm_turbo(client):
    async with model_lock():
        await unload_other_model(client, ROUTER_MODEL)
        await client.generate(
            model=ROUTER_MODEL,
            keep_alive=TURBO_KEEP_ALIVE,
            options={"num_ctx": TURBO_CONTEXT},
        )


async def unload_turbo(client):
    async with model_lock():
        loaded = await client.ps()
        if any(process.model == ROUTER_MODEL for process in loaded.models):
            await client.generate(model=ROUTER_MODEL, keep_alive=0)
