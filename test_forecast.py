import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from forecast import DAY, forecast

CLI = Path(__file__).resolve().parent / "forecast.py"


class ForecastTests(unittest.TestCase):
    def test_exact_growth(self):
        out = forecast([(0, 200, 1000), (DAY, 300, 1000), (2 * DAY, 400, 1000)], 90)
        self.assertEqual(out["state"], "projected")
        self.assertEqual(out["growth_bytes_per_day"], 100)
        self.assertEqual(out["days_from_last_sample"], 5)

    def test_changed_capacity_discards_old_segment(self):
        out = forecast([(0, 200, 1000), (DAY, 300, 1000), (2 * DAY, 400, 2000)], 90)
        self.assertEqual(out["samples_used"], 1)
        self.assertEqual(out["state"], "insufficient_history")

    def test_already_past_threshold(self):
        out = forecast([(0, 915, 1000)], 90)
        self.assertEqual(out["state"], "at_or_above_threshold")
        self.assertEqual(out["days_from_last_sample"], 0)

    def test_not_growing_or_duplicate_timestamps(self):
        out = forecast([(0, 300, 1000), (DAY, 250, 1000), (DAY, 240, 1000),
                        (2 * DAY, 200, 1000)], 90)
        self.assertEqual(out["state"], "not_growing")
        self.assertEqual(out["samples_used"], 3)
        self.assertIsNone(out["days_from_last_sample"])

    def test_short_window_is_insufficient(self):
        out = forecast([(0, 200, 1000), (60, 201, 1000), (120, 202, 1000)], 90)
        self.assertEqual(out["state"], "insufficient_history")


class CliTests(unittest.TestCase):
    def test_record_real_filesystem_then_report(self):
        with tempfile.TemporaryDirectory() as tmp:
            def run(*args):
                return subprocess.run([sys.executable, str(CLI), "--db", str(Path(tmp) / "test.sqlite3"),
                                       *args], capture_output=True, text=True, check=True, timeout=5)
            recorded = json.loads(run("record", "--volume", "sample", "--path", tmp).stdout)
            self.assertGreater(recorded["total_bytes"], 0)
            self.assertGreaterEqual(recorded["used_bytes"], 0)
            report = json.loads(run("report", "--volume", "sample", "--threshold", "100").stdout)
            self.assertEqual(report["samples_used"], 1)
            self.assertEqual(report["last_sample_at"], recorded["sampled_at"])
            self.assertEqual(report["last_used_percent"], recorded["used_percent"])
