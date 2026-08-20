from pathlib import Path
import sys
import unittest
from unittest.mock import patch

APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))
import research_documents as documents  # noqa: E402


class ResearchDocumentTests(unittest.TestCase):
    def test_normalize_cninfo_pdf_url_forces_https_and_exact_host(self):
        with patch.object(documents, "_public_ip_addresses", return_value=["1.1.1.1"]):
            url = documents.normalize_cninfo_pdf_url("finalpage/2026-01-01/abc.pdf")
            self.assertEqual(url, "https://static.cninfo.com.cn/finalpage/2026-01-01/abc.pdf")
            with self.assertRaises(ValueError):
                documents.normalize_cninfo_pdf_url("https://example.com/a.pdf")

    def test_validate_remote_url_rejects_http_credentials_and_custom_ports(self):
        with patch.object(documents, "_public_ip_addresses", return_value=["1.1.1.1"]):
            for url in (
                "http://static.cninfo.com.cn/a.pdf",
                "https://user@static.cninfo.com.cn/a.pdf",
                "https://static.cninfo.com.cn:8443/a.pdf",
            ):
                with self.subTest(url=url), self.assertRaises(ValueError):
                    documents.validate_remote_url(url, allowed_hosts=documents.CNINFO_PDF_HOSTS)

    def test_validate_remote_url_rejects_private_dns_result(self):
        with patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("127.0.0.1", 443))]):
            with self.assertRaises(ValueError):
                documents.validate_remote_url("https://static.cninfo.com.cn/a.pdf", allowed_hosts=documents.CNINFO_PDF_HOSTS)

    def test_extract_pdf_text_reports_missing_dependency_without_fabricating_text(self):
        with patch.dict(sys.modules, {"pypdf": None}):
            result = documents.extract_pdf_text(b"%PDF-1.4\n")
        self.assertEqual(result["status"], "extract_error")
        self.assertEqual(result["text"], "")
        self.assertTrue(result["sha256"])


if __name__ == "__main__":
    unittest.main()
