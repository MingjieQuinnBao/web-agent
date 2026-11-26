"""Message-scoped uploads, draft recovery and portable attachments."""

from dataclasses import replace
from pathlib import Path
import tempfile
import unittest

from interview_agent.bootstrap import create_application
from interview_agent.config import Settings
from interview_agent.domain import UserError
from interview_agent.web.routes import route
from test_capabilities import ScriptedModel


class AttachmentTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.settings = Settings(Path(self.folder.name))
        self.model = ScriptedModel()
        self.app = create_application(self.settings, model=self.model)
        self.sid = self.app.sessions.store.create().id
        self.app.sessions.select_skill(self.sid, "")

    def stage(self, name="notes.txt", text=b"A unique document fact: Orion 731"):
        session = self.app.sessions.attach(self.sid, name, text, draft=True)
        return session["pending_document_ids"][-1]

    def test_upload_mid_conversation_stays_draft_until_sent(self):
        first = self.app.chat.send(self.sid, "Hello")["turn"]
        doc_id = self.stage()
        session = self.app.sessions.get(self.sid)
        self.assertEqual(session["document_ids"], [])
        self.assertEqual(session["pending_document_ids"], [doc_id])
        self.assertEqual(first["document_ids"], [])
        turn = self.app.chat.send(self.sid, "Explain the file", document_ids=[doc_id])["turn"]
        self.assertEqual(turn["document_ids"], [doc_id])
        self.assertIn("Orion 731", self.model.calls[-1][0][1]["content"])
        session = self.app.sessions.get(self.sid)
        self.assertEqual(session["pending_documents"], [])
        self.assertEqual(session["document_ids"], [doc_id])
        self.assertEqual(session["turns"][0]["document_ids"], [])

    def test_removed_draft_does_not_enter_model_context(self):
        doc_id = self.stage()
        response = route(self.app, "DELETE", f"/api/sessions/{self.sid}/documents/{doc_id}", {})
        self.assertEqual(response.body["pending_document_ids"], [])
        self.app.chat.send(self.sid, "Hello")
        self.assertNotIn("Orion 731", str(self.model.calls[-1][0]))
        with self.assertRaises(UserError):
            self.app.sessions.remove_draft(self.sid, doc_id)

    def test_failed_send_keeps_drafts_and_success_consumes_only_selected(self):
        first = self.stage()
        second = self.stage("second.txt", b"Another file")
        with self.assertRaises(UserError):
            self.app.chat.send(self.sid, "Hello", {"model": "unknown"}, document_ids=[first])
        self.assertEqual(self.app.sessions.get(self.sid)["pending_document_ids"], [first, second])
        budget = self.app.chat.context_chars
        self.app.chat.context_chars = 80
        with self.assertRaises(UserError):
            self.app.chat.send(self.sid, "Read it", document_ids=[first])
        self.app.chat.context_chars = budget
        self.assertEqual(self.app.sessions.get(self.sid)["pending_document_ids"], [first, second])
        self.assertEqual(self.app.sessions.get(self.sid)["turns"], [])
        self.app.chat.send(self.sid, "Read first", document_ids=[first])
        session = self.app.sessions.get(self.sid)
        self.assertEqual(session["pending_document_ids"], [second])
        self.assertEqual(session["document_ids"], [first])

    def test_drafts_restore_and_export_with_sent_files(self):
        first = self.stage()
        self.app.chat.send(self.sid, "Read it")
        second = self.stage("draft.txt", b"Unsent draft")
        restarted = create_application(self.settings, model=self.model)
        self.assertEqual(restarted.sessions.get(self.sid)["pending_document_ids"], [second])
        target = create_application(replace(self.settings, data_dir=self.settings.data_dir / "imported"), model=self.model)
        imported = target.sessions.import_bundle(self.app.sessions.export(self.sid))
        self.assertEqual(imported["document_ids"], [first])
        self.assertEqual(imported["pending_document_ids"], [second])
        self.assertEqual(imported["turns"][0]["document_ids"], [first])

    def test_cross_session_and_duplicate_attachment_ids_are_rejected(self):
        doc_id = self.stage()
        other = self.app.sessions.store.create().id
        for ids in ([doc_id, doc_id], "bad", ["doc_unknown"]):
            with self.assertRaises(UserError):
                self.app.chat.send(self.sid, "Hello", document_ids=ids)
        with self.assertRaises(UserError):
            self.app.chat.send(other, "Hello", document_ids=[doc_id])

    def test_reattach_sent_file_and_remove_draft_preserves_original(self):
        doc_id = self.stage()
        self.app.chat.send(self.sid, "Read it")
        self.stage()
        session = self.app.sessions.remove_draft(self.sid, doc_id)
        self.assertEqual(session["document_ids"], [doc_id])
        self.assertEqual(session["turns"][0]["document_ids"], [doc_id])
        self.app.sessions.import_bundle(self.app.sessions.export(self.sid))
