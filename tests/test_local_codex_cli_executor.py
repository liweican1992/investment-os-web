import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))

import analysis_executor  # noqa: E402
import server  # noqa: E402


class CompletedProcess:
    pid = 12345
    returncode = 0
    invocation = None

    def __init__(self, command, stdout, stderr, **kwargs):
        type(self).invocation = (command, kwargs)
        stdout.write('{"type":"item.updated","item":{"type":"agent_message","text":"secret-value"}}\n')
        stdout.write('{"type":"turn.completed"}\n')
        stdout.flush()
        stderr.write("codex diagnostic secret-value\n")
        stderr.flush()

    def poll(self):
        return self.returncode


class StubbornProcess:
    pid = 23456
    returncode = None

    def __init__(self, command, stdout, stderr, **kwargs):
        stdout.write("partial stdout secret-value\n")
        stdout.flush()
        stderr.write("partial stderr secret-value\n")
        stderr.flush()

    def poll(self):
        return None

    def wait(self, timeout=None):
        raise subprocess.TimeoutExpired(["codex", "exec"], timeout)


class LocalCodexCliExecutorTests(unittest.TestCase):
    def make_spec(self, root: Path, timeout_seconds=30):
        run_dir = root / "analyses" / "run-001"
        run_dir.mkdir(parents=True)
        return analysis_executor.ExecutionSpec(
            run_id="run-001",
            workspace=root,
            run_dir=run_dir,
            command=("codex", "exec", "--json", "--skip-git-repo-check"),
            environment={"COMPANY_API_KEY": "secret-value"},
            timeout_seconds=timeout_seconds,
        )

    def test_command_builder_keeps_existing_codex_network_profile(self):
        command = server.codex_command(
            "codex",
            Path("/workspace"),
            Path("/workspace/run/summary.md"),
            "prompt text",
            "research",
        )

        self.assertEqual(command[:4], ["codex", "exec", "--json", "--skip-git-repo-check"])
        self.assertIn("workspace-write", command)
        self.assertIn('approval_policy="never"', command)
        self.assertIn('web_search="live"', command)
        self.assertNotIn("secret-value", command)

    def test_execute_uses_process_group_and_preserves_raw_files(self):
        with tempfile.TemporaryDirectory() as temporary:
            spec = self.make_spec(Path(temporary))
            emitted = []
            with patch.object(analysis_executor.subprocess, "Popen", side_effect=CompletedProcess):
                result = analysis_executor.LocalCodexCliExecutor().execute(spec, emitted.append, lambda: False)

            command, kwargs = CompletedProcess.invocation
            self.assertEqual(command, list(spec.command))
            self.assertTrue(kwargs["start_new_session"])
            self.assertEqual(kwargs["env"]["COMPANY_API_KEY"], "secret-value")
            self.assertEqual(result.status, "completed")
            self.assertEqual(result.exit_code, 0)
            stdout = spec.stdout_path.read_text(encoding="utf-8")
            stderr = spec.stderr_path.read_text(encoding="utf-8")
            events = spec.event_path.read_text(encoding="utf-8")
            self.assertNotIn("secret-value", stdout)
            self.assertNotIn("secret-value", stderr)
            self.assertNotIn("secret-value", events)
            self.assertEqual([event["type"] for event in emitted], ["run.started", "message.delta", "run.completed"])
            self.assertEqual([json.loads(line)["type"] for line in events.splitlines()], ["item.updated", "turn.completed"])

    def test_failed_process_redacts_all_persisted_logs(self):
        class FailedProcess(CompletedProcess):
            returncode = 7

        with tempfile.TemporaryDirectory() as temporary:
            spec = self.make_spec(Path(temporary))
            with patch.object(analysis_executor.subprocess, "Popen", side_effect=FailedProcess):
                result = analysis_executor.LocalCodexCliExecutor().execute(spec, lambda _event: None, lambda: False)

            self.assertEqual(result.status, "failed")
            for path in (spec.stdout_path, spec.stderr_path, spec.event_path):
                self.assertNotIn("secret-value", path.read_text(encoding="utf-8"))

    def test_timeout_sends_sigterm_then_sigkill_after_five_seconds(self):
        with tempfile.TemporaryDirectory() as temporary:
            spec = self.make_spec(Path(temporary), timeout_seconds=1)
            monotonic_values = iter((0.0, 0.0, 2.0, 2.0))
            with patch.object(analysis_executor.subprocess, "Popen", side_effect=StubbornProcess), \
                 patch.object(analysis_executor.os, "killpg") as killpg, \
                 patch.object(analysis_executor.time, "monotonic", side_effect=lambda: next(monotonic_values)), \
                 patch.object(analysis_executor.time, "sleep"):
                result = analysis_executor.LocalCodexCliExecutor().execute(spec, lambda event: None, lambda: False)

            self.assertEqual(result.status, "timed_out")
            self.assertEqual(result.exit_code, None)
            self.assertEqual(
                killpg.call_args_list,
                [
                    unittest.mock.call(StubbornProcess.pid, analysis_executor.signal.SIGTERM),
                    unittest.mock.call(StubbornProcess.pid, analysis_executor.signal.SIGKILL),
                ],
            )
            self.assertNotIn("secret-value", spec.stdout_path.read_text(encoding="utf-8"))
            self.assertNotIn("secret-value", spec.stderr_path.read_text(encoding="utf-8"))
            self.assertNotIn("secret-value", spec.event_path.read_text(encoding="utf-8"))

    def test_cancelled_process_redacts_partial_logs_and_events(self):
        with tempfile.TemporaryDirectory() as temporary:
            spec = self.make_spec(Path(temporary), timeout_seconds=30)
            with patch.object(analysis_executor.subprocess, "Popen", side_effect=StubbornProcess), \
                 patch.object(analysis_executor.os, "killpg") as killpg:
                result = analysis_executor.LocalCodexCliExecutor().execute(spec, lambda _event: None, lambda: True)

            self.assertEqual(result.status, "cancelled")
            self.assertTrue(killpg.called)
            for path in (spec.stdout_path, spec.stderr_path, spec.event_path):
                self.assertNotIn("secret-value", path.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
