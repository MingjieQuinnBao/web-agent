"""Skill selection, context injection, persistence and HTTP integration."""

import json
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from interview_agent.bootstrap import create_application
from interview_agent.config import Settings
from interview_agent.domain import UserError
from interview_agent.web.routes import route
from test_capabilities import ScriptedModel


class SkillTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.settings = Settings(Path(self.folder.name))
        self.model = ScriptedModel()
        self.app = create_application(self.settings, model=self.model)
        self.sid = self.app.sessions.store.create().id

    def test_default_is_general_and_catalog_exposes_only_metadata(self):
        self.assertEqual(self.app.sessions.get(self.sid)["skill_id"], "")
        choices = route(self.app, "GET", "/api/skills", {}).body["skills"]
        self.assertEqual({item["id"] for item in choices},
                         {"interview-coach", "emotional-companion", "research-assistant"})
        self.app.chat.send(self.sid, "你好")
        prompt = self.model.calls[-1][0][0]["content"]
        self.assertIn("通用智能助手", prompt)
        self.assertNotIn("# 面试教练", prompt)

    def test_selection_is_injected_recorded_and_survives_restart(self):
        response = route(self.app, "PATCH", f"/api/sessions/{self.sid}", {"skill_id": "interview-coach"})
        self.assertEqual(response.body["skill_id"], "interview-coach")
        result = self.app.chat.send(self.sid, "模拟技术面试")
        prompt = self.model.calls[-1][0][0]["content"]
        self.assertIn("# 面试教练", prompt)
        self.assertIn("# 反馈与评价标准", prompt)
        skill = result["turn"]["skill"]
        self.assertEqual(len(skill["files"]), 3)
        self.assertTrue(all(len(item["sha256"]) == 64 for item in skill["files"]))
        self.assertEqual(self.app.runs.get(result["turn"]["run_id"])["skill"], skill)
        restored = create_application(self.settings, model=self.model)
        self.assertEqual(restored.sessions.get(self.sid)["skill_id"], "interview-coach")

    def test_switching_drops_previous_skill_instructions_and_preserves_turns(self):
        self.app.sessions.select_skill(self.sid, "interview-coach")
        self.app.chat.send(self.sid, "开始练习")
        self.app.sessions.select_skill(self.sid, "emotional-companion")
        self.app.chat.send(self.sid, "今天很累，只想聊聊")
        prompt = self.model.calls[-1][0][0]["content"]
        self.assertIn("# 情感陪伴", prompt)
        self.assertNotIn("# 面试教练", prompt)
        self.app.sessions.select_skill(self.sid, "")
        self.app.chat.send(self.sid, "解释一下递归")
        self.assertNotIn("# 情感陪伴", self.model.calls[-1][0][0]["content"])
        self.assertEqual(len(self.app.sessions.get(self.sid)["turns"]), 3)

    def test_reference_loading_uses_explicit_resource_choices(self):
        _, ordinary = self.app.skills.load("emotional-companion", references=["references/conversation-support.md"])
        self.assertEqual(len(ordinary["files"]), 2)
        _, urgent = self.app.skills.load("emotional-companion", references=["references/urgent-support.md"])
        self.assertIn("references/urgent-support.md", [item["path"] for item in urgent["files"]])
        _, reading = self.app.skills.load("research-assistant", references=["references/reading-and-evidence.md"])
        _, experiment = self.app.skills.load("research-assistant")
        self.assertEqual(len(reading["files"]), 2)
        self.assertEqual(len(experiment["files"]), 3)

    def test_invalid_ids_and_ambiguous_updates_leave_session_unchanged(self):
        for skill_id in (None, [], "../../.env", "unknown"):
            with self.assertRaises(UserError):
                self.app.sessions.select_skill(self.sid, skill_id)
        with self.assertRaises(UserError):
            route(self.app, "PATCH", f"/api/sessions/{self.sid}", {"skill_id": "", "title": "mixed"})
        self.assertEqual(self.app.sessions.get(self.sid)["skill_id"], "")

    def test_import_export_and_legacy_payload(self):
        self.app.sessions.select_skill(self.sid, "research-assistant")
        bundle = self.app.sessions.export(self.sid)
        imported = self.app.sessions.import_bundle(bundle)
        self.assertEqual(imported["skill_id"], "research-assistant")
        bundle["session"].pop("skill_id")
        self.assertEqual(self.app.sessions.import_bundle(bundle)["skill_id"], "")
        # An existing SQLite payload without the new field needs no migration.
        with closing(sqlite3.connect(self.settings.data_dir / "sessions.sqlite3")) as db, db:
            record = json.loads(db.execute("SELECT payload FROM sessions WHERE id=?", (self.sid,)).fetchone()[0])
            record.pop("skill_id")
            db.execute("UPDATE sessions SET payload=? WHERE id=?", (json.dumps(record), self.sid))
        self.assertEqual(self.app.sessions.get(self.sid)["skill_id"], "")


if __name__ == "__main__":
    unittest.main()
