import sys
import tempfile
import unittest
from pathlib import Path


APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))
import server  # noqa: E402


class UsCloseReviewTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.paths = server.workspace_paths(Path(self.temporary.name))
        server.ensure_workspace(self.paths["root"])

    def tearDown(self):
        self.temporary.cleanup()

    def test_us_close_review_refreshes_before_the_immutable_snapshot(self):
        preflight = server.analysis_preflight(self.paths, "us", "close-review", network_supplement=True)

        self.assertTrue(preflight["can_start"])
        self.assertTrue(preflight["refresh_before_freeze"])
        self.assertTrue(preflight["network_supplement"])
        self.assertFalse(preflight["live_market_research"])

    def test_us_close_review_uses_its_dedicated_skill_and_optional_network_profile(self):
        run_dir = self.paths["analyses"] / "2026-08-04" / "us-close-test"
        context_file = run_dir / "context.json"
        prompt = server.create_prompt(
            {"market": "us", "analysis_type": "close-review", "network_supplement": True, "notes": "", "id": "us-close-test"},
            context_file,
        )
        command = server.codex_command("codex", self.paths["root"], run_dir / "summary.md", prompt, "close-review", True)

        self.assertIn("$us-portfolio-close-review", prompt)
        self.assertIn("美东", prompt)
        self.assertIn("research-sources.md", prompt)
        self.assertIn("下一交易日只看三项", prompt)
        self.assertIn("workspace-write", command)
        self.assertIn('web_search="live"', command)

    def test_us_close_review_without_network_keeps_the_snapshot_only(self):
        prompt = server.create_prompt(
            {"market": "us", "analysis_type": "close-review", "network_supplement": False, "notes": "", "id": "us-close-offline"},
            self.paths["analyses"] / "2026-08-04" / "us-close-offline" / "context.json",
        )

        self.assertIn("默认不联网", prompt)
        self.assertNotIn("本次已明确启用“联网补充复盘”", prompt)


if __name__ == "__main__":
    unittest.main()
