import sys
import tempfile
import unittest
from pathlib import Path


APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))
import server  # noqa: E402


class InstrumentAnalysisHistoryTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.paths = server.workspace_paths(Path(self.temporary.name))
        server.ensure_workspace(self.paths["root"])
        server.write_json(self.paths["portfolios"] / "a-share.yaml", {"market": "a-share", "positions": []})
        server.write_json(self.paths["watchlists"] / "a-share.yaml", {"market": "a-share", "items": []})

    def tearDown(self):
        self.temporary.cleanup()

    def add_analysis(self, run_id, record, context=None, insights=None):
        run_dir = self.paths["analyses"] / "2026-07-31" / run_id
        server.write_json(run_dir / "record.json", record)
        if context is not None:
            server.write_json(run_dir / "context.json", context)
        if insights is not None:
            server.write_json(run_dir / "insights.json", insights)
        return run_dir

    def test_associates_direct_target_frozen_context_and_explicit_insight(self):
        created_at = "2026-07-31 10:00:00 CST"
        self.add_analysis("direct", {
            "id": "direct", "market": "a-share", "target": "600350 / 山东高速",
            "analysis_type": "research", "research_mode": "deep", "status": "completed", "created_at": created_at,
        })
        self.add_analysis("position", {
            "id": "position", "market": "a-share", "target": "", "analysis_type": "close-review",
            "status": "completed", "created_at": created_at,
        }, {"market_data": {"positions": [{"symbol": "600350", "name": "山东高速"}], "watchlist": []}})
        self.add_analysis("watch", {
            "id": "watch", "market": "a-share", "target": "", "analysis_type": "morning",
            "status": "completed", "created_at": "2026-07-30 10:00:00 CST",
        }, {"market_data": {"positions": [], "watchlist": [{"symbol": "600350", "name": "山东高速"}]}})
        self.add_analysis("insight", {
            "id": "insight", "market": "a-share", "target": "", "analysis_type": "research",
            "status": "completed", "created_at": "2026-07-29 10:00:00 CST",
        }, {"market_data": {"positions": [], "watchlist": []}}, {
            "instrument_keys": ["a-share:600350"], "parse_status": "valid",
        })
        self.add_analysis("unrelated", {
            "id": "unrelated", "market": "a-share", "target": "000001 / 平安银行",
            "analysis_type": "research", "status": "completed", "created_at": "2026-07-31 12:00:00 CST",
        })

        history = server.instrument_analysis_history(self.paths, "a-share", "600350")

        self.assertEqual([item["id"] for item in history], ["direct", "position", "watch", "insight"])
        self.assertEqual([item["association"] for item in history], ["target", "position", "watchlist", "insight"])
        self.assertTrue(history[0]["direct_target"])
        self.assertEqual(history[1]["association_label"], "冻结持仓")
        self.assertEqual(history[2]["association_label"], "冻结观察池")
        self.assertEqual(history[3]["association_label"], "结构化提及")

    def test_does_not_guess_association_when_context_is_missing(self):
        self.add_analysis("missing-context", {
            "id": "missing-context", "market": "a-share", "target": "", "analysis_type": "morning",
            "status": "completed", "created_at": "2026-07-31 10:00:00 CST",
        })

        self.assertEqual(server.instrument_analysis_history(self.paths, "a-share", "600350"), [])


if __name__ == "__main__":
    unittest.main()
