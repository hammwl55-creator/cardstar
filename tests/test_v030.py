# CardStar - checks for what 0.3.0 adds: themes, screen size, stereo out.
# Copyright (C) 2026 TheBeardedHamm
# SPDX-License-Identifier: GPL-2.0-only
"""Run from the project folder:  python3 -m unittest discover -s tests -v
Local files only; all values are made up and nothing here prints a setting."""
import array
import json
import os
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
TOP = os.path.dirname(HERE)
sys.path[:0] = [os.path.join(TOP, "src"), os.path.join(TOP, "vendor")]

import cardstar  # noqa: E402
import cardstar_layout as layout  # noqa: E402
import cardstar_setup as setup  # noqa: E402
import cardstar_ui as ui  # noqa: E402

# A settings file exactly as CardStar 0.2.1 writes it (made-up values).
FILE_021 = {"host": "node.example.net", "port": 4569, "login": "secret",
            "username": "testuser", "secret": "made-up-secret", "my_node": "",
            "node": "12345", "caller_id": "", "codec": "slin16", "mic_gain": 4.0,
            "compact": "auto", "slin_byte_order": "auto"}
FILE_01X = {"host": "node.example.net", "port": 4569, "username": "testuser",
            "secret": "made-up-secret", "node": "12345", "caller_id": "", "mic_gain": 4.0}


class SettingsBase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self._saved = setup.CONFIG_DIR, setup.CONFIG_FILE
        setup.CONFIG_DIR = os.path.join(self.dir, "cardstar")
        setup.CONFIG_FILE = os.path.join(setup.CONFIG_DIR, "config")

    def tearDown(self):
        setup.CONFIG_DIR, setup.CONFIG_FILE = self._saved

    def write(self, data):
        setup.make_private()
        with open(setup.CONFIG_FILE, "w") as f:
            json.dump(data, f)

    def read(self):
        with open(setup.CONFIG_FILE) as f:
            return json.load(f)


class TestOldFiles(SettingsBase):
    def test_021_and_01x_files_load_unchanged_with_neon(self):
        for old in (FILE_021, FILE_01X):
            with self.subTest(keys=len(old)):
                self.write(old)
                cfg = setup.load()
                self.assertIsNotNone(cfg)
                self.assertEqual(cfg["theme"], "neon")          # the 0.3.0 default
                self.assertEqual(cfg["screen"], "auto")
                for key, value in old.items():                  # nothing else changes
                    self.assertEqual(cfg[key], value, key)
                self.assertEqual(setup.dial_args(cfg), {"username": "testuser",
                                                        "secret": "made-up-secret"})

    def test_save_keeps_every_old_key(self):
        self.write(dict(FILE_021, screen="40x9"))
        cfg = setup.load()
        setup.save({k: v for k, v in cfg.items() if k not in ("compact", "screen")})
        data = self.read()
        for key, value in FILE_021.items():
            self.assertEqual(data[key], value, key)
        self.assertEqual(data["screen"], "40x9")
        self.assertEqual(data["theme"], "neon")


class TestThemeSetting(SettingsBase):
    def test_values(self):
        for stored, want in (("neon", "neon"), ("minimal", "minimal"), ("banana", "neon"),
                             ("", "neon"), (None, "neon"), (7, "neon")):
            with self.subTest(stored=stored):
                self.write(dict(FILE_021, theme=stored))
                cfg = setup.load()
                self.assertIsNotNone(cfg, "an odd theme must never lose the settings")
                self.assertEqual(cfg["theme"], want)

    def test_theme_field_is_a_choice_and_neon_first(self):
        self.assertEqual(setup.CHOICES["theme"][0], "neon")
        self.assertEqual(set(setup.CHOICES["theme"]), set(ui.THEMES))
        self.assertIn("theme", [f[0] for f in setup.visible(FILE_021)])


class TestScreenSetting(SettingsBase):
    def test_parse(self):
        self.assertEqual(layout.parse_size("53x12"), (12, 53))
        self.assertEqual(layout.parse_size(" 40X9 "), (9, 40))
        for bad in ("", "auto", "12", "x", "53x", "53x12x1", "-5x9", "5x9", "53x2",
                    "９x9", None, 53, "53.0x12"):
            self.assertIsNone(layout.parse_size(bad), bad)

    def test_file_value(self):
        for stored, want in (("40x9", "40x9"), ("auto", "auto"), ("tiny", "auto"),
                             (12, "auto"), (None, "auto")):
            self.write(dict(FILE_021, screen=stored))
            cfg = setup.load()
            self.assertIsNotNone(cfg)
            self.assertEqual(cfg["screen"], want)
            self.assertEqual(setup.read_setting("screen", "auto"), want)

    def test_read_without_full_settings(self):
        self.assertEqual(setup.read_setting("screen", "auto"), "auto")   # no file
        self.write({"screen": "53x12"})                                  # incomplete file
        self.assertIsNone(setup.load())
        self.assertEqual(setup.read_setting("screen", "auto"), "53x12")


class TestScreenSize(unittest.TestCase):
    def zoom_file(self, data):
        path = os.path.join(tempfile.mkdtemp(), "config.json")
        with open(path, "w") as f:
            f.write(data if isinstance(data, str) else json.dumps(data))
        return path

    def test_order(self):
        z = self.zoom_file({"gh0st": {"term": {"zoom": 2}}})
        s = layout.screen_size
        self.assertEqual(s("30x8", "53x12", True, z), ((8, 30), "CARDSTAR_SCREEN"))
        self.assertEqual(s(None, "53x12", True, z), ((12, 53), "settings file"))
        self.assertEqual(s("bad", "auto", True, z), ((9, 40), "gh0st-term text size 2"))
        self.assertEqual(s(None, "auto", False, z), ((layout.ROWS, layout.COLS), "default"))

    def test_each_zoom(self):
        for zoom, want in ((0, (12, 53)), (1, (10, 40)), (2, (9, 40)), (3, (8, 32)),
                           (9, layout.GH0ST_UNKNOWN)):
            z = self.zoom_file({"brightness": 100, "gh0st": {"term": {"zoom": zoom}}})
            self.assertEqual(layout.screen_size(None, "auto", True, z)[0], want, zoom)

    def test_odd_files(self):
        missing = os.path.join(tempfile.mkdtemp(), "none.json")
        self.assertEqual(layout.gh0st_zoom(missing), 0)                  # never changed
        self.assertEqual(layout.gh0st_zoom(self.zoom_file({"gh0st": {}})), 0)
        self.assertIsNone(layout.gh0st_zoom(self.zoom_file("{not json")))
        self.assertIsNone(layout.gh0st_zoom(self.zoom_file({"gh0st": {"term": {"zoom": "2"}}})))
        self.assertIsNone(layout.gh0st_zoom(self.zoom_file({"gh0st": {"term": {"zoom": True}}})))
        z = self.zoom_file("{not json")
        self.assertEqual(layout.screen_size(None, "auto", True, z)[0], layout.GH0ST_UNKNOWN)

    def test_zoom_file_only_read(self):
        z = self.zoom_file({"gh0st": {"term": {"zoom": 1}}})
        before = os.stat(z).st_mtime_ns, open(z).read()
        layout.screen_size(None, "auto", True, z)
        self.assertEqual((os.stat(z).st_mtime_ns, open(z).read()), before)


class TestStereo(unittest.TestCase):
    def test_same_both_sides(self):
        mono = array.array("h", [0, 1, -1, 32767, -32768, 1234])
        both = array.array("h", cardstar.to_stereo(mono.tobytes()))
        self.assertEqual(len(both), 2 * len(mono))
        self.assertEqual(list(both[0::2]), list(mono))
        self.assertEqual(list(both[1::2]), list(mono))
        self.assertEqual(cardstar.to_stereo(b""), b"")

    def test_player_asks_for_two_channels_and_mic_one(self):
        self.assertIn("--channels=2", cardstar.PLAYER)
        self.assertIn("--channels=1", cardstar.RECORDER)        # mic input unchanged
        self.assertIn("--rate=16000", cardstar.at_rate(cardstar.PLAYER, 16000))


class TestColours(unittest.TestCase):
    def test_palette_match(self):
        self.assertEqual(ui.xterm256("000000"), 16)
        self.assertEqual(ui.xterm256("ffffff"), 231)
        self.assertEqual(ui.xterm256("ff0000"), 196)
        self.assertEqual(ui.xterm256("808080"), 244)
        for theme in ui.THEMES.values():
            for role, value in theme.items():
                if value and role != "meter":
                    self.assertTrue(16 <= ui.xterm256(value) <= 255, role)

    def test_both_themes_have_every_role(self):
        roles = set(ui.THEMES["neon"])
        self.assertEqual(set(ui.THEMES["minimal"]), roles)
        self.assertEqual(set(ui.BASIC["neon"]), roles - {"meter"})
        self.assertEqual(set(ui.BASIC["minimal"]), roles - {"meter"})

    def test_ascii_set_is_ascii(self):
        self.assertEqual(set(ui.ASCII), set(ui.UNICODE))
        for value in ui.ASCII.values():
            self.assertTrue(value.isascii(), value)


if __name__ == "__main__":
    unittest.main()
