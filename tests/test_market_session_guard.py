import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch
from zoneinfo import ZoneInfo


APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))
import server  # noqa: E402


class MarketSessionGuardTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.paths = server.workspace_paths(Path(self.temporary.name))
        server.ensure_workspace(self.paths["root"])

    def tearDown(self):
        self.temporary.cleanup()

    def test_a_share_regular_session_recommends_intraday(self):
        session = server.market_session_state(
            "a-share",
            datetime(2026, 8, 6, 10, 30, tzinfo=ZoneInfo("Asia/Shanghai")),
        )

        self.assertEqual(session["phase"], "regular")
        self.assertEqual(session["recommended_analysis_type"], "intraday")

    def test_us_regular_session_recommends_intraday(self):
        session = server.market_session_state(
            "us",
            datetime(2026, 8, 5, 11, 0, tzinfo=ZoneInfo("America/New_York")),
        )

        self.assertEqual(session["phase"], "regular")
        self.assertEqual(session["recommended_analysis_type"], "intraday")

    def test_a_share_lunch_break_does_not_recommend_intraday(self):
        session = server.market_session_state(
            "a-share",
            datetime(2026, 8, 6, 12, 0, tzinfo=ZoneInfo("Asia/Shanghai")),
        )

        self.assertEqual(session["phase"], "off-hours")
        self.assertIsNone(session["recommended_analysis_type"])

    def test_a_share_post_close_recommends_close_review(self):
        session = server.market_session_state(
            "a-share",
            datetime(2026, 7, 31, 15, 0, tzinfo=ZoneInfo("Asia/Shanghai")),
        )

        self.assertEqual(session["phase"], "post-close")
        self.assertEqual(session["recommended_analysis_type"], "close-review")
        self.assertTrue(session["requires_intraday_confirmation"])

    def test_us_post_close_recommends_close_review(self):
        session = server.market_session_state(
            "us",
            datetime(2026, 7, 31, 16, 0, tzinfo=ZoneInfo("America/New_York")),
        )

        self.assertEqual(session["phase"], "post-close")
        self.assertEqual(session["recommended_analysis_type"], "close-review")
        self.assertTrue(session["requires_intraday_confirmation"])
        self.assertIn("收盘复盘", session["notice"])

    def test_a_share_intraday_needs_explicit_post_close_confirmation(self):
        post_close = {
            "market": "a-share", "phase": "post-close", "is_regular_session": False,
            "recommended_analysis_type": "close-review", "requires_intraday_confirmation": True,
            "notice": "A 股常规交易已收盘。",
        }
        with patch.object(server, "market_session_state", return_value=post_close):
            blocked = server.analysis_preflight(self.paths, "a-share", "intraday")
            confirmed = server.analysis_preflight(self.paths, "a-share", "intraday", after_close_confirmed=True)

        self.assertFalse(blocked["can_start"])
        self.assertIn("收盘复盘", blocked["errors"][0])
        self.assertTrue(confirmed["can_start"])
        self.assertTrue(confirmed["market_session"]["requires_intraday_confirmation"])

    def test_us_intraday_needs_explicit_post_close_confirmation(self):
        post_close = {
            "market": "us", "phase": "post-close", "is_regular_session": False,
            "recommended_analysis_type": "close-review", "requires_intraday_confirmation": True,
            "notice": "美股常规交易已收盘。",
        }
        with patch.object(server, "market_session_state", return_value=post_close):
            blocked = server.analysis_preflight(self.paths, "us", "intraday")
            confirmed = server.analysis_preflight(self.paths, "us", "intraday", after_close_confirmed=True)

        self.assertFalse(blocked["can_start"])
        self.assertIn("美股常规交易已收盘", blocked["errors"][0])
        self.assertTrue(confirmed["can_start"])


if __name__ == "__main__":
    unittest.main()
