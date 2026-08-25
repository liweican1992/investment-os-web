import sys
import tempfile
import unittest
from pathlib import Path


APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))
import server  # noqa: E402


class IntradayAnalysisTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.paths = server.workspace_paths(Path(self.temporary.name))
        server.ensure_workspace(self.paths["root"])

    def tearDown(self):
        self.temporary.cleanup()

    def test_intraday_preflight_refreshes_before_freeze_for_both_markets(self):
        for market in ("a-share", "us"):
            with self.subTest(market=market):
                preflight = server.analysis_preflight(self.paths, market, "intraday", after_close_confirmed=True)

                self.assertTrue(preflight["can_start"])
                self.assertTrue(preflight["refresh_before_freeze"])
                self.assertFalse(preflight["live_market_research"])
                self.assertEqual(preflight["analysis_type"], "intraday")
                self.assertIn("盘中异动分析", preflight["execution_profile"]["sandbox"])

    def test_intraday_uses_the_dedicated_skill_and_network_profile(self):
        run_dir = self.paths["analyses"] / "2026-07-31" / "intraday-test"
        context_file = run_dir / "context.json"
        prompt = server.create_prompt(
            {"market": "a-share", "analysis_type": "intraday", "notes": "", "id": "intraday-test"},
            context_file,
        )
        command = server.codex_command("codex", self.paths["root"], run_dir / "summary.md", prompt, "intraday")

        self.assertIn("$investment-os-intraday-analysis", prompt)
        self.assertIn("research-sources.md", prompt)
        self.assertIn("intraday_action_context", prompt)
        self.assertIn("全部真实持仓", prompt)
        self.assertIn("workspace-write", command)
        self.assertIn('web_search="live"', command)

    def test_a_share_quote_normalizes_intraday_range_and_volume(self):
        quote = server.sina_quote_from_fields(
            ["建设银行", "10.50", "10.00", "10.32", "10.60", "10.26", "", "", "123456", "789012", *( [""] * 20 ), "2026-08-03", "11:06:00"],
        )

        self.assertEqual(quote["open"], 10.50)
        self.assertEqual(quote["high"], 10.60)
        self.assertEqual(quote["low"], 10.26)
        self.assertEqual(quote["volume"], 123456)
        self.assertEqual(quote["turnover"], 789012)
        self.assertEqual(quote["change_pct"], 3.2)

    def test_a_share_quote_keeps_price_when_optional_intraday_fields_are_missing(self):
        quote = server.sina_quote_from_fields(
            ["建设银行", "10.50", "10.00", "10.32", "10.60", "10.26", "", "", "", "", *( [""] * 20 ), "2026-08-03", "11:06:00"],
        )

        self.assertEqual(quote["close"], 10.32)
        self.assertIsNone(quote["volume"])
        self.assertIsNone(quote["turnover"])

    def test_intraday_action_context_keeps_rules_separate_from_frozen_price_facts(self):
        data = {
            "positions": [
                {"symbol": "601939", "name": "建设银行", "quantity": 100, "cost": 9.5, "intraday_plan": "10.20–10.35 仅观察；收回 10.50 再验证"},
                {"symbol": "512760", "name": "芯片ETF", "quantity": 200, "cost": 0},
            ],
            "watchlist": [{
                "symbol": "600660", "name": "福耀玻璃",
                "entry_condition": "49–52", "pause_condition": "中报前不动",
                "intraday_plan": "49.50–50.50 观察首笔；跌破 48.80 暂停",
            }],
            "last_quote_refresh": {
                "fetched_at": "2026-08-03 11:06:00 CST",
                "provider": "sina",
                "indexes": {"科创50": {"close": 1584.2, "change_pct": -3.72}},
                "quotes": {
                    "601939": {"close": 10.32, "previous_close": 10.85, "change_pct": -4.88, "low": 10.26},
                    "512760": {"close": 1.016, "previous_close": 1.074, "change_pct": -5.4, "low": 1.006},
                },
            },
        }

        action = server.intraday_action_context(data)

        self.assertEqual(action["portfolio"]["market_value"], 1235.2)
        self.assertEqual(action["portfolio"]["previous_close_value"], 1299.8)
        self.assertEqual(action["portfolio"]["day_change_value"], -64.6)
        self.assertEqual(action["positions"][0]["intraday_plan"], "10.20–10.35 仅观察；收回 10.50 再验证")
        self.assertEqual(action["positions"][0]["low"], 10.26)
        self.assertEqual(action["positions"][1]["intraday_plan"], "")
        self.assertEqual(action["watchlist"][0]["entry_condition"], "49–52")
        self.assertEqual(action["watchlist"][0]["intraday_plan"], "49.50–50.50 观察首笔；跌破 48.80 暂停")


if __name__ == "__main__":
    unittest.main()
