import json
import unittest
import tempfile
from pathlib import Path
from report import analyze, index, title


class Recording(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)

    def make(self, channel, data):
        f = Path(self.tmp.name) / (
            "FL-20260103-115900-20260103-12_" + channel + ".jsonl"
        )
        f.write_text(
            "".join(
                json.dumps(["2026-01-03T12:00:%02d+03:00" % s, v]) + "\n"
                for s, v in data
            ),
            encoding="utf8",
        )
        return f

    def result(self):
        k, f = index(self.tmp.name)[0]
        self.assertEqual(title(k), "03.01.2026   /   12:00")
        return analyze(f)[0]

    def test_window_hang(self):
        self.make(
            "ui",
            [
                (s, dict(foreground=[7, False, 704], taskbar=[1, True, 0]))
                for s in range(0, 30, 2)
            ],
        )
        self.make(
            "process",
            [(s, [[7, "demo.exe", 0, (1 + s) * 2**30, 0, 0, 4]]) for s in range(4)],
        )
        a = self.result()
        self.assertEqual(len(a), 2)
        self.assertIn("demo.exe", a[0][2])
        self.assertIn("30 с", a[0][3])
        self.assertIn("Рост памяти", a[1][2])

    def test_isolated_spike(self):
        self.make("ui", [(0, dict(foreground=[7, False, 709]))])
        self.make("system", [(0, dict(cpu=100)), (2, dict(cpu=43))])
        self.assertEqual(self.result(), [])

    def test_disk(self):
        self.make(
            "disk",
            [
                (s, dict(PhysicalDrive3=dict(read_count=s, read_time_ms=s * 110)))
                for s in range(0, 12, 2)
            ],
        )
        self.assertIn("PhysicalDrive3", self.result()[0][2])

    def test_truncated(self):
        f = self.make("pulse", [(0, 2), (10, 12)])
        with f.open("ab") as stream:
            stream.write(b'["')
        self.assertEqual(len(self.result()), 2)

    def test_event_time(self):
        e = [
            "Application",
            73,
            "2026-01-03T12:00:10",
            "Application Hang",
            1002,
            "sample",
        ]
        self.make(
            "events",
            [
                (10, [e, e]),
                (30, [e, ["System", 30, "2026-01-02T12:00:10", "disk", 7, "old"]]),
            ],
        )
        self.assertEqual(len(self.result()), 1)

    def test_denied_is_not_hang(self):
        self.make("ui", [(s, dict(foreground=[9, False, 0])) for s in range(0, 20, 2)])
        self.assertEqual(self.result()[0][0], 2)
