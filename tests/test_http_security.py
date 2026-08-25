import json
from http.client import HTTPConnection
from pathlib import Path
import socket
import sys
import tempfile
import threading
import time
import unittest
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from unittest.mock import patch


APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))
import server  # noqa: E402
from conversation_service import ConversationError, ConversationManager, FakeConversationRunner  # noqa: E402


class FailThenSuccessRunner:
    def __init__(self):
        self.outcomes = [ConversationError("测试失败"), "重试成功"]

    def run(self, *, prompt, workspace, environment, model, cancelled):
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


class HttpSecurityTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temporary.name) / "workspace"
        server.ensure_workspace(self.workspace)
        self.original_conversation_manager = server.CONVERSATION_MANAGER
        server.CONVERSATION_MANAGER = ConversationManager(FakeConversationRunner("HTTP 测试回答"))
        self.http_server = server.create_http_server(self.workspace, "127.0.0.1", 0)
        self.thread = threading.Thread(target=self.http_server.serve_forever, daemon=True)
        self.thread.start()
        host, port = self.http_server.server_address[:2]
        self.base_url = f"http://{host}:{port}"

    def tearDown(self):
        self.http_server.shutdown()
        self.thread.join(timeout=5)
        self.http_server.server_close()
        server.CONVERSATION_MANAGER = self.original_conversation_manager
        self.temporary.cleanup()

    def test_health_endpoint_works_on_ephemeral_server(self):
        with urlopen(f"{self.base_url}/api/health", timeout=5) as response:
            payload = json.loads(response.read().decode("utf-8"))

        self.assertEqual(response.status, 200)
        self.assertEqual(payload["status"], "ok")

    def test_conversation_lifecycle_isolated_and_cancellable(self):
        status, _, body = self.json_request("/api/conversations", {"title": "组合问答"})
        self.assertEqual(status, 201)
        conversation = json.loads(body)["conversation"]
        conversation_id = conversation["id"]
        status, _, body = self.request(f"/api/conversations/{conversation_id}")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["conversation"]["id"], conversation_id)
        status, _, body = self.json_request(
            f"/api/conversations/{conversation_id}/messages",
            {"content": "请给出一个测试回答", "model": "gpt-5.6-terra"},
        )
        self.assertEqual(status, 202)
        for _ in range(50):
            status, _, body = self.request(f"/api/conversations/{conversation_id}")
            record = json.loads(body)["conversation"]
            if record["status"] == "completed":
                break
            time.sleep(0.01)
        self.assertEqual(record["messages"][-1]["content"], "HTTP 测试回答")
        self.assertNotIn("COMPANY_API_KEY", body.decode("utf-8"))
        context_path = self.workspace / "conversations" / conversation_id / "context.json"
        self.assertTrue(context_path.is_file())
        context_text = context_path.read_text(encoding="utf-8")
        self.assertIn("conversation-context-v1", context_text)
        self.assertIn("current_discipline", context_text)
        self.assertNotIn("COMPANY_API_KEY", context_text)

    def test_conversation_archive_restore_retry_and_busy_archive_guard(self):
        status, _, body = self.json_request("/api/conversations", {"title": "可归档问答"})
        self.assertEqual(status, 201)
        conversation_id = json.loads(body)["conversation"]["id"]

        status, _, body = self.json_request(f"/api/conversations/{conversation_id}/archive", {})
        self.assertEqual(status, 200)
        archived = json.loads(body)["conversation"]
        self.assertTrue(archived["archived"])
        self.assertEqual(archived["status"], "idle")

        status, _, body = self.request("/api/conversations")
        self.assertEqual(status, 200)
        self.assertNotIn(conversation_id, {item["id"] for item in json.loads(body)["items"]})
        status, _, body = self.request("/api/conversations?archived=true")
        self.assertEqual(status, 200)
        self.assertIn(conversation_id, {item["id"] for item in json.loads(body)["items"]})

        status, _, body = self.json_request(
            f"/api/conversations/{conversation_id}/messages",
            {"content": "归档期间不可发送", "model": "gpt-5.6-terra"},
        )
        self.assertEqual(status, 400)
        self.assertIn("只读", body.decode("utf-8"))

        status, _, body = self.json_request(f"/api/conversations/{conversation_id}/restore", {})
        self.assertEqual(status, 200)
        self.assertFalse(json.loads(body)["conversation"]["archived"])
        status, _, body = self.json_request(
            f"/api/conversations/{conversation_id}/messages",
            {"content": "恢复后发送问题", "model": "gpt-5.6-terra"},
        )
        self.assertEqual(status, 202)
        for _ in range(50):
            status, _, body = self.request(f"/api/conversations/{conversation_id}")
            record = json.loads(body)["conversation"]
            if record["status"] == "completed":
                break
            time.sleep(0.01)
        self.assertEqual(record["status"], "completed")
        status, _, body = self.json_request(f"/api/conversations/{conversation_id}/archive", {})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["conversation"]["status"], "completed")
        self.assertEqual(len(json.loads(body)["conversation"]["messages"]), 2)

        original_manager = server.CONVERSATION_MANAGER
        server.CONVERSATION_MANAGER = ConversationManager(FakeConversationRunner("慢回答", delay=0.2))
        try:
            status, _, body = self.json_request("/api/conversations", {"title": "运行中不可归档"})
            self.assertEqual(status, 201)
            busy_id = json.loads(body)["conversation"]["id"]
            status, _, _ = self.json_request(
                f"/api/conversations/{busy_id}/messages",
                {"content": "等待取消", "model": "gpt-5.6-terra"},
            )
            self.assertEqual(status, 202)
            status, _, body = self.json_request(f"/api/conversations/{busy_id}/archive", {})
            self.assertEqual(status, 400)
            self.assertIn("不可归档", body.decode("utf-8"))
            status, _, _ = self.json_request(f"/api/conversations/{busy_id}/cancel", {})
            self.assertEqual(status, 200)
        finally:
            server.CONVERSATION_MANAGER = original_manager

    def test_conversation_retry_endpoint_reuses_user_message(self):
        original_manager = server.CONVERSATION_MANAGER
        server.CONVERSATION_MANAGER = ConversationManager(FailThenSuccessRunner())
        try:
            status, _, body = self.json_request("/api/conversations", {"title": "失败可重试"})
            self.assertEqual(status, 201)
            conversation_id = json.loads(body)["conversation"]["id"]
            status, _, _ = self.json_request(
                f"/api/conversations/{conversation_id}/messages",
                {"content": "原始问题", "model": "gpt-5.6-terra"},
            )
            self.assertEqual(status, 202)
            for _ in range(50):
                status, _, body = self.request(f"/api/conversations/{conversation_id}")
                record = json.loads(body)["conversation"]
                if record["status"] == "failed":
                    break
                time.sleep(0.01)
            self.assertEqual(record["status"], "failed")
            self.assertEqual(record["attempt_count"], 1)
            status, _, body = self.json_request(
                f"/api/conversations/{conversation_id}/retry",
                {"model": "gpt-5.6-terra"},
            )
            self.assertEqual(status, 202)
            self.assertEqual(json.loads(body)["conversation"]["attempt_count"], 2)
            for _ in range(50):
                status, _, body = self.request(f"/api/conversations/{conversation_id}")
                record = json.loads(body)["conversation"]
                if record["status"] == "completed":
                    break
                time.sleep(0.01)
            self.assertEqual([item["role"] for item in record["messages"]], ["user", "assistant"])
            self.assertEqual(record["messages"][0]["content"], "原始问题")
        finally:
            server.CONVERSATION_MANAGER = original_manager

    def request(self, path, method="GET", headers=None, data=None):
        request = Request(f"{self.base_url}{path}", method=method, headers=headers or {}, data=data)
        try:
            with urlopen(request, timeout=2) as response:
                return response.status, response.headers, response.read()
        except HTTPError as error:
            try:
                return error.code, error.headers, error.read()
            finally:
                error.close()

    def json_request(self, path, payload, origin=None):
        headers = {"Content-Type": "application/json"}
        if origin is not None:
            headers["Origin"] = origin
        return self.request(path, method="POST", headers=headers, data=json.dumps(payload).encode("utf-8"))

    def raw_request(self, path, method="POST", headers=None, body=b"", content_length="auto"):
        connection_host, connection_port = self.http_server.server_address[:2]
        connection = HTTPConnection(connection_host, connection_port, timeout=2)
        request_headers = dict(headers or {})
        request_headers.setdefault("Host", f"{connection_host}:{connection_port}")
        if content_length == "auto":
            request_headers.setdefault("Content-Length", str(len(body)))
        elif content_length is not None:
            request_headers["Content-Length"] = str(content_length)
        try:
            connection.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
            for name, value in request_headers.items():
                connection.putheader(name, value)
            connection.endheaders()
            if body:
                connection.send(body)
            if connection.sock is not None:
                connection.sock.shutdown(socket.SHUT_WR)
            response = connection.getresponse()
            return response.status, response.headers, response.read()
        finally:
            connection.close()

    def workspace_snapshot(self):
        snapshot = {}
        for path in self.workspace.rglob("*"):
            relative = str(path.relative_to(self.workspace))
            snapshot[relative] = path.read_bytes() if path.is_file() else None
        return snapshot

    def test_public_assets_are_allowlisted(self):
        expected_types = {
            "/": "text/html",
            "/index.html": "text/html",
            "/app.js": "text/javascript",
            "/styles.css": "text/css",
            "/report-links.css": "text/css",
            "/market-snapshot.css": "text/css",
            "/macro-context.css": "text/css",
            "/trend-monitor.css": "text/css",
            "/conversation.css": "text/css",
            "/conversation-guardrail.css": "text/css",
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

    def test_same_origin_post_reaches_normal_validation(self):
        status, _, body = self.json_request(
            "/api/analysis-preflight",
            {"market": "a-share", "analysis_type": "morning"},
            origin=self.base_url,
        )
        self.assertEqual(status, 200)
        self.assertIn(b"can_start", body)

    def test_foreign_origin_cannot_mutate_workspace(self):
        before = self.workspace_snapshot()
        status, _, _ = self.json_request(
            "/api/market",
            {"market": "a-share", "positions": [], "watchlist": []},
            origin="http://foreign.example",
        )
        after = self.workspace_snapshot()

        self.assertEqual(status, 403)
        self.assertEqual(after, before)

    def test_null_and_malformed_origins_are_rejected(self):
        for origin in ("null", "not-an-origin", "http://foreign.example/path"):
            with self.subTest(origin=origin):
                status, _, _ = self.json_request(
                    "/api/analysis-preflight",
                    {"market": "a-share", "analysis_type": "morning"},
                    origin=origin,
                )
                self.assertEqual(status, 403)

    def test_missing_origin_remains_available_to_local_api_clients(self):
        status, _, body = self.json_request(
            "/api/analysis-preflight",
            {"market": "a-share", "analysis_type": "morning"},
        )
        self.assertEqual(status, 200)
        self.assertIn(b"can_start", body)

    def test_options_from_foreign_origin_is_rejected_without_permissive_cors(self):
        status, headers, _ = self.request(
            "/api/analysis-preflight",
            method="OPTIONS",
            headers={"Origin": "http://foreign.example"},
        )
        self.assertEqual(status, 403)
        self.assertNotIn("Access-Control-Allow-Origin", headers)

    def test_foreign_origin_delete_is_rejected_before_workspace_access(self):
        before = self.workspace_snapshot()
        status, _, _ = self.request(
            "/api/analyses/missing-run",
            method="DELETE",
            headers={"Origin": "http://foreign.example"},
        )
        after = self.workspace_snapshot()

        self.assertEqual(status, 403)
        self.assertEqual(after, before)

    def test_oversized_body_is_rejected_before_read(self):
        started = time.monotonic()
        status, _, _ = self.raw_request(
            "/api/analysis-preflight",
            headers={"Content-Type": "application/json"},
            body=b"{}",
            content_length=1_048_577,
        )
        self.assertLess(time.monotonic() - started, 1.5)
        self.assertEqual(status, 413)

    def test_invalid_json_requests_are_rejected(self):
        nested = {}
        for _ in range(13):
            nested = {"nested": nested}
        cases = (
            ("missing content length", {"Content-Type": "application/json"}, b"{}", None),
            ("negative content length", {"Content-Type": "application/json"}, b"", -1),
            ("non-numeric content length", {"Content-Type": "application/json"}, b"", "abc"),
            ("non-json body", {"Content-Type": "text/plain"}, b"{}", "auto"),
            ("invalid utf8", {"Content-Type": "application/json"}, b"\xff", "auto"),
            ("invalid json", {"Content-Type": "application/json"}, b"{", "auto"),
            ("array root", {"Content-Type": "application/json"}, b"[]", "auto"),
            ("excessive nesting", {"Content-Type": "application/json"}, json.dumps(nested).encode("utf-8"), "auto"),
            ("oversized string", {"Content-Type": "application/json"}, json.dumps({"value": "x" * (64 * 1024 + 1)}).encode("utf-8"), "auto"),
            ("oversized collection", {"Content-Type": "application/json"}, json.dumps({"items": [0] * 10_001}).encode("utf-8"), "auto"),
        )
        for label, headers, body, content_length in cases:
            with self.subTest(label=label):
                status, _, _ = self.raw_request(
                    "/api/analysis-preflight",
                    headers=headers,
                    body=body,
                    content_length=content_length,
                )
                self.assertEqual(status, 400)

    def test_non_loopback_bind_is_rejected(self):
        for host in ("127.0.0.1", "localhost", "::1"):
            with self.subTest(host=host):
                self.assertEqual(server.validate_bind_host(host), host)

        for host in ("0.0.0.0", "127.0.0.2", "::", "192.168.1.20", "8.8.8.8", "example.test"):
            with self.subTest(host=host):
                with self.assertRaisesRegex(ValueError, "CLOUD-01"):
                    server.validate_bind_host(host)

    def test_main_rejects_non_loopback_before_workspace_side_effects(self):
        with patch.object(sys, "argv", ["server.py", "--host", "0.0.0.0", "--workspace", str(self.workspace / "must-not-exist")]), \
             patch.object(server, "ensure_workspace") as ensure_workspace, \
             patch.object(server, "start_analysis_worker") as start_worker, \
             patch.object(server, "recover_pending_analyses") as recover:
            with self.assertRaises(SystemExit) as raised:
                server.main()

        self.assertEqual(raised.exception.code, 2)
        ensure_workspace.assert_not_called()
        start_worker.assert_not_called()
        recover.assert_not_called()


if __name__ == "__main__":
    unittest.main()
