import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))

import analysis_executor  # noqa: E402
import server  # noqa: E402


class SecretFailExecutor:
    def execute(self, spec, emit, cancelled):
        return analysis_executor.ExecutionResult(
            "failed",
            1,
            0.01,
            "OPENAI_API_KEY=short-secret",
            "test-executor",
            "test-v1",
        )


class FakeAnalysisExecutorTests(unittest.TestCase):
    def make_spec(self, root: Path, run_id="fake-001"):
        run_dir = root / "analyses" / run_id
        run_dir.mkdir(parents=True)
        return analysis_executor.ExecutionSpec(
            run_id=run_id,
            workspace=root,
            run_dir=run_dir,
            command=(),
            environment={"COMPANY_API_KEY": "must-not-be-written"},
            timeout_seconds=30,
        )

    def test_analysis_environment_uses_current_user_vault_key_and_fixed_endpoint(self):
        class FakeVault:
            def __init__(self):
                self.loaded_roots = []

            def load(self, root):
                self.loaded_roots.append(root)
                return "user-key"

        with tempfile.TemporaryDirectory() as temporary:
            user_root = Path(temporary) / "user-workspace"
            paths = server.workspace_paths(user_root)
            vault = FakeVault()
            with patch.object(server, "CREDENTIAL_VAULT", vault), patch.dict(
                server.os.environ,
                {"COMPANY_API_KEY": "operator-key", "OPENAI_BASE_URL": "operator-base"},
            ):
                environment = server.analysis_environment(paths)

            self.assertEqual(vault.loaded_roots, [paths["root"]])
            self.assertEqual(environment[server.COMPANY_MODEL_API_KEY_ENV], "user-key")
            self.assertEqual(environment["OPENAI_BASE_URL"], server.COMPANY_MODEL_BASE_URL)

    def test_analysis_environment_removes_operator_key_when_user_vault_has_none(self):
        class EmptyVault:
            def load(self, root):
                return None

        with tempfile.TemporaryDirectory() as temporary:
            paths = server.workspace_paths(Path(temporary) / "user-workspace")
            with patch.object(server, "CREDENTIAL_VAULT", EmptyVault()), patch.dict(
                server.os.environ,
                {"COMPANY_API_KEY": "operator-key", "OPENAI_BASE_URL": "operator-base"},
            ):
                environment = server.analysis_environment(paths)

            self.assertNotIn(server.COMPANY_MODEL_API_KEY_ENV, environment)
            self.assertEqual(environment["OPENAI_BASE_URL"], server.COMPANY_MODEL_BASE_URL)

    def test_fake_scenarios_return_deterministic_statuses_without_processes(self):
        cases = {
            "success": "completed",
            "failure": "failed",
            "timeout": "timed_out",
            "cancelled": "cancelled",
            "missing-result": "completed",
            "malformed-events": "completed",
        }
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for index, (scenario, expected) in enumerate(cases.items()):
                with self.subTest(scenario=scenario):
                    spec = self.make_spec(root, f"fake-{index}")
                    result = analysis_executor.FakeAnalysisExecutor(scenario=scenario).execute(
                        spec,
                        lambda event: None,
                        lambda: False,
                    )
                    self.assertEqual(result.status, expected)
                    self.assertEqual((spec.run_dir / "result.md").exists(), scenario not in {"failure", "timeout", "cancelled", "missing-result"})

    def test_fake_can_write_explicit_artifacts_and_preserve_malformed_raw_events(self):
        with tempfile.TemporaryDirectory() as temporary:
            spec = self.make_spec(Path(temporary))
            executor = analysis_executor.FakeAnalysisExecutor(
                scenario="malformed-events",
                artifacts={"result.md": "# Controlled result\n", "extra.json": '{"ok":true}\n'},
            )

            result = executor.execute(spec, lambda event: None, lambda: False)

            self.assertEqual(result.status, "completed")
            self.assertEqual((spec.run_dir / "result.md").read_text(encoding="utf-8"), "# Controlled result\n")
            self.assertEqual((spec.run_dir / "extra.json").read_text(encoding="utf-8"), '{"ok":true}\n')
            self.assertIn("malformed", spec.event_path.read_text(encoding="utf-8"))
            self.assertNotIn("must-not-be-written", spec.event_path.read_text(encoding="utf-8"))

    def test_default_executor_selector_is_cli_unless_fake_is_explicit(self):
        self.assertIsInstance(server.default_analysis_executor({}), analysis_executor.LocalCodexCliExecutor)
        fake = server.default_analysis_executor({
            server.ANALYSIS_EXECUTOR_ENV: "fake",
            server.FAKE_ANALYSIS_SCENARIO_ENV: "timeout",
        })
        self.assertIsInstance(fake, analysis_executor.FakeAnalysisExecutor)
        self.assertEqual(fake.scenario, "timeout")
        self.assertIsInstance(
            server.default_analysis_executor({server.ANALYSIS_EXECUTOR_ENV: "sdk"}),
            analysis_executor.LocalCodexCliExecutor,
        )
        sdk = server.default_analysis_executor({
            server.ANALYSIS_EXECUTOR_ENV: "sdk",
            server.SDK_ANALYSIS_TYPES_ENV: "discipline-draft",
        })
        self.assertIsInstance(sdk, analysis_executor.AnalysisExecutorRouter)
        self.assertEqual(sdk.sdk_analysis_types, frozenset({"discipline-draft"}))

    def test_server_lifecycle_uses_fake_without_starting_codex(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary) / "workspace"
            paths = server.workspace_paths(workspace)
            server.ensure_workspace(workspace)
            run_dir = paths["analyses"] / "2026-08-21" / "fake-success"
            run_dir.mkdir(parents=True)
            server.write_json(run_dir / "context.json", {})
            record = {
                "id": "fake-success",
                "market": "a-share",
                "analysis_type": "research",
                "research_mode": "deep",
                "target": "600690 / 海尔智家",
                "notes": "",
                "network_supplement": False,
                "status": "queued",
                "execution_profile": {"runner": "test"},
            }
            server.write_json(run_dir / "record.json", record)

            with patch.object(server.shutil, "which", return_value=None), \
                 patch.object(analysis_executor.LocalCodexCliExecutor, "execute") as cli_execute:
                server.execute_analysis(
                    paths,
                    run_dir,
                    record,
                    executor=analysis_executor.FakeAnalysisExecutor(),
                )

            archived = server.read_json(run_dir / "record.json", {})
            execution = server.read_json(run_dir / "execution.json", {})
            self.assertEqual(archived["status"], "completed")
            self.assertEqual(execution["status"], "completed")
            self.assertEqual(execution["executor"], "fake")
            self.assertEqual(execution["executor_version"], "deterministic-v1")
            self.assertEqual(execution["command"], [])
            self.assertNotIn("must-not-be-written", (run_dir / "execution.json").read_text(encoding="utf-8"))
            cli_execute.assert_not_called()

    def test_server_redacts_executor_errors_from_archive_and_logs(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary) / "workspace"
            paths = server.workspace_paths(workspace)
            server.ensure_workspace(workspace)
            run_dir = paths["analyses"] / "2026-08-21" / "secret-failure"
            run_dir.mkdir(parents=True)
            server.write_json(run_dir / "context.json", {})
            record = {
                "id": "secret-failure",
                "market": "a-share",
                "analysis_type": "research",
                "research_mode": "deep",
                "target": "synthetic target",
                "status": "queued",
            }
            server.write_json(run_dir / "record.json", record)

            server.execute_analysis(paths, run_dir, record, executor=SecretFailExecutor())

            for path in (run_dir / "stderr.log", run_dir / "execution.json", run_dir / "record.json"):
                self.assertNotIn("short-secret", path.read_text(encoding="utf-8"))
            execution = server.read_json(run_dir / "execution.json", {})
            self.assertEqual(execution["executor"], "test-executor")
            self.assertEqual(execution["executor_version"], "test-v1")

    def test_server_marks_missing_fake_result_as_failed(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary) / "workspace"
            paths = server.workspace_paths(workspace)
            server.ensure_workspace(workspace)
            run_dir = paths["analyses"] / "2026-08-21" / "fake-missing"
            run_dir.mkdir(parents=True)
            server.write_json(run_dir / "context.json", {})
            record = {
                "id": "fake-missing",
                "market": "a-share",
                "analysis_type": "research",
                "research_mode": "deep",
                "target": "600690 / 海尔智家",
                "notes": "",
                "network_supplement": False,
                "status": "queued",
            }

            with patch.object(server.shutil, "which", return_value=None):
                server.execute_analysis(
                    paths,
                    run_dir,
                    record,
                    executor=analysis_executor.FakeAnalysisExecutor(scenario="missing-result"),
                )

            archived = server.read_json(run_dir / "record.json", {})
            self.assertEqual(archived["status"], "failed")
            self.assertIn("没有保存完整报告", archived["status_detail"])

    def test_server_maps_fake_failure_timeout_cancel_and_malformed_events(self):
        cases = {
            "failure": ("failed", "failed"),
            "timeout": ("failed", "timed_out"),
            "cancelled": ("cancelled", "cancelled"),
            "malformed-events": ("completed", "completed"),
        }
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary) / "workspace"
            paths = server.workspace_paths(workspace)
            server.ensure_workspace(workspace)
            for scenario, (record_status, execution_status) in cases.items():
                with self.subTest(scenario=scenario):
                    run_id = f"fake-{scenario}"
                    run_dir = paths["analyses"] / "2026-08-21" / run_id
                    run_dir.mkdir(parents=True)
                    server.write_json(run_dir / "context.json", {})
                    record = {
                        "id": run_id,
                        "market": "a-share",
                        "analysis_type": "research",
                        "research_mode": "deep",
                        "target": "600690 / 海尔智家",
                        "notes": "",
                        "network_supplement": False,
                        "status": "queued",
                        "execution_profile": {"runner": "test"},
                    }
                    with patch.object(server.shutil, "which", return_value=None):
                        server.execute_analysis(
                            paths,
                            run_dir,
                            record,
                            executor=analysis_executor.FakeAnalysisExecutor(scenario=scenario),
                        )

                    archived = server.read_json(run_dir / "record.json", {})
                    execution = server.read_json(run_dir / "execution.json", {})
                    self.assertEqual(archived["status"], record_status)
                    self.assertEqual(execution["status"], execution_status)
                    if scenario == "malformed-events":
                        self.assertIn("malformed", (run_dir / "codex-events.jsonl").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
