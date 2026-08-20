import copy
import json
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen


APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))
import server  # noqa: E402


def valid_indicator(key, value, change=0.1, change_pct=0.2, as_of="2026-08-12"):
    return {
        "key": key,
        "label": key,
        "group": "test",
        "value": value,
        "unit": "%",
        "change": change,
        "change_pct": change_pct,
        "as_of": as_of,
        "provider": "test",
        "status": "valid",
        "fallback_reason": None,
        "error": None,
    }


class MacroContextTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.workspace = Path(self.temporary.name) / "workspace"
        self.paths = server.workspace_paths(self.workspace)
        server.ensure_workspace(self.workspace)

    def tearDown(self):
        self.temporary.cleanup()

    def test_eastmoney_treasury_parser_extracts_latest_and_previous_points(self):
        payload = {
            "result": {
                "data": [
                    {
                        "SOLAR_DATE": "2026-08-10 00:00:00",
                        "EMM00166466": 1.7074,
                        "EMG00001306": 4.25,
                        "EMG00001310": 4.72,
                        "EMG01339436": 0.47,
                    },
                    {
                        "SOLAR_DATE": "2026-08-11 00:00:00",
                        "EMM00166466": 1.7161,
                        "EMG00001306": 4.22,
                        "EMG00001310": 4.70,
                        "EMG01339436": 0.48,
                    },
                    {
                        "SOLAR_DATE": "2026-08-12 00:00:00",
                        "EMM00166466": None,
                        "EMG00001306": float("nan"),
                        "EMG00001310": None,
                    },
                ]
            }
        }

        parsed = server.parse_eastmoney_treasury_yield(payload)

        self.assertAlmostEqual(parsed["us10y"]["value"], 4.70)
        self.assertAlmostEqual(parsed["us10y"]["change"], -0.02)
        self.assertEqual(parsed["us10y"]["as_of"], "2026-08-11")
        self.assertAlmostEqual(parsed["us2y"]["value"], 4.22)
        self.assertAlmostEqual(parsed["us2y"]["change"], -0.03)
        self.assertEqual(parsed["us2y"]["as_of"], "2026-08-11")
        self.assertAlmostEqual(parsed["cn10y"]["value"], 1.7161)
        self.assertAlmostEqual(parsed["cn10y"]["change"], 0.0087)
        self.assertEqual(parsed["cn10y"]["as_of"], "2026-08-11")

    def test_eastmoney_treasury_parser_sorts_dates_and_skips_invalid_values_per_series(self):
        payload = {
            "result": {
                "data": [
                    {"SOLAR_DATE": "2026-08-09 00:00:00", "EMG00001306": 4.10, "EMG00001310": 4.60},
                    {"SOLAR_DATE": "2026-08-11", "EMG00001306": 4.22, "EMG00001310": 4.70},
                    {"SOLAR_DATE": "2026-08-10 00:00:00", "EMG00001306": None, "EMG00001310": 4.72},
                    {"SOLAR_DATE": "2026-08-12 00:00:00", "EMG00001306": "NaN", "EMG00001310": None},
                ]
            }
        }

        parsed = server.parse_eastmoney_treasury_yield(payload)

        self.assertAlmostEqual(parsed["us2y"]["value"], 4.22)
        self.assertAlmostEqual(parsed["us2y"]["change"], 0.12)
        self.assertEqual(parsed["us2y"]["as_of"], "2026-08-11")
        self.assertAlmostEqual(parsed["us10y"]["value"], 4.70)
        self.assertAlmostEqual(parsed["us10y"]["change"], -0.02)
        self.assertEqual(parsed["us10y"]["as_of"], "2026-08-11")

    def test_cboe_vix_csv_uses_last_two_valid_closes(self):
        quote = server.parse_cboe_vix_history_csv(
            "DATE,OPEN,HIGH,LOW,CLOSE\n"
            "2026-08-10,18.0,19.0,17.0,18.5\n"
            "2026-08-11,18.5,20.0,18.0,.\n"
            "2026-08-12,19.0,20.0,18.0,19.25\n"
        )

        self.assertEqual(quote["provider"], "cboe")
        self.assertEqual(quote["close"], 19.25)
        self.assertEqual(quote["previous_close"], 18.5)
        self.assertEqual(quote["as_of"], "2026-08-12")
        self.assertEqual(quote["change_pct"], 4.05)

    def test_frankfurter_usd_cny_uses_adjacent_business_days(self):
        quote = server.parse_frankfurter_usd_cny({
            "rates": {
                "2026-08-10": {"CNY": 7.18},
                "2026-08-11": {"CNY": None},
                "2026-08-12": {"CNY": 7.2},
            }
        })

        self.assertEqual(quote["provider"], "frankfurter")
        self.assertEqual(quote["close"], 7.2)
        self.assertEqual(quote["previous_close"], 7.18)
        self.assertEqual(quote["as_of"], "2026-08-12")

    def test_frankfurter_dxy_calculates_official_currency_basket(self):
        payload = {
            "rates": {
                "2026-08-11": {"EUR": 0.86, "JPY": 158.0, "GBP": 0.74, "CAD": 1.38, "SEK": 9.45, "CHF": 0.81},
                "2026-08-12": {"EUR": 0.87, "JPY": 159.0, "GBP": 0.75, "CAD": 1.39, "SEK": 9.5, "CHF": 0.82},
            }
        }

        quote = server.parse_frankfurter_dxy(payload)

        self.assertEqual(quote["provider"], "frankfurter-dxy-calculated")
        self.assertEqual(quote["as_of"], "2026-08-12")
        self.assertGreater(quote["close"], 0)
        self.assertGreater(quote["previous_close"], 0)

    def test_dxy_falls_back_to_frankfurter_when_openbb_and_yahoo_fail(self):
        calculated = {
            "close": 99.8,
            "previous_close": 99.5,
            "change_pct": 0.3,
            "provider": "frankfurter-dxy-calculated",
            "as_of": "2026-08-12",
        }
        with patch.object(server, "openbb_us_historical_quote", side_effect=ValueError("404")), \
             patch.object(server, "yahoo_us_chart_quote", side_effect=ValueError("403")), \
             patch.object(server, "fetch_frankfurter_dxy_quote", return_value=calculated):
            quote = server.preferred_us_quote(self.paths, "/api/v1/index/price/historical", "DX-Y.NYB")

        self.assertEqual(quote["provider"], "frankfurter-dxy-calculated")
        self.assertIn("OpenBB：404", quote["fallback_reason"])
        self.assertIn("Yahoo Finance：403", quote["fallback_reason"])

    def test_tencent_futures_parser_uses_previous_settlement(self):
        payload = 'v_hf_GC="4452.58,-0.47,4452.70,4453.10,4493.10,4450.00,10:52:03,4473.70,4473.40,0,2,2,2026-08-18,纽约黄金";'
        with patch.object(server, "tencent_request", return_value=payload):
            quote = server.tencent_futures_quote("hf_GC")

        self.assertEqual(quote["provider"], "tencent-futures")
        self.assertEqual(quote["close"], 4452.58)
        self.assertEqual(quote["previous_close"], 4473.70)
        self.assertEqual(quote["as_of"], "2026-08-18")

    def test_macro_indicators_use_dedicated_providers_and_keep_dates(self):
        quote = {"close": 100.0, "previous_close": 99.0, "change_pct": 1.01, "provider": "openbb/yfinance"}
        dedicated = {
            "vix": {"close": 19.25, "previous_close": 18.5, "change_pct": 4.05, "as_of": "2026-08-12", "provider": "cboe"},
            "cny": {"close": 7.2, "previous_close": 7.18, "change_pct": 0.28, "as_of": "2026-08-12", "provider": "frankfurter"},
            "gold": {"close": 2400.0, "previous_close": 2390.0, "change_pct": 0.42, "as_of": "2026-08-12", "provider": "tencent-futures"},
            "wti": {"close": 75.0, "previous_close": 74.0, "change_pct": 1.35, "as_of": "2026-08-12", "provider": "tencent-futures"},
        }
        with patch.object(server, "fetch_eastmoney_treasury_yield", return_value={}), \
             patch.object(server, "fetch_cboe_vix_quote", return_value=dedicated["vix"]), \
             patch.object(server, "fetch_frankfurter_usd_cny_quote", return_value=dedicated["cny"]), \
             patch.object(server, "tencent_futures_quote", side_effect=[dedicated["gold"], dedicated["wti"]]), \
             patch.object(server, "preferred_us_quote", return_value=quote), \
             patch.object(server, "now", return_value="2099-01-02 03:04:05 UTC"):
            updates = server.fetch_macro_indicators(self.paths)

        self.assertEqual(updates["vix"]["provider"], "cboe")
        self.assertEqual(updates["cny"]["provider"], "frankfurter")
        self.assertEqual(updates["gold"]["provider"], "tencent-futures")
        self.assertEqual(updates["wti"]["provider"], "tencent-futures")
        self.assertEqual(updates["dxy"]["provider"], "openbb/yfinance")
        self.assertEqual(updates["dxy"]["value"], 100.0)
        self.assertEqual(updates["dxy"]["status"], "valid")
        for key in ("vix", "cny", "gold", "wti"):
            with self.subTest(key=key):
                self.assertEqual(updates[key]["as_of"], "2026-08-12")

    def test_macro_dedicated_provider_failure_keeps_missing_error_semantics(self):
        with patch.object(server, "fetch_eastmoney_treasury_yield", return_value={}), \
             patch.object(server, "fetch_cboe_vix_quote", side_effect=ValueError("Cboe unavailable")), \
             patch.object(server, "fetch_frankfurter_usd_cny_quote", side_effect=ValueError("Frankfurter unavailable")), \
             patch.object(server, "tencent_futures_quote", side_effect=ValueError("Tencent unavailable")), \
             patch.object(server, "preferred_us_quote", side_effect=ValueError("Yahoo unavailable")):
            updates = server.fetch_macro_indicators(self.paths)

        self.assertEqual(updates["vix"]["status"], "missing")
        self.assertEqual(updates["vix"]["error"], "Cboe unavailable")
        self.assertIsNone(updates["vix"]["value"])
        self.assertEqual(updates["gold"]["error"], "Tencent unavailable")
        self.assertEqual(updates["dxy"]["status"], "missing")
        self.assertEqual(updates["dxy"]["error"], "Yahoo unavailable")
        self.assertIsNone(updates["dxy"]["value"])

    def test_macro_headline_uses_thresholds_and_excludes_spread_from_headline(self):
        indicators = {
            "us10y": valid_indicator("us10y", 4.5),
            "us10y2y": valid_indicator("us10y2y", -0.4),
            "cn10y": valid_indicator("cn10y", 1.8),
            "vix": valid_indicator("vix", 20),
            "dxy": valid_indicator("dxy", 104, change_pct=0.3),
            "cny": valid_indicator("cny", 7.2),
            "gold": valid_indicator("gold", 2400),
            "wti": valid_indicator("wti", 75),
        }

        headline = server.macro_headline(indicators)

        self.assertEqual(headline["rate"], "利率偏紧")
        self.assertEqual(headline["dollar"], "美元走强")
        self.assertEqual(headline["risk"], "风险偏好谨慎")
        self.assertEqual(headline["text"], "利率偏紧 · 美元走强 · 风险偏好谨慎")
        self.assertNotIn("倒挂", headline["text"])

    def test_macro_headline_marks_missing_without_treating_it_as_zero(self):
        indicators = {"us10y": {"value": None, "status": "missing"}, "dxy": {"value": None, "status": "missing"}, "vix": {"value": None, "status": "missing"}}

        headline = server.macro_headline(indicators)

        self.assertEqual(headline["text"], "利率数据不足 · 美元数据不足 · 风险数据不足")

    def test_merge_keeps_old_value_as_stale_and_never_writes_zero(self):
        previous = {
            "schema": server.MACRO_CONTEXT_SCHEMA,
            "indicators": {"vix": valid_indicator("vix", 19.5)},
        }
        updates = {"vix": {"status": "missing", "error": "provider unavailable"}, "dxy": {"status": "missing", "error": "no cache"}}

        merged = server.merge_macro_context(previous, updates, refreshed_at="2026-08-12 10:00:00 CST")

        self.assertEqual(merged["indicators"]["vix"]["value"], 19.5)
        self.assertEqual(merged["indicators"]["vix"]["status"], "stale")
        self.assertEqual(merged["indicators"]["vix"]["error"], "provider unavailable")
        self.assertIsNone(merged["indicators"]["dxy"]["value"])
        self.assertEqual(merged["indicators"]["dxy"]["status"], "missing")
        self.assertNotEqual(merged["indicators"]["dxy"]["value"], 0)

    def test_read_macro_context_returns_a_deep_copy_for_task_freezing(self):
        snapshot = {"schema": server.MACRO_CONTEXT_SCHEMA, "indicators": {"vix": valid_indicator("vix", 21)}}
        path = self.paths["market_data"] / "macro" / "latest.json"
        server.write_json(path, snapshot)

        frozen = server.read_macro_context(self.paths)
        frozen["indicators"]["vix"]["value"] = 99

        self.assertEqual(server.read_json(path, {})["indicators"]["vix"]["value"], 21)

    def test_refresh_writes_latest_and_timestamped_archive_without_network_in_test(self):
        updates = {key: valid_indicator(key, index + 1) for index, key in enumerate(server.MACRO_INDICATOR_KEYS)}
        with patch.object(server, "fetch_macro_indicators", return_value=updates):
            snapshot = server.refresh_macro_context(self.paths, refreshed_at="2026-08-12 10:11:12 CST")

        latest = self.paths["market_data"] / "macro" / "latest.json"
        archives = list((self.paths["market_data"] / "macro" / "2026-08-12").glob("macro-*.json"))
        self.assertEqual(server.read_json(latest, {})["schema"], server.MACRO_CONTEXT_SCHEMA)
        self.assertEqual(snapshot["indicators"]["vix"]["value"], 4)
        self.assertEqual(len(archives), 1)

    def test_dashboard_reads_macro_cache_and_refresh_endpoint_is_explicit(self):
        snapshot = {"schema": server.MACRO_CONTEXT_SCHEMA, "indicators": {}, "headline": {"text": "测试"}}
        server.write_json(self.paths["market_data"] / "macro" / "latest.json", snapshot)
        http_server = server.create_http_server(self.workspace, "127.0.0.1", 0)
        thread = threading.Thread(target=http_server.serve_forever, daemon=True)
        thread.start()
        host, port = http_server.server_address[:2]
        base = f"http://{host}:{port}"

        try:
            with patch.object(server, "fetch_macro_indicators", side_effect=AssertionError("dashboard must not fetch")):
                with urlopen(f"{base}/api/dashboard", timeout=2) as response:
                    dashboard = json.loads(response.read().decode("utf-8"))
            self.assertEqual(dashboard["macro_context"]["headline"]["text"], "测试")

            with patch.object(server, "refresh_macro_context", return_value=snapshot) as refresh:
                request = Request(f"{base}/api/macro/refresh", data=b"{}", headers={"Content-Type": "application/json"}, method="POST")
                with urlopen(request, timeout=2) as response:
                    self.assertEqual(response.status, 200)
                refresh.assert_called_once()
        finally:
            http_server.shutdown()
            thread.join(timeout=5)
            http_server.server_close()

    def test_analyze_freezes_macro_context_from_latest_cache(self):
        snapshot = {"schema": server.MACRO_CONTEXT_SCHEMA, "indicators": {"vix": valid_indicator("vix", 21)}, "headline": {"text": "冻结"}}
        server.write_json(self.paths["market_data"] / "macro" / "latest.json", snapshot)
        http_server = server.create_http_server(self.workspace, "127.0.0.1", 0)
        thread = threading.Thread(target=http_server.serve_forever, daemon=True)
        thread.start()
        host, port = http_server.server_address[:2]
        request = Request(
            f"http://{host}:{port}/api/analyze",
            data=json.dumps({"market": "a-share", "analysis_type": "morning"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with patch.object(server, "enqueue_analysis"):
                with urlopen(request, timeout=2) as response:
                    payload = json.loads(response.read().decode("utf-8"))
            run_dir = server.analysis_path(self.paths, payload["record"]["id"])
            frozen = server.read_json(run_dir / "context.json", {})["macro_context"]
            self.assertEqual(frozen, snapshot)
            snapshot["headline"]["text"] = "后改"
            self.assertEqual(server.read_json(run_dir / "context.json", {})["macro_context"]["headline"]["text"], "冻结")
        finally:
            http_server.shutdown()
            thread.join(timeout=5)
            http_server.server_close()

    def test_all_web_prompts_declare_frozen_macro_context(self):
        records = [
            {"market": "a-share", "analysis_type": "morning", "notes": ""},
            {"market": "a-share", "analysis_type": "intraday", "notes": ""},
            {"market": "a-share", "analysis_type": "close-review", "notes": ""},
            {"market": "a-share", "analysis_type": "research", "research_mode": "deep", "notes": ""},
            {"market": "a-share", "analysis_type": "discipline-draft", "generator_preferences": {}, "notes": ""},
        ]
        for record in records:
            with self.subTest(analysis_type=record["analysis_type"]):
                prompt = server.create_prompt(record, self.paths["root"] / "context.json")
                self.assertIn("macro_context", prompt)
                self.assertIn("investment-os-macro-context", prompt)


if __name__ == "__main__":
    unittest.main()
