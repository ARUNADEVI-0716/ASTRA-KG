"""Exercise the SPA-only authentication exemption without external dependencies."""

from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.services import Settings

TOKEN = "fictional-static-host-test-token-12345"
HTML = {"Accept": "text/html"}


class StaticFrontendTests(TestCase):
    def setUp(self):
        dist = Path(self.enterContext(TemporaryDirectory()))
        (dist / "assets").mkdir()
        (dist / "index.html").write_text("<h1>Fictional SPA fixture</h1>", encoding="utf8")
        (dist / "assets/app.js").write_text("/* Fictional bundle */", encoding="utf8")
        (dist / "orbital-banner.jpg").write_bytes(b"fixture image")
        (dist / ".env").write_text("fictional secret file", encoding="utf8")
        settings = Settings(production=True, token=TOKEN, hosts=("testserver",), serve_frontend=True,
                            request_limit=2, chat_limit=1)
        services = SimpleNamespace(ready=lambda: {"status": "ready"})
        app = create_app(settings, frontend_dir=dist, service_context=lambda _: nullcontext(services))
        self.client = self.enterContext(TestClient(app))
        self.auth = {**HTML, "Authorization": "Bearer " + TOKEN}

    def test_page_reload_assets_and_head_do_not_use_api_quota(self):
        for path in ("/", "/missions", "/graph"):
            with self.subTest(path=path):
                response = self.client.get(path, headers=HTML)
                self.assertEqual(response.status_code, 200)
                self.assertIn("Fictional SPA", response.text)
                self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(self.client.get("/assets/app.js").status_code, 200)
        self.assertEqual(self.client.head("/orbital-banner.jpg").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/health/live").status_code, 200)
        self.assertEqual(self.client.get("/api/v1/health/ready", headers=self.auth).status_code, 200)

    def test_api_and_reserved_paths_never_fall_back_to_html(self):
        self.assertEqual(self.client.get("/api/v1/health/ready", headers=HTML).status_code, 401)
        for path in ("/api/v1/does-not-exist", "/docs"):
            response = self.client.get(path, headers=self.auth)
            self.assertEqual(response.status_code, 404)
            self.assertEqual(response.json()["error"]["code"], "http_error")

    def test_missing_assets_and_hidden_files_are_not_served(self):
        for path in ("/assets/missing.js", "/missing.css", "/assets/%2e%2e/.env", "/.env"):
            response = self.client.get(path, headers=HTML)
            self.assertIn(response.status_code, (401, 404))
            self.assertNotIn("fictional secret", response.text)
        self.assertEqual(self.client.get("/missions").status_code, 404)

    def test_enabled_serving_requires_built_frontend(self):
        with TemporaryDirectory() as empty:
            with self.assertRaisesRegex(RuntimeError, "Build frontend/dist"):
                create_app(Settings(serve_frontend=True), frontend_dir=Path(empty))
