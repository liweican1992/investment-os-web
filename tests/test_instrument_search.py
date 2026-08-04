import sys
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import URLError


APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))
import server  # noqa: E402


class FakeResponse:
    def __init__(self, body: str):
        self.body = body.encode("utf-8")

    def read(self):
        return self.body


class InstrumentSearchTests(unittest.TestCase):
    def test_a_share_search_uses_tencent_when_eastmoney_connection_is_refused(self):
        response = FakeResponse('v_hint="sh~512760~\\u82af\\u7247ETF\\u56fd\\u6cf0~xpetfgt~ETF"')
        with mock.patch.object(server, "urlopen", side_effect=[URLError(ConnectionRefusedError(61, "Connection refused")), response]):
            result = server.search_instruments("a-share", "512760")

        self.assertEqual(result["provider"], "tencent")
        self.assertIn("降级", result["fallback"])
        self.assertEqual(result["results"], [{"symbol": "512760", "name": "芯片ETF国泰", "exchange": "ETF", "provider": "tencent"}])

    def test_a_share_search_reports_a_user_actionable_error_after_all_sources_fail(self):
        refused = URLError(ConnectionRefusedError(61, "Connection refused"))
        with mock.patch.object(server, "urlopen", side_effect=[refused, refused]):
            with self.assertRaisesRegex(ValueError, "手动填写"):
                server.search_instruments("a-share", "工商银行")


if __name__ == "__main__":
    unittest.main()
