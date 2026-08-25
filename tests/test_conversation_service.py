import tempfile
import time
import unittest
from pathlib import Path

import sys

APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))

from conversation_service import (  # noqa: E402
    CodexConversationRunner,
    ConversationError,
    ConversationManager,
    FakeConversationRunner,
    create_conversation,
    get_conversation,
    list_conversations,
)


class Notification:
    def __init__(self, method, payload):
        self.method = method
        self.payload = payload


class FakeTurn:
    def __init__(self):
        self.interrupt_calls = 0

    def stream(self):
        yield Notification("item/completed", {"item": {"type": "agentMessage", "phase": "final_answer", "text": "SDK 回答"}})
        yield Notification("turn/completed", {"turn": {"status": "completed", "error": None}})

    def interrupt(self):
        self.interrupt_calls += 1


class FakeThread:
    def __init__(self):
        self.turn_handle = FakeTurn()

    def turn(self, *_args, **_kwargs):
        return self.turn_handle


class FakeClient:
    def __init__(self, _config):
        self.thread = FakeThread()

    def thread_start(self, **_kwargs):
        return self.thread

    def close(self):
        return None


class FakeSdk:
    ApprovalMode = type("ApprovalMode", (), {"deny_all": "deny_all"})
    Sandbox = type("Sandbox", (), {"read_only": "read-only"})

    def CodexConfig(self, **kwargs):
        return kwargs

    def Codex(self, config):
        return FakeClient(config)


class SequenceRunner:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.prompts = []

    def run(self, *, prompt, workspace, environment, model, cancelled):
        self.prompts.append(prompt)
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


class ConversationServiceTests(unittest.TestCase):
    def paths(self, root: Path):
        return {"root": root}

    def wait_for(self, paths, conversation_id, status):
        for _ in range(100):
            record = get_conversation(paths, conversation_id)
            if record["status"] == status:
                return record
            time.sleep(0.01)
        self.fail(f"conversation did not reach {status}: {record}")

    def test_create_list_and_path_validation(self):
        with tempfile.TemporaryDirectory() as temporary:
            paths = self.paths(Path(temporary))
            record = create_conversation(paths)
            self.assertEqual(record["schema"], "investment-os/conversation-v1")
            self.assertEqual(list_conversations(paths)[0]["id"], record["id"])
            with self.assertRaises(ConversationError):
                get_conversation(paths, "../secrets")

    def test_submit_archives_user_and_assistant_without_environment(self):
        with tempfile.TemporaryDirectory() as temporary:
            paths = self.paths(Path(temporary))
            record = create_conversation(paths)
            runner = FakeConversationRunner("基于当前资料的测试回答")
            manager = ConversationManager(runner)
            manager.submit(paths, record["id"], "请检查我的组合", environment={"COMPANY_API_KEY": "secret"}, model="gpt-5.6-terra")
            completed = self.wait_for(paths, record["id"], "completed")
            self.assertEqual([item["role"] for item in completed["messages"]], ["user", "assistant"])
            self.assertFalse(completed["messages"][-1]["metadata"]["verified"])
            self.assertFalse(completed["messages"][-1]["metadata"]["affects_state"])
            self.assertNotIn("COMPANY_API_KEY", str(completed))
            self.assertNotIn("secret", str(completed))
            self.assertIn("请检查我的组合", runner.prompts[0])
            self.assertIn("潜在冲突（待验证）", runner.prompts[0])

    def test_cancellation_is_terminal_and_does_not_add_answer(self):
        with tempfile.TemporaryDirectory() as temporary:
            paths = self.paths(Path(temporary))
            record = create_conversation(paths)
            manager = ConversationManager(FakeConversationRunner(delay=0.2))
            manager.submit(paths, record["id"], "请慢慢回答", environment={}, model="gpt-5.6-terra")
            time.sleep(0.02)
            manager.cancel(paths, record["id"])
            cancelled = self.wait_for(paths, record["id"], "cancelled")
            self.assertEqual(len(cancelled["messages"]), 1)

    def test_only_one_turn_can_run_per_conversation(self):
        with tempfile.TemporaryDirectory() as temporary:
            paths = self.paths(Path(temporary))
            record = create_conversation(paths)
            manager = ConversationManager(FakeConversationRunner(delay=0.1))
            manager.submit(paths, record["id"], "第一个问题", environment={}, model="gpt-5.6-terra")
            with self.assertRaises(ConversationError):
                manager.submit(paths, record["id"], "第二个问题", environment={}, model="gpt-5.6-terra")

    def test_message_size_is_limited(self):
        with tempfile.TemporaryDirectory() as temporary:
            paths = self.paths(Path(temporary))
            record = create_conversation(paths)
            manager = ConversationManager(FakeConversationRunner())
            with self.assertRaises(ConversationError):
                manager.submit(paths, record["id"], "x" * 8001, environment={}, model="gpt-5.6-terra")

    def test_failed_retry_reuses_original_user_message_and_frozen_context(self):
        with tempfile.TemporaryDirectory() as temporary:
            paths = self.paths(Path(temporary))
            record = create_conversation(paths)
            runner = SequenceRunner([ConversationError("模型暂时不可用"), "重试后的回答"])
            manager = ConversationManager(runner)
            frozen = {"schema": "conversation-context-v1", "snapshot": "first"}
            manager.submit(paths, record["id"], "请检查这个假设", environment={}, model="gpt-5.6-terra", context=frozen)
            failed = self.wait_for(paths, record["id"], "failed")
            self.assertEqual([item["role"] for item in failed["messages"]], ["user"])
            self.assertEqual(failed["attempt_count"], 1)
            self.assertTrue(failed["failed_at"])
            self.assertIn("模型暂时不可用", failed["error"])

            context_path = paths["root"] / "conversations" / record["id"] / "context.json"
            original_context = context_path.read_text(encoding="utf-8")
            retrying = manager.retry(paths, record["id"], environment={}, model="gpt-5.6-terra")
            self.assertEqual(retrying["status"], "running")
            self.assertEqual(len(retrying["messages"]), 1)
            self.assertEqual(retrying["attempt_count"], 2)
            completed = self.wait_for(paths, record["id"], "completed")
            self.assertEqual([item["role"] for item in completed["messages"]], ["user", "assistant"])
            self.assertEqual(context_path.read_text(encoding="utf-8"), original_context)

    def test_cancelled_conversation_can_retry_without_adding_duplicate_question(self):
        with tempfile.TemporaryDirectory() as temporary:
            paths = self.paths(Path(temporary))
            record = create_conversation(paths)
            manager = ConversationManager(FakeConversationRunner("取消后重试回答", delay=0.2))
            manager.submit(paths, record["id"], "请慢慢回答", environment={}, model="gpt-5.6-terra")
            time.sleep(0.02)
            manager.cancel(paths, record["id"])
            cancelled = self.wait_for(paths, record["id"], "cancelled")
            self.assertEqual([item["role"] for item in cancelled["messages"]], ["user"])

            manager.runner.delay = 0
            retrying = manager.retry(paths, record["id"], environment={}, model="gpt-5.6-terra")
            self.assertEqual(retrying["attempt_count"], 2)
            completed = self.wait_for(paths, record["id"], "completed")
            self.assertEqual([item["role"] for item in completed["messages"]], ["user", "assistant"])

    def test_archive_restore_filters_and_preserves_terminal_status(self):
        with tempfile.TemporaryDirectory() as temporary:
            paths = self.paths(Path(temporary))
            record = create_conversation(paths)
            manager = ConversationManager(FakeConversationRunner("回答", delay=0.2))
            archived = manager.archive(paths, record["id"])
            self.assertTrue(archived["archived"])
            self.assertEqual(archived["status"], "idle")
            self.assertEqual(list_conversations(paths), [])
            self.assertEqual(list_conversations(paths, archived=True)[0]["id"], record["id"])
            with self.assertRaises(ConversationError):
                manager.submit(paths, record["id"], "归档期间不应发送", environment={}, model="gpt-5.6-terra")

            restored = manager.restore(paths, record["id"])
            self.assertFalse(restored["archived"])
            manager.submit(paths, record["id"], "恢复后可以发送", environment={}, model="gpt-5.6-terra")
            running = get_conversation(paths, record["id"])
            with self.assertRaises(ConversationError):
                manager.archive(paths, record["id"])
            self.assertEqual(running["status"], "running")
            manager.cancel(paths, record["id"])
            cancelled = self.wait_for(paths, record["id"], "cancelled")
            archived = manager.archive(paths, record["id"])
            self.assertTrue(archived["archived"])
            self.assertEqual(archived["status"], "cancelled")
            self.assertEqual(len(archived["messages"]), 1)

    def test_sdk_runner_uses_read_only_turn_and_returns_final_answer(self):
        runner = CodexConversationRunner(sdk_loader=lambda: FakeSdk())
        response = runner.run(
            prompt="只读测试",
            workspace=Path("/tmp"),
            environment={"COMPANY_API_KEY": "secret"},
            model="gpt-5.6-terra",
            cancelled=lambda: False,
        )
        self.assertEqual(response, "SDK 回答")


if __name__ == "__main__":
    unittest.main()
