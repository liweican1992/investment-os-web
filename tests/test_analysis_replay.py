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
            with urlopen(request, timeout=2) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            try:
                return error.code, json.loads(error.read().decode("utf-8"))
            finally:
                error.close()

    def concurrent_posts(self, base_url, path, count=2):
        start = threading.Barrier(count, timeout=2)
        results = []
        results_lock = threading.Lock()

        def send():
            try:
                start.wait()
                result = self.post_json(base_url, path)
            except Exception as error:  # noqa: BLE001
                result = error
            with results_lock:
                results.append(result)

        threads = [threading.Thread(target=send, daemon=True) for _ in range(count)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=2)
        self.assertTrue(all(not thread.is_alive() for thread in threads))
        return results

    def add_source_read_barrier(self, source_dir):
        original_read_json = server.read_json
        source_read_barrier = threading.Barrier(2, timeout=0.5)

        def read_json_with_barrier(path, fallback):
            if Path(path) == source_dir / "record.json":
                try:
                    source_read_barrier.wait()
                except threading.BrokenBarrierError:
                    pass
            return original_read_json(path, fallback)

        return read_json_with_barrier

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
        frozen = {"market_data": {"frozen": True}, "macro_context": {"schema": "investment-os/macro-context-v1", "marker": "source"}, "audit_marker": "retain"}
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
        self.assertEqual(new_context["macro_context"], frozen["macro_context"])
        self.assertNotEqual(new_record["id"], source["id"])

    def test_retry_endpoint_reserves_source_once_under_concurrency(self):
        source = self.source_fixture()
        source["id"] = "failed-concurrent"
        source["retry_count"] = 0
        source_dir = self.create_archive(source)
        base_url = self.start_server()

        with patch.object(server, "read_json", side_effect=self.add_source_read_barrier(source_dir)), \
             patch.object(server, "enqueue_analysis") as enqueue:
            results = self.concurrent_posts(base_url, "/api/analyses/failed-concurrent/retry")

        statuses = sorted(result[0] for result in results if isinstance(result, tuple))
        self.assertEqual(statuses, [202, 400])
        self.assertEqual(enqueue.call_count, 1)
        records = server.list_analyses(server.workspace_paths(self.workspace))
        self.assertEqual({record["id"] for record in records}, {"failed-concurrent", next(record["id"] for record in records if record["id"] != "failed-concurrent")})
        self.assertEqual(server.read_json(source_dir / "record.json", {})["retry_count"], 1)

    def test_regenerate_endpoint_preserves_execution_intent_and_frozen_context(self):
        source = self.source_fixture()
        source.update({"id": "legacy-research", "analysis_type": "research", "status": "completed"})
        frozen = {"market_data": {"frozen": True}, "macro_context": {"schema": "investment-os/macro-context-v1", "marker": "source"}, "audit_marker": "retain"}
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
        self.assertEqual(new_context["macro_context"], frozen["macro_context"])
        self.assertNotEqual(new_record["id"], source["id"])

    def test_regenerate_endpoint_reserves_source_once_under_concurrency(self):
        source = self.source_fixture()
        source.update({"id": "legacy-concurrent", "analysis_type": "research", "status": "completed"})
        source_dir = self.create_archive(
            source,
            {"schema": "investment-os/analysis-context-v1", "request": source, "audit_marker": "retain"},
            result="已完成并准出\n",
        )
        base_url = self.start_server()

        with patch.object(server, "read_json", side_effect=self.add_source_read_barrier(source_dir)), \
             patch.object(server, "enqueue_analysis") as enqueue:
            results = self.concurrent_posts(base_url, "/api/analyses/legacy-concurrent/regenerate")

        statuses = sorted(result[0] for result in results if isinstance(result, tuple))
        self.assertEqual(statuses, [202, 400])
        self.assertEqual(enqueue.call_count, 1)
        records = server.list_analyses(server.workspace_paths(self.workspace))
        self.assertEqual(len(records), 2)
        self.assertEqual(server.read_json(source_dir / "record.json", {}).get("regenerated_by") is not None, True)


if __name__ == "__main__":
    unittest.main()
