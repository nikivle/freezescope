import unittest, json, tempfile
from pathlib import Path
from datetime import datetime, timedelta
import incident
from report import index


class Incident(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name)
        self.prefix = "FL-20260412-232323-"
        self.zero = datetime(2026, 4, 13)
        self.add("pulse", 0, 1)

    def add(self, channel, sec, x, prefix=None):
        date = self.zero + timedelta(seconds=sec)
        f = self.path / (
            (prefix or self.prefix)
            + date.strftime("%Y%m%d-%H")
            + "_"
            + channel
            + ".jsonl"
        )
        with f.open("a", encoding="utf8") as stream:
            stream.write(json.dumps([date.isoformat(), x]) + "\n")
        return f

    def case(self):
        return incident.inspect(dict(index(self.path)), self.prefix + "20260413-00", 0)

    def test_midnight_and_session(self):
        self.add("system", -20, dict(cpu=15))
        self.add("system", 1, dict(cpu=98))
        self.add("system", 1, dict(cpu=22), "FL-20260413-000001-")
        self.add("system", 21, dict(cpu=100))
        self.assertEqual(self.case()["metrics"]["CPU"], [(-20, 15), (1, 98)])

    def test_event_time_and_duplicates(self):
        e = ["System", 51, "2026-04-12T23:59:58.000+03:00", "display", 4101, "private"]
        self.add("events", 30, [e, e])
        self.assertEqual(self.case()["events"], [(-2, "display", 4101)])

    def test_privacy(self):
        self.add("process", 0, [[94444, "name-secret.exe", 3, 2**30, 1024, 0, 5]])
        self.add("ui", 1, dict(foreground=[94444, False, 700]))
        self.add(
            "events",
            2,
            [
                [
                    "System",
                    21,
                    "2026-04-13T00:00:01",
                    "provider-secret",
                    41,
                    "path-secret",
                ]
            ],
        )
        info = self.case()
        self.assertIn("name-secret", str(incident.summary(info)))
        text = incident.share(info)
        for token in ["secret", "94444", "2026", "00:00:01"]:
            self.assertNotIn(token, text)
        self.assertIn("Процесс 1", text)

    def test_taskbar_missing(self):
        for t in [0, 2]:
            self.add("ui", t, dict(foreground=[9, False, 706], taskbar=[1, False, 0]))
        self.assertNotIn("Панель задач отвечала", incident.share(self.case()))

    def test_window_only(self):
        for t in [0, 2]:
            self.add("ui", t, dict(foreground=[9, False, 706], taskbar=[1, True, 0]))
        self.assertIn("Панель задач отвечала", incident.share(self.case()))

    def test_both(self):
        for t in [0, 2]:
            self.add("ui", t, dict(foreground=[9, False, 706], taskbar=[1, False, 700]))
        self.assertIn("одновременно", incident.share(self.case()))

    def test_different_pid(self):
        for t in [1, 2]:
            self.add("ui", t, dict(foreground=[t, False, 706], taskbar=[1, True, 0]))
        self.assertNotIn("Панель задач отвечала", incident.share(self.case()))

    def test_sustained(self):
        for t in [0, 2, 4, 6, 8]:
            self.add("system", t, dict(cpu=98))
        self.assertEqual(len(list(incident.signals(self.case()))), 1)

    def test_no_spike_or_missing_samples(self):
        for t in [0, 2, 4, 12, 14, 16]:
            self.add("system", t, dict(cpu=98))
        self.assertEqual(list(incident.signals(self.case())), [])

    def test_disk_reset(self):
        for t, n, ms in [(0, 3, 300), (2, 5, 400), (4, 1, 10), (20, 2, 900)]:
            self.add("disk", t, {"Disk1": dict(read_count=n, read_time_ms=ms)})
        self.assertEqual(self.case()["metrics"]["Диск"], [(2, 50)])

    def test_gap_and_partial(self):
        f = self.add("pulse", 7, 2)
        with f.open("ab") as s:
            s.write(b'["')
        self.assertIn("пауза", incident.share(self.case()))
        self.assertEqual(self.case()["errors"], 1)

    def test_gpus(self):
        self.add(
            "gpu",
            2,
            {
                "adapters": [
                    {"utilization.gpu": 54},
                    {"utilization.gpu": 89},
                    {"utilization.gpu": "N/A"},
                ]
            },
        )
        self.assertEqual(self.case()["metrics"]["GPU"], [(2, 89)])
