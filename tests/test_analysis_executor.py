import sys
import tempfile
import unittest
from pathlib import Path


APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))


class AnalysisExecutorContractTests(unittest.TestCase):
    def execution_spec(self, root: Path, **overrides):
        from analysis_executor import ExecutionSpec

        run_dir = root / "analyses" / "run-001"
        run_dir.mkdir(parents=True, exist_ok=True)
        values = {
            "run_id": "run-001",
            "workspace": root,
            "run_dir": run_dir,
            "command": ("codex", "exec"),
            "environment": {"COMPANY_API_KEY": "secret-value"},
            "timeout_seconds": 30,
        }
        values.update(overrides)
        return ExecutionSpec(**values)

    def test_execution_spec_hides_environment_from_repr_and_archive_metadata(self):
        with tempfile.TemporaryDirectory() as temporary:
            spec = self.execution_spec(Path(temporary), prompt="private prompt")

        self.assertNotIn("COMPANY_API_KEY", repr(spec))
        self.assertNotIn("secret-value", repr(spec))
        self.assertNotIn("private prompt", repr(spec))
        self.assertNotIn("environment", spec.archive_metadata())
        self.assertNotIn("prompt", spec.archive_metadata())

    def test_execution_spec_rejects_run_directory_outside_workspace(self):
        from analysis_executor import ExecutionSpec

        with tempfile.TemporaryDirectory() as workspace, tempfile.TemporaryDirectory() as outside:
            with self.assertRaises(ValueError):
                ExecutionSpec(
                    run_id="run-001",
                    workspace=Path(workspace),
                    run_dir=Path(outside),
                    command=("codex", "exec"),
                    environment={},
                )

    def test_execution_spec_rejects_output_paths_outside_run_directory(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for field in ("stdout_path", "stderr_path", "event_path"):
                with self.subTest(field=field), self.assertRaises(ValueError):
                    self.execution_spec(root, **{field: root / f"outside-{field}.log"})

    def test_execution_result_accepts_only_supported_statuses(self):
        from analysis_executor import ExecutionResult

        for status in ("completed", "failed", "timed_out", "cancelled", "blocked"):
            with self.subTest(status=status):
                result = ExecutionResult(status=status, exit_code=0, duration_seconds=1.25)
                self.assertEqual(result.status, status)
        with self.assertRaises(ValueError):
            ExecutionResult(status="unknown", exit_code=None, duration_seconds=0)

    def test_execution_event_has_stable_required_fields(self):
        from analysis_executor import create_execution_event, validate_execution_event

        event = create_execution_event(
            run_id="run-001",
            sequence=3,
            event_type="run.started",
            payload={"executor": "fake"},
            created_at="2026-08-21T10:00:00+08:00",
        )

        self.assertEqual(
            set(event),
            {"schema", "run_id", "sequence", "type", "created_at", "payload"},
        )
        self.assertEqual(event["schema"], "investment-os/execution-event-v1")
        self.assertTrue(validate_execution_event(event))
        self.assertFalse(validate_execution_event({**event, "sequence": -1}))
        self.assertFalse(validate_execution_event({key: value for key, value in event.items() if key != "run_id"}))


if __name__ == "__main__":
    unittest.main()
