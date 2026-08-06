import sys
import tempfile
import unittest
from pathlib import Path


APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))
import server  # noqa: E402


class IntradayReportNormalizationTests(unittest.TestCase):
    @staticmethod
    def context(watchlist):
        return {"market_data": {"watchlist": watchlist}}

    def test_intraday_prompt_declares_the_readable_output_contract(self):
        prompt = server.create_prompt(
            {"market": "a-share", "analysis_type": "intraday", "notes": "", "id": "intraday-language-contract"},
            Path("/private/tmp/intraday-language-contract/context.json"),
        )

        self.assertIn("观察池目前都没有设置明确条件", prompt)
        self.assertIn("报告正文不得出现裸字段名 `thesis`、`entry_condition`、`pause_condition`、`intraday_plan`", prompt)
        self.assertIn("分析档案中的来源记录", prompt)

    def test_empty_conditions_replace_confusing_watchlist_language(self):
        report = """# 盘中异动分析

## 盘中结论
thesis 仍需人工核对。
无 intraday_plan 的 ETF 继续观察。
完整来源见 research-sources.md。

## 观察池例外
六项观察池的 entry_condition 与 pause_condition 均为空，仍远离研究区。
对无 intraday_plan 的 ETF，不判断纪律。
来源见 research-sources.md。
"""
        normalized = server.normalize_analysis_report_text(
            report,
            "intraday",
            self.context([
                {"symbol": "600660", "thesis": "跌到 49–52 再看"},
                {"symbol": "510300", "thesis": "等待回到 3.80 附近"},
            ]),
        )

        for field in ("thesis", "entry_condition", "pause_condition", "intraday_plan"):
            self.assertNotIn(field, normalized)
        self.assertNotIn("远离研究区", normalized)
        self.assertIn("观察池目前都没有设置明确条件", normalized)
        self.assertIn("观察池研究假设", normalized)
        self.assertIn("持仓纪律", normalized)
        self.assertIn("分析档案中的来源记录", normalized)
        self.assertNotIn("research-sources.md", normalized)

    def test_structured_conditions_keep_clear_comparison(self):
        report = """## 观察池例外
600660 当前 50.20，entry_condition 为 49–52，pause_condition 为跌破 45；当前处于研究区内。
"""
        normalized = server.normalize_analysis_report_text(
            report,
            "intraday",
            self.context([{"symbol": "600660", "entry_condition": "49–52", "pause_condition": "跌破 45"}]),
        )

        self.assertIn("当前处于研究区内", normalized)
        self.assertIn("首笔条件", normalized)
        self.assertIn("暂停条件", normalized)
        self.assertNotIn("观察池目前都没有设置明确条件", normalized)
        self.assertNotIn("entry_condition", normalized)
        self.assertNotIn("pause_condition", normalized)

    def test_only_intraday_is_normalized(self):
        report = "## 观察池例外\nentry_condition 为空，远离研究区；来源见 research-sources.md。\n"
        context = self.context([{"symbol": "600660", "thesis": "49–52"}])

        for analysis_type in ("morning", "close-review", "research"):
            with self.subTest(analysis_type=analysis_type):
                self.assertEqual(server.normalize_analysis_report_text(report, analysis_type, context), report)

    def test_changed_report_keeps_original_and_unchanged_report_does_not_create_copy(self):
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary)
            result_path = run_dir / "result.md"
            original = "## 观察池例外\nentry_condition 与 pause_condition 均为空，远离研究区。\n"
            result_path.write_text(original, encoding="utf-8")

            audit = server.normalize_intraday_report_file(run_dir, self.context([{"symbol": "600660"}]))

            self.assertTrue(audit["applied"])
            self.assertEqual(audit["original_file"], "result.original.md")
            self.assertEqual((run_dir / "result.original.md").read_text(encoding="utf-8"), original)
            self.assertNotEqual(result_path.read_text(encoding="utf-8"), original)

            second_audit = server.normalize_intraday_report_file(run_dir, self.context([{"symbol": "600660"}]))
            self.assertFalse(second_audit["applied"])
            self.assertEqual((run_dir / "result.original.md").read_text(encoding="utf-8"), original)

    def test_already_readable_report_does_not_create_original_copy(self):
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary)
            (run_dir / "result.md").write_text("## 观察池例外\n无新增信号。\n", encoding="utf-8")

            audit = server.normalize_intraday_report_file(run_dir, self.context([{"symbol": "600660", "entry_condition": "49–52"}]))

            self.assertFalse(audit["applied"])
            self.assertFalse((run_dir / "result.original.md").exists())


if __name__ == "__main__":
    unittest.main()
