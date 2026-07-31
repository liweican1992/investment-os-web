import os
import sys
import unittest
from unittest.mock import patch
from pathlib import Path


APP_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP_ROOT))
import server  # noqa: E402


class AnalysisConcurrencyTests(unittest.TestCase):
    def test_defaults_to_two_workers(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(server.analysis_worker_count(), 2)

    def test_accepts_a_safe_explicit_override(self):
        with patch.dict(os.environ, {"INVESTMENT_OS_ANALYSIS_CONCURRENCY": "1"}, clear=True):
            self.assertEqual(server.analysis_worker_count(), 1)

    def test_bounds_invalid_or_excessive_overrides(self):
        with patch.dict(os.environ, {"INVESTMENT_OS_ANALYSIS_CONCURRENCY": "9"}, clear=True):
            self.assertEqual(server.analysis_worker_count(), 4)
        with patch.dict(os.environ, {"INVESTMENT_OS_ANALYSIS_CONCURRENCY": "not-a-number"}, clear=True):
            self.assertEqual(server.analysis_worker_count(), 2)


if __name__ == "__main__":
    unittest.main()
