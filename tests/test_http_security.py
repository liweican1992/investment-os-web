import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from urllib.request import urlopen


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


if __name__ == "__main__":
    unittest.main()
