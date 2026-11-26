from dataclasses import replace
import io
import json
from pathlib import Path
import tempfile
import unittest

from interview_agent.bootstrap import create_application
from interview_agent.config import Settings
from interview_agent.domain import Completion, GenerationOptions, ModelError, UserError
from interview_agent.infrastructure.models import DeepSeekModel
from interview_agent.application.materials import segments
import test_foundation as foundation


class ScriptedModel:
    def __init__(self, name="deepseek-flash", failures=0, truncated=False):
        self.name, self.failures, self.truncated = name, failures, truncated
        self.calls = []

    def stream(self, messages, options, on_delta, on_reasoning=lambda text: None):
        self.calls.append((messages, options))
        if self.failures:
            self.failures -= 1
            on_reasoning("unfinished reasoning")
            on_delta("partial")
            raise ModelError("modelDisconnected")
        on_reasoning("API-provided reasoning")
        if self.truncated:
            self.truncated = False
            on_delta("cut off")
            return Completion("cut off", self.name, {"total_tokens": 5}, "length", "partial reasoning")
        if messages[0]["content"].startswith("Extract factual"):
            part = json.loads(messages[-1]["content"])["part"]
            text = f'notes {part["line_start"]}: {part["text"][-60:]}'
        elif messages[0]["content"].startswith("Compress ALL"):
            text = json.dumps({"summary": messages[-1]["content"][-160:]})
        else:
            text = "A complete answer"
        on_delta(text)
        return Completion(text, self.name, {"total_tokens": 10}, "stop", "API-provided reasoning")


class CapabilityTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.settings = Settings(Path(self.folder.name), system_prompt="Coach", context_chars=9000)
        self.model = ScriptedModel()
        self.app = create_application(self.settings, model=self.model)
        self.sid = self.app.sessions.store.create().id
        self.app.sessions.select_skill(self.sid, "")

    def test_model_selection_is_saved_and_used_on_followups(self):
        pro = ScriptedModel("deepseek-v4-pro")
        self.app.models.clients[pro.name] = pro
        self.app.chat.send(self.sid, "First", {"model": pro.name})
        self.app.chat.send(self.sid, "Second")
        self.assertEqual(len(pro.calls), 2)
        self.assertEqual(len(self.model.calls), 0)
        self.assertEqual(self.app.sessions.get(self.sid)["options"]["model"], pro.name)
        with self.assertRaises(UserError):
            self.app.chat.send(self.sid, "Invalid", {"model": "unknown"})

    def test_model_change_is_saved_without_sending_a_message(self):
        from interview_agent.web.routes import route
        self.app.models.clients['deepseek-v4-pro'] = ScriptedModel('deepseek-v4-pro')
        response = route(self.app, 'PATCH', f'/api/sessions/{self.sid}', {'model':'deepseek-v4-pro'})
        self.assertEqual(response.body['options']['model'], 'deepseek-v4-pro')
        self.assertEqual(self.app.sessions.get(self.sid)['options']['model'], 'deepseek-v4-pro')
        self.assertEqual(self.app.sessions.get(self.sid)['turns'], [])
        self.assertEqual(self.model.calls, [])

    def test_new_conversation_defaults_to_flash_independently(self):
        from interview_agent.web.routes import route
        self.app.models.clients['deepseek-v4-pro'] = ScriptedModel('deepseek-v4-pro')
        self.app.models.default = 'deepseek-v4-pro'
        self.app.sessions.select_model(self.sid, 'deepseek-v4-pro')
        new = route(self.app, 'POST', '/api/sessions', {}).body
        self.assertEqual(new['options']['model'], 'deepseek-flash')
        self.assertEqual(self.app.sessions.get(self.sid)['options']['model'], 'deepseek-v4-pro')

    def test_model_patch_validates_before_saving(self):
        from interview_agent.web.routes import route
        previous = self.app.sessions.get(self.sid)['options']
        for model in ['auto', 'unknown', None]:
            with self.assertRaises(UserError):
                route(self.app, 'PATCH', f'/api/sessions/{self.sid}', {'model':model})
        self.assertEqual(self.app.sessions.get(self.sid)['options'], previous)

    def test_short_materials_are_read_in_full_even_without_keyword_matches(self):
        source = "# Resume\n\nPython experience\n\nUnique final requirement: bilingual communication."
        self.app.sessions.attach(self.sid, "resume.md", source.encode())
        result = self.app.chat.send(self.sid, "Please review the entire resume")
        self.assertIn("Unique final requirement", self.model.calls[-1][0][1]["content"])
        self.assertEqual(result["turn"]["materials"]["coverage"], "full")
        self.assertEqual(result["turn"]["evidence"][0]["text"], source)

    def test_long_materials_cover_every_segment_and_reuse_cached_notes(self):
        source = "# Resume\n\n" + "Python project accomplishments.\n" * 700 + "FINAL_UNIQUE_REQUIREMENT"
        self.app.sessions.attach(self.sid, "long.md", source.encode())
        first = self.app.chat.send(self.sid, "Review all material")
        reading_calls = [messages for messages, _ in self.model.calls if messages[0]["content"].startswith("Extract factual")]
        reconstructed = "".join(json.loads(messages[-1]["content"])["part"]["text"] for messages in reading_calls)
        self.assertEqual(reconstructed, source)
        self.assertIn("FINAL_UNIQUE_REQUIREMENT", self.model.calls[-1][0][1]["content"])
        coverage = first["turn"]["materials"]
        self.assertEqual(coverage["segments_read"], coverage["segments_total"])
        self.assertGreater(coverage["segments_total"], 1)
        count = len(self.model.calls)
        second = self.app.chat.send(self.sid, "Review again")
        self.assertEqual(len(self.model.calls) - count, 1)
        self.assertTrue(second["turn"]["materials"]["documents"][0]["cached"])
        self.assertFalse(any(run["recovered"] for run in self.app.runs.recent(self.sid)))

    def test_reasoning_is_streamed_persisted_and_exported_separately(self):
        events = []
        result = self.app.chat.send(self.sid, "Start", emit=lambda kind, **data: events.append((kind, data)))
        self.assertIn(("reasoning", {"text": "API-provided reasoning"}), events)
        self.assertEqual(result["turn"]["reasoning"], "API-provided reasoning")
        run = self.app.runs.get(result["turn"]["run_id"])
        self.assertEqual(run["calls"][0]["reasoning"], result["turn"]["reasoning"])
        bundle = self.app.sessions.export(self.sid)
        imported = self.app.sessions.import_bundle(bundle)
        self.assertEqual(imported["turns"][0]["reasoning"], result["turn"]["reasoning"])

    def test_transient_failure_retries_and_resets_partial_stream(self):
        self.model.failures = 1
        events = []
        result = self.app.chat.send(self.sid, "Retry", emit=lambda kind, **data: events.append((kind, data)))
        self.assertEqual(len(self.model.calls), 2)
        self.assertTrue(any(kind == "reset" for kind, _ in events))
        run = self.app.runs.get(result["turn"]["run_id"])
        self.assertEqual([call["status"] for call in run["calls"]], ["error", "completed"])
        self.assertEqual(run["calls"][0]["response"], "partial")
        self.assertEqual(result["turn"]["answer"], "A complete answer")
        self.assertTrue(self.app.runs.recent(self.sid)[0]["recovered"])

    def test_pro_failure_fails_over_to_flash_and_records_actual_model(self):
        pro = ScriptedModel("deepseek-v4-pro", failures=2)
        self.app.models.clients[pro.name] = pro
        result = self.app.chat.send(self.sid, "Failover", {"model": pro.name})
        self.assertEqual(result["turn"]["model"], "deepseek-flash")
        run = self.app.runs.get(result["turn"]["run_id"])
        self.assertEqual(len(run["calls"]), 3)
        self.assertEqual(run["model"], pro.name)
        self.assertEqual(run["actual_model"], "deepseek-flash")

    def test_failed_model_with_documents_degrades_to_original_evidence(self):
        self.model.failures = 2
        self.app.sessions.attach(self.sid, "resume.md", b"# Resume\n\nPython Redis project experience.")
        result = self.app.chat.send(self.sid, "Python Redis")
        self.assertEqual(result["turn"]["model"], "local-evidence")
        self.assertIn("Python Redis", result["turn"]["answer"])
        self.assertEqual(result["turn"]["reasoning"], "")
        self.assertEqual(result["turn"]["materials"]["coverage"], "evidence_only")
        self.assertEqual(self.app.runs.get(result["turn"]["run_id"])["status"], "degraded")

    def test_output_length_retry_extends_budget_and_aggregates_usage(self):
        self.model.truncated = True
        result = self.app.chat.send(self.sid, "Long answer", {"max_tokens": 100})
        self.assertGreater(self.model.calls[1][1].max_tokens, self.model.calls[0][1].max_tokens)
        self.assertEqual(result["turn"]["usage"]["total_tokens"], 15)

    def test_segmentation_preserves_content_and_line_provenance(self):
        source = "first\n" + "a" * 4000 + "\nlast"
        parts = segments(source, 1000)
        self.assertEqual("".join(part["text"] for part in parts), source)
        for part in parts:
            self.assertLessEqual(part["line_start"], part["line_end"])

    def test_import_rejects_invalid_reasoning_payload(self):
        with self.assertRaises(UserError):
            self.app.sessions.import_bundle({"schema_version": 1, "session": {
                "turns": [{"question": "q", "answer": "a", "reasoning": ["invalid"]}]}})

    def test_sse_transport_handles_reasoning_and_omits_unsupported_sampling(self):
        chunks = [{"choices": [{"delta": {"reasoning_content": "Think"}}]},
                  {"choices": [{"delta": {"content": "Answer"}, "finish_reason": "stop"}], "usage": {"total_tokens": 10}}]
        raw = "".join("data: " + json.dumps(chunk) + "\n\n" for chunk in chunks).encode() + b"data: [DONE]\n"
        requests = []
        def opener(request, **kwargs):
            requests.append(json.loads(request.data))
            return io.BytesIO(raw)
        thoughts = []
        result = DeepSeekModel(self.settings, opener=opener).stream([], GenerationOptions(), lambda text: None, thoughts.append)
        self.assertEqual(thoughts, ["Think"])
        self.assertEqual(result.reasoning, "Think")
        self.assertEqual(requests[0]["thinking"], {"type": "enabled"})
        self.assertNotIn("temperature", requests[0])
        self.assertNotIn("top_p", requests[0])


class DiagnosticsHTTPTests(unittest.TestCase):
    setUp = foundation.HTTPTests.setUp
    tearDown = foundation.HTTPTests.tearDown
    call = foundation.HTTPTests.call

    def test_diagnostics_page_and_session_scoped_history(self):
        sid = self.app.sessions.store.create().id
        self.app.sessions.select_skill(sid, "")
        result = self.app.chat.send(sid, "Diagnostics check")
        with self.call("/diagnostics") as response:
            self.assertIn(b"diagnostic-detail", response.read())
        with self.call(f"/api/runs?session={sid}") as response:
            records = json.load(response)["runs"]
        self.assertEqual(records[0]["id"], result["turn"]["run_id"])
        self.assertEqual(records[0]["call_count"], 1)
        with self.call("/api/meta") as response:
            self.assertTrue(json.load(response)["models"])


if __name__ == "__main__":
    unittest.main()
