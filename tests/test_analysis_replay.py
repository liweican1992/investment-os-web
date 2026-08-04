import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen


APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))
import server  # noqa: E402


class AnalysisReplayTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temporary.name) / "workspace"
        server.ensure_workspace(self.workspace)
        self.http_server = None
        self.http_thread = None

    def tearDown(self):
        if self.http_server is not None:
            self.http_server.shutdown()
            self.http_thread.join(timeout=5)
            self.http_server.server_close()
        self.temporary.cleanup()

    def source_fixture(self):
        return {
            "market": "us",
            "analysis_type": "close-review",
            "research_mode": "deep",
            "research_mode_label": "完整深度研究",
            "research_bundle_id": "bundle-1",
            "network_supplement": True,
            "execution_profile": {"sandbox": "workspace-write", "network": True},
            "target": "NVDA",
            "notes": "keep me",
            "instrument_key": "us:NVDA",
            "profile_requested": True,
            "discipline_draft_requested": True,
            "generator_preferences": {"position_role": "core"},
            "created_at": "old",
            "status": "failed",
        }

    def create_archive(self, record, context=None, result=None):
        run_dir = self.workspace / "analyses" / "2026-08-04" / str(record["id"])
        server.write_json(run_dir / "record.json", record)
        server.write_json(run_dir / "context.json", context or {"request": record, "frozen": {"keep": True}})
        if result is not None:
            (run_dir / "result.md").write_text(result, encoding="utf-8")
        return run_dir

    def start_server(self):
        self.http_server = server.create_http_server(self.workspace, "127.0.0.1", 0)
        self.http_thread = threading.Thread(target=self.http_server.serve_forever, daemon=True)
        self.http_thread.start()
        host, port = self.http_server.server_address[:2]
        return f"http://{host}:{port}"

    def post_json(self, base_url, path, payload=None):
        body = json.dumps(payload or {}).encode("utf-8")
        request = Request(
            f"{base_url}{path}",
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urlopen(request, timeout=5) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            return error.code, json.loads(error.read().decode("utf-8"))

    def test_replay_helper_copies_execution_intent_deeply(self):
        source = self.source_fixture()
        replay = server.replay_analysis_record(source, "new-run", "retry_of", "old-run")

        for field in server.REPLAYABLE_ANALYSIS_FIELDS:
            self.assertEqual(replay[field], source[field])
        self.assertEqual(replay["id"], "new-run")
        self.assertEqual(replay["retry_of"], "old-run")
        self.assertNotIn("created_at", replay)
        self.assertNotIn("status", replay)
        self.assertNotIn("retry_count", replay)

        replay["execution_profile"]["network"] = False
        replay["generator_preferences"]["position_role"] = "satellite"
        self.assertTrue(source["execution_profile"]["network"])
        self.assertEqual(source["generator_preferences"]["position_role"], "core")

    def test_replay_helper_recomputes_profile_for_legacy_record(self):
        source = self.source_fixture()
        source.pop("execution_profile")

        replay = server.replay_analysis_record(source, "legacy-run", "regenerated_from", "old-run")

        self.assertEqual(replay["execution_profile"], server.execution_profile("close-review", True))

    def test_retry_endpoint_preserves_execution_intent_and_frozen_context(self):
        source = self.source_fixture()
        source["id"] = "failed-source"
        source["retry_count"] = 0
        frozen = {"market_data": {"frozen": True}, "audit_marker": "retain"}
        self.create_archive(source, {"schema": "investment-os/analysis-context-v1", "request": source, **frozen})
        base_url = self.start_server()

        with patch.object(server, "enqueue_analysis") as enqueue:
            status, payload = self.post_json(base_url, "/api/analyses/failed-source/retry")

        self.assertEqual(status, 202)
        enqueue.assert_called_once()
        new_id = payload["record"]["id"]
        run_dir = server.analysis_path(server.workspace_paths(self.workspace), new_id)
        new_record = server.read_json(run_dir / "record.json", {})
        new_context = server.read_json(run_dir / "context.json", {})
        for field in server.REPLAYABLE_ANALYSIS_FIELDS:
            self.assertEqual(new_record[field], source[field])
            self.assertEqual(new_context["request"][field], source[field])
        self.assertEqual(new_record["retry_of"], "failed-source")
        self.assertEqual(new_record["retry_count"], 1)
        self.assertEqual(new_record["status"], "queued")
        self.assertEqual(new_context["audit_marker"], "retain")
        self.assertNotEqual(new_record["id"], source["id"])

    def test_regenerate_endpoint_preserves_execution_intent_and_frozen_context(self):
        source = self.source_fixture()
        source.update({"id": "legacy-research", "analysis_type": "research", "status": "completed"})
        frozen = {"market_data": {"frozen": True}, "audit_marker": "retain"}
        self.create_archive(
            source,
            {"schema": "investment-os/analysis-context-v1", "request": source, **frozen},
            result="已完成并准出\n",
        )
        base_url = self.start_server()

        with patch.object(server, "enqueue_analysis") as enqueue:
            status, payload = self.post_json(base_url, "/api/analyses/legacy-research/regenerate")

        self.assertEqual(status, 202)
        enqueue.assert_called_once()
        new_id = payload["record"]["id"]
        run_dir = server.analysis_path(server.workspace_paths(self.workspace), new_id)
        new_record = server.read_json(run_dir / "record.json", {})
        new_context = server.read_json(run_dir / "context.json", {})
        for field in server.REPLAYABLE_ANALYSIS_FIELDS:
            self.assertEqual(new_record[field], source[field])
            self.assertEqual(new_context["request"][field], source[field])
        self.assertEqual(new_record["regenerated_from"], "legacy-research")
        self.assertEqual(new_record["status"], "queued")
        self.assertEqual(new_context["audit_marker"], "retain")
        self.assertNotEqual(new_record["id"], source["id"])


if __name__ == "__main__":
    unittest.main()
