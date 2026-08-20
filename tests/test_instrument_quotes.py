from datetime import datetime, timezone
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))
import server  # noqa: E402


class InstrumentQuoteTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.paths = server.workspace_paths(Path(self.temporary.name))

    def tearDown(self):
        self.temporary.cleanup()

    def test_a_share_quote_is_read_only_and_keeps_provider_timestamp(self):
        snapshot = {
            "fetched_at": "2026-08-04 10:00:00 CST", "provider": "sina", "errors": [],
            "quotes": {"601398": {"name": "工商银行", "close": 8.15, "previous_close": 8.0,
                                  "change_pct": 1.88, "provider": "sina", "date": "2026-08-04", "time": "10:00:00"}},
        }
        with mock.patch.object(server, "fetch_a_share_market", return_value=snapshot) as fetch:
            result = server.fetch_instrument_quote(self.paths, "a-share", "601398")

        fetch.assert_called_once_with(["601398"])
        self.assertEqual(result["name"], "工商银行")
        self.assertEqual(result["quote"]["close"], 8.15)
        self.assertEqual(result["quote"]["provider"], "sina")
        self.assertEqual(result["quote"]["as_of"], "2026-08-04 10:00:00")

    def test_us_quote_uses_preferred_adapter_without_loading_market_indexes(self):
        quote = {"close": 190.01, "previous_close": 189.0, "change_pct": 0.53,
                 "provider": "openbb/yfinance", "name": "NVIDIA Corporation"}
        with mock.patch.object(server, "preferred_us_quote", return_value=quote) as fetch:
            result = server.fetch_instrument_quote(self.paths, "us", "nvda")

        fetch.assert_called_once_with(self.paths, "/api/v1/equity/price/historical", "NVDA")
        self.assertEqual(result["symbol"], "NVDA")
        self.assertEqual(result["quote"]["close"], 190.01)
        self.assertEqual(result["quote"]["provider"], "openbb/yfinance")

    def test_us_equity_falls_back_to_tencent_after_yahoo_failure(self):
        tencent_quote = {
            "close": 305.59,
            "previous_close": 305.93,
            "change_pct": -0.11,
            "as_of": "2026-08-17",
            "provider": "tencent-finance",
            "name": "苹果",
        }
        with mock.patch.object(server, "openbb_us_historical_quote", side_effect=ValueError("OpenBB 404")), \
             mock.patch.object(server, "yahoo_us_chart_quote", side_effect=ValueError("Yahoo 403")), \
             mock.patch.object(server, "tencent_us_equity_quote", return_value=tencent_quote) as fetch:
            quote = server.preferred_us_quote(
                self.paths,
                "/api/v1/equity/price/historical",
                "AAPL",
            )

        fetch.assert_called_once_with("AAPL")
        self.assertEqual(quote["close"], 305.59)
        self.assertEqual(quote["provider"], "tencent-finance")
        self.assertIn("Yahoo Finance：Yahoo 403", quote["fallback_reason"])

    def test_tencent_us_equity_parser_normalizes_price_pair_and_date(self):
        payload = 'v_usAAPL="200~苹果~AAPL.OQ~305.59~305.93~306.21~0~0~0~0~0~0~0~0~0~0~0~0~0~0~0~0~0~0~0~0~0~0~0~~2026-08-17 16:00:02~-0.34~-0.11";'
        with mock.patch.object(server, "tencent_request", return_value=payload):
            quote = server.tencent_us_equity_quote("AAPL")

        self.assertEqual(quote["name"], "苹果")
        self.assertEqual(quote["close"], 305.59)
        self.assertEqual(quote["previous_close"], 305.93)
        self.assertEqual(quote["as_of"], "2026-08-17")
        self.assertEqual(quote["provider"], "tencent-finance")

    def test_quote_rejects_an_invalid_symbol_before_contacting_a_provider(self):
        with self.assertRaisesRegex(ValueError, "代码格式"):
            server.fetch_instrument_quote(self.paths, "a-share", "not-a-stock")

    def test_tencent_us_index_parser_normalizes_price_pair_and_date(self):
        payload = 'v_usINX="200~标普500~.INX~7745.06~7785.76~7790.68~0~0~0~0~0~0~0~0~0~0~0~0~0~0~0~0~0~0~0~0~0~0~0~~2026-08-17 16:42:27~-40.70~-0.52";'
        with mock.patch.object(server, "tencent_request", return_value=payload):
            quote = server.tencent_us_index_quote("usINX")

        self.assertEqual(quote["provider"], "tencent-finance")
        self.assertEqual(quote["name"], "标普500")
        self.assertEqual(quote["close"], 7745.06)
        self.assertEqual(quote["previous_close"], 7785.76)
        self.assertEqual(quote["as_of"], "2026-08-17")
        self.assertEqual(quote["change_pct"], -0.52)

    def test_us_index_falls_back_to_tencent_after_openbb_and_yahoo_failure(self):
        tencent_quote = {
            "close": 7745.06,
            "previous_close": 7785.76,
            "change_pct": -0.52,
            "as_of": "2026-08-17",
            "provider": "tencent-finance",
            "name": "标普500",
        }
        with mock.patch.object(server, "openbb_us_historical_quote", side_effect=ValueError("OpenBB yfinance 403")), \
             mock.patch.object(server, "yahoo_us_chart_quote", side_effect=ValueError("HTTP Error 403: Forbidden")), \
             mock.patch.object(server, "tencent_us_index_quote", return_value=tencent_quote) as fetch:
            quote = server.preferred_us_index_quote(self.paths, "^GSPC")

        fetch.assert_called_once_with("usINX")
        self.assertEqual(quote["provider"], "tencent-finance")
        self.assertIn("OpenBB：OpenBB yfinance 403", quote["fallback_reason"])
        self.assertIn("Yahoo Finance：HTTP Error 403: Forbidden", quote["fallback_reason"])

    def test_us_index_snapshot_surfaces_tencent_fallback_reason(self):
        quote = {"close": 100.0, "previous_close": 99.0, "change_pct": 1.01, "provider": "tencent-finance", "fallback_reason": "Yahoo Finance：HTTP Error 403"}
        with mock.patch.object(server, "preferred_us_index_quote", side_effect=lambda *_: dict(quote)):
            snapshot = server.fetch_us_market_indexes(self.paths)

        self.assertEqual(snapshot["provider"], "tencent-finance")
        self.assertEqual(len(snapshot["indexes"]), 4)
        self.assertTrue(all(item["provider"] == "tencent-finance" for item in snapshot["indexes"].values()))
        self.assertEqual(len(snapshot["fallbacks"]), 4)
        self.assertIn("Yahoo Finance：HTTP Error 403", snapshot["fallbacks"][0])

    def test_yahoo_quote_as_of_tracks_last_valid_close_when_series_contains_null(self):
        timestamps = [
            int(datetime(2026, 8, 9, 20, 0, tzinfo=timezone.utc).timestamp()),
            int(datetime(2026, 8, 10, 1, 0, tzinfo=timezone.utc).timestamp()),
            int(datetime(2026, 8, 11, 1, 0, tzinfo=timezone.utc).timestamp()),
            int(datetime(2026, 8, 12, 1, 0, tzinfo=timezone.utc).timestamp()),
        ]
        result = {
            "meta": {"exchangeTimezoneName": "America/New_York"},
            "timestamp": timestamps,
            "indicators": {"quote": [{"close": [100.0, None, 102.0, 103.0]}]},
        }

        quote = server.yahoo_chart_quote(result)

        self.assertEqual(quote["close"], 103.0)
        self.assertEqual(quote["previous_close"], 102.0)
        self.assertEqual(quote["as_of"], "2026-08-11")

    def test_openbb_quote_preserves_last_valid_row_date(self):
        payload = {
            "provider": "yfinance",
            "results": [
                {"close": 100.0, "date": "2026-08-09T00:00:00"},
                {"close": None, "date": "2026-08-10T00:00:00"},
                {"close": 102.0, "datetime": "2026-08-11T23:00:00Z"},
            ],
        }

        class FakeResponse:
            def read(self):
                return json.dumps(payload).encode("utf-8")

        with mock.patch.object(server, "openbb_service_config", return_value={"url": "http://openbb"}), \
             mock.patch.object(server, "probe_openbb_api", return_value={"running": True}), \
             mock.patch.object(server, "urlopen", return_value=FakeResponse()):
            quote = server.openbb_us_historical_quote(self.paths, "/api/v1/index/price/historical", "^VIX")

        self.assertEqual(quote["close"], 102.0)
        self.assertEqual(quote["previous_close"], 100.0)
        self.assertEqual(quote["as_of"], "2026-08-11")


if __name__ == "__main__":
    unittest.main()
