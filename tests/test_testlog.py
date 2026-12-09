"""Tests of the test log itself: it must never report a failure as a pass."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from northstar import testlog  # noqa: E402


def _run(expected):
    """Runs a throwaway test. It's defined here so test discovery doesn't pick it up as a real test."""

    class Throwaway(unittest.TestCase):
        def runTest(self):
            self.assertEqual(2 + 2, expected)

    return testlog.run_suite(unittest.TestSuite([Throwaway()]))[0]


class TestLog(unittest.TestCase):
    def test_catalog_covers_every_test(self):
        names = {testlog.short_name(i) for i in testlog.discover_test_ids(ROOT)}
        catalog = set(testlog.load_catalog(ROOT))
        self.assertEqual(sorted(names - catalog), [])
        self.assertEqual(sorted(catalog - names), [])

    def test_recorder_marks_a_failed_test_as_failed(self):
        record = _run(5)
        self.assertEqual(record["outcome"], "FAIL")
        self.assertIn("4", record["values"][0])
        self.assertIn("5", record["values"][0])

    def test_recorder_captures_values_from_a_passing_test(self):
        record = _run(4)
        self.assertEqual(record["outcome"], "PASS")
        self.assertIn("assertEqual(4, 4)", record["values"][0])

    def test_test_log_marks_a_run_failed_if_any_record_fails(self):
        log = testlog.Log()
        log.add("RUN", "s", "good", "c", "e", "o", "PASS", "i", "x")
        log.add("RUN", "s", "bad", "c", "e", "o", "FAIL", "i", "x")
        summary = testlog.summarize(log.records)
        self.assertEqual(int(summary["FAIL"].sum()), 1)
        self.assertEqual(int(summary["PASS"].sum()), 1)


if __name__ == "__main__":
    unittest.main()
