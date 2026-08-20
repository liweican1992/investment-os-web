import sys
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import URLError

APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))
import server  # noqa: E402


class FakeResponse:
    def __init__(self, body: str): self.body = body.encode("utf-8")
    def read(self): return self.body


class InstrumentSearchTests(unittest.TestCase):
    def test_a_share_search_uses_tencent_when_eastmoney_connection_is_refused(self):
        response = FakeResponse('v_hint="sh~512760~\\u82af\\u7247ETF\\u56fd\\u6cf0~xpetfgt~ETF"')
        with mock.patch.object(server, "urlopen", side_effect=[URLError(ConnectionRefusedError(61, "Connection refused")), response]):
            result = server.search_instruments("a-share", "512760")
        self.assertEqual(result["provider"], "tencent")
        self.assertEqual(result["results"][0]["name"], "芯片ETF国泰")

    def test_a_share_search_reports_a_user_actionable_error_after_all_sources_fail(self):
        refused = URLError(ConnectionRefusedError(61, "Connection refused"))
        with mock.patch.object(server, "urlopen", side_effect=[refused, refused]):
            with self.assertRaisesRegex(ValueError, "手动填写"):
                server.search_instruments("a-share", "工商银行")

    def test_us_search_uses_tencent_when_yahoo_returns_403(self):
        response = FakeResponse('v_hint="us~aapl.oq~\\u82f9\\u679c~pg~GP^hk~09988~\\u963f\\u91cc~alibaba~GP"')
        forbidden = URLError("HTTP Error 403: Forbidden")
        with mock.patch.object(server, "urlopen", side_effect=[forbidden, response]):
            result = server.search_instruments("us", "AAPL")

        self.assertEqual(result["provider"], "tencent")
        self.assertEqual(result["results"], [{"symbol": "AAPL", "name": "苹果", "exchange": "US", "provider": "tencent"}])
        self.assertIn("已切换至腾讯", result["fallback"])

    def test_us_tencent_search_strips_exchange_suffix_and_deduplicates(self):
        response = FakeResponse('v_hint="us~msft.oq~Microsoft~microsoft~GP^us~msft.oq~Microsoft~microsoft~GP"')
        with mock.patch.object(server, "urlopen", return_value=response):
            results = server.search_us_tencent("Microsoft")

        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["symbol"], "MSFT")


if __name__ == "__main__": unittest.main()
