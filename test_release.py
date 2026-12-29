import unittest

from release import check_version


class ReleaseTests(unittest.TestCase):
    def test_stable(self):
        check_version("1.2.3", "v1.2.3")

    def test_mismatch(self):
        for tag in ("v1.2.2", "1.2.3", "v1.2.3-rc1"):
            with self.assertRaises(ValueError):
                check_version("1.2.3", tag)

    def test_invalid_version(self):
        for version in ("01.2.3", "1.2", "1.2.x", "1.2.3/other"):
            with self.assertRaises(ValueError):
                check_version(version)
