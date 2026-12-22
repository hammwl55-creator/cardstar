# CardStar - compact layout for small or panning terminals.
# Copyright (C) 2026 TheBeardedHamm
# SPDX-License-Identifier: GPL-2.0-only
"""Gh0st OS's launcher terminal (gh0st-term) says it is 80x24, but its
display only shows part of that and pans to follow the cursor. In compact
mode CardStar ignores the reported size, draws into an area at the top left
that fits what is really visible, and keeps the (hidden) cursor there, so
nothing is off-screen.

How big that area is (rows x columns), first match wins:
  1. CARDSTAR_SCREEN=53x12 (columns x rows) in the environment
  2. "screen": "53x12" in the settings file
  3. under gh0st-term: from its text size (Fn+r / Fn+t), which it saves as
     gh0st.term.zoom in ~/.config/cardputerzero/config.json (read only)
  4. otherwise 46x10, the 0.1.7 compact size

Chosen once at start, first match wins:
  1. --compact / --no-compact
  2. CARDSTAR_COMPACT=1 / 0
  3. "compact" in the settings file: "auto" (default), true or false
  4. auto: compact under gh0st-term, or if the terminal reports less than 80x24
"""
import curses
import os

import json

ROWS, COLS = 10, 46             # the compact drawing area when nothing better is known
FULL_ROWS, FULL_COLS = 24, 80   # smaller than this counts as a small terminal
MAX_ROWS, MAX_COLS = 16, 64     # full layout: never spread wider or taller than this
MIN_ROWS, MIN_COLS = 6, 24      # a "screen" setting smaller than this is ignored
GH0ST_TERM = "gh0st-term"
PROC = "/proc"
GH0ST_CONFIG = "~/.config/cardputerzero/config.json"
# gh0st-term text size -> what its 320x170 screen really shows (rows, columns).
# 0 and 1 measured on a CardputerZero; 2 and 3 worked out from the cell size.
GH0ST_ZOOM = {0: (12, 53), 1: (10, 40), 2: (9, 40), 3: (8, 32)}
GH0ST_UNKNOWN = (8, 32)         # a zoom level we have not met: the smallest known

COMPACT = False                 # set once by pick_layout()
SIZE = (ROWS, COLS)             # rows, columns CardStar draws in (set by area())
MARGIN = 0                      # blank columns on the left (compact: 1)
FORCE_QUIT_SHORT = "Esc/Home 5s=kill; TX may linger"


def parse_switch(value):
    """True / False from a flag-like value, or None for "auto" / unknown."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        v = value.strip().lower()
        if v in ("1", "true", "yes", "on"):
            return True
        if v in ("0", "false", "no", "off"):
            return False
    return None


def config_value(value):
    """What the settings file's "compact" key means: "auto", True or False.
    Anything unknown is treated as "auto" so an odd value never breaks loading."""
    switch = parse_switch(value)
    return "auto" if switch is None else switch


def _names(pid: int, proc: str):
    """(parent pid, names) for one process: its comm plus program names
    from the command line (a script's comm is its interpreter)."""
    with open(os.path.join(proc, str(pid), "stat"), "rb") as f:
        stat = f.read().decode("utf-8", "replace")
    # "pid (comm) state ppid ..." - comm may itself contain spaces or ")".
    left, right = stat.find("("), stat.rfind(")")
    names = {stat[left + 1:right]}
    ppid = int(stat[right + 2:].split()[1])
    try:
        with open(os.path.join(proc, str(pid), "cmdline"), "rb") as f:
            argv = f.read().split(b"\0")[:2]
        for arg in argv:
            base = os.path.basename(arg.decode("utf-8", "replace"))
            names.add(base[:-3] if base.endswith(".py") else base)
    except OSError:
        pass
    return ppid, names


def under_gh0st_term(pid=None, proc: str = PROC) -> bool:
    """Is any ancestor process gh0st-term? Walks /proc/<pid>/stat upwards.
    False wherever there is no /proc (and on any read problem)."""
    pid = os.getppid() if pid is None else pid
    for _ in range(64):                   # a sane limit on the chain
        if pid <= 0:
            return False
        try:
            ppid, names = _names(pid, proc)
        except (OSError, ValueError, IndexError):
            return False
        if GH0ST_TERM in names:
            return True
        if pid == 1 or ppid == pid:
            return False
        pid = ppid
    return False


def choose(flag, env, cfg_value, size, gh0st=None):
    """Decide compact mode. Returns (compact, reason).
    flag: True/False/None from the command line. env: CARDSTAR_COMPACT or None.
    cfg_value: the settings file's value. size: (rows, cols) the terminal reports.
    gh0st: result of under_gh0st_term() (looked up if None)."""
    if flag is not None:
        return flag, "command line"
    switch = parse_switch(env)
    if switch is not None:
        return switch, "CARDSTAR_COMPACT"
    switch = parse_switch(cfg_value)
    if switch is not None:
        return switch, "settings file"
    if gh0st is None:
        gh0st = under_gh0st_term()
    if gh0st:
        return True, "auto: gh0st-term"
    rows, cols = size
    if rows < FULL_ROWS or cols < FULL_COLS:
        return True, "auto: small terminal"
    return False, "auto"


def parse_size(value):
    """(rows, columns) from "COLSxROWS" (e.g. "53x12"), or None if it is not
    a sensible size. Columns come first, as terminals usually write it."""
    if not isinstance(value, str):
        return None
    parts = value.strip().lower().split("x")
    if len(parts) != 2 or not all(p.isascii() and p.isdigit() for p in parts):
        return None
    cols, rows = int(parts[0]), int(parts[1])
    if not (MIN_COLS <= cols <= 500 and MIN_ROWS <= rows <= 200):
        return None
    return rows, cols


def gh0st_zoom(path: str = GH0ST_CONFIG):
    """gh0st-term's text size (an int), 0 if it was never changed, or None
    if the file cannot be read. Only reads the file."""
    try:
        with open(os.path.expanduser(path), encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return 0
    except (OSError, ValueError):
        return None
    try:
        zoom = data["gh0st"]["term"]["zoom"]
    except (KeyError, TypeError):
        return 0
    return zoom if isinstance(zoom, int) and not isinstance(zoom, bool) else None


def screen_size(env, cfg_value, gh0st=None, zoom_path: str = GH0ST_CONFIG):
    """The compact area as (rows, columns), and why. See the module notes."""
    for value, why in ((env, "CARDSTAR_SCREEN"), (cfg_value, "settings file")):
        size = parse_size(value)
        if size:
            return size, why
    if gh0st is None:
        gh0st = under_gh0st_term()
    if gh0st:
        zoom = gh0st_zoom(zoom_path)
        return GH0ST_ZOOM.get(zoom, GH0ST_UNKNOWN), f"gh0st-term text size {zoom}"
    return (ROWS, COLS), "default"


def area(stdscr, size=None):
    """The window to draw in. Normal terminals: the whole screen, at most
    MAX_ROWS x MAX_COLS. Compact mode: `size` (from screen_size()) at the
    top left. Never bigger than the real terminal."""
    global SIZE, MARGIN
    h, w = stdscr.getmaxyx()
    if not COMPACT:
        SIZE, MARGIN = (min(h, MAX_ROWS), min(w, MAX_COLS)), 0
        return stdscr
    rows, cols = size or (ROWS, COLS)
    SIZE, MARGIN = (min(rows, h), min(cols, w)), 1
    win = curses.newwin(SIZE[0], SIZE[1], 0, 0)
    win.keypad(True)
    return win


def park(scr) -> None:
    """Compact mode: leave the cursor at the top left of the area, so a
    terminal that pans to follow the cursor keeps showing the area."""
    if COMPACT:
        try:
            scr.move(0, 0)
        except curses.error:
            pass


def force_quit_note(full: str) -> str:
    return FORCE_QUIT_SHORT if COMPACT else full
