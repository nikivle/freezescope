import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import skin


class ThemeTests(unittest.TestCase):
    def test_preference(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "theme.txt"
            self.assertEqual(skin.read_mode(path), "system")
            for mode in skin.MODES:
                path.write_text(mode, encoding="utf-8")
                self.assertEqual(skin.read_mode(path), mode)
            for raw in (b"wrong", b"\xff"):
                path.write_bytes(raw)
                self.assertEqual(skin.read_mode(path), "system")

    @patch("skin.winreg.OpenKey")
    @patch("skin.winreg.QueryValueEx")
    def test_windows_changes(self, read, opened):
        for value, mode in [(1, "light"), (0, "dark"), (1, "light")]:
            read.return_value = (value, skin.winreg.REG_DWORD)
            self.assertEqual(skin.resolve("system"), mode)
            self.assertEqual(read.call_args.args[1], "AppsUseLightTheme")
        opened.side_effect = PermissionError
        self.assertEqual(skin.resolve("system"), "light")

    @patch("skin.winreg.OpenKey")
    def test_manual_override(self, opened):
        for mode in ("light", "dark"):
            self.assertEqual(skin.resolve(mode), mode)
        opened.assert_not_called()

    def test_palettes_can_round_trip(self):
        self.assertEqual(skin.LIGHT.keys(), skin.DARK.keys())
        for palette in (skin.LIGHT, skin.DARK):
            self.assertEqual(len(palette), len(set(palette.values())))
