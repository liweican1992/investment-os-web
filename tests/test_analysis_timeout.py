import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))
import server  # noqa: E402


class FakeTimeoutProcess:
    pid = 43210

    def __init__(self, command, stdout, stderr, **kwargs):
        stdout.write("codex stdout before timeout\n")
        stdout.flush()
        stderr.write("codex stderr before timeout\n")
        stderr.flush()
        self.returncode = None

    def poll(self):
        return None

    def wait(self, timeout=None):
        self.returncode = -15
        return self.returncode


class AnalysisTimeoutTests(unittest.TestCase):
    def test_timeout_defaults_by_analysis_complexity(self):
        self.assertEqual(server.analysis_timeout_seconds({"analysis_type": "research", "research_mode": "deep"}), 3600)
        for record in (
            {"analysis_type": "research", "research_mode": "buy-check"},
            {"analysis_type": "morning", "research_mode": "deep"},
            {"analysis_type": "intraday"},
            {"analysis_type": "close-review"},
            {"analysis_type": "discipline-draft"},
        ):
            with self.subTest(record=record):
                self.assertEqual(server.analysis_timeout_seconds(record), 1800)
        self.assertEqual(server.classify_execution_error("Codex 分析在 30 分钟内未完成")["code"], "timeout")

    def test_timeout_environment_overrides_and_invalid_values_fall_back(self):
        environment = {
            server.DEEP_RESEARCH_TIMEOUT_ENV: "7200",
            server.STANDARD_ANALYSIS_TIMEOUT_ENV: "2400",
        }
        self.assertEqual(server.analysis_timeout_seconds({"analysis_type": "research", "research_mode": "deep"}, environment), 7200)
        self.assertEqual(server.analysis_timeout_seconds({"analysis_type": "intraday"}, environment), 2400)
        invalid_environment = {
            server.DEEP_RESEARCH_TIMEOUT_ENV: "-1",
            server.STANDARD_ANALYSIS_TIMEOUT_ENV: "not-a-number",
        }
        self.assertEqual(server.analysis_timeout_seconds({"analysis_type": "research", "research_mode": "deep"}, invalid_environment), 3600)
        self.assertEqual(server.analysis_timeout_seconds({"analysis_type": "intraday"}, invalid_environment), 1800)

    def test_timeout_records_actual_limit_and_preserves_written_logs(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary) / "workspace"
            paths = server.workspace_paths(workspace)
            server.ensure_workspace(workspace)
            run_dir = paths["analyses"] / "2026-08-10" / "timeout-deep"
            run_dir.mkdir(parents=True)
            server.write_json(run_dir / "context.json", {})
            server.write_json(run_dir / "record.json", {
                "id": "timeout-deep", "market": "a-share", "analysis_type": "research",
                "research_mode": "deep", "target": "600690 / 海尔智家", "notes": "",
                "network_supplement": False, "status": "queued", "execution_profile": {"runner": "test"},
            })
            (run_dir / "codex-events.jsonl").write_text("existing event\n", encoding="utf-8")
            monotonic_values = iter((0.0, 0.0, 9999.0, 9999.0))

            with patch.object(server, "create_prompt", return_value="test prompt"), \
                patch.object(server, "codex_command", return_value=["codex", "exec"]), \
                patch.object(server, "execution_profile", return_value={"runner": "test"}), \
                patch.object(server.shutil, "which", return_value="codex"), \
                patch.object(server.subprocess, "Popen", side_effect=FakeTimeoutProcess), \
                patch.object(server.os, "killpg") as killpg, \
                patch.object(server.time, "monotonic", side_effect=lambda: next(monotonic_values)), \
                patch.object(server.time, "sleep"):
                server.execute_analysis(paths, run_dir, server.read_json(run_dir / "record.json", {}))

            execution = server.read_json(run_dir / "execution.json", {})
            record = server.read_json(run_dir / "record.json", {})
            self.assertEqual(execution["timeout_seconds"], 3600)
            self.assertEqual(execution["status"], "timed_out")
            self.assertEqual(record["status"], "failed")
            self.assertIn("60 分钟", record["status_detail"])
            self.assertEqual((run_dir / "stdout.log").read_text(encoding="utf-8"), "codex stdout before timeout\n")
            self.assertEqual((run_dir / "stderr.log").read_text(encoding="utf-8"), "codex stderr before timeout\n")
            self.assertEqual((run_dir / "codex-events.jsonl").read_text(encoding="utf-8"), "existing event\n")
            killpg.assert_called_once_with(FakeTimeoutProcess.pid, server.signal.SIGTERM)


if __name__ == "__main__":
    unittest.main()
