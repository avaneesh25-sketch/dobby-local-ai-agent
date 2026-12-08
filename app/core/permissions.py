import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CONFIG = ROOT / "permissions.json"


def check_permission(action: str) -> dict:

    with open(CONFIG, encoding="utf-8-sig") as file:
        rules = json.load(file)

    if action in rules["blocked_actions"]:
        return {
            "allowed": False,
            "status": "blocked"
        }

    if action in rules["approval_required"]:
        return {
            "allowed": False,
            "status": "approval_required"
        }

    if action in rules["automatic_actions"]:
        return {
            "allowed": True,
            "status": "authorized"
        }

    return {
        "allowed": False,
        "status": "unknown_action"
    }


def check_path(path: str) -> bool:

    with open(CONFIG, encoding="utf-8-sig") as file:
        rules = json.load(file)

    target = Path(path).resolve()

    return any(
        target.is_relative_to(Path(folder).resolve())
        for folder in rules["approved_folders"]
    )
