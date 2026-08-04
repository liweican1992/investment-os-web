import sys
import unittest
from pathlib import Path


APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))
import server  # noqa: E402


class AShareCloseReviewLanguageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skill = (APP_ROOT / "skills" / "a-share-portfolio-close-review" / "SKILL.md").read_text(encoding="utf-8")
        cls.prompt = server.create_prompt(
            {"market": "a-share", "analysis_type": "close-review", "network_supplement": False, "notes": "", "id": "language-contract"},
            Path("/private/tmp/language-contract/context.json"),
        )

    def assert_contract_in_skill_and_prompt(self, text):
        self.assertIn(text, self.skill)
        self.assertIn(text, self.prompt)

    def test_close_review_routes_the_bundled_skill(self):
        self.assertIn("$a-share-portfolio-close-review", self.prompt)

    def test_report_contract_forbids_raw_watchlist_field_names(self):
        self.assert_contract_in_skill_and_prompt("报告正文不得出现裸字段名 `thesis`、`entry_condition`、`pause_condition`")

    def test_empty_structured_conditions_do_not_turn_thesis_prices_into_a_research_zone(self):
        self.assert_contract_in_skill_and_prompt("历史研究假设中的价格描述，尚未形成正式条件，需核对/更新")
        self.assert_contract_in_skill_and_prompt("不得据此声称进入、低于、高于、触及或未触及研究区")

    def test_non_empty_structured_conditions_remain_formal_conditions(self):
        self.assert_contract_in_skill_and_prompt("只有结构化的首笔条件或暂停条件非空时，才可称为正式的研究区、首笔条件、暂停线或触发条件")

    def test_conflicting_snapshot_price_uses_plain_language(self):
        self.assert_contract_in_skill_and_prompt("历史研究假设与当前冻结价格不一致，需要更新观察条件")


if __name__ == "__main__":
    unittest.main()
