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
                preflight = server.analysis_preflight(self.paths, market, "intraday")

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
        self.assertIn("workspace-write", command)
        self.assertIn('web_search="live"', command)


if __name__ == "__main__":
    unittest.main()
