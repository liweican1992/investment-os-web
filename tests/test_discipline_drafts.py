import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))
import server  # noqa: E402


class DisciplineDraftTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.paths = server.workspace_paths(Path(self.temporary.name))
        server.ensure_workspace(self.paths["root"])
        server.write_json(self.paths["portfolios"] / "a-share.yaml", {
            "market": "a-share",
            "positions": [{"symbol": "601939", "name": "建设银行", "quantity": 100, "cost": 9.5, "intraday_plan": ""}],
        })
        server.write_json(self.paths["watchlists"] / "a-share.yaml", {"market": "a-share", "items": []})

    def tearDown(self):
        self.temporary.cleanup()

    def create_draft_run(self, run_id="draft-001", symbol="601939", name="建设银行"):
        run_dir = self.paths["analyses"] / "2026-08-03" / run_id
        instrument_key = f"a-share:{symbol}"
        record = {
            "id": run_id, "market": "a-share", "analysis_type": "discipline-draft", "status": "completed",
            "created_at": "2026-08-03 12:00:00 CST", "instrument_key": instrument_key,
            "discipline_draft_requested": True, "target": f"{symbol} / {name}",
        }
        server.write_json(run_dir / "record.json", record)
        server.write_json(run_dir / "discipline-draft.json", {
            "schema": server.DISCIPLINE_DRAFT_SCHEMA,
            "instrument_key": instrument_key,
            "analysis_id": run_id,
            "generated_at": "2026-08-03 12:05:00 CST",
            "proposed_intraday_plan": "仅在收盘确认后复核；盘中不因单日波动改变仓位。",
            "rationale": ["已核验公开披露"],
            "next_validation": ["核验下一次业绩披露"],
            "data_gaps": ["行业数据待交叉核验"],
            "source_refs": ["https://example.com/source"],
        })
        return run_dir

    def add_price_action_card(self, run_dir):
        document = server.read_json(run_dir / "discipline-draft.json", {})
        document["action_card_format"] = "price-zones-v1"
        document["action_card"] = [
            {"key": "hold", "price_zone": "49.00–52.00", "rule": "保持观察，不因盘中单日波动自动建仓。"},
            {"key": "add", "price_zone": "47.50–49.00", "rule": "仅在安全边际与基本面条件同时满足时复核首笔建仓。"},
            {"key": "reduce", "price_zone": "58.00–60.00", "rule": "建仓后仅在估值或仓位过重时复核减仓。"},
            {"key": "pause", "price_zone": "收盘跌破 46.80", "rule": "暂停新增风险暴露，重审基本面与原研究假设。"},
            {"key": "close_validation", "price_zone": "收回 49.20", "rule": "收盘站回验证线后，再核对量能与公开披露。"},
        ]
        server.write_json(run_dir / "discipline-draft.json", document)

    def test_detail_exposes_valid_draft_without_changing_current_plan(self):
        self.create_draft_run()

        detail = server.instrument_detail(self.paths, "a-share", "601939")

        self.assertEqual(detail["discipline"]["active_plan"], "")
        self.assertTrue(detail["discipline"]["can_generate"])
        self.assertEqual(detail["discipline"]["drafts"][0]["analysis_id"], "draft-001")
        self.assertIn("收盘确认", detail["discipline"]["drafts"][0]["proposed_intraday_plan"])

    def test_detail_exposes_pending_draft_to_prevent_duplicate_submission(self):
        run_dir = self.paths["analyses"] / "2026-08-03" / "draft-pending"
        server.write_json(run_dir / "record.json", {
            "id": "draft-pending", "market": "a-share", "analysis_type": "discipline-draft", "status": "running",
            "created_at": "2026-08-03 12:00:00 CST", "instrument_key": "a-share:601939",
            "discipline_draft_requested": True, "status_detail": "正在生成候选纪律",
        })

        detail = server.instrument_detail(self.paths, "a-share", "601939")

        self.assertEqual(detail["discipline"]["pending"]["id"], "draft-pending")
        self.assertEqual(detail["discipline"]["pending"]["status"], "running")

    def test_apply_adopts_only_valid_target_bound_draft_and_keeps_source_version(self):
        self.create_draft_run()

        adopted = server.apply_discipline_draft(self.paths, "a-share", "601939", "draft-001")
        portfolio = server.read_json(self.paths["portfolios"] / "a-share.yaml", {})
        position = portfolio["positions"][0]

        self.assertIn("收盘确认", adopted["intraday_plan"])
        self.assertEqual(position["intraday_plan"], adopted["intraday_plan"])
        self.assertEqual(position["intraday_plan_versions"][-1]["source"], {"kind": "discipline-draft", "analysis_id": "draft-001"})

    def test_watchlist_stock_can_generate_and_adopt_entry_discipline_without_creating_position(self):
        server.write_json(self.paths["watchlists"] / "a-share.yaml", {
            "market": "a-share",
            "items": [{
                "symbol": "600660", "name": "福耀玻璃",
                "entry_condition": "49–52", "pause_condition": "中报前不动",
            }],
        })
        self.create_draft_run("draft-watch", "600660", "福耀玻璃")
        portfolio_before = server.read_json(self.paths["portfolios"] / "a-share.yaml", {})

        detail = server.instrument_detail(self.paths, "a-share", "600660")
        adopted = server.apply_discipline_draft(self.paths, "a-share", "600660", "draft-watch")
        portfolio_after = server.read_json(self.paths["portfolios"] / "a-share.yaml", {})
        watchlist = server.read_json(self.paths["watchlists"] / "a-share.yaml", {})

        self.assertIsNone(detail["position"])
        self.assertIsNotNone(detail["watch"])
        self.assertTrue(detail["discipline"]["can_generate"])
        self.assertTrue(detail["discipline"]["watch_mode"])
        self.assertEqual(adopted["scope"], "watchlist")
        self.assertEqual(watchlist["items"][0]["intraday_plan"], adopted["intraday_plan"])
        self.assertEqual(watchlist["items"][0]["entry_condition"], "49–52")
        self.assertEqual(watchlist["items"][0]["pause_condition"], "中报前不动")
        self.assertEqual(adopted["filled_conditions"], {})
        self.assertEqual(portfolio_after, portfolio_before)

    def test_watchlist_adoption_fills_empty_entry_and_pause_conditions_from_action_card(self):
        server.write_json(self.paths["watchlists"] / "a-share.yaml", {
            "market": "a-share",
            "items": [{
                "symbol": "600660", "name": "福耀玻璃", "thesis": "玻璃业务长期跟踪",
                "entry_condition": "", "pause_condition": "",
            }],
        })
        run_dir = self.create_draft_run("draft-watch-card", "600660", "福耀玻璃")
        self.add_price_action_card(run_dir)

        adopted = server.apply_discipline_draft(self.paths, "a-share", "600660", "draft-watch-card")
        watch = server.read_json(self.paths["watchlists"] / "a-share.yaml", {})["items"][0]

        self.assertEqual(watch["thesis"], "玻璃业务长期跟踪")
        self.assertIn("首笔建仓观察｜47.50–49.00", watch["entry_condition"])
        self.assertIn("收盘验证｜收回 49.20", watch["entry_condition"])
        self.assertIn("暂停／重审｜收盘跌破 46.80", watch["pause_condition"])
        self.assertEqual(adopted["filled_conditions"]["entry_condition"], watch["entry_condition"])
        self.assertEqual(adopted["filled_conditions"]["pause_condition"], watch["pause_condition"])

    def test_validator_strips_model_status_prefix_from_adoptable_plan(self):
        run_dir = self.create_draft_run("draft-prefixed")
        document = server.read_json(run_dir / "discipline-draft.json", {})
        document["proposed_intraday_plan"] = "尚未采用的候选纪律：盘中不因单日波动改变仓位，收盘后复核。"
        server.write_json(run_dir / "discipline-draft.json", document)

        draft, error = server.validate_discipline_draft(document, "a-share:601939", "draft-prefixed")

        self.assertEqual(error, "")
        self.assertEqual(draft["proposed_intraday_plan"], "盘中不因单日波动改变仓位，收盘后复核。")

    def test_prompt_requires_draft_file_and_never_auto_writes_portfolio(self):
        run_dir = self.paths["analyses"] / "2026-08-03" / "draft-001"
        prompt = server.create_prompt({
            "id": "draft-001", "market": "a-share", "analysis_type": "discipline-draft",
            "target": "601939 / 建设银行", "instrument_key": "a-share:601939", "notes": "",
            "generator_preferences": {
                "position_intent": "长期核心", "add_policy": "只给观察条件",
                "reduce_policy": "估值或仓位过重时复核", "special_request": "",
            },
        }, run_dir / "context.json")
        command = server.codex_command("codex", self.paths["root"], run_dir / "summary.md", prompt, "discipline-draft")

        self.assertIn("交易纪律生成器", prompt)
        self.assertIn("action_card", prompt)
        self.assertIn("price-zones-v1", prompt)
        self.assertIn("减仓复核区", prompt)
        self.assertIn("daily_candles", prompt)
        self.assertIn("20／60 日区间", prompt)
        self.assertIn("日内 high/low", prompt)
        self.assertIn("不要调用或复写 `$investment-research`", prompt)
        self.assertIn("discipline-draft.json", prompt)
        self.assertIn("不得修改、覆盖或将任何候选内容写回 portfolio", prompt)
        self.assertIn("workspace-write", command)
        self.assertIn('web_search="live"', command)

    def test_action_card_is_normalized_into_an_adoptable_five_line_plan(self):
        document = {
            "schema": server.DISCIPLINE_DRAFT_SCHEMA,
            "instrument_key": "a-share:601939", "analysis_id": "draft-card",
            "generated_at": "2026-08-03 12:05:00 CST",
            "proposed_intraday_plan": "模型冗余文本不应被采用",
            "action_card": [
                {"key": "reduce", "rule": "仅在估值或仓位显著偏离目标时，于收盘后复核减仓。"},
                {"key": "hold", "rule": "持有现有仓位；盘中单日波动不单独改变数量。"},
                {"key": "pause", "rule": "未完成基本面或价格确认前，暂停新增操作。"},
                {"key": "close_validation", "rule": "收盘前核验价格是否回到关键区间及是否有可核验新公告。"},
                {"key": "add", "rule": "只记录满足安全边际和收盘确认后的加仓观察条件。"},
            ],
            "rationale": ["已核验公开披露"], "next_validation": ["核验下一次业绩披露"],
            "data_gaps": [], "source_refs": ["https://example.com/source"],
        }

        draft, error = server.validate_discipline_draft(document, "a-share:601939", "draft-card")

        self.assertEqual(error, "")
        self.assertEqual([item["key"] for item in draft["action_card"]], ["hold", "add", "reduce", "pause", "close_validation"])
        self.assertTrue(draft["proposed_intraday_plan"].startswith("持有："))
        self.assertNotIn("模型冗余文本", draft["proposed_intraday_plan"])

    def test_new_price_zone_card_requires_a_number_for_every_action(self):
        action_card = [
            {"key": "hold", "price_zone": "10.90–11.10", "rule": "位于当前持有区间时维持底仓，不因盘中波动改单。"},
            {"key": "add", "price_zone": "10.50–10.80", "rule": "仅在非放量下跌且收盘确认后复核小幅加仓。"},
            {"key": "reduce", "price_zone": "11.60–12.00", "rule": "到达该区只复核仓位和估值，不自动卖出。"},
            {"key": "pause", "price_zone": "收盘跌破 10.50", "rule": "停止所有新增风险暴露，复核分红和基本面。"},
            {"key": "close_validation", "price_zone": "收回 11.10–11.20", "rule": "收盘站回该区后确认趋势修复和量能。"},
        ]

        card, error = server.normalize_discipline_action_card(action_card, require_price_zones=True)

        self.assertEqual(error, "")
        self.assertEqual(card[1]["price_zone"], "10.50–10.80")
        missing_price = [dict(item) for item in action_card]
        missing_price[2]["price_zone"] = "等待确认"
        invalid, invalid_error = server.normalize_discipline_action_card(missing_price, require_price_zones=True)
        self.assertIsNone(invalid)
        self.assertIn("价格坐标", invalid_error)

    def test_generator_preferences_require_explicit_supported_choices(self):
        preferences, error = server.normalize_discipline_preferences({
            "position_intent": "长期核心", "add_policy": "只给观察条件",
            "reduce_policy": "估值或仓位过重时复核", "special_request": "优先安全边际",
        })

        self.assertEqual(error, "")
        self.assertEqual(preferences["special_request"], "优先安全边际")
        invalid, invalid_error = server.normalize_discipline_preferences({"position_intent": "随便"})
        self.assertIsNone(invalid)
        self.assertIn("position_intent", invalid_error)

    def test_manual_version_append_keeps_existing_draft_history(self):
        position = {"intraday_plan": "旧纪律"}
        server.append_plan_version(position, "旧纪律", {"kind": "discipline-draft", "analysis_id": "draft-001"})
        server.append_plan_version(position, "手动修订", {"kind": "manual"})

        self.assertEqual(len(position["intraday_plan_versions"]), 2)
        self.assertEqual(position["intraday_plan_versions"][-1]["content"], "手动修订")
        self.assertEqual(position["intraday_plan_versions"][-1]["source"], {"kind": "manual"})

    def test_discipline_data_packet_adds_nominal_daily_ranges_without_signal(self):
        bundle_path = "market-data/a-share/2026-08-03/research/packet-001.json"
        base = {"id": "packet-001", "file": bundle_path, "sources": {}, "errors": []}
        candles = [
            {"date": f"2026-07-{index:02d}", "open": 10 + index / 100, "close": 10.1 + index / 100,
             "high": 10.3 + index / 100, "low": 9.9 + index / 100, "volume": 1000}
            for index in range(1, 25)
        ]
        with mock.patch.object(server, "prepare_research_data", return_value=base), mock.patch.object(server, "eastmoney_daily_candles", return_value={
            "provider": "eastmoney", "fetched_at": "2026-08-03 12:00:00 CST",
            "price_basis": "日线未复权（fqt=0，名义交易价格）", "interval": "1d", "candles": candles,
        }):
            packet = server.prepare_discipline_data(self.paths, "a-share", "600350 / 山东高速")

        self.assertEqual(packet["discipline_data_version"], "investment-os/discipline-data-v1")
        self.assertEqual(packet["sources"]["daily_candles"]["status"], "ready")
        self.assertEqual(packet["price_stats"]["range_20d"]["low"], 9.95)
        self.assertNotIn("recommendation", packet["price_stats"])
        self.assertTrue((self.paths["root"] / bundle_path).is_file())

    def test_discipline_data_packet_marks_recent_cached_candles_as_partial_on_provider_failure(self):
        candles = [
            {"date": f"2026-07-{index:02d}", "open": 10, "close": 10.1,
             "high": 10.3, "low": 9.9, "volume": 1000}
            for index in range(1, 25)
        ]
        daily = {"provider": "eastmoney", "fetched_at": "2026-08-03 12:00:00 CST",
                 "price_basis": "日线未复权（fqt=0，名义交易价格）", "interval": "1d", "candles": candles}
        server.cache_discipline_candles(self.paths, "a-share", "600350", daily)
        base = {"id": "packet-cache", "file": "market-data/a-share/2026-08-03/research/packet-cache.json", "sources": {}, "errors": []}
        with mock.patch.object(server, "prepare_research_data", return_value=base), mock.patch.object(server, "eastmoney_daily_candles", side_effect=ValueError("temporary upstream error")), mock.patch.object(server, "sina_daily_candles", side_effect=ValueError("fallback unavailable")):
            packet = server.prepare_discipline_data(self.paths, "a-share", "600350 / 山东高速")

        source = packet["sources"]["daily_candles"]
        self.assertEqual(source["status"], "partial")
        self.assertIn("temporary upstream error", source["fallback_reason"])
        self.assertEqual(packet["price_stats"]["observations"], 24)
        self.assertTrue(packet["errors"][0].startswith("近期日线实时刷新失败"))

    def test_valid_structured_draft_without_markdown_gets_transparent_fallback_report(self):
        run_dir = self.create_draft_run("draft-fallback")
        document = server.read_json(run_dir / "discipline-draft.json", {})
        document.update({
            "action_card_format": "price-zones-v1",
            "action_card": [
                {"key": "hold", "price_zone": "10.90–11.20", "rule": "位于该区间时维持现有底仓，不因盘中波动改单。"},
                {"key": "add", "price_zone": "10.50–10.80", "rule": "仅在非放量下跌且收盘确认后复核小幅加仓。"},
                {"key": "reduce", "price_zone": "11.60–12.00", "rule": "到达该区后复核仓位和估值，不自动卖出。"},
                {"key": "pause", "price_zone": "收盘跌破 10.50", "rule": "停止新增风险暴露并重新核验基本面。"},
                {"key": "close_validation", "price_zone": "收回 11.10–11.20", "rule": "收盘站回该区后复核趋势与量能。"},
            ],
        })
        server.write_json(run_dir / "discipline-draft.json", document)
        record = server.read_json(run_dir / "record.json", {})

        report_path = server.materialize_discipline_draft_report(run_dir, record)

        self.assertEqual(report_path, run_dir / "result.md")
        content = report_path.read_text(encoding="utf-8")
        self.assertIn("结构化行动卡归档生成", content)
        self.assertIn("10.50–10.80", content)
        self.assertIn("不会自动交易", content)


if __name__ == "__main__":
    unittest.main()
