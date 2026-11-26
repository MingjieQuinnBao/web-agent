import base64
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
import io
import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import urllib.error
import urllib.request

from interview_agent.application.context import build_messages
from interview_agent.bootstrap import create_application
from interview_agent.config import Settings
from interview_agent.domain import Completion, ConflictError, GenerationOptions, ModelError
from interview_agent.infrastructure.documents import extract_text
from interview_agent.infrastructure.models import DeepSeekModel
from interview_agent.web.markdown import render_markdown
from interview_agent.web.server import create_server


class RecordingModel:
    name = "test-model"

    def __init__(self):
        self.calls = []

    def stream(self, messages, options, on_delta, on_reasoning=lambda text: None):
        self.calls.append(messages)
        on_delta("第一段")
        on_delta("第二段")
        return Completion("第一段第二段", self.name, {"total_tokens": 18}, "stop")


class FoundationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.settings = Settings(self.root / "data", system_prompt="教練指令")
        self.model = RecordingModel()
        self.app = create_application(self.settings, model=self.model)
        self.session_id = self.app.sessions.store.create().id
        self.app.sessions.select_skill(self.session_id, "")

    def test_multiturn_context_survives_application_restart(self):
        events = []
        first = self.app.chat.send(self.session_id, "我面試 Python 後端", emit=lambda kind, **data: events.append((kind, data)))
        self.assertEqual([data["text"] for kind, data in events if kind == "delta"], ["第一段", "第二段"])
        restarted = create_application(self.settings, model=self.model)
        restarted.chat.send(self.session_id, "請追問剛剛的問題")
        self.assertEqual([message["role"] for message in self.model.calls[-1]], ["system", "user", "assistant", "user"])
        self.assertEqual(self.model.calls[-1][1]["content"], "我面試 Python 後端")
        self.assertEqual(len(restarted.sessions.get(self.session_id)["turns"]), 2)
        run = self.app.runs.get(first["turn"]["run_id"])
        self.assertEqual(run["usage"]["total_tokens"], 18)
        self.assertEqual(run["status"], "completed")
        self.assertNotIn("api_key", json.dumps(run))

    def test_document_retrieval_is_scoped_and_has_provenance(self):
        session = self.app.sessions.attach(self.session_id, "resume.md", "# 經歷\n\n使用 Python 開發訂單 API，負責 Redis 快取。".encode())
        other = self.app.sessions.store.create().id
        self.app.sessions.attach(other, "unrelated.md", b"# Secret\n\nPython unrelated secret.")
        result = self.app.chat.send(self.session_id, "Python Redis")
        evidence = result["turn"]["evidence"]
        self.assertTrue(evidence)
        self.assertEqual(evidence[0]["document_id"], session["document_ids"][0])
        self.assertEqual(evidence[0]["line_start"], 1)
        self.assertEqual(len(evidence[0]["sha256"]), 64)
        self.assertIn("REFERENCE_DATA", self.model.calls[-1][1]["content"])
        self.assertNotIn("unrelated secret", json.dumps(self.model.calls[-1]))

    def test_document_ingestion_is_idempotent(self):
        first = self.app.sessions.attach(self.session_id, "a.md", b"# A\n\nPython experience")
        second = self.app.sessions.attach(self.session_id, "b.md", b"# A\n\nPython experience")
        self.assertEqual(first["document_ids"], second["document_ids"])

    def test_portable_export_import_and_continue_in_new_data_directory(self):
        self.app.sessions.attach(self.session_id, "resume.txt", "Python 工作經驗".encode())
        self.app.chat.send(self.session_id, "Python")
        bundle = self.app.sessions.export(self.session_id)
        target = create_application(replace(self.settings, data_dir=self.root / "second"), model=self.model)
        restored = target.sessions.import_bundle(bundle)
        self.assertNotEqual(restored["id"], self.session_id)
        for key in ("question", "answer", "evidence", "model", "usage"):
            self.assertEqual(restored["turns"][0][key], bundle["session"]["turns"][0][key])
        self.assertEqual(restored["turns"][0]["run_id"], "")
        self.assertEqual(restored["turns"][0]["imported_run_id"], bundle["session"]["turns"][0]["run_id"])
        self.assertEqual(restored["document_ids"], bundle["session"]["document_ids"])
        target.chat.send(restored["id"], "Python 的專案細節")
        self.assertEqual(len(target.sessions.get(restored["id"])["turns"]), 2)

    def test_same_session_concurrent_turns_do_not_lose_history(self):
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda message: self.app.chat.send(self.session_id, message), ["第一輪", "第二輪"]))
        self.assertEqual(sorted(result["turn"]["number"] for result in results), [1, 2])
        self.assertEqual(len(self.model.calls[1]), 4)

    def test_failed_stream_is_logged_without_a_success_turn(self):
        def fail(messages, options, on_delta, on_reasoning=lambda text: None):
            on_delta("部分文字")
            raise ModelError("modelDisconnected")
        self.model.stream = fail
        with self.assertRaises(ModelError):
            self.app.chat.send(self.session_id, "面試")
        self.assertEqual(self.app.sessions.get(self.session_id)["turns"], [])
        records = list((self.settings.data_dir / "runs").glob("*.json"))
        self.assertEqual(json.loads(records[0].read_text(encoding="utf-8"))["status"], "error")

    def test_rename_delete_and_empty_sidebar_behavior(self):
        self.assertEqual(self.app.sessions.store.recent(), [])
        self.app.sessions.rename(self.session_id, "後端練習")
        self.assertEqual(self.app.sessions.store.recent()[0]["title"], "後端練習")
        self.app.chat.send(self.session_id, "開始")
        self.assertEqual(self.app.sessions.get(self.session_id)["title"], "後端練習")
        self.app.sessions.delete(self.session_id)
        with self.assertRaises(FileNotFoundError):
            self.app.sessions.get(self.session_id)

    def test_documents_can_be_added_after_a_turn(self):
        self.app.chat.send(self.session_id, "開始")
        session = self.app.sessions.attach(self.session_id, "new.txt", b"new content")
        self.assertEqual(len(session["documents"]), 1)
        self.assertEqual(len(session["turns"]), 1)

    def test_invalid_import_does_not_create_a_session(self):
        with self.assertRaises(ValueError):
            self.app.sessions.import_bundle({"schema_version": 1, "session": {"turns": [{}]}})
        self.assertEqual(self.app.sessions.store.recent(), [])

    def test_rejects_invalid_generation_options(self):
        for value in ({"temperature": float("nan")}, {"max_tokens": True}, {"top_p": 0}, {"unknown": 1}):
            with self.subTest(value=value), self.assertRaises(ValueError):
                GenerationOptions.parse(value)

    def test_bounds_context_by_complete_recent_turns(self):
        history = [{"question": "older" * 20, "answer": "a" * 100}, {"question": "recent", "answer": "answer"}]
        result = build_messages("sys", history, "current", [], 40)
        self.assertEqual([item["content"] for item in result], ["sys", "recent", "answer", "current"])

    def test_text_and_pdf_import(self):
        self.assertEqual(extract_text("a.txt", "你好".encode("gb18030")), "你好")
        with self.assertRaises(ValueError):
            extract_text("bad.pdf", b"invalid PDF")
        from pypdf import PdfWriter
        from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject
        blank = io.BytesIO()
        writer = PdfWriter()
        writer.add_blank_page(width=300, height=300)
        writer.write(blank)
        with self.assertRaisesRegex(ValueError, "OCR"):
            extract_text("scan.pdf", blank.getvalue())
        page = writer.pages[0]
        font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                                 NameObject("/Subtype"): NameObject("/Type1"),
                                 NameObject("/BaseFont"): NameObject("/Helvetica")})
        page[NameObject("/Resources")] = DictionaryObject({NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
        content = DecodedStreamObject()
        content.set_data(b"BT /F1 12 Tf 20 200 Td (Python resume) Tj ET")
        page[NameObject("/Contents")] = writer._add_object(content)
        readable = io.BytesIO()
        writer.write(readable)
        self.assertIn("Python resume", extract_text("resume.pdf", readable.getvalue()))

    def test_markdown_sanitizes_html_links_and_preserves_math(self):
        html = render_markdown(r"**bold** <script>alert(1)</script> [bad](javascript:alert(1)) \(x+1\)")
        self.assertIn("<strong>bold</strong>", html)
        self.assertNotIn("<script>", html)
        self.assertNotIn('href="javascript:', html)
        self.assertIn(r"\(x+1\)", html)

    def test_math_preserves_subscripts_alignment_and_backslashes(self):
        expression = r"\[\begin{aligned}x_{i} &= a*b \\ y &= \frac{1}{2}\end{aligned}\]"
        rendered = render_markdown("Before\n" + expression + "\nAfter")
        self.assertIn(expression.replace("&", "&amp;"), rendered)
        self.assertNotIn("<em>", rendered)
        self.assertIn("<p>Before</p>", rendered)
        self.assertIn("<p>After</p>", rendered)

    def test_math_cannot_inject_html_and_code_remains_code(self):
        rendered = render_markdown(r"\(<img src=x onerror=alert(1)>\) and `\(x_i\)`")
        self.assertNotIn("<img", rendered)
        self.assertIn("&lt;img", rendered)
        self.assertIn(r"<code>\(x_i\)</code>", rendered)

    def test_configuration_is_project_local_and_environment_wins(self):
        (self.root / ".env").write_text("DEEPSEEK_API_KEY=local-key\nDEEPSEEK_MODEL=custom\nINTERVIEW_DATA_DIR=storage", encoding="utf-8")
        with patch.dict(os.environ, {"DEEPSEEK_API_KEY": "env-key"}, clear=True):
            settings = Settings.load(self.root)
        self.assertEqual(settings.api_key, "env-key")
        self.assertEqual(settings.model, "custom")
        self.assertEqual(settings.data_dir, (self.root / "storage").resolve())
        self.assertNotIn("env-key", repr(settings))


class TransportTests(unittest.TestCase):
    def test_cloud_stream_reassembles_unicode_and_usage(self):
        events = [
            {"model": "server-model", "choices": [{"delta": {"content": "你好"}}]},
            {"choices": [{"delta": {"content": "世界"}, "finish_reason": "stop"}], "usage": {"total_tokens": 12}},
        ]
        raw = b": keepalive\n" + b"".join(("data: " + json.dumps(item, ensure_ascii=False) + "\n\n").encode() for item in events) + b"data: [DONE]\n"
        captured = []
        def open_response(request, timeout):
            captured.append(request)
            return io.BytesIO(raw)
        model = DeepSeekModel(Settings(Path("unused"), api_key="test-key"), opener=open_response)
        pieces = []
        result = model.stream([{"role": "user", "content": "測試"}], GenerationOptions(), pieces.append)
        self.assertEqual(result.text, "你好世界")
        self.assertEqual(result.model, "server-model")
        self.assertEqual(result.usage["total_tokens"], 12)
        self.assertEqual("".join(pieces), result.text)
        self.assertTrue(json.loads(captured[0].data)["stream"])

    def test_incomplete_cloud_stream_raises(self):
        model = DeepSeekModel(Settings(Path("unused")), opener=lambda *a, **k: io.BytesIO(b'data: {"choices":[{"delta":{"content":"partial"}}]}\n'))
        with self.assertRaises(ModelError):
            model.stream([], GenerationOptions(), lambda delta: None)


class HTTPTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.app = create_application(Settings(Path(self.temporary.name)), model=RecordingModel())
        self.server = create_server(self.app, 0)
        self.app = self.server.accounts.application({"X-Guest-Token": "a"*32})[0]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_port}"

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join()

    def call(self, path, method="GET", body=None, headers=None):
        request = urllib.request.Request(self.base + path, method=method,
                  data=None if body is None else json.dumps(body).encode(),
                  headers={"Content-Type": "application/json", "X-Guest-Token": "a"*32, **(headers or {})})
        return urllib.request.urlopen(request, timeout=5)

    def test_real_http_stream_and_restore(self):
        with self.call("/api/sessions", "POST") as response:
            session = json.load(response)
        sid = session["id"]
        with self.call(f"/api/sessions/{sid}/messages", "POST", {"message": "開始面試"}) as response:
            self.assertIn("application/x-ndjson", response.headers["Content-Type"])
            events = [json.loads(line) for line in response]
        self.assertEqual(events[-1]["type"], "done")
        self.assertEqual(events[-1]["turn"]["answer"], "第一段第二段")
        with self.call(f"/api/sessions/{sid}") as response:
            self.assertEqual(len(json.load(response)["turns"]), 1)

    def test_static_modules_and_error_statuses(self):
        for path in ("/", "/static/js/app.js", "/static/js/markdown.js", "/static/katex/katex.min.js"):
            with self.call(path) as response:
                self.assertEqual(response.status, 200)
        with self.assertRaises(urllib.error.HTTPError) as invalid:
            self.call("/api/sessions/bad")
        self.assertEqual(invalid.exception.code, 400)
        invalid.exception.close()
        with self.assertRaises(urllib.error.HTTPError) as missing:
            self.call("/api/no-such-route")
        self.assertEqual(missing.exception.code, 404)
        missing.exception.close()

    def test_document_attach_over_json_api(self):
        with self.call("/api/sessions", "POST") as response:
            sid = json.load(response)["id"]
        with self.call(f"/api/sessions/{sid}/documents", "POST", {
            "name": "履歷.txt", "content_base64": base64.b64encode(b"Python backend").decode(),
        }) as response:
            self.assertEqual(json.load(response)["pending_documents"][0]["name"], "履歷.txt")

    def test_invalid_json_and_cross_origin_requests(self):
        with self.assertRaises(urllib.error.HTTPError) as invalid:
            self.call("/api/sessions", "POST", [], {})
        self.assertEqual(invalid.exception.code, 400)
        invalid.exception.close()
        with self.assertRaises(urllib.error.HTTPError) as cross_origin:
            self.call("/api/sessions", "POST", {}, {"Origin": "http://other.example"})
        self.assertEqual(cross_origin.exception.code, 403)
        cross_origin.exception.close()

    def test_stream_failure_returns_error_event_and_preserves_transcript(self):
        with self.call("/api/sessions", "POST") as response:
            sid = json.load(response)["id"]
        def fail(messages, options, on_delta, on_reasoning=lambda text: None):
            on_delta("未完成")
            raise ModelError("modelDisconnected")
        self.app.chat.model.stream = fail
        with self.call(f"/api/sessions/{sid}/messages", "POST", {"message": "測試"}) as response:
            events = [json.loads(line) for line in response]
        self.assertEqual(events[-1]['type'], 'done')
        self.assertEqual(events[-1]['task']['state'], 'failed')
        self.assertEqual(events[-1]['task']['error'], 'modelDisconnected')
        self.assertEqual(self.app.sessions.get(sid)["turns"], [])


if __name__ == "__main__":
    unittest.main()
