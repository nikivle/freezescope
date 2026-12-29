import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

import guide
import incident
import report


class GuideTests(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.home = Path(self.tmp.name)

    def write(self, t, value, ch="ui", day="20260102", start="100000"):
        key = f"FL-{day}-{start}-{day}-{t[:2]}"
        stamp = f"2026-01-{day[-2:]}T{t}"
        with (self.home / f"{key}_{ch}.jsonl").open("a") as f:
            f.write(json.dumps([stamp, value]) + "\n")
        return key

    def groups(self):
        return dict(report.index(self.home))

    def day(self):
        return guide.scan(self.groups(), "20260102")

    def miss(self, time, bar=False, **kw):
        return self.write(
            time,
            {
                "foreground": [4, False, 700],
                "taskbar": [80, not bar, 700 if bar else 1],
            },
            **kw,
        )

    def test_cross_hour(self):
        key = self.miss("10:59:59")
        self.miss("11:00:01")
        self.assertEqual(
            self.day().findings, [guide.Moment(key, 39599, "Окно не отвечало", 4)]
        )

    def test_exclude_restarts(self):
        self.miss("10:59:59")
        self.miss("11:00:01", start="110000")
        self.assertFalse(self.day().findings)
        self.assertEqual(len(self.day().ends), 2)

    def test_denied(self):
        for i in [1, 3, 5]:
            self.write(f"10:10:0{i}", {"foreground": [4, False, 10]})
        self.assertEqual(self.day().checks, 0)
        self.assertEqual(self.day().findings, [])

    def test_reset_on_response_and_change(self):
        self.miss("10:10:01")
        self.write("10:10:03", {"foreground": [4, True, 0]})
        self.miss("10:10:05")
        self.write("10:10:07", {"foreground": [5, False, 700]})
        self.assertFalse(self.day().findings)

    def test_both_one_event(self):
        key = self.miss("10:01:03", True)
        self.miss("10:01:05", True)
        hits = self.day().findings
        self.assertEqual(len(hits), 1)
        self.assertEqual(hits[0].kind, "Окно и панель")
        info = incident.inspect(self.groups(), key, hits[0].at)
        self.assertIn("затронула", guide.describe(info)[1])

    def test_time_search(self):
        self.miss("10:00:14")
        self.miss("10:00:16")
        self.write("10:00:25", 1, "pulse")
        self.assertEqual(self.day().locate("10:00").at, 36014)
        self.assertEqual(self.day().locate("10:00:20").at, 36020)
        for bad in ["15:47", "25:12", "22:99", ""]:
            with self.assertRaises(ValueError):
                self.day().locate(bad)

    def test_latest_ignores_load(self):
        self.miss("10:20:01", day="20260101")
        self.miss("10:20:03", day="20260101")
        for i in range(0, 10, 2):
            self.write(f"10:00:0{i}", {"cpu": 99}, "system")
        self.assertEqual(len(self.day().findings), 1)
        self.assertEqual(
            guide.latest_hang(self.groups(), ["20260102", "20260101"], lambda: False),
            ("20260101", False),
        )

    def test_pinned_timestamp_does_not_change_report(self):
        key = self.write("10:00:00", {})
        info = incident.inspect(self.groups(), key, 36000)
        report_lines = guide.explanation(info)
        self.assertEqual(report_lines[0], ("02.01.2026     /     10:00:00", "tag"))
        self.assertEqual(guide.explanation(info, include_stamp=False), report_lines[1:])

    def test_anonymous(self):
        key = self.miss("10:00:00")
        self.miss("10:00:02")
        self.write("10:00:01", [[4, "confidential.exe", 2, 100, 0, 0]], "process")
        info = incident.inspect(self.groups(), key, 36000)
        self.assertIn("confidential", str(guide.explanation(info)))
        self.assertNotIn("confidential", str(guide.explanation(info, anonymous=True)))

    def test_stopped(self):
        self.write("10:12:00", 1, "pulse")
        self.assertIsNone(guide.scan(self.groups(), "20260102", lambda: True))

    def test_gap(self):
        for t in ("10:00:01", "10:00:23"):
            self.write(t, 1, "pulse")
        self.assertEqual(self.day().findings[0].duration, 22)
        self.assertNotIn("зависание", self.day().findings[0].kind)

    def test_short_spike(self):
        for i in range(0, 10, 2):
            self.write(f"10:00:0{i}", {"cpu": 99 if i < 4 else 10}, "system")
        self.assertFalse(self.day().findings)
