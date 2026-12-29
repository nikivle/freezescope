import unittest, tempfile, struct
from pathlib import Path
import gpu_win as gpu, dumps, report, json


class GPU(unittest.TestCase):
    def test_hybrid(self):
        intel, amd = "000000000000abcd", "000000000001ef02"
        dev = {
            intel: dict(name="Intel Graphics", vendor=gpu.vendors[0x8086]),
            amd: dict(name="AMD Radeon", vendor=gpu.vendors[0x1002]),
        }
        a = "luid_0x00000000_0x0001ef02_phys_0"
        b = "luid_0x00000000_0x0000abcd_phys_0"
        gpu.aggregate(
            dev,
            {
                "engine": [
                    ("pid_4_" + a + "_eng_0_engtype_3D", 45),
                    ("pid_9_" + a + "_eng_0_engtype_3D", 28),
                    ("pid_1_" + a + "_eng_1_engtype_Copy", 54),
                    ("pid_5_" + b + "_eng_0_engtype_3D", 14),
                ],
                "memory.used": [(a, 256 * 2**20)],
                "shared.mib": [(b, 2**30)],
            },
        )
        sample = gpu.ordered(list(dev.values()))
        self.assertEqual(sample["vendor"], "AMD")
        self.assertEqual(sample["utilization.gpu"], 73)
        self.assertEqual(dev[intel]["shared.mib"], 1024)
        self.assertNotIn("temperature.gpu", dev[intel])
        self.assertEqual(dev[amd]["memory.used"], 256)

    def test_series(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "FL-20261201-111500-20261201-11_gpu.jsonl"
            p.write_text(
                "".join(
                    json.dumps(
                        [
                            f"2026-12-01T11:15:{i:02}",
                            {
                                "adapters": [
                                    {
                                        "name": "AMD",
                                        "temperature.gpu": 90,
                                        "memory.used": 500,
                                    },
                                    {
                                        "name": "Intel",
                                        "utilization.gpu": 30,
                                        "temperature.gpu": 50,
                                    },
                                ]
                            },
                        ]
                    )
                    + "\n"
                    for i in range(0, 12, 2)
                )
            )
            a, v = report.analyze({"gpu": p})
            self.assertEqual(len(a), 1)
            self.assertIn("AMD", a[0][2])
            self.assertIn("GPU #1 Intel", v)

    def test_mixed_smi(self):
        d = gpu.ordered(
            [
                {"vendor": "Intel", "utilization.gpu": 43.5},
                {"vendor": "NVIDIA", "utilization.gpu": "9"},
            ]
        )
        self.assertEqual(d["vendor"], "Intel")

    def test_no_device(self):
        self.assertEqual(gpu.ordered([]), {"adapters": []})

    def test_real(self):
        import time

        m = gpu.Monitor()
        time.sleep(0.4)
        self.assertIsInstance(m.sample()["adapters"], list)


class Dump(unittest.TestCase):
    def parse(self, data):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "example.dmp"
            p.write_bytes(data)
            return dumps.parse(p)

    def test_kernel(self):
        b = bytearray(8192)
        b[:8] = b"PAGEDU64"
        struct.pack_into("<I4x4Q", b, 56, 0x1CC, 11, 22, 16, 45)
        self.assertIn("45", dumps.describe(self.parse(b))[2][0])

    def test_user(self):
        b = bytearray(300)
        b[:4] = b"MDMP"
        struct.pack_into("<II", b, 8, 1, 32)
        struct.pack_into("<III", b, 32, 6, 168, 48)
        struct.pack_into("<I", b, 56, 0xC0000005)
        self.assertEqual(self.parse(b)["code"], 0xC0000005)

    def test_bad(self):
        for b in (
            b"bad",
            b"PAGEDU64" + bytes(500),
            b"MDMP" + bytes(4) + bytes([255]) * 20,
        ):
            with self.assertRaises(ValueError):
                self.parse(b)

    def test_chrome(self):
        d = dict(
            kind="Приложение", process="chrome.exe", code=0xE0000008, args=[2097152]
        )
        self.assertIn("Chromium", dumps.describe(d)[0])
        d["process"] = "test.exe"
        self.assertNotIn("Chromium", dumps.describe(d)[0])
