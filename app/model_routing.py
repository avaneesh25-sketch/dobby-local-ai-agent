from local_models import HIGHER_MODEL, ROUTER_MODEL, chat as local_chat

import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path

QUEUE_PATH = Path(__file__).resolve().parents[1] / "guidance.sqlite3"


def connect_queue():
    db = sqlite3.connect(QUEUE_PATH)
    db.execute(
        """CREATE TABLE IF NOT EXISTS guidance (
            id INTEGER PRIMARY KEY,
            question TEXT NOT NULL,
            guidance TEXT
        )"""
    )
    return db


def ask_guidance(question):
    with closing(connect_queue()) as db, db:
        return db.execute(
            "INSERT INTO guidance(question) VALUES (?)", (question,)
        ).lastrowid


def pending_questions():
    with closing(connect_queue()) as db:
        return [
            {"id": row[0], "question": row[1]}
            for row in db.execute(
                "SELECT id, question FROM guidance WHERE guidance IS NULL ORDER BY id"
            )
        ]


def record_guidance(question_id, guidance):
    guidance = guidance.strip()
    if not guidance:
        raise ValueError("Guidance is required.")
    with closing(connect_queue()) as db, db:
        return db.execute(
            "UPDATE guidance SET guidance = ? WHERE id = ? AND guidance IS NULL",
            (guidance, question_id),
        ).rowcount == 1


def guidance_status(question_id):
    with closing(connect_queue()) as db:
        row = db.execute(
            "SELECT guidance FROM guidance WHERE id = ?", (question_id,)
        ).fetchone()
    if row is None:
        return "No guidance request with that ID."
    if row[0] is None:
        return "That question is still awaiting guidance."
    return row[0]


GREETINGS = {
    "hi": "Hello, Master!",
    "hello": "Hello, Master!",
    "hey": "Hello, Master!",
    "hiya": "Hello, Master!",
    "good morning": "Good morning, Master!",
    "good afternoon": "Good afternoon, Master!",
    "good evening": "Good evening, Master!",
    "how are you": "Dobby is doing well, Master!",
}
GREETING_PATTERN = re.compile(
    r"(?:dobby[\s,!?]+)?"
    r"(?P<greeting>hi|hello|hey|hiya|good morning|good afternoon|good evening|how are you)"
    r"(?:[\s,!?]+(?:there|dobby))?"
    r"(?:[\s,.!?]+(?P<check_in>how are you))?[\s.!?👋]*"
)


def greeting_reply(prompt):
    normalized = " ".join(prompt.casefold().split())
    match = GREETING_PATTERN.fullmatch(normalized)
    if match is None:
        return None
    return GREETINGS[match["check_in"] or match["greeting"]]


def route_request(prompt):
    greeting = greeting_reply(prompt)
    if greeting is not None:
        return greeting, None, ""

    parts = prompt.strip().split(maxsplit=1)
    command = parts[0].lower() if parts else ""
    argument = parts[1] if len(parts) == 2 else ""

    if command == "/guidance":
        if not argument.isascii() or not argument.isdigit():
            return "Usage: /guidance QUESTION_ID", None, ""
        if len(argument) > 18:
            return "No guidance request with that ID.", None, ""
        return guidance_status(int(argument)), None, ""

    if command == "/ask-guidance":
        if not argument:
            return "Usage: /ask-guidance QUESTION", None, ""
        question_id = ask_guidance(argument)
        return f"Guidance request #{question_id}. Check /guidance {question_id}.", None, ""

    if command == "/think":
        if not argument:
            return "Usage: /think QUESTION", None, ""
        return None, HIGHER_MODEL, argument

    return None, ROUTER_MODEL, prompt


async def planning_guidance(llm, prompt):
    result = await local_chat(
        llm,
        model=ROUTER_MODEL,
        messages=[
            {"role": "system", "content": (
                "Classify a work request submitted for planning. Use guidance when an "
                "owner decision, authorization, or missing fact is needed before planning. "
                "Otherwise use routine or higher. For guidance, ask a concise question "
                "with the essential task context. Never execute actions."
            )},
            {"role": "user", "content": f"Task submitted for planning:\n{prompt}"},
        ],
        format={
            "type": "object",
            "properties": {
                "route": {"type": "string", "enum": ["routine", "higher", "guidance"]},
                "question": {"type": "string"},
            },
            "required": ["route", "question"],
        },
        options={"temperature": 0, "num_predict": 160},
    )
    decision = json.loads(result.message.content or "{}")
    if decision.get("route") in ("routine", "higher"):
        return None
    question = decision.get("question", "").strip()
    if decision.get("route") != "guidance" or not question:
        raise RuntimeError("Dobby did not receive a valid planning decision.")
    question_id = ask_guidance(question)
    return f"Guidance request #{question_id}: {question}\nCheck the reply with /guidance {question_id}."
