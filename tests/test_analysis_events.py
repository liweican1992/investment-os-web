import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.request import urlopen


APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))

import analysis_executor  # noqa: E402
import server  # noqa: E402


class AnalysisEventTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temporary.name) / "workspace"
        self.paths = server.workspace_paths(self.workspace)
        server.ensure_workspace(self.workspace)

    def tearDown(self):
        self.temporary.cleanup()

    def create_run(self, run_id="events-001", status="running"):
        run_dir = self.paths["analyses"] / "2026-08-24" / run_id
        server.write_json(run_dir / "record.json", {
            "id": run_id,
            "market": "a-share",
            "analysis_type": "research",
            "research_mode": "deep",
            "status": status,
            "created_at": "2026-08-24 10:00:00 CST",
        })
        return run_dir

    def test_jsonl_reader_ignores_malformed_lines_and_keeps_unknown_valid_events(self):
        run_dir = self.create_run()
        path = run_dir / "execution-events.jsonl"
        known = analysis_executor.create_execution_event(
            run_id="events-001", sequence=0, event_type="run.started", created_at="2026-08-24 10:00:01 CST"
        )
        unknown = analysis_executor.create_execution_event(
            run_id="events-001", sequence=1, event_type="future.event", payload={"safe": True}, created_at="2026-08-24 10:00:02 CST"
        )
        path.write_text(
            json.dumps(known, ensure_ascii=False) + "\n" + "{broken\n" + json.dumps(unknown, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

        events = analysis_executor.read_execution_events(path, after=-1, limit=200)

        self.assertEqual([event["sequence"] for event in events], [0, 1])
        self.assertEqual(events[1]["type"], "future.event")

    def test_event_reader_applies_after_cursor_and_hard_limit(self):
        run_dir = self.create_run()
        path = run_dir / "execution-events.jsonl"
        for sequence in range(230):
            analysis_executor.append_execution_event(path, analysis_executor.create_execution_event(
                run_id="events-001",
                sequence=sequence,
                event_type="message.delta",
                payload={"text": f"message {sequence}"},
                created_at="2026-08-24 10:00:00 CST",
            ))

        events = analysis_executor.read_execution_events(path, after=9, limit=999)

        self.assertEqual(len(events), 200)
        self.assertEqual(events[0]["sequence"], 10)
        self.assertEqual(events[-1]["sequence"], 209)

    def test_codex_raw_items_map_to_safe_internal_progress_events(self):
        started = analysis_executor.codex_progress_events({
            "type": "item.started",
            "item": {"id": "item-1", "type": "command_execution", "command": "python report.py --api-key secret"},
        })
        completed = analysis_executor.codex_progress_events({
            "type": "item.completed",
            "item": {"id": "item-1", "type": "command_execution", "command": "python report.py --api-key secret"},
        })
        message = analysis_executor.codex_progress_events({
            "type": "item.completed",
            "item": {"id": "item-2", "type": "agent_message", "text": "正在核验公告与价格条件。"},
        })

        self.assertEqual(started, [("tool.started", {"name": "命令执行", "item_id": "item-1"})])
        self.assertEqual(completed, [("tool.completed", {"name": "命令执行", "item_id": "item-1"})])
        self.assertEqual(message[0][0], "message.delta")
        self.assertIn("核验公告", message[0][1]["text"])
        self.assertNotIn("secret", json.dumps(started + completed, ensure_ascii=False))

    def test_events_endpoint_is_incremental_and_reports_current_status(self):
        run_dir = self.create_run()
        path = run_dir / "execution-events.jsonl"
        for sequence in range(3):
            analysis_executor.append_execution_event(path, analysis_executor.create_execution_event(
                run_id="events-001",
                sequence=sequence,
                event_type="run.started" if sequence == 0 else "message.delta",
                payload={"text": f"step {sequence}"} if sequence else {},
                created_at="2026-08-24 10:00:00 CST",
            ))
        http_server = server.create_http_server(self.workspace, "127.0.0.1", 0)
        thread = threading.Thread(target=http_server.serve_forever, daemon=True)
        thread.start()
        host, port = http_server.server_address[:2]
        try:
            with urlopen(f"http://{host}:{port}/api/analyses/events-001/events?after=0", timeout=3) as response:
                payload = json.loads(response.read().decode("utf-8"))
        finally:
            http_server.shutdown()
            thread.join(timeout=5)
            http_server.server_close()

        self.assertEqual([event["sequence"] for event in payload["events"]], [1, 2])
        self.assertEqual(payload["next_sequence"], 2)
        self.assertEqual(payload["status"], "running")
        self.assertFalse(payload["terminal"])

    def test_events_endpoint_does_not_cross_workspace_boundary(self):
        self.create_run()
        other_workspace = Path(self.temporary.name) / "other"
        other_paths = server.workspace_paths(other_workspace)
        server.ensure_workspace(other_workspace)
        other_dir = other_paths["analyses"] / "2026-08-24" / "other-only"
        server.write_json(other_dir / "record.json", {"id": "other-only", "status": "running"})
        http_server = server.create_http_server(self.workspace, "127.0.0.1", 0)
        thread = threading.Thread(target=http_server.serve_forever, daemon=True)
        thread.start()
        host, port = http_server.server_address[:2]
        try:
            with self.assertRaises(Exception):
                urlopen(f"http://{host}:{port}/api/analyses/other-only/events", timeout=3)
        finally:
            http_server.shutdown()
            thread.join(timeout=5)
            http_server.server_close()


if __name__ == "__main__":
    unittest.main()
