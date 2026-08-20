import math
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch


APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))
import server  # noqa: E402


def trend_rows(closes):
    return [
        {
            "timestamp": float(index),
            "high": close + 1,
            "low": close - 1,
            "close": float(close),
        }
        for index, close in enumerate(closes, start=1)
    ]


class TrendMonitorTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.paths = server.workspace_paths(Path(self.temporary.name))

    def tearDown(self):
        self.temporary.cleanup()

    def test_number_sma_and_atr_reject_invalid_or_short_inputs(self):
        self.assertIsNone(server._trend_number(None))
        self.assertIsNone(server._trend_number(float("nan")))
        self.assertIsNone(server._trend_number(float("inf")))
        self.assertEqual(server._trend_number("12.5"), 12.5)
        self.assertIsNone(server._trend_sma([1, 2], 3))
        self.assertEqual(server._trend_sma([1, 2, 3], 2), 2.5)
        self.assertIsNone(server._trend_atr([2], [0], [1], 1))
        self.assertEqual(server._trend_atr([11, 12, 13], [9, 10, 11], [10, 11, 12], 2), 2)

    def test_signal_requires_at_least_sixty_daily_rows(self):
        with self.assertRaisesRegex(ValueError, "日线不足"):
            server.trend_signal_for_rows(trend_rows([100] * 59))

    def test_live_price_previous_close_uses_adjacent_daily_sessions(self):
        rows = trend_rows([100] * 58 + [101, 102])

        near_daily = server.trend_signal_for_rows(rows, 102.01)
        intraday = server.trend_signal_for_rows(rows, 104)
        fallback = server.trend_signal_for_rows(rows, None)

        self.assertEqual(near_daily["previousClose"], 101)
        self.assertEqual(intraday["previousClose"], 102)
        self.assertEqual(fallback["previousClose"], 101)

    def test_signal_and_ma60_confirmation_cover_all_six_actions(self):
        cases = [
            ([100] * 60, 102, "YES", "BUY_HOLD", 6),
            ([120] * 40 + [100] * 20, 102, "YES", "REBOUND", 5),
            ([80] * 40 + [100] * 20, 100, "NEUTRAL", "HOLD_WATCH", 4),
            ([120] * 40 + [100] * 20, 100, "NEUTRAL", "DEFENSIVE_WATCH", 3),
            ([80] * 40 + [100] * 20, 98, "NO", "REDUCE", 2),
            ([100] * 60, 98, "NO", "SELL_DEFENSIVE", 1),
        ]

        for closes, live_price, signal, action, rank in cases:
            with self.subTest(signal=signal, action=action):
                result = server.trend_signal_for_rows(trend_rows(closes), live_price)
                self.assertEqual(result["signal"], signal)
                self.assertEqual(result["actionSignal"], action)
                self.assertEqual(result["actionRank"], rank)
                self.assertTrue(math.isfinite(result["bufferPct"]))
                self.assertTrue(result["chart"])
                self.assertIn("ma20", result["chart"][-1])
                self.assertIn("ma60", result["chart"][-1])
                self.assertIn("upper", result["chart"][-1])
                self.assertIn("lower", result["chart"][-1])

    def test_read_cache_returns_missing_then_accepts_valid_schema(self):
        missing = server.read_trend_monitor(self.paths)
        self.assertEqual(missing["cacheStatus"], "missing")
        self.assertEqual(missing["records"], [])

        cached = {"schema": server.TREND_MONITOR_SCHEMA, "records": [{"symbol": "SPY"}]}
        server.write_json(server.trend_monitor_cache_path(self.paths), cached)

        self.assertEqual(server.read_trend_monitor(self.paths), cached)

    def test_universe_merges_core_positions_and_watchlist_without_duplicates(self):
        server.write_json(
            server.market_document(self.paths, "us", "portfolio"),
            {"market": "us", "positions": [{"symbol": " aapl ", "name": "Apple"}, {"symbol": "SPY"}]},
        )
        server.write_json(
            server.market_document(self.paths, "us", "watchlist"),
            {"market": "us", "items": [{"symbol": "AAPL"}, {"symbol": "msft", "name": "Microsoft"}, {"symbol": "INVALID/SYMBOL"}]},
        )

        universe = server.trend_monitor_universe(self.paths)
        symbols = [item["symbol"] for item in universe]

        self.assertEqual(symbols[:4], list(server.TREND_MONITOR_CORE_SYMBOLS))
        self.assertEqual(symbols.count("SPY"), 1)
        self.assertEqual(symbols.count("AAPL"), 1)
        self.assertEqual(symbols.count("MSFT"), 1)
        self.assertNotIn("INVALIDSYMBOL", symbols)
        sources = {item["symbol"]: item["source"] for item in universe}
        self.assertEqual(sources["AAPL"], "position")
        self.assertEqual(sources["MSFT"], "watchlist")

    def test_refresh_isolates_symbol_failure_and_writes_user_cache(self):
        universe = [
            {"symbol": "SPY", "name": "SPY", "source": "core", "isCore": True},
            {"symbol": "FAIL", "name": "FAIL", "source": "portfolio", "isCore": False},
        ]
        chart = {
            "meta": {"regularMarketPrice": 102, "longName": "S&P 500 ETF", "currency": "USD"},
            "rows": trend_rows([100] * 60),
        }

        def fetch(symbol):
            if symbol == "FAIL":
                raise ValueError("provider unavailable")
            return chart

        with patch.object(server, "trend_monitor_universe", return_value=universe), \
             patch.object(server, "fetch_trend_chart", side_effect=fetch):
            payload = server.refresh_trend_monitor(self.paths)

        self.assertEqual(payload["summary"]["total"], 1)
        self.assertEqual(payload["summary"]["yes"], 1)
        self.assertEqual(payload["records"][0]["symbol"], "SPY")
        self.assertEqual(payload["failures"], [{"symbol": "FAIL", "message": "provider unavailable"}])
        self.assertEqual(server.read_trend_monitor(self.paths), payload)

    def test_refresh_rejects_empty_universe(self):
        with patch.object(server, "trend_monitor_universe", return_value=[]):
            with self.assertRaisesRegex(ValueError, "观察范围为空"):
                server.refresh_trend_monitor(self.paths)


if __name__ == "__main__":
    unittest.main()
