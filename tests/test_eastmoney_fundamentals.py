import io
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))
import server  # noqa: E402


class Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


class EastmoneyBankMetricsTests(unittest.TestCase):
    def test_bank_metrics_preserve_source_fields_periods_and_nulls(self):
        rows = [
            {
                "ORG_TYPE": "银行", "REPORT_DATE": "2026-03-31 00:00:00", "REPORT_DATE_NAME": "2026一季报",
                "NOTICE_DATE": "2026-04-29", "NET_INTEREST_MARGIN": 1.29, "NONPERLOAN": 1.31,
                "BLDKBBL": 214.38, "LOAN_PROVISION_RATIO": None, "HXYJBCZL": 13.26,
                "FIRST_ADEQUACY_RATIO": 14.56, "NEWCAPITALADER": 18.21,
            },
            {
                "ORG_TYPE": "银行", "REPORT_DATE": "2025-12-31 00:00:00", "REPORT_DATE_NAME": "2025年报",
                "LOAN_PROVISION_RATIO": 2.79, "OVERDUE_LOANS": 462735000000,
            },
        ]
        response = Response(json.dumps({"data": rows}).encode())
        with patch.object(server, "urlopen", return_value=response) as fetch:
            result = server.eastmoney_bank_metrics("601398")

        self.assertIn("code=SH601398", fetch.call_args.args[0].full_url)
        self.assertTrue(result["applicable"])
        self.assertEqual(result["latest"]["metrics"]["cet1_capital_adequacy_ratio"]["source_field"], "HXYJBCZL")
        self.assertEqual(result["latest"]["metrics"]["cet1_capital_adequacy_ratio"]["value"], 13.26)
        self.assertEqual(result["latest"]["metrics"]["loan_loss_provision_ratio"]["value"], 2.79)
        self.assertEqual(result["latest"]["metrics"]["loan_loss_provision_ratio"]["as_of"], "2025-12-31")
        self.assertIsNone(result["history"][0]["metrics"]["loan_loss_provision_ratio"]["value"])

    def test_non_bank_is_not_reported_as_request_error(self):
        response = Response(json.dumps({"data": [{"ORG_TYPE": "工业", "REPORT_DATE": "2025-12-31"}]}).encode())
        with patch.object(server, "urlopen", return_value=response):
            result = server.eastmoney_bank_metrics("600519")
        self.assertFalse(result["applicable"])
        self.assertEqual(result["status"], "missing")


if __name__ == "__main__":
    unittest.main()
