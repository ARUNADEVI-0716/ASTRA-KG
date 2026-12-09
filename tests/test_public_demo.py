"""Focused tests for anonymous hosted demo admission."""

from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.services import load_settings
from knowledge_graph.config import ConfigError
from retrieval.graph_rag import AssistantAnswer
from retrieval.rag_routing import Context


BASE = {"ASTRA_API_MODE": "public-demo", "ASTRA_API_ALLOWED_HOSTS": "testserver",
        "ASTRA_API_SERVE_FRONTEND": "true", "ASTRA_API_REQUESTS_PER_MINUTE": "3",
        "ASTRA_API_CHAT_PER_MINUTE": "1"}


class PublicDemoTests(TestCase):
    def setUp(self):
        directory = Path(self.enterContext(TemporaryDirectory()))
        (directory / "assets").mkdir()
        (directory / "index.html").write_text("Fictional demo", encoding="utf-8")
        self.file = directory / "missing.env"
        settings = load_settings(self.file, BASE)
        assistant = Mock()
        assistant.answer.return_value = AssistantAnswer(
            "abstained", "unsupported", "Fictional answer", (), {}, (), (), (), Context(),
            "deterministic", "not_requested", 0, 0, 0, 0)
        services = SimpleNamespace(assistant=assistant, ready=lambda: {"status": "ready"})
        app = create_app(settings, frontend_dir=directory, service_context=lambda _: nullcontext(services))
        self.client = self.enterContext(TestClient(app, base_url="https://testserver"))
        self.assistant = assistant

    def test_anonymous_request_and_chat_quotas(self):
        self.assertEqual(self.client.get("/", headers={"Accept":"text/html"}).status_code, 200)
        self.assertEqual(self.client.get("/api/v1/health/live").status_code, 200)
        ready = "/api/v1/health/ready"
        self.assertEqual(self.client.get(ready).status_code, 200)
        chat = "/api/v1/chat"
        first = self.client.post(chat, json={"question":"Fictional mission"},
                                 headers={"Origin":"https://testserver"})
        self.assertEqual((first.status_code, first.json()["provider"]), (200, "deterministic"))
        self.assertEqual(self.client.post(chat,json={"question":"Fictional mission"}).status_code,429)
        self.assertEqual(self.client.get(ready).status_code,200)
        limited=self.client.get(ready,headers={"X-Forwarded-For":"192.0.2.7"})
        self.assertEqual((limited.status_code,limited.headers["retry-after"]),(429,"60"))
        self.assistant.answer.assert_called_once()

    def test_rejects_cross_origin_and_oversized_posts(self):
        path="/api/v1/chat"
        for origin in ("https://untrusted.example","null","http://testserver"):
            response=self.client.post(path,json={"question":"Fictional"},headers={"Origin":origin})
            self.assertEqual(response.status_code,403)
            self.assertNotIn("access-control-allow-origin",response.headers)
        self.assertEqual(self.client.post(path,content=b"x"*16385).status_code,413)
        self.assertEqual(self.client.get("/api/v1/health/live",headers={"Host":"untrusted.example"}).status_code,400)
        self.assistant.answer.assert_not_called()

    def test_public_configuration_fails_closed(self):
        for key,value in (("ASTRA_API_ENABLE_GEMINI","true"),("ASTRA_API_ACCESS_TOKEN","fictional-private-token"),
                          ("ASTRA_API_ALLOWED_HOSTS",""),("ASTRA_API_SERVE_FRONTEND","false"),
                          ("ASTRA_API_CORS_ORIGINS","https://other.example")):
            with self.subTest(setting=key), self.assertRaises(ConfigError):
                load_settings(self.file,{**BASE,key:value})
