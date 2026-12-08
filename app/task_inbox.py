"""Local, durable inbox for Dobby's plan-only tasks."""

import asyncio
import logging
import sqlite3
import time
from contextlib import closing
from pathlib import Path
from uuid import UUID, uuid4

from local_models import chat as local_chat
from model_routing import HIGHER_MODEL, planning_guidance
from ollama import AsyncClient


DATABASE = Path(__file__).resolve().parents[1] / "task_inbox.sqlite3"
MODEL_TIMEOUT = 180
LEASE_SECONDS = MODEL_TIMEOUT + 30
CONTROL_LIMIT = 12000
LOG = logging.getLogger(__name__)


def connect():
    db = sqlite3.connect(DATABASE, timeout=5)
    db.row_factory = sqlite3.Row
    db.execute(
        """CREATE TABLE IF NOT EXISTS tasks (
               id TEXT PRIMARY KEY, prompt TEXT NOT NULL, status TEXT NOT NULL,
               result TEXT, lease_token TEXT, lease_until REAL
           )"""
    )
    return db


def submit_task(prompt: str, request_id: str) -> dict:
    prompt = prompt.strip()
    request_id = str(UUID(request_id))
    if not prompt or len(prompt) > CONTROL_LIMIT:
        raise ValueError(f"Provide a prompt of 1 to {CONTROL_LIMIT} characters.")
    with closing(connect()) as db, db:
        db.execute(
            "INSERT OR IGNORE INTO tasks (id, prompt, status) VALUES (?, ?, 'queued')",
            (request_id, prompt),
        )
        row = db.execute("SELECT prompt, status FROM tasks WHERE id = ?", (request_id,)).fetchone()
        if row["prompt"] != prompt:
            raise ValueError("This request ID is already associated with a different prompt.")
        return {"task_id": request_id, "status": row["status"]}


def get_task_status(task_id: str) -> dict:
    with closing(connect()) as db:
        row = db.execute("SELECT status, result FROM tasks WHERE id = ?", (task_id,)).fetchone()
    return {"task_id": task_id, **dict(row)} if row else {"task_id": task_id, "status": "unknown"}


def claim_task():
    now = time.time()
    token = str(uuid4())
    with closing(connect()) as db, db:
        return db.execute(
            """UPDATE tasks SET status = 'running', lease_token = ?, lease_until = ?
               WHERE NOT EXISTS (
                   SELECT 1 FROM tasks WHERE status = 'running' AND lease_until >= ?
               ) AND rowid = (
                   SELECT rowid FROM tasks
                   WHERE status = 'queued' OR (status = 'running' AND lease_until < ?)
                   ORDER BY rowid LIMIT 1
               )
               RETURNING id, prompt, lease_token""",
            (token, now + LEASE_SECONDS, now, now),
        ).fetchone()


async def prepare_plan(client, prompt):
    # The inbox accepts work descriptions. Keep slash commands in Dobby's own UI.
    immediate = await planning_guidance(client, prompt)
    if immediate:
        return "awaiting_guidance", immediate

    response = await local_chat(
        client,
        model=HIGHER_MODEL,
        messages=[
            {"role": "system", "content": (
                "Prepare an answer or a proposed plan for owner review. "
                "This worker only produces text. Do not claim to have taken actions. "
                "Identify actions that need the owner's approval."
            )},
            {"role": "user", "content": prompt},
        ],
        think=False,
        options={"num_predict": 1024},
    )
    result = (response.message.content or "").strip()
    if not result:
        raise RuntimeError("The model returned an empty plan.")
    return "ready_for_review", result


async def work():
    client = AsyncClient(host="http://127.0.0.1:11434")
    while True:
        try:
            task = claim_task()
            if task is None:
                await asyncio.sleep(2)
                continue
            try:
                status, result = await asyncio.wait_for(
                    prepare_plan(client, task["prompt"]), MODEL_TIMEOUT
                )
            except Exception:
                LOG.exception("Dobby task planning failed for %s", task["id"])
                status, result = "failed", "Dobby could not prepare a plan. Check local Ollama and the configured models."
            with closing(connect()) as db, db:
                db.execute(
                    """UPDATE tasks SET status = ?, result = ?, lease_token = NULL, lease_until = NULL
                       WHERE id = ? AND lease_token = ?""",
                    (status, result, task["id"], task["lease_token"]),
                )
        except sqlite3.Error:
            LOG.exception("Dobby task inbox is temporarily unavailable")
            await asyncio.sleep(5)

