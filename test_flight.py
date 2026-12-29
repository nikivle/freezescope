import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import flight as f


class FlightTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "Logs"
        self.root.mkdir()
        self.now = datetime.now().replace(microsecond=0)
        self.session = self.now.strftime("%Y%m%d-%H%M%S")

    def sample(self, channel="pulse", data=1, delta=0):
        at = self.now + timedelta(seconds=delta)
        path = self.root / f"FL-{self.session}-{at:%Y%m%d-%H}_{channel}.jsonl"
        with path.open("a", encoding="utf-8") as file:
            file.write(json.dumps([at.isoformat(), data]) + "\n")
        return path

    def test_normal_stop(self):
        self.sample()
        f.transition(self.root, self.session, "abc")
        f.finish(self.root, self.session)
        f.recover(self.root, lambda: False)
        self.assertFalse(f.cases(self.root))

    def test_reboot_once(self):
        p = self.sample()
        with p.open("ab") as file:
            file.write(b"[broken")
        f.transition(self.root, self.session, "abc")
        f.transition(self.root, boot="def")
        f.transition(self.root, boot="def")
        f.process(self.root)
        [row] = f.cases(self.root)
        self.assertEqual(row[2], f.REBOOT)
        self.assertTrue(f.unread(self.root))
        b = f.Browser(self.root)
        self.assertIn("не доказывает", b.body)
        self.assertFalse(f.unread(self.root))

    def test_restart_same_boot(self):
        self.sample()
        f.transition(self.root, self.session, "1000")
        f.transition(self.root, boot="1001")
        self.assertEqual(f.cases(self.root)[0][2], f.BREAK)

    def test_live_session(self):
        self.sample()
        f.transition(self.root, self.session)
        f.recover(self.root, lambda: True)
        self.assertFalse(f.cases(self.root))

    def test_mark_needs_data(self):
        with self.assertRaises(ValueError):
            f.mark(self.root)
        (self.root.parent / "enabled").touch()
        self.sample(delta=-300)
        with self.assertRaises(ValueError):
            f.mark(self.root)

    def test_midnight_and_privacy(self):
        self.now = datetime(2026, 1, 1)
        self.sample()
        self.sample("system", dict(cpu=98), -2)
        self.sample("system", dict(cpu=17), 11)
        self.sample("process", [[1, "secret.exe", 1, 10000]])
        with f.db(self.root) as c:
            f.insert(c, self.session, self.now, f.MANUAL, 0, True)
        f.process(self.root)
        b = f.Browser(self.root)
        self.assertIn("CPU 98%", b.body)
        self.assertIn("CPU 17%", b.body)
        self.assertNotIn("secret", b.shared)
        self.assertNotIn("2026", b.shared)
        self.assertIn("23:59:00", b.body)
        self.assertNotIn("Не удалось прочитать", b.body)
        b.toggle()
        self.assertFalse(b.pinned)

    def test_pinned_outlives_rotation(self):
        self.sample()
        (self.root.parent / "enabled").touch()
        f.mark(self.root)
        b = f.Browser(self.root)
        self.assertTrue(b.pinned)
        self.assertIsNone(b.shared)
        f.process(self.root, True)
        self.assertTrue(b.reload())
        self.assertTrue(b.shared)
        with patch.object(f, "LIMIT", 1):
            for i in range(3):
                with f.db(self.root) as c:
                    f.insert(c, self.session, self.now, f.HANG, 0)
                f.process(self.root)
        self.assertEqual(len(f.cases(self.root)), 2)
        self.assertEqual(f.read(self.root, b.key)[0], b.body)

    def test_limits(self):
        self.assertEqual(f.limits(self.root), f.DEFAULT)
        with self.assertRaises(ValueError):
            f.limits(self.root, (0, -1))
        f.limits(self.root, (1, 256))
        self.assertEqual(f.limits(self.root), (1, 256))
        old = self.sample()
        os.utime(old, (1, 1))
        current = self.sample("system", dict(cpu=1))
        f.retain(self.root)
        self.assertFalse(old.exists())
        self.assertTrue(current.exists())

    def test_detection(self):
        r = f.Recorder(self.root, self.session)
        for n in range(16):
            at = self.now + timedelta(seconds=n)
            r.sample("pulse", 1, at)
            r.sample("system", dict(cpu=96), at)
            r.sample("ui", dict(taskbar=[1, False, 700]), at)
        r.sample("pulse", 1, at + timedelta(seconds=10))
        r.close()
        self.assertCountEqual(
            [row[2] for row in f.cases(self.root)], [f.PAUSE, f.PRESSURE, f.HANG]
        )

    def test_linux_report(self):
        self.sample("diskspace", [1000, 100, 900])
        self.sample("process", [[1, "editor", 35, 1048576]])
        self.sample("pulse")
        info = f.incident.inspect(
            dict(f.report.index(self.root)),
            f"FL-{self.session}-{self.now:%Y%m%d-%H}",
            self.now.minute * 60 + self.now.second,
        )
        text = f.render(info, f.MANUAL)
        self.assertIn("Linux", text)
        self.assertIn("35.0 %", text)
        self.assertNotIn("События Windows", text)
        self.assertNotIn("Время CPU", text)

    def test_single_peak(self):
        r = f.Recorder(self.root, self.session)
        r.sample("system", dict(cpu=100), self.now)
        r.sample("system", dict(cpu=1), self.now + timedelta(seconds=1))
        r.sample("ui", dict(taskbar=[1, False, 10]), self.now)
        r.close()
        self.assertFalse(f.cases(self.root))
