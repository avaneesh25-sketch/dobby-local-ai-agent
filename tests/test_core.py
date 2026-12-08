import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))

import model_routing
import task_inbox
from core import permissions


class RoutingTests(unittest.TestCase):
    def test_greeting_short_circuits(self):
        reply, model, request = model_routing.route_request("hello")
        self.assertTrue(reply)
        self.assertIsNone(model)
        self.assertEqual(request, "")

    def test_default_and_explicit_reasoning_routes(self):
        self.assertEqual(
            model_routing.route_request("Explain SQLite"),
            (None, model_routing.ROUTER_MODEL, "Explain SQLite"),
        )
        self.assertEqual(
            model_routing.route_request("/think Explain SQLite"),
            (None, model_routing.HIGHER_MODEL, "Explain SQLite"),
        )

    def test_guidance_can_be_answered_once(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(model_routing, "QUEUE_PATH", Path(directory) / "guidance.db"):
                question_id = model_routing.ask_guidance("Which language?")
                self.assertEqual(len(model_routing.pending_questions()), 1)
                self.assertTrue(model_routing.record_guidance(question_id, "Python"))
                self.assertFalse(model_routing.record_guidance(question_id, "Rust"))
                self.assertEqual(model_routing.pending_questions(), [])
                self.assertEqual(model_routing.guidance_status(question_id), "Python")


class InboxTests(unittest.TestCase):
    def test_idempotency_and_serial_claim(self):
        with tempfile.TemporaryDirectory() as directory:
            with patch.object(task_inbox, "DATABASE", Path(directory) / "inbox.db"):
                first = str(uuid4())
                second = str(uuid4())
                queued = task_inbox.submit_task("First task", first)
                self.assertEqual(task_inbox.submit_task("First task", first), queued)
                with self.assertRaises(ValueError):
                    task_inbox.submit_task("Different task", first)
                task_inbox.submit_task("Second task", second)
                self.assertEqual(task_inbox.claim_task()["id"], first)
                self.assertIsNone(task_inbox.claim_task())
                self.assertEqual(task_inbox.get_task_status(second)["status"], "queued")


class PermissionsTests(unittest.TestCase):
    def test_sample_allows_status_and_denies_unlisted_actions(self):
        sample = Path(__file__).resolve().parents[1] / "permissions.example.json"
        with patch.object(permissions, "CONFIG", sample):
            self.assertTrue(permissions.check_permission("get_system_status")["allowed"])
            self.assertFalse(permissions.check_permission("other_action")["allowed"])
