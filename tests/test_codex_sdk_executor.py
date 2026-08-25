import importlib
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch


APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))

import analysis_executor  # noqa: E402
import server  # noqa: E402


class Payload:
    def __init__(self, **values):
        self.values = values

    def model_dump(self, **_kwargs):
        return dict(self.values)


class Notification:
    def __init__(self, method, **payload):
        self.method = method
        self.payload = Payload(**payload)


class FakeTurn:
    def __init__(self, notifications=None, stream_error=None):
        self.id = "turn-001"
        self.notifications = list(notifications or [])
        self.stream_error = stream_error
        self.interrupt_calls = 0

    def stream(self):
        if self.stream_error:
            raise self.stream_error
        yield from self.notifications

    def interrupt(self):
        self.interrupt_calls += 1
        return SimpleNamespace()


class SlowCancelledTurn(FakeTurn):
    def stream(self):
        time.sleep(0.03)
        yield Notification(
            "turn/completed",
            turn={"id": self.id, "status": "interrupted", "error": None},
        )


class FakeThread:
    def __init__(self, turn):
        self.turn_handle = turn
        self.turn_inputs = []

    def turn(self, prompt, **kwargs):
        self.turn_inputs.append((prompt, kwargs))
        return self.turn_handle


class FakeCodexClient:
    def __init__(self, thread):
        self.thread = thread
        self.closed = False
        self.thread_start_kwargs = None

    def thread_start(self, **kwargs):
        self.thread_start_kwargs = kwargs
        return self.thread

    def close(self):
        self.closed = True


class FakeSdkModule:
    __version__ = "0.147.0"
    ApprovalMode = SimpleNamespace(deny_all="deny_all")
    Sandbox = SimpleNamespace(workspace_write="workspace-write")

    def __init__(self, client):
        self.client = client
        self.configs = []

    def CodexConfig(self, **kwargs):
        self.configs.append(kwargs)
        return SimpleNamespace(**kwargs)

    def Codex(self, config):
        self.client.config = config
        return self.client


class RecordingExecutor:
    def __init__(self, name="codex-cli", result_status="completed"):
        self.name = name
        self.result_status = result_status
        self.calls = []

    def execute(self, spec, emit, cancelled):
        self.calls.append(spec)
        return analysis_executor.ExecutionResult(
            self.result_status,
            0 if self.result_status == "completed" else 1,
            0.01,
            executor=self.name,
            executor_version="test",
        )


class CodexSdkExecutorTests(unittest.TestCase):
    def make_spec(self, root: Path, analysis_type="discipline-draft", timeout_seconds=30):
        run_dir = root / "analyses" / "run-sdk-001"
        run_dir.mkdir(parents=True)
        return analysis_executor.ExecutionSpec(
            run_id="run-sdk-001",
            workspace=root,
            run_dir=run_dir,
            command=("codex", "exec"),
            environment={"COMPANY_API_KEY": "must-not-be-archived"},
            prompt="private frozen prompt",
            model="gpt-5.6-terra",
            analysis_type=analysis_type,
            network_access=True,
            timeout_seconds=timeout_seconds,
        )

    def test_sdk_import_is_lazy_and_prompt_is_not_archived_or_repr(self):
        with patch.object(importlib, "import_module") as importer:
            executor = analysis_executor.CodexSdkExecutor()
            importer.assert_not_called()

        with tempfile.TemporaryDirectory() as temporary:
            spec = self.make_spec(Path(temporary))
            self.assertNotIn("private frozen prompt", repr(spec))
            self.assertNotIn("prompt", spec.archive_metadata())
            self.assertNotIn("must-not-be-archived", repr(spec))
        self.assertIsNotNone(executor)

    def test_sdk_initialization_failure_falls_back_to_cli(self):
        fallback = RecordingExecutor()
        executor = analysis_executor.CodexSdkExecutor(
            fallback=fallback,
            sdk_loader=Mock(side_effect=ImportError("SDK unavailable")),
        )
        with tempfile.TemporaryDirectory() as temporary:
            result = executor.execute(self.make_spec(Path(temporary)), lambda _event: None, lambda: False)

        self.assertEqual(result.status, "completed")
        self.assertEqual(result.executor, "codex-cli")
        self.assertEqual(len(fallback.calls), 1)

    def test_thread_creation_failure_falls_back_once(self):
        fallback = RecordingExecutor()

        class FailingClient(FakeCodexClient):
            def thread_start(self, **_kwargs):
                raise RuntimeError("thread unavailable")

        sdk = FakeSdkModule(FailingClient(FakeThread(FakeTurn())))
        executor = analysis_executor.CodexSdkExecutor(fallback=fallback, sdk_loader=lambda: sdk)

        with tempfile.TemporaryDirectory() as temporary:
            result = executor.execute(self.make_spec(Path(temporary)), lambda _event: None, lambda: False)

        self.assertEqual(result.executor, "codex-cli")
        self.assertEqual(len(fallback.calls), 1)

    def test_failure_after_turn_is_accepted_does_not_fall_back(self):
        fallback = RecordingExecutor()
        turn = FakeTurn(stream_error=RuntimeError("accepted turn failed"))
        sdk = FakeSdkModule(FakeCodexClient(FakeThread(turn)))
        executor = analysis_executor.CodexSdkExecutor(fallback=fallback, sdk_loader=lambda: sdk)

        with tempfile.TemporaryDirectory() as temporary:
            result = executor.execute(self.make_spec(Path(temporary)), lambda _event: None, lambda: False)

        self.assertEqual(result.status, "failed")
        self.assertEqual(result.executor, "codex-sdk")
        self.assertIn("accepted turn failed", result.error)
        self.assertEqual(fallback.calls, [])

    def test_missing_turn_result_does_not_fall_back(self):
        fallback = RecordingExecutor()
        turn = FakeTurn(notifications=[Notification(
            "turn/completed",
            turn={"id": "turn-001", "status": "completed", "error": None},
        )])
        sdk = FakeSdkModule(FakeCodexClient(FakeThread(turn)))
        executor = analysis_executor.CodexSdkExecutor(fallback=fallback, sdk_loader=lambda: sdk)

        with tempfile.TemporaryDirectory() as temporary:
            result = executor.execute(self.make_spec(Path(temporary)), lambda _event: None, lambda: False)

        self.assertEqual(result.status, "completed")
        self.assertEqual(result.executor, "codex-sdk")
        self.assertEqual(fallback.calls, [])
        self.assertEqual((Path(temporary) / "analyses" / "run-sdk-001" / "summary.md").exists(), False)

    def test_sdk_events_are_mapped_and_raw_notifications_are_preserved(self):
        notifications = [
            Notification("turn/started", turn={"id": "turn-001", "status": "inProgress"}),
            Notification("item/started", item={"id": "tool-1", "type": "commandExecution"}),
            Notification("item/agentMessage/delta", itemId="msg-1", delta="正在生成纪律卡"),
            Notification("item/completed", item={"id": "tool-1", "type": "commandExecution"}),
            Notification(
                "item/completed",
                item={"id": "msg-1", "type": "agentMessage", "phase": "final_answer", "text": "已完成"},
            ),
            Notification("turn/completed", turn={"id": "turn-001", "status": "completed", "error": None}),
        ]
        turn = FakeTurn(notifications=notifications)
        client = FakeCodexClient(FakeThread(turn))
        sdk = FakeSdkModule(client)
        emitted = []

        with tempfile.TemporaryDirectory() as temporary:
            spec = self.make_spec(Path(temporary))
            result = analysis_executor.CodexSdkExecutor(sdk_loader=lambda: sdk).execute(
                spec,
                emitted.append,
                lambda: False,
            )
            raw = spec.event_path.read_text(encoding="utf-8")
            summary = (spec.run_dir / "summary.md").read_text(encoding="utf-8")

        self.assertEqual(result.status, "completed")
        self.assertEqual(result.executor, "codex-sdk")
        self.assertEqual(result.executor_version, "0.147.0")
        self.assertEqual(
            [event["type"] for event in emitted],
            ["run.started", "tool.started", "message.delta", "tool.completed", "run.completed"],
        )
        self.assertIn('"method":"item/agentMessage/delta"', raw)
        self.assertEqual(summary, "已完成\n")
        self.assertEqual(client.thread_start_kwargs["approval_mode"], "deny_all")
        self.assertEqual(client.thread_start_kwargs["sandbox"], "workspace-write")
        self.assertTrue(client.closed)
        self.assertNotIn("must-not-be-archived", raw)

    def test_cancellation_is_forwarded_to_sdk_interrupt(self):
        turn = SlowCancelledTurn()
        sdk = FakeSdkModule(FakeCodexClient(FakeThread(turn)))
        executor = analysis_executor.CodexSdkExecutor(sdk_loader=lambda: sdk)
        executor.poll_interval_seconds = 0.001

        with tempfile.TemporaryDirectory() as temporary:
            result = executor.execute(self.make_spec(Path(temporary)), lambda _event: None, lambda: True)

        self.assertEqual(result.status, "cancelled")
        self.assertEqual(turn.interrupt_calls, 1)

    def test_timeout_is_forwarded_to_sdk_interrupt(self):
        turn = SlowCancelledTurn()
        sdk = FakeSdkModule(FakeCodexClient(FakeThread(turn)))
        executor = analysis_executor.CodexSdkExecutor(sdk_loader=lambda: sdk)
        executor.poll_interval_seconds = 0.001

        with tempfile.TemporaryDirectory() as temporary:
            result = executor.execute(self.make_spec(Path(temporary), timeout_seconds=0.001), lambda _event: None, lambda: False)

        self.assertEqual(result.status, "timed_out")
        self.assertEqual(turn.interrupt_calls, 1)

    def test_raw_sdk_payload_redacts_secret_keys_and_values(self):
        notifications = [Notification(
            "item/agentMessage/delta",
            itemId="msg-1",
            delta="delta contains must-not-be-archived",
        ), Notification(
            "item/completed",
            item={
                "id": "msg-1",
                "type": "agentMessage",
                "phase": "final_answer",
                "text": "final must-not-be-archived",
                "api_key": "must-not-be-archived",
            },
        ), Notification(
            "turn/completed",
            turn={"id": "turn-001", "status": "completed", "error": None},
        )]
        sdk = FakeSdkModule(FakeCodexClient(FakeThread(FakeTurn(notifications=notifications))))
        emitted = []

        with tempfile.TemporaryDirectory() as temporary:
            spec = self.make_spec(Path(temporary))
            result = analysis_executor.CodexSdkExecutor(sdk_loader=lambda: sdk).execute(
                spec,
                emitted.append,
                lambda: False,
            )
            raw = spec.event_path.read_text(encoding="utf-8")
            stdout = spec.stdout_path.read_text(encoding="utf-8")
            summary = (spec.run_dir / "summary.md").read_text(encoding="utf-8")

        self.assertEqual(result.status, "completed")
        self.assertNotIn("short-secret", raw)
        self.assertNotIn("must-not-be-archived", raw)
        self.assertNotIn("short-secret", stdout)
        self.assertNotIn("must-not-be-archived", stdout)
        self.assertNotIn("must-not-be-archived", summary)
        self.assertNotIn("must-not-be-archived", repr(emitted))
        self.assertIn("[已隐藏]", raw)

    def test_router_uses_sdk_only_for_configured_analysis_types(self):
        cli = RecordingExecutor("codex-cli")
        sdk = RecordingExecutor("codex-sdk")
        router = analysis_executor.AnalysisExecutorRouter(
            default_executor=cli,
            sdk_executor=sdk,
            sdk_analysis_types={"discipline-draft"},
        )

        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            discipline = self.make_spec(root, "discipline-draft")
            research_dir = root / "analyses" / "run-sdk-001"
            research_dir.rmdir()
            research = self.make_spec(root, "research")
            router.execute(discipline, lambda _event: None, lambda: False)
            router.execute(research, lambda _event: None, lambda: False)

        self.assertEqual(len(sdk.calls), 1)
        self.assertEqual(sdk.calls[0].analysis_type, "discipline-draft")
        self.assertEqual(len(cli.calls), 1)
        self.assertEqual(cli.calls[0].analysis_type, "research")

    def test_server_selector_builds_single_type_sdk_gray_route(self):
        executor = server.default_analysis_executor({
            server.ANALYSIS_EXECUTOR_ENV: "cli",
            server.SDK_ANALYSIS_TYPES_ENV: "discipline-draft,intraday",
        })

        self.assertIsInstance(executor, analysis_executor.AnalysisExecutorRouter)
        self.assertEqual(executor.sdk_analysis_types, frozenset({"discipline-draft"}))

    def test_server_sdk_selector_still_routes_intraday_and_research_to_cli(self):
        cli = RecordingExecutor("codex-cli")
        sdk = RecordingExecutor("codex-sdk")
        with patch.object(server, "LocalCodexCliExecutor", return_value=cli), \
             patch.object(server, "CodexSdkExecutor", return_value=sdk):
            executor = server.default_analysis_executor({
                server.ANALYSIS_EXECUTOR_ENV: "sdk",
                server.SDK_ANALYSIS_TYPES_ENV: "discipline-draft,intraday,research",
            })

        self.assertIsInstance(executor, analysis_executor.AnalysisExecutorRouter)
        self.assertEqual(executor.sdk_analysis_types, frozenset({"discipline-draft"}))
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            discipline = self.make_spec(root, "discipline-draft")
            (root / "analyses" / "run-sdk-001").rmdir()
            intraday = self.make_spec(root, "intraday")
            (root / "analyses" / "run-sdk-001").rmdir()
            research = self.make_spec(root, "research")
            executor.execute(discipline, lambda _event: None, lambda: False)
            executor.execute(intraday, lambda _event: None, lambda: False)
            executor.execute(research, lambda _event: None, lambda: False)

        self.assertEqual([spec.analysis_type for spec in sdk.calls], ["discipline-draft"])
        self.assertEqual(
            [spec.analysis_type for spec in cli.calls],
            ["intraday", "research"],
        )


if __name__ == "__main__":
    unittest.main()
