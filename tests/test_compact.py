# CardStar - checks for the compact layout (every Gh0st OS text size).
# Copyright (C) 2026 TheBeardedHamm
# SPDX-License-Identifier: GPL-2.0-only
"""Run from the project folder:  python3 -m unittest discover -s tests -v
Every screen is drawn into fake windows of each compact size, in both themes.
All values are made up, and nothing here prints any setting."""
import asyncio
import json
import os
import sys
import tempfile
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(os.path.dirname(HERE), "src")
sys.path[:0] = [SRC, os.path.join(os.path.dirname(HERE), "vendor")]

import cardstar  # noqa: E402
import cardstar_layout as layout  # noqa: E402
import cardstar_setup as setup  # noqa: E402
import cardstar_ui as ui  # noqa: E402

ROWS, COLS = layout.ROWS, layout.COLS
SECRET = "made-up-secret-" + "x" * 113          # 128 characters, the longest
FULL_NOTE = setup.FORCE_QUIT_NOTE
# Every compact size: the 0.1.7 default and each gh0st-term text size.
SIZES = [(ROWS, COLS)] + sorted(set(layout.GH0ST_ZOOM.values()))
THEMES = list(ui.THEMES)


class FakeWin:
    """Just enough of a curses window. Remembers what was drawn and where;
    a write outside the window is recorded as a problem (real curses would
    raise curses.error, which the app quietly ignores)."""

    def __init__(self, h=ROWS, w=COLS, keys=()):
        self.h, self.w = h, w
        self.keys = list(keys)
        self.problems = []
        self.cut = []                  # texts that did not fit and were cut
        self.cursor = (0, 0)
        self.parked = None
        self.erase()

    def getmaxyx(self):
        return self.h, self.w

    def erase(self):
        self.grid = [[" "] * self.w for _ in range(self.h)]

    clear = erase

    def bkgd(self, *_):
        pass

    def nodelay(self, *_):
        pass

    def move(self, y, x):
        if not (0 <= y < self.h and 0 <= x < self.w):
            self.problems.append(("move", y, x))
            return
        self.cursor = (y, x)

    def addnstr(self, y, x, text, n, attr=0):
        drawn = text[:n]
        if len(drawn) < len(text):
            self.cut.append(text)
        if not (0 <= y < self.h and x >= 0 and x + len(drawn) <= self.w):
            self.problems.append(("write", y, x, len(drawn)))
            return
        for i, ch in enumerate(drawn):
            self.grid[y][x + i] = ch
        self.cursor = (y, min(self.w - 1, x + len(drawn)))

    def insstr(self, y, x, text, attr=0):
        if not (0 <= y < self.h and 0 <= x < self.w):
            self.problems.append(("insert", y, x, len(text)))
            return
        self.grid[y][x] = text[0]

    def refresh(self):
        self.parked = self.cursor

    def get_wch(self):
        if not self.keys:
            raise cardstar.curses.error("no input")
        return self.keys.pop(0)

    def lines(self):
        return ["".join(row).rstrip() for row in self.grid]

    def text(self):
        return "\n".join(self.lines())


def client(**kw):
    c = types.SimpleNamespace(
        tx=False, tx_since=None, tx_peak=0, tx_best=0, rx=False, since=None,
        connected=False, status="IDLE", detail="Press c to connect", typed="",
        dtmf="", rx_vol=4, codec="ULAW", rx_peak=0, notice="",
        cfg={"node": "12345", "username": "testuser", "mic_gain": 4.0})
    for k, v in kw.items():
        setattr(c, k, v)
    return c


def now():
    return cardstar.time.monotonic()


MAIN_SCREENS = {
    "idle": {},
    "connecting": dict(status="CONNECTING", detail="testuser -> 12345"),
    "failed": dict(status="FAILED", detail="No answer from server"),
    "failed-plaintext": dict(status="FAILED", detail="Server wants plain-text login: refused"),
    "failed-long": dict(status="FAILED", detail="OSError: " + "a very long reason " * 6),
    "reconnecting": dict(status="RECONNECTING", detail="Link lost - retry 12 in 60s"),
    "connected": dict(status="CONNECTED", detail="Node 12345", connected=True,
                      since=now() - 3725),
    "connected-rx": dict(status="CONNECTED", detail="Node 12345", connected=True,
                         rx=True, since=now() - 5),
    "connected-typing": dict(status="CONNECTED", detail="Node 12345", connected=True,
                             typed="*" + "1" * 19, dtmf="*3" + "9" * 18, since=now()),
    "disconnecting": dict(status="DISCONNECTING", detail=""),
    "long-names": dict(cfg={"node": "9" * 20, "username": "u" * 64, "mic_gain": 4.0}),
    # 0.2.0: private-node login, slin16 link, a long DTMF command beside "Your link"
    "private-slin16": dict(status="CONNECTED", detail="Node 12345", connected=True,
                           since=now(), codec="SLIN16", dtmf="*3" + "9" * 18,
                           cfg={"node": "9" * 20, "login": "private", "my_node": "9" * 20,
                                "username": "", "mic_gain": 4.0}),
}
for vol in range(1, 6):
    MAIN_SCREENS[f"volume-{vol}"] = dict(rx_vol=vol, status="CONNECTED",
                                         connected=True, since=now())
TX_SCREENS = {
    "tx-start": dict(tx=True, tx_since=now(), connected=True),
    "tx-loud": dict(tx=True, tx_since=now() - 119, tx_peak=32767, tx_best=32767,
                    connected=True,
                    cfg={"node": "9" * 20, "username": "u" * 64, "mic_gain": 10.0}),
    "tx-gain-1": dict(tx=True, tx_since=now() - 60, tx_peak=9000, tx_best=12000,
                      connected=True,
                      cfg={"node": "12345", "username": "testuser", "mic_gain": 1.0}),
}

SETUP_VALUES = {
    "host": "h" * 253, "port": "65535", "username": "u" * 64, "secret": SECRET,
    "node": "9" * 20, "caller_id": "c" * 64, "mic_gain": "10",
}
# 0.2.0: a private-node login (made-up node numbers), slin16 on.
PRIVATE_VALUES = dict(SETUP_VALUES, login="private", my_node="9" * 20, codec="slin16")


class CompactBase(unittest.TestCase):
    def setUp(self):
        self._was = layout.COMPACT, layout.MARGIN
        layout.COMPACT, layout.MARGIN = True, 1
        ui.forget_background()
        ui.G.clear()
        ui.G.update(ui.UNICODE)

    def tearDown(self):
        layout.COMPACT, layout.MARGIN = self._was

    def windows(self):
        """A fresh fake window per size; also sets the theme of the client."""
        for h, w in SIZES:
            for theme in THEMES:
                with self.subTest(size=f"{w}x{h}", theme=theme):
                    yield FakeWin(h, w), theme

    def check_fits(self, win, name):
        self.assertEqual(win.problems, [], f"{name}: drawn outside {win.w}x{win.h}")
        lines = win.lines()
        self.assertLessEqual(len(lines), win.h, name)
        for line in lines:
            self.assertLessEqual(len(line), win.w, f"{name}: line too long")
        self.assertEqual(win.parked, (0, 0), f"{name}: cursor not parked")
        # The frame: the margin column stays blank, all four corners are drawn.
        g = win.grid
        for y in range(win.h):
            self.assertEqual(g[y][0], " ", f"{name}: margin used on row {y}")
        corners = (g[0][1], g[0][win.w - 1], g[win.h - 1][1], g[win.h - 1][win.w - 1])
        self.assertEqual(corners, tuple(ui.G[k] for k in ("tl", "tr", "bl", "br")), name)


def with_theme(kw, theme):
    kw = dict(kw)
    kw["cfg"] = dict(kw.get("cfg", client().cfg), theme=theme)
    return kw


class TestMainScreens(CompactBase):
    def test_every_main_screen_fits(self):
        for name, kw in {**MAIN_SCREENS, **TX_SCREENS}.items():
            for win, theme in self.windows():
                cardstar.draw(win, client(**with_theme(kw, theme)))
                self.check_fits(win, name)

    def test_footer_header_and_warning_shown_whole(self):
        for name in ("idle", "failed", "connected"):
            for win, theme in self.windows():
                c = client(**with_theme(MAIN_SCREENS[name], theme))
                cardstar.draw(win, c)
                text = win.text()
                self.assertTrue(any(n in text for n in ui.FORCE_QUIT_NOTES), name)
                keys = ui.keys_main(c, win.w - 1 < ui.NARROW)
                self.assertIn(keys, win.lines()[-1], name)
                self.assertIn("12345", win.lines()[0], name)
                word = "linked" if name == "connected" else "failed" if name == "failed" else "offline"
                self.assertIn(word, win.lines()[0], name)

    def test_codec_of_own_link_in_header(self):
        for codec in ("ULAW", "SLIN16"):
            for win, theme in self.windows():
                cardstar.draw(win, client(**with_theme(dict(
                    MAIN_SCREENS["connected"], codec=codec), theme)))
                self.assertIn(f"12345 {ui.G['sep']} {codec}", win.lines()[0])

    def test_status_time_volume_visible(self):
        for win, theme in self.windows():
            cardstar.draw(win, client(**with_theme(MAIN_SCREENS["connected-rx"], theme)))
            text = win.text()
            for want in ("RX", "Receiving", "0:05", "vol 4/5", "rx"):
                self.assertIn(want, text)

    def test_details_and_messages_shown(self):
        for win, theme in self.windows():
            cardstar.draw(win, client(**with_theme(MAIN_SCREENS["failed"], theme)))
            self.assertIn("Failed", win.text())
            self.assertIn("No answer from server", win.text())
        for win, theme in self.windows():
            cardstar.draw(win, client(**with_theme(dict(MAIN_SCREENS["connected"],
                                                        detail="Press d first, then s"), theme)))
            self.assertIn("Press d first, then s", win.text())

    def test_tx_screen_contents(self):
        for win, theme in self.windows():
            cardstar.draw(win, client(**with_theme(TX_SCREENS["tx-loud"], theme)))
            text = win.text()
            for want in ("TX", "Transmitting", "pk 100%", "space stop", "live", "0:01"):
                self.assertIn(want, text)
            self.assertTrue("auto-stop 0:01" in text or "stop in 0:01" in text)
            self.assertTrue(any(n in text for n in ui.FORCE_QUIT_NOTES))
            if win.w - 1 >= ui.NARROW:
                self.assertIn("gain 10" + ui.G["times"], text)

    def test_paused_notice(self):
        for win, theme in self.windows():
            c = client(**with_theme(MAIN_SCREENS["connected"], theme))
            c.notice, c.notice_until = "", 0.0
            layout.SIZE = (win.h, win.w)
            cardstar.note_gap(c, 0.2)
            self.assertEqual(c.notice, "")
            cardstar.note_gap(c, 30.0)
            self.assertTrue(c.notice.startswith("Paused at screen-off"))
            cardstar.draw(win, c)
            self.check_fits(win, "paused")
            self.assertIn("Paused at screen-off", win.text())

    def test_ascii_fallback(self):
        ui.G.clear()
        ui.G.update(ui.ASCII)
        for name, kw in {**MAIN_SCREENS, **TX_SCREENS}.items():
            for win, theme in self.windows():
                cardstar.draw(win, client(**with_theme(kw, theme)))
                self.check_fits(win, name)
                self.assertTrue(all(ord(ch) < 128 for ch in win.text()), name)

    def test_short_warnings_fit(self):
        narrowest = min(w for _h, w in SIZES) - 1
        self.assertLessEqual(len(ui.FORCE_QUIT_NOTES[-1]), narrowest - 4)
        self.assertEqual(ui.FORCE_QUIT_NOTES[1], layout.FORCE_QUIT_SHORT)


class TestSetupScreens(CompactBase):
    def test_every_field_fits(self):
        for editing in (False, True):
            for values in (SETUP_VALUES, {k: "" for k in SETUP_VALUES}, PRIVATE_VALUES):
                for at in range(len(setup.visible(values))):
                    for message in ("", "Node number is needed (digits only)",
                                    "Could not save the settings file"):
                        name = f"setup at={at} editing={editing} msg={bool(message)}"
                        for win, theme in self.windows():
                            setup._draw(win, dict(values, theme=theme), at, message,
                                        editing, False)
                            self.check_fits(win, name)

    def test_all_fields_and_footer_visible(self):
        # The list scrolls: each field must be on screen when the cursor is on
        # it, with the key help always shown (and the warning where there is room).
        for values in (SETUP_VALUES, PRIVATE_VALUES):
            for at, (_name, label, _hint, _max) in enumerate(setup.visible(values)):
                for win, theme in self.windows():
                    setup._draw(win, dict(values, theme=theme), at, "", True, False)
                    text = win.text()
                    self.assertIn(label.lower(), text)
                    narrow = win.w - 1 < ui.NARROW
                    self.assertIn(ui.keys_setup(True, narrow), win.lines()[-1])
                    if win.h >= 10:
                        self.assertTrue(any(n in text for n in ui.FORCE_QUIT_NOTES))

    def test_theme_field_and_message(self):
        at = [f[0] for f in setup.visible(SETUP_VALUES)].index("theme")
        for win, theme in self.windows():
            setup._draw(win, dict(SETUP_VALUES, theme=theme), at, "Mic gain must be 1 to 10",
                        True, False)
            self.assertIn(f"{ui.G['left']} {theme} {ui.G['right']}", win.text())
            self.assertIn("Mic gain must be 1 to 10"[: win.w - 5], win.text())

    def test_show_hide_secret_fits(self):
        at = [f[0] for f in setup.FIELDS].index("secret")
        for editing, secret in ((False, SECRET), (True, SECRET), (True, ""), (False, "")):
            values = dict(SETUP_VALUES, secret=secret)
            for reveal in (False, True):
                for win, theme in self.windows():
                    setup._draw(win, dict(values, theme=theme), at, "", editing, reveal)
                    self.check_fits(win, "secret view")
                    inside = "".join(line[3:-1].rstrip() if len(line) > 4 else ""
                                     for line in win.lines()[1:-1])
                    if reveal and secret:   # all of it must be readable
                        self.assertIn(SECRET + ui.G["cursor"], inside)
                    else:
                        self.assertNotIn(SECRET[:20], win.text().replace("\n", ""))


class TestFullLayout(unittest.TestCase):
    """With compact off: the whole terminal, up to 64x16, no margin."""

    def setUp(self):
        self._was = layout.COMPACT, layout.MARGIN
        layout.COMPACT, layout.MARGIN = False, 0
        ui.forget_background()

    def tearDown(self):
        layout.COMPACT, layout.MARGIN = self._was

    def test_full_note_and_size(self):
        win = FakeWin(24, 80)
        cardstar.draw(win, client())
        self.assertEqual(win.problems, [])
        self.assertIn(FULL_NOTE, win.text())
        lines = win.lines()
        self.assertEqual(lines[0][0], ui.G["tl"])              # no margin
        self.assertEqual(len(lines[0]), layout.MAX_COLS)
        self.assertEqual(lines[layout.MAX_ROWS - 1][0], ui.G["bl"])
        self.assertEqual("".join(lines[layout.MAX_ROWS:]).strip(), "")

    def test_area_is_stdscr_when_full(self):
        class Std:
            def getmaxyx(self):
                return 24, 80
        sentinel = Std()
        self.assertIs(layout.area(sentinel), sentinel)
        self.assertEqual(layout.SIZE, (layout.MAX_ROWS, layout.MAX_COLS))
        self.assertEqual(layout.MARGIN, 0)


class TestChoose(unittest.TestCase):
    big, small = (24, 80), (12, 50)

    def test_order(self):
        c = layout.choose
        self.assertEqual(c(False, "1", True, self.small, gh0st=True), (False, "command line"))
        self.assertEqual(c(True, "0", False, self.big, gh0st=False), (True, "command line"))
        self.assertEqual(c(None, "0", True, self.small, gh0st=True), (False, "CARDSTAR_COMPACT"))
        self.assertEqual(c(None, "1", False, self.big, gh0st=False), (True, "CARDSTAR_COMPACT"))
        self.assertEqual(c(None, None, False, self.small, gh0st=True), (False, "settings file"))
        self.assertEqual(c(None, "", True, self.big, gh0st=False), (True, "settings file"))
        self.assertEqual(c(None, None, "auto", self.big, gh0st=True), (True, "auto: gh0st-term"))
        self.assertEqual(c(None, None, "auto", (23, 80), gh0st=False),
                         (True, "auto: small terminal"))
        self.assertEqual(c(None, None, "auto", (24, 79), gh0st=False),
                         (True, "auto: small terminal"))
        self.assertEqual(c(None, None, "auto", self.big, gh0st=False), (False, "auto"))
        self.assertEqual(c(None, "banana", "banana", (50, 200), gh0st=False), (False, "auto"))

    def test_values(self):
        for v in ("1", "true", "YES", "on", True):
            self.assertIs(layout.parse_switch(v), True)
        for v in ("0", "false", "No", "off", False):
            self.assertIs(layout.parse_switch(v), False)
        for v in ("auto", "", None, 1, "2"):
            self.assertIsNone(layout.parse_switch(v))
            self.assertEqual(layout.config_value(v), "auto")


class TestProcWalk(unittest.TestCase):
    def make(self, tree):
        """tree: {pid: (comm, ppid, argv)} written as a fake /proc."""
        root = tempfile.mkdtemp()
        for pid, (comm, ppid, argv) in tree.items():
            os.makedirs(os.path.join(root, str(pid)))
            with open(os.path.join(root, str(pid), "stat"), "w") as f:
                f.write(f"{pid} ({comm}) S {ppid} {pid} {pid} 0 -1 4194560 0 0\n")
            with open(os.path.join(root, str(pid), "cmdline"), "wb") as f:
                f.write(b"\0".join(a.encode() for a in argv) + b"\0")
        return root

    def test_found_as_program(self):
        proc = self.make({1: ("systemd", 0, ["/sbin/init"]),
                          150: ("gh0st-term", 1, ["/usr/bin/gh0st-term"]),
                          200: ("sh", 150, ["/bin/sh", "-c", "cardstar"]),
                          300: ("python3", 200, ["/usr/bin/python3", "cardstar.py"])})
        self.assertTrue(layout.under_gh0st_term(300, proc))
        self.assertTrue(layout.under_gh0st_term(200, proc))

    def test_found_as_script(self):
        proc = self.make({1: ("systemd", 0, ["/sbin/init"]),
                          150: ("python3", 1, ["python3", "/opt/gh0st/gh0st-term.py"]),
                          300: ("weird ) name", 150, ["x"])})
        self.assertTrue(layout.under_gh0st_term(300, proc))

    def test_not_found(self):
        proc = self.make({1: ("systemd", 0, ["/sbin/init"]),
                          150: ("sshd", 1, ["sshd: testuser"]),
                          200: ("bash", 150, ["-bash"]),
                          300: ("python3", 200, ["python3", "cardstar.py"])})
        self.assertFalse(layout.under_gh0st_term(300, proc))
        self.assertFalse(layout.under_gh0st_term(999, proc))       # no such pid
        self.assertFalse(layout.under_gh0st_term(300, "/no/such/proc"))

    def test_loop_ends(self):
        proc = self.make({5: ("a", 6, ["a"]), 6: ("b", 5, ["b"])})
        self.assertFalse(layout.under_gh0st_term(5, proc))


class TestSettingsFile(unittest.TestCase):
    OLD = {"host": "example.org", "port": 4569, "username": "testuser",
           "secret": "made-up-secret", "node": "12345", "caller_id": "", "mic_gain": 4.0}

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

    def test_old_file_loads_as_auto(self):
        self.write(self.OLD)
        cfg = setup.load()
        self.assertIsNotNone(cfg)
        self.assertEqual(cfg["compact"], "auto")
        self.assertEqual(setup.read_compact(), "auto")

    def test_values_and_bad_value(self):
        for stored, want in ((True, True), (False, False), ("auto", "auto"),
                             ("banana", "auto"), (None, "auto"), (7, "auto")):
            self.write(dict(self.OLD, compact=stored))
            cfg = setup.load()
            self.assertIsNotNone(cfg, stored)       # an odd value never breaks loading
            self.assertEqual(cfg["compact"], want)
            self.assertEqual(setup.read_compact(), want)

    def test_read_compact_without_full_settings(self):
        self.assertEqual(setup.read_compact(), "auto")           # no file
        self.write({"compact": False})                           # incomplete file
        self.assertIsNone(setup.load())
        self.assertIs(setup.read_compact(), False)

    def test_save_keeps_key(self):
        self.write(dict(self.OLD, compact=False))
        cfg = {k: v for k, v in self.OLD.items()}               # no "compact"
        setup.save(cfg)
        self.assertIs(self.read()["compact"], False)

    def run_setup(self, old, keys):
        win = FakeWin(keys=keys)
        stop = asyncio.Event()

        async def go():        # never hang: give up after 5 s with no result
            return await asyncio.wait_for(setup.setup_screen(win, old, stop), 5)
        return asyncio.run(go()), win

    def test_setup_screen_keeps_key(self):
        self.write(dict(self.OLD, compact=False))
        old = setup.load()
        new, win = self.run_setup(old, ["\n"] * len(setup.FIELDS))
        self.assertIsNotNone(new)
        data = self.read()
        self.assertIs(data["compact"], False)
        self.assertEqual(data["secret"], self.OLD["secret"])     # blank kept it
        self.assertIs(setup.load()["compact"], False)

    def test_first_run_keeps_key_from_incomplete_file(self):
        self.write({"compact": True})
        # 0.2.0: one more Enter for Login (after Port), one for Audio (before Mic gain)
        # 0.3.0: one more for Theme (the last field)
        keys = (list("example.org") + ["\n", "\n", "\n"] + list("testuser") + ["\n"]
                + list("made-up-secret") + ["\n"] + list("12345") + ["\n"] * 5)
        new, _ = self.run_setup(None, keys)
        self.assertIsNotNone(new)
        self.assertIs(self.read()["compact"], True)

    def test_first_run_writes_auto(self):
        # 0.2.0: one more Enter for Login (after Port), one for Audio (before Mic gain)
        # 0.3.0: one more for Theme (the last field)
        keys = (list("example.org") + ["\n", "\n", "\n"] + list("testuser") + ["\n"]
                + list("made-up-secret") + ["\n"] + list("12345") + ["\n"] * 5)
        new, _ = self.run_setup(None, keys)
        self.assertIsNotNone(new)
        self.assertEqual(self.read()["compact"], "auto")
        self.assertEqual(oct(os.stat(setup.CONFIG_FILE).st_mode & 0o777), "0o600")


if __name__ == "__main__":
    unittest.main()
