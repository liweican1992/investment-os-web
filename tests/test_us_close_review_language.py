import sys
import tempfile
import unittest
from pathlib import Path


APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))
import server  # noqa: E402


class UsCloseReviewLanguageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = (APP_ROOT / "skills" / "us-portfolio-close-review" / "SKILL.md").read_text(encoding="utf-8")
        cls.prompt = server.create_prompt(
            {
                "market": "us",
                "analysis_type": "close-review",
                "network_supplement": False,
                "notes": "",
                "id": "us-close-language-contract",
            },
            Path("/private/tmp/us-close-language-contract/context.json"),
        )

    @staticmethod
    def context(watchlist):
        return {"market_data": {"watchlist": watchlist}}

    def test_skill_and_prompt_use_plain_watchlist_language(self):
        for text in (self.skill, self.prompt):
            self.assertIn("观察池需要关注的标的", text)
            self.assertNotIn("## 观察池例外", text)
            self.assertIn("买入观察条件", text)
            self.assertIn("暂停观察条件", text)
            self.assertIn("报告正文不得出现裸字段名", text)

    def test_empty_conditions_are_rewritten_without_audit_language(self):
        report = """# 2026-08-11 美股收盘复盘

## 观察池例外
AAPL 当日下跌 1.09%。entry condition 与 pause condition 均为空，无法判断是否进入研究区或暂停线，也不能声称已触发或未触发。
历史 thesis 仍写着旧价格，intraday_plan 为空。
对无 intraday_plan 的 ETF，继续观察。
"""
        normalized = server.normalize_us_close_review_report(
            report,
            self.context([{"symbol": "AAPL", "entry_condition": "", "pause_condition": ""}]),
        )

        self.assertIn("## 观察池需要关注的标的", normalized)
        self.assertIn("AAPL", normalized)
        self.assertIn("1.09%", normalized)
        self.assertIn("目前还没有设置买入观察条件和暂停观察条件", normalized)
        self.assertIn("本次只记录波动，暂时无法判断是否需要采取行动", normalized)
        for field in ("entry condition", "entry_condition", "pause condition", "pause_condition", "thesis", "intraday_plan"):
            self.assertNotIn(field, normalized)
        for phrase in ("观察池例外", "研究区", "暂停线", "触发", "未触发"):
            self.assertNotIn(phrase, normalized)

    def test_structured_conditions_keep_comparison_meaning(self):
        report = """## 观察池例外
AAPL 收盘 175.20，entry condition 为 170–172，pause_condition 为跌破 165；当前接近研究区。
"""
        normalized = server.normalize_us_close_review_report(
            report,
            self.context([{"symbol": "AAPL", "entry_condition": "170–172", "pause_condition": "跌破 165"}]),
        )

        self.assertIn("## 观察池需要关注的标的", normalized)
        self.assertIn("买入观察条件", normalized)
        self.assertIn("暂停观察条件", normalized)
        self.assertIn("当前接近研究区", normalized)
        self.assertNotIn("entry condition", normalized)
        self.assertNotIn("pause_condition", normalized)
        self.assertNotIn("目前还没有设置买入观察条件和暂停观察条件", normalized)

    def test_mixed_watchlist_only_sanitizes_symbols_without_conditions(self):
        report = """## 观察池例外
AAPL 收盘 175.20，entry condition 为 170–172，pause_condition 为跌破 165；当前接近研究区。
MSFT 当日下跌 2.10%，entry_condition 与 pause_condition 均为空，远离研究区。
"""
        normalized = server.normalize_us_close_review_report(
            report,
            self.context([
                {"symbol": "AAPL", "entry_condition": "170–172", "pause_condition": "跌破 165"},
                {"symbol": "MSFT", "entry_condition": "", "pause_condition": ""},
            ]),
        )

        self.assertIn("AAPL 收盘 175.20", normalized)
        self.assertIn("当前接近研究区", normalized)
        self.assertIn("MSFT 当日下跌 2.10%", normalized)
        self.assertIn("MSFT 当日下跌 2.10%\n目前还没有设置买入观察条件和暂停观察条件", normalized)
        self.assertNotIn("MSFT 当日下跌 2.10%，entry", normalized)
        self.assertNotIn("MSFT 当日下跌 2.10%\n远离研究区", normalized)

    def test_already_plain_us_report_is_unchanged(self):
        report = """## 观察池需要关注的标的
AAPL 当日下跌 1.09%。目前还没有设置买入观察条件和暂停观察条件，因此本次只记录波动，暂时无法判断是否需要采取行动。
"""
        self.assertEqual(
            server.normalize_us_close_review_report(
                report,
                self.context([{"symbol": "AAPL", "entry_condition": "", "pause_condition": ""}]),
            ),
            report,
        )

    def test_only_us_close_review_is_normalized(self):
        report = "## 观察池例外\nentry_condition 为空，远离研究区。\n"
        context = self.context([{"symbol": "AAPL", "entry_condition": "", "pause_condition": ""}])

        self.assertEqual(server.normalize_analysis_report_text(report, "close-review", context), report)
        self.assertEqual(server.normalize_analysis_report_text(report, "close-review", context, market="a-share"), report)
        self.assertNotEqual(server.normalize_analysis_report_text(report, "close-review", context, market="us"), report)
        self.assertEqual(server.normalize_analysis_report_text(report, "morning", context, market="us"), report)

    def test_changed_report_keeps_original_copy(self):
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary)
            original = "## 观察池例外\nentry_condition 与 pause_condition 均为空，远离研究区。\n"
            (run_dir / "result.md").write_text(original, encoding="utf-8")

            audit = server.normalize_us_close_review_report_file(
                run_dir,
                self.context([{"symbol": "AAPL", "entry_condition": "", "pause_condition": ""}]),
            )

            self.assertTrue(audit["applied"])
            self.assertEqual(audit["original_file"], "result.original.md")
            self.assertEqual((run_dir / "result.original.md").read_text(encoding="utf-8"), original)
            self.assertNotEqual((run_dir / "result.md").read_text(encoding="utf-8"), original)

    def test_readable_report_does_not_create_an_original_copy(self):
        with tempfile.TemporaryDirectory() as temporary:
            run_dir = Path(temporary)
            (run_dir / "result.md").write_text(
                "## 观察池需要关注的标的\n目前还没有设置买入观察条件和暂停观察条件，因此本次只记录波动，暂时无法判断是否需要采取行动。\n",
                encoding="utf-8",
            )

            audit = server.normalize_us_close_review_report_file(
                run_dir,
                self.context([{"symbol": "AAPL", "entry_condition": "", "pause_condition": ""}]),
            )

            self.assertFalse(audit["applied"])
            self.assertFalse((run_dir / "result.original.md").exists())


if __name__ == "__main__":
    unittest.main()
