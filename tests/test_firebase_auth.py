import json
from http.client import HTTPConnection
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch


APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))
import server  # noqa: E402
from auth import AuthenticatedUser, CredentialVault, FirebaseAuthenticator, UserWorkspaceRegistry  # noqa: E402


class FirebaseAuthTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temporary.name) / "workspace"
        self.key_file = Path(self.temporary.name) / "fernet.key"
        self.key_file.write_text(CredentialVault.generate_key(), encoding="utf-8")
        self.vault = CredentialVault.from_key_file(self.key_file)
        self.registry = UserWorkspaceRegistry(self.workspace, server.ensure_workspace)
        self.authenticator = FirebaseAuthenticator()
        self.authenticator._app = object()
        self.authenticator._auth_module = object()
        self.http_server = server.create_http_server(
            self.workspace,
            "127.0.0.1",
            0,
            authenticator=self.authenticator,
            registry=self.registry,
            vault=self.vault,
            firebase_web_config={"projectId": "investment-os-web"},
        )
        self.thread = threading.Thread(target=self.http_server.serve_forever, daemon=True)
        self.thread.start()
        host, port = self.http_server.server_address[:2]
        self.base_url = f"http://{host}:{port}"

    def tearDown(self):
        self.http_server.shutdown()
        self.thread.join(timeout=5)
        self.http_server.server_close()
        self.temporary.cleanup()

    def request(self, path, method="GET", headers=None, data=None):
        request = Request(f"{self.base_url}{path}", method=method, headers=headers or {}, data=data)
        try:
            with urlopen(request, timeout=3) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            try:
                return error.code, json.loads(error.read().decode("utf-8"))
            finally:
                error.close()

    def authenticated_headers(self, token="token-a"):
        return {"Authorization": f"Bearer {token}"}

    def mock_token(self, token):
        uid = "uid-alice" if token == "token-a" else "uid-bob"
        return {
            "uid": uid,
            "email": f"{uid}@example.com",
            "name": uid,
            "email_verified": True,
        }

    def test_private_api_rejects_missing_token(self):
        status, payload = self.request("/api/dashboard")
        self.assertEqual(status, 401)
        self.assertEqual(payload["code"], "auth_required")

    def test_public_auth_config_does_not_require_token(self):
        status, payload = self.request("/api/auth/config")
        self.assertEqual(status, 200)
        self.assertTrue(payload["auth_required"])
        self.assertEqual(payload["firebase"]["projectId"], "investment-os-web")

    def test_anonymous_health_remains_public(self):
        status, payload = self.request("/api/health")
        self.assertEqual(status, 200)
        self.assertEqual(payload["workspace"], "未登录")
        self.assertTrue(payload["auth_required"])

    @patch.object(FirebaseAuthenticator, "verify")
    def test_users_receive_distinct_workspaces(self, verify):
        verify.side_effect = lambda header: AuthenticatedUser(uid="uid-alice" if header.endswith("token-a") else "uid-bob")
        first_status, first = self.request("/api/dashboard", headers=self.authenticated_headers("token-a"))
        second_status, second = self.request("/api/dashboard", headers=self.authenticated_headers("token-b"))
        self.assertEqual(first_status, 200)
        self.assertEqual(second_status, 200)
        self.assertNotEqual(first["workspace"], second["workspace"])
        self.assertTrue((self.workspace / "users" / "uid-alice" / "workspace.yaml").is_file())
        self.assertTrue((self.workspace / "users" / "uid-bob" / "workspace.yaml").is_file())

    @patch.object(FirebaseAuthenticator, "verify")
    def test_authenticated_health_returns_user_workspace(self, verify):
        verify.return_value = AuthenticatedUser(uid="uid-alice")
        status, payload = self.request("/api/health", headers=self.authenticated_headers())
        self.assertEqual(status, 200)
        self.assertEqual(payload["workspace"], "用户工作区 · uid-alice")
        self.assertNotEqual(payload["workspace"], "未登录")

    @patch.object(FirebaseAuthenticator, "verify")
    def test_credential_store_never_returns_secret(self, verify):
        verify.return_value = AuthenticatedUser(uid="uid-alice")
        headers = {**self.authenticated_headers(), "Content-Type": "application/json"}
        status, payload = self.request(
            "/api/auth/credentials",
            method="POST",
            headers=headers,
            data=json.dumps({"model_api_key": "very-secret-value"}).encode("utf-8"),
        )
        self.assertEqual(status, 200)
        self.assertTrue(payload["configured"])
        self.assertNotIn("very-secret-value", json.dumps(payload))
        user_root = self.workspace / "users" / "uid-alice"
        encrypted = (user_root / "credentials.json").read_text(encoding="utf-8")
        self.assertNotIn("very-secret-value", encrypted)
        self.assertEqual(self.vault.load(user_root), "very-secret-value")

    @patch.object(FirebaseAuthenticator, "verify")
    def test_invalid_authorization_header_is_rejected(self, verify):
        verify.side_effect = server.AuthenticationError("登录状态无效或已过期，请重新登录")
        status, payload = self.request("/api/dashboard", headers={"Authorization": "Bearer bad"})
        self.assertEqual(status, 401)
        self.assertEqual(payload["code"], "auth_required")


if __name__ == "__main__":
    unittest.main()
