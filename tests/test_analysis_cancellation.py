import json
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from urllib.request import Request, urlopen


APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))

import analysis_executor  # noqa: E402
import server  # noqa: E402


class WaitingExecutor:
    def __init__(self):
        self.started = threading.Event()
        self.cancel_seen = threading.Event()

    def execute(self, spec, emit, cancelled):
        emit(analysis_executor.create_execution_event(
            run_id=spec.run_id, sequence=0, event_type="run.started", created_at="2026-08-24 10:00:00 CST"
        ))
        self.started.set()
        deadline = time.monotonic() + 3
        while time.monotonic() < deadline:
            if cancelled():
                self.cancel_seen.set()
                emit(analysis_executor.create_execution_event(
                    run_id=spec.run_id, sequence=1, event_type="run.cancelled", created_at="2026-08-24 10:00:01 CST"
                ))
                return analysis_executor.ExecutionResult("cancelled", None, 0.1)
            time.sleep(0.01)
        return analysis_executor.ExecutionResult("failed", 1, 3, "cancel was not observed")


class AnalysisCancellationTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temporary.name) / "workspace"
        self.paths = server.workspace_paths(self.workspace)
        server.ensure_workspace(self.workspace)

    def tearDown(self):
        self.temporary.cleanup()

    def create_run(self, run_id="cancel-001", status="queued"):
        run_dir = self.paths["analyses"] / "2026-08-24" / run_id
        record = {
            "id": run_id,
            "market": "a-share",
            "analysis_type": "research",
            "research_mode": "deep",
            "target": "600690 / 海尔智家",
            "notes": "",
            "network_supplement": False,
            "status": status,
            "created_at": "2026-08-24 10:00:00 CST",
            "execution_profile": {"runner": "test"},
        }
        server.write_json(run_dir / "record.json", record)
        server.write_json(run_dir / "context.json", {})
        return run_dir, record

    def test_active_registry_key_includes_workspace_root(self):
        other = server.workspace_paths(Path(self.temporary.name) / "other")
        first = server.analysis_run_key(self.paths, "same-id")
        second = server.analysis_run_key(other, "same-id")

        self.assertNotEqual(first, second)
        self.assertEqual(first[1], second[1])

    def test_queued_task_can_be_cancelled_without_executor(self):
        run_dir, _ = self.create_run()

        record = server.cancel_analysis(self.paths, "cancel-001")

        self.assertEqual(record["status"], "cancelled")
        self.assertIn("排队时取消", record["status_detail"])
        events = analysis_executor.read_execution_events(run_dir / "execution-events.jsonl")
        self.assertEqual(events[-1]["type"], "run.cancelled")

    def test_running_task_moves_through_cancelling_and_executor_observes_request(self):
        run_dir, record = self.create_run()
        executor = WaitingExecutor()
        worker = threading.Thread(target=server.execute_analysis, args=(self.paths, run_dir, record, executor))
        worker.start()
        self.assertTrue(executor.started.wait(timeout=2))

        cancelling = server.cancel_analysis(self.paths, "cancel-001")

        self.assertEqual(cancelling["status"], "cancelling")
        self.assertTrue(executor.cancel_seen.wait(timeout=2))
        worker.join(timeout=3)
        self.assertFalse(worker.is_alive())
        archived = server.read_json(run_dir / "record.json", {})
        self.assertEqual(archived["status"], "cancelled")
        self.assertFalse((run_dir / "result.md").exists())
        self.assertEqual(analysis_executor.read_execution_events(run_dir / "execution-events.jsonl")[-1]["type"], "run.cancelled")

    def test_http_cancel_and_event_polling_complete_one_isolated_flow(self):
        run_dir, record = self.create_run()
        executor = WaitingExecutor()
        worker = threading.Thread(target=server.execute_analysis, args=(self.paths, run_dir, record, executor))
        http_server = server.create_http_server(self.workspace, "127.0.0.1", 0)
        http_thread = threading.Thread(target=http_server.serve_forever, daemon=True)
        http_thread.start()
        worker.start()
        self.assertTrue(executor.started.wait(timeout=2))
        host, port = http_server.server_address[:2]
        try:
            request = Request(
                f"http://{host}:{port}/api/analyses/cancel-001/cancel",
                data=b"{}",
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            with urlopen(request, timeout=3) as response:
                cancellation = json.loads(response.read().decode("utf-8"))
            self.assertEqual(cancellation["record"]["status"], "cancelling")
            worker.join(timeout=3)
            self.assertFalse(worker.is_alive())
            with urlopen(f"http://{host}:{port}/api/analyses/cancel-001/events?after=-1", timeout=3) as response:
                progress = json.loads(response.read().decode("utf-8"))
            self.assertTrue(progress["terminal"])
            self.assertEqual(progress["status"], "cancelled")
            self.assertEqual(progress["events"][-1]["type"], "run.cancelled")
        finally:
            http_server.shutdown()
            http_thread.join(timeout=5)
            http_server.server_close()

    def test_terminal_and_duplicate_cancellation_are_rejected(self):
        for status in ("completed", "failed", "blocked", "cancelled", "cancelling"):
            with self.subTest(status=status):
                run_id = f"terminal-{status}"
                self.create_run(run_id, status)
                with self.assertRaises(ValueError):
                    server.cancel_analysis(self.paths, run_id)

    def test_recovery_archives_cancelling_without_requeue(self):
        run_dir, _ = self.create_run(status="cancelling")

        server.recover_pending_analyses(self.paths)

        record = server.read_json(run_dir / "record.json", {})
        self.assertEqual(record["status"], "cancelled")
        self.assertIn("服务重启", record["status_detail"])
        events = analysis_executor.read_execution_events(run_dir / "execution-events.jsonl")
        self.assertEqual(events[-1]["type"], "run.cancelled")


if __name__ == "__main__":
    unittest.main()
