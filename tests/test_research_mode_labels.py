import sys
import tempfile
import unittest
from pathlib import Path


APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))
import server  # noqa: E402


class ResearchModeLabelTests(unittest.TestCase):
    @staticmethod
    def record(mode="buy-check", label="买入前检查", analysis_type="research"):
        return {
            "id": "research-mode-test",
            "market": "us",
            "analysis_type": analysis_type,
            "research_mode": mode,
            "research_mode_label": label,
            "target": "META / Meta Platforms, Inc.",
            "notes": "",
            "network_supplement": False,
        }

    def test_prompt_uses_mode_label_in_task_and_h1_contract(self):
        prompt = server.create_prompt(
            self.record(),
            Path("/private/tmp/research-mode-label-contract/context.json"),
        )

        self.assertIn("任务：为 美股 生成买入前检查。", prompt)
        self.assertIn(
            "报告首个 H1 必须严格写成 `# META / Meta Platforms, Inc. · 买入前检查`",
            prompt,
        )
        self.assertNotIn("任务：为 美股 生成单股深度研究。", prompt)

    def test_prompt_and_heading_use_deep_and_earnings_labels(self):
        for mode, label in (("deep", "完整深度研究"), ("earnings", "财报／公告解读")):
            with self.subTest(mode=mode):
                record = self.record(mode, label)
                prompt = server.create_prompt(
                    record,
                    Path(f"/private/tmp/research-mode-{mode}/context.json"),
                )
                self.assertIn(f"任务：为 美股 生成{label}。", prompt)
                self.assertIn(f"· {label}`", prompt)

    def test_missing_or_generic_h1_is_repaired_without_rewriting_body(self):
        record = self.record()
        body = "\n## 研究结论\n\n正文保留。\n"

        for original in ("# 单股深度研究" + body, body.lstrip("\n")):
            with self.subTest(original=original):
                normalized = server.normalize_research_report_title(original, record)
                expected = "# META / Meta Platforms, Inc. · 买入前检查\n"
                self.assertTrue(normalized.startswith(expected))
                self.assertTrue(normalized.endswith("## 研究结论\n\n正文保留。\n"))
                self.assertEqual(
                    normalized.count("正文保留。"),
                    1,
                )

    def test_correct_h1_and_non_research_are_unchanged(self):
        record = self.record()
        report = "# META / Meta Platforms, Inc. · 买入前检查\n\n## 研究结论\n正文。\n"
        self.assertEqual(server.normalize_research_report_title(report, record), report)
        self.assertEqual(
            server.normalize_research_report_title(
                "# 单股深度研究\n\n正文。\n",
                self.record(analysis_type="morning", label=""),
            ),
            "# 单股深度研究\n\n正文。\n",
        )

    def test_archive_normalization_keeps_original_only_when_changed(self):
        record = self.record()
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary)
            original = "# 单股深度研究\n\n正文。\n"
            (run_dir / "result.md").write_text(original, encoding="utf-8")

            audit = server.normalize_research_report_file(run_dir, record)

            self.assertTrue(audit["applied"])
            self.assertEqual(audit["original_file"], "result.original.md")
            self.assertEqual((run_dir / "result.original.md").read_text(encoding="utf-8"), original)
            self.assertIn("META / Meta Platforms, Inc. · 买入前检查", (run_dir / "result.md").read_text(encoding="utf-8"))

            second_audit = server.normalize_research_report_file(run_dir, record)
            self.assertFalse(second_audit["applied"])

        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary)
            correct = "# META / Meta Platforms, Inc. · 买入前检查\n\n正文。\n"
            (run_dir / "result.md").write_text(correct, encoding="utf-8")
            audit = server.normalize_research_report_file(run_dir, record)
            self.assertFalse(audit["applied"])
            self.assertFalse((run_dir / "result.original.md").exists())

    def test_restart_recovery_applies_research_heading_protection(self):
        with tempfile.TemporaryDirectory() as temporary:
            workspace = Path(temporary) / "workspace"
            server.ensure_workspace(workspace)
            paths = server.workspace_paths(workspace)
            run_dir = paths["analyses"] / "2026-08-12" / "recover-research"
            run_dir.mkdir(parents=True)
            record = self.record()
            record.update({"id": "recover-research", "status": "running"})
            server.write_json(run_dir / "record.json", record)
            server.write_json(run_dir / "context.json", {"request": record})
            (run_dir / "result.md").write_text("# 单股深度研究\n\n恢复正文。\n", encoding="utf-8")
            (run_dir / "codex-events.jsonl").write_text('{"type":"turn.completed"}\n', encoding="utf-8")

            server.recover_pending_analyses(paths)

            recovered = server.read_json(run_dir / "record.json", {})
            self.assertEqual(recovered["status"], "completed")
            self.assertIn("META / Meta Platforms, Inc. · 买入前检查", (run_dir / "result.md").read_text(encoding="utf-8"))
            self.assertTrue((run_dir / "result.original.md").exists())


if __name__ == "__main__":
    unittest.main()
