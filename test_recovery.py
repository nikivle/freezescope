import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

import report


class RecoveryTests(unittest.TestCase):
    def test_calendar(self):
        with TemporaryDirectory() as folder:
            for stamp in ("20240229-23", "20250229-12", "20240229-24"):
                Path(folder, f"FL-20240229-000000-{stamp}_pulse.jsonl").touch()
            Path(folder, "FL-20240229-250000-20240229-23_ui.jsonl").touch()
            Path(folder, "FL-20240229-000000-20240229-23_disk.jsonl").mkdir()
            [(key, files)] = report.index(folder)
            self.assertEqual(key, "FL-20240229-000000-20240229-23")
            self.assertEqual(list(files), ["pulse"])

    def test_partial_hour(self):
        with TemporaryDirectory() as folder:
            path = Path(folder, "system.jsonl")
            stamp = "2024-02-29T12:00:00+02:00"
            path.write_text(
                "".join(
                    json.dumps([stamp, v]) + "\n"
                    for v in (None, {"total": 10}, {"cpu": float("nan")}, {"cpu": 43})
                )
                + '{"partial"',
                encoding="utf8",
            )
            issues, curves = report.analyze(
                {"system": path, "process": path.with_suffix(".missing")}
            )
            self.assertEqual(curves["CPU"], [(43200, 43)])
            self.assertIn("5 пропущено", [item[3] for item in issues])

    def test_bad_channels(self):
        for name, value in dict(
            ui={"window": []},
            events=[[1]],
            process=[[0]],
            gpu={"adapters": None},
            disk={"C": {"read_time_ms": 1}},
            perf={"% DPC Time": "?"},
            dumps=[{}],
        ).items():
            with self.subTest(name=name):
                self.assertFalse(report.valid_sample(name, value))
