"""Synthetic production admission and disclosure regression tests."""

from contextlib import nullcontext
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.services import Settings, load_settings
from knowledge_graph.config import ConfigError

TOKEN = "fictional-viewer-token-for-offline-tests"
LIVE = "/api/v1/health/live"
READY = "/api/v1/health/ready"


class HostedApiTests(TestCase):
    def setUp(self):
        self.services = SimpleNamespace(ready=Mock(return_value={"status": "ready", "database_version": "5.fixture"}))
        settings = Settings(production=True, token=TOKEN, hosts=("testserver",),
                            cors_origins=("https://fixture.example",), request_limit=3, chat_limit=1)
        self.client = self.enterContext(TestClient(create_app(settings, service_context=lambda _: nullcontext(self.services))))
        self.auth = {"Authorization": "Bearer " + TOKEN}

    def test_requires_token_and_protects_docs(self):
        self.assertEqual(self.client.get(LIVE).json(), {"status": "alive"})
        self.assertEqual(self.client.get(READY).status_code, 401)
        self.assertEqual(self.client.get(READY, headers={"Authorization":"Bearer wrong"}).status_code, 401)
        self.services.ready.assert_not_called()
        ready = self.client.get(READY, headers=self.auth)
        self.assertEqual(ready.status_code, 200)
        self.assertEqual(ready.headers["Cache-Control"], "no-store")
        self.assertEqual(self.client.get("/docs", headers=self.auth).status_code, 404)

    def test_cors_preflight_and_host_allowlist(self):
        headers = {"Origin":"https://fixture.example", "Access-Control-Request-Method":"POST",
                   "Access-Control-Request-Headers":"authorization"}
        preflight = self.client.options("/api/v1/chat", headers=headers)
        self.assertEqual(preflight.status_code, 200)
        self.assertEqual(preflight.headers["access-control-allow-origin"], headers["Origin"])
        self.assertEqual(self.client.get(LIVE, headers={"Host":"untrusted.example"}).status_code, 400)
        self.assertNotIn("access-control-allow-origin",
                         self.client.options("/api/v1/chat", headers={**headers,"Origin":"https://untrusted.example"}).headers)

    def test_body_and_chat_limits_without_service_calls(self):
        path = "/api/v1/chat"
        too_large = self.client.post(path, content=b"x" * 16385, headers=self.auth)
        self.assertEqual(too_large.status_code, 413)
        rejected = self.client.post(path, json={"question":"Fixture question"}, headers=self.auth)
        self.assertEqual(rejected.status_code, 429)
        self.assertEqual(rejected.headers["Retry-After"], "60")
        self.assertEqual(self.client.get(READY, headers=self.auth).status_code, 200)

    def test_general_limit_ignores_untrusted_forwarding_header(self):
        for _ in range(3):
            self.assertEqual(self.client.get(READY, headers=self.auth).status_code, 200)
        self.assertEqual(self.client.get(READY, headers={**self.auth, "X-Forwarded-For":"192.0.2.3"}).status_code, 429)

    def test_production_rejects_missing_configuration(self):
        with self.assertRaises(ConfigError):
            load_settings(environment={"ASTRA_API_MODE":"production"})
        with self.assertRaises(ConfigError):
            Settings(production=True, token=TOKEN, hosts=("testserver",), cors_origins=("http://fixture.example",))
