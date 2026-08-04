import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen


APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))
import server  # noqa: E402


class HttpSecurityTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temporary.name) / "workspace"
        server.ensure_workspace(self.workspace)
        self.http_server = server.create_http_server(self.workspace, "127.0.0.1", 0)
        self.thread = threading.Thread(target=self.http_server.serve_forever, daemon=True)
        self.thread.start()
        host, port = self.http_server.server_address[:2]
        self.base_url = f"http://{host}:{port}"

    def tearDown(self):
        self.http_server.shutdown()
        self.thread.join(timeout=5)
        self.http_server.server_close()
        self.temporary.cleanup()

    def test_health_endpoint_works_on_ephemeral_server(self):
        with urlopen(f"{self.base_url}/api/health", timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))

        self.assertEqual(response.status, 200)
        self.assertEqual(payload["status"], "ok")

    def request(self, path, method="GET"):
        request = Request(f"{self.base_url}{path}", method=method)
        try:
            with urlopen(request, timeout=5) as response:
                return response.status, response.headers, response.read()
        except HTTPError as error:
            return error.code, error.headers, error.read()

    def test_public_assets_are_allowlisted(self):
        expected_types = {
            "/": "text/html",
            "/index.html": "text/html",
            "/app.js": "text/javascript",
            "/styles.css": "text/css",
            "/report-links.css": "text/css",
            "/market-snapshot.css": "text/css",
        }
        for path, content_type in expected_types.items():
            with self.subTest(path=path):
                status, headers, body = self.request(path)
                self.assertEqual(status, 200)
                self.assertTrue(headers.get_content_type().startswith(content_type))
                self.assertTrue(body)

        status, headers, body = self.request("/app.js?cache=1")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get_content_type(), "text/javascript")
        self.assertTrue(body)

    def test_private_project_files_are_not_served(self):
        for path in (
            "/.git/config",
            "/server.py",
            "/../server.py",
            "/%2e%2e/server.py",
            "/README.md",
            "/skills/manifest.json",
            "/unknown-private-path",
        ):
            with self.subTest(path=path):
                status, _, body = self.request(path)
                self.assertEqual(status, 404)
                self.assertNotIn(b"Local-first server", body)

        status, _, body = self.request("/server.py", method="HEAD")
        self.assertEqual(status, 404)
        self.assertEqual(body, b"")


if __name__ == "__main__":
    unittest.main()
