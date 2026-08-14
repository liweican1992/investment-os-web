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
        self.assertEqual(history[1]["association_label"], "当时的持仓")
        self.assertEqual(history[2]["association_label"], "当时的观察池")
        self.assertEqual(history[3]["association_label"], "报告中提到")

    def test_does_not_guess_association_when_context_is_missing(self):
        self.add_analysis("missing-context", {
            "id": "missing-context", "market": "a-share", "target": "", "analysis_type": "morning",
            "status": "completed", "created_at": "2026-07-31 10:00:00 CST",
        })

        self.assertEqual(server.instrument_analysis_history(self.paths, "a-share", "600350"), [])

    def test_target_scoped_tasks_do_not_fall_back_to_full_portfolio(self):
        self.add_analysis("foreign-discipline", {
            "id": "foreign-discipline", "market": "a-share", "target": "",
            "instrument_key": "a-share:601939", "analysis_type": "discipline-draft",
            "status": "completed", "created_at": "2026-08-10 12:00:00 CST",
        }, {"market_data": {"positions": [{"symbol": "600690", "name": "海尔智家"}], "watchlist": []}})
        self.add_analysis("foreign-research", {
            "id": "foreign-research", "market": "a-share", "target": "600350 / 山东高速",
            "analysis_type": "research", "status": "completed", "created_at": "2026-08-10 11:00:00 CST",
        }, {"market_data": {"positions": [{"symbol": "600690", "name": "海尔智家"}], "watchlist": []}})
        self.add_analysis("own-discipline", {
            "id": "own-discipline", "market": "a-share", "target": "",
            "instrument_key": "a-share:600690", "analysis_type": "discipline-draft",
            "status": "completed", "created_at": "2026-08-10 10:00:00 CST",
        }, {"market_data": {"positions": [{"symbol": "600690", "name": "海尔智家"}], "watchlist": []}})
        self.add_analysis("portfolio-review", {
            "id": "portfolio-review", "market": "a-share", "target": "", "analysis_type": "close-review",
            "status": "completed", "created_at": "2026-08-10 09:00:00 CST",
        }, {"market_data": {"positions": [{"symbol": "600690", "name": "海尔智家"}], "watchlist": []}})

        history = server.instrument_analysis_history(self.paths, "a-share", "600690")

        self.assertEqual([item["id"] for item in history], ["own-discipline", "portfolio-review"])
        self.assertEqual([item["association"] for item in history], ["target", "position"])

    def test_valid_insight_keeps_association_for_target_scoped_task(self):
        self.add_analysis("target-with-insight", {
            "id": "target-with-insight", "market": "a-share", "target": "601939 / 建设银行",
            "analysis_type": "research", "status": "completed", "created_at": "2026-08-10 13:00:00 CST",
        }, {"market_data": {"positions": [{"symbol": "600690", "name": "海尔智家"}], "watchlist": []}}, {
            "instrument_keys": ["a-share:600690"], "parse_status": "valid",
        })

        history = server.instrument_analysis_history(self.paths, "a-share", "600690")

        self.assertEqual([item["id"] for item in history], ["target-with-insight"])
        self.assertEqual(history[0]["association"], "insight")

    def test_invalid_insight_does_not_create_target_scoped_association(self):
        self.add_analysis("invalid-insight", {
            "id": "invalid-insight", "market": "a-share", "target": "601939 / 建设银行",
            "analysis_type": "research", "status": "completed", "created_at": "2026-08-10 13:30:00 CST",
        }, {"market_data": {"positions": [{"symbol": "600690", "name": "海尔智家"}], "watchlist": []}}, {
            "instrument_keys": ["a-share:600690"], "parse_status": "invalid",
        })

        self.assertEqual(server.instrument_analysis_history(self.paths, "a-share", "600690"), [])

    def test_corrupt_context_does_not_create_target_scoped_association(self):
        run_dir = self.add_analysis("corrupt-target-context", {
            "id": "corrupt-target-context", "market": "a-share", "target": "601939 / 建设银行",
            "analysis_type": "research", "status": "completed", "created_at": "2026-08-10 14:00:00 CST",
        })
        (run_dir / "context.json").write_text("{not-json", encoding="utf-8")

        self.assertEqual(server.instrument_analysis_history(self.paths, "a-share", "600690"), [])


if __name__ == "__main__":
    unittest.main()
