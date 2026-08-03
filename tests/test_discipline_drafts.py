import sys
import tempfile
import unittest
from pathlib import Path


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

    def create_draft_run(self, run_id="draft-001"):
        run_dir = self.paths["analyses"] / "2026-08-03" / run_id
        record = {
            "id": run_id, "market": "a-share", "analysis_type": "discipline-draft", "status": "completed",
            "created_at": "2026-08-03 12:00:00 CST", "instrument_key": "a-share:601939",
            "discipline_draft_requested": True, "target": "601939 / 建设银行",
        }
        server.write_json(run_dir / "record.json", record)
        server.write_json(run_dir / "discipline-draft.json", {
            "schema": server.DISCIPLINE_DRAFT_SCHEMA,
            "instrument_key": "a-share:601939",
            "analysis_id": run_id,
            "generated_at": "2026-08-03 12:05:00 CST",
            "proposed_intraday_plan": "仅在收盘确认后复核；盘中不因单日波动改变仓位。",
            "rationale": ["已核验公开披露"],
            "next_validation": ["核验下一次业绩披露"],
            "data_gaps": ["行业数据待交叉核验"],
            "source_refs": ["https://example.com/source"],
        })
        return run_dir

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


if __name__ == "__main__":
    unittest.main()
