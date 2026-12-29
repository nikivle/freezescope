from pathlib import Path
from tempfile import TemporaryDirectory
import io
import tarfile
import unittest
from linux_package import build
from version import VERSION


class PackageTests(unittest.TestCase):
    def test_linux_payloads(self):
        with TemporaryDirectory() as tmp:
            deb, pkg = build(Path(tmp))
            archive = io.BytesIO(deb.read_bytes())
            self.assertEqual(archive.read(8), b"!<arch>\n")
            ar = {}
            while h := archive.read(60):
                length = int(h[48:58])
                ar[h[:16].strip()] = archive.read(length)
                archive.read(length % 2)
            self.assertEqual(ar[b"debian-binary"], b"2.0\n")
            with tarfile.open(fileobj=io.BytesIO(ar[b"control.tar.xz"])) as t:
                control = t.extractfile("control").read().decode()
                self.assertIn("Version: " + VERSION, control)
                self.assertIn("gir1.2-gtk-3.0", control)
            with tarfile.open(
                fileobj=io.BytesIO(ar[b"data.tar.xz"])
            ) as data, tarfile.open(pkg) as pac:
                self.assertIn(
                    "pkgver = " + VERSION + "-1",
                    pac.extractfile(".PKGINFO").read().decode(),
                )
                self.assertEqual(
                    set(pac.getnames()), set(data.getnames()) | {".PKGINFO"}
                )
                for package in (data, pac):
                    parents = {Path(".")}
                    for member in package:
                        path = Path(member.name)
                        self.assertIn(path.parent, parents)
                        if member.isdir():
                            self.assertEqual(member.mode, 0o755)
                            parents.add(path)
                for f in data:
                    if f.isdir():
                        continue
                    self.assertTrue(
                        f.isfile() and f.name.startswith("usr/") and ".." not in f.name
                    )
                    self.assertEqual(
                        data.extractfile(f).read(), pac.extractfile(f.name).read()
                    )
                self.assertEqual(data.getmember("usr/bin/freezescope").mode, 0o755)
                self.assertIn(
                    VERSION,
                    data.extractfile("usr/lib/freezescope/version.py").read().decode(),
                )
