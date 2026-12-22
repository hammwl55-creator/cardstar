# CardStar - how the screens look: themes, colours and drawing.
# Copyright (C) 2026 TheBeardedHamm
# SPDX-License-Identifier: GPL-2.0-only
"""Two themes: "neon" (the default: deep dark background, violet lines,
magenta for transmit, cyan for receive) and "minimal" (the terminal's own
background, grey lines, one soft accent). The layout adapts to the size it is
given (see cardstar_layout). Colours are matched to the terminal's 256-colour
palette; with 8 colours or none, text weight and reverse video take over.
Box lines and symbols fall back to plain ASCII when the terminal is not UTF-8.

Nothing here prints or logs a setting: the secret is only ever drawn as dots,
or in full when the user asks to see it on the setup screen."""
import curses
import locale
import os
import sys
import time

import cardstar_layout

THEMES = {
    "neon": dict(
        bg="0b0a14", text="dcd8f0", dim="8a85a8", faint="4a4468", border="6a5cab",
        accent="a78bfa", ok="22d3ee", warn="f5c26b", bad="ff5d73",
        tx="ff6fbe", tx_bg="ff3ea5", tx_fg="0b0a14",
        rx="22d3ee", rx_bg="22d3ee", rx_fg="0b0a14", sel_bg="1c1833", meter="dots"),
    "minimal": dict(
        bg=None, text="e6e8eb", dim="8b919a", faint="555b63", border="6b727c",
        accent="8ab4f8", ok="6cc59a", warn="e0b860", bad="e5675e",
        tx="f08a82", tx_bg="e5675e", tx_fg="ffffff",
        rx="6cc59a", rx_bg="4fb48a", rx_fg="0c1f17", sel_bg="262a31", meter="line"),
}
DEFAULT_THEME = "neon"
# The same roles with only the 8 basic colours.
BASIC = {
    "neon": dict(bg="black", text="white", dim="white", faint="white", border="magenta",
                 accent="magenta", ok="cyan", warn="yellow", bad="red",
                 tx="magenta", tx_bg="magenta", tx_fg="black",
                 rx="cyan", rx_bg="cyan", rx_fg="black", sel_bg="black"),
    "minimal": dict(bg=None, text="white", dim="white", faint="white", border="white",
                    accent="blue", ok="green", warn="yellow", bad="red",
                    tx="red", tx_bg="red", tx_fg="white",
                    rx="green", rx_bg="green", rx_fg="black", sel_bg=None),
}
BASIC_NUM = {"black": 0, "red": 1, "green": 2, "yellow": 3, "blue": 4,
             "magenta": 5, "cyan": 6, "white": 7}

UNICODE = dict(tl="┌", tr="┐", bl="└", br="┘", h="─", v="│", dot="●", ring="○",
               sep="·", cursor="▏", bar_on="━", bar_half="╸", bar_off="─",
               dots_on="⠶", dots_half="⠆", dots_off="⠤", left="‹", right="›",
               sel="▍", updown="↑↓", leftright="←→", times="×", pm="±", mask="•",
               more="…")
ASCII = dict(tl="+", tr="+", bl="+", br="+", h="-", v="|", dot="*", ring="o",
             sep="-", cursor="_", bar_on="=", bar_half="-", bar_off=".",
             dots_on="#", dots_half="+", dots_off=".", left="<", right=">",
             sel=">", updown="Up/Dn", leftright="L/R", times="x", pm="+/-", mask="*",
             more="~")
G = dict(UNICODE)

FORCE_QUIT_NOTES = ("Esc/Home held 5s kills; TX may linger",   # long screens
                    "Esc/Home 5s=kill; TX may linger",          # 0.1.7 compact note
                    "Esc/Home 5s=kill:TX lingers")              # narrow screens
NARROW = 44            # narrower than this (inside the margin): shorter texts

_colors = {"mode": "none", "pairs": {}, "next": 1}


def pick_glyphs() -> None:
    """Box lines and symbols when the terminal speaks UTF-8, ASCII otherwise.
    CARDSTAR_ASCII=1 forces ASCII."""
    enc = (getattr(sys.stdout, "encoding", None) or locale.getpreferredencoding(False) or "")
    plain = os.environ.get("CARDSTAR_ASCII", "") not in ("", "0") or "utf" not in enc.lower()
    G.clear()
    G.update(ASCII if plain else UNICODE)


def init_colors() -> None:
    """Call once after curses starts."""
    pick_glyphs()
    _colors.update(mode="none", pairs={}, next=1)
    try:
        if not curses.has_colors():
            return
        curses.start_color()
        try:
            curses.use_default_colors()
            _colors["default_bg"] = -1
        except curses.error:
            _colors["default_bg"] = curses.COLOR_BLACK
        _colors["mode"] = "256" if curses.COLORS >= 256 and curses.COLOR_PAIRS >= 64 else "8"
    except curses.error:
        _colors["mode"] = "none"


def xterm256(hexcolor: str) -> int:
    """The nearest colour in the standard xterm 256-colour palette."""
    r, g, b = (int(hexcolor[i:i + 2], 16) for i in (0, 2, 4))
    steps = (0, 95, 135, 175, 215, 255)

    def near(v):
        return min(range(6), key=lambda i: abs(steps[i] - v))

    ci = (near(r), near(g), near(b))
    cube = 16 + 36 * ci[0] + 6 * ci[1] + ci[2]
    cube_rgb = tuple(steps[i] for i in ci)
    gray_i = max(0, min(23, round((sum((r, g, b)) / 3 - 8) / 10)))
    gray = 232 + gray_i
    gray_rgb = (8 + 10 * gray_i,) * 3

    def dist(c):
        return sum((a - b) ** 2 for a, b in zip(c, (r, g, b)))

    return cube if dist(cube_rgb) <= dist(gray_rgb) else gray


class Painter:
    """Draws one screen into a curses window (or the tests' fake window).
    x is counted from the left margin; nothing is ever drawn past the edge."""

    def __init__(self, scr, theme: str):
        self.scr = scr
        self.theme = theme if theme in THEMES else DEFAULT_THEME
        h, w = scr.getmaxyx()
        if not cardstar_layout.COMPACT:
            h, w = min(h, cardstar_layout.MAX_ROWS), min(w, cardstar_layout.MAX_COLS)
        self.h, self.L = h, min(cardstar_layout.MARGIN, max(0, w - 1))
        self.w = w                      # window columns used
        self.W = w - self.L             # the framed area's width
        self.narrow = self.W < NARROW

    # -- colours ---------------------------------------------------------
    def color(self, role):
        if role is None:
            return None
        mode = _colors["mode"]
        if mode == "256":
            value = THEMES[self.theme].get(role)
            return None if value is None else xterm256(value)
        if mode == "8":
            value = BASIC[self.theme].get(role)
            return None if value is None else BASIC_NUM[value]
        return None

    def attr(self, fg="text", bg=None, bold=False, reverse_if_plain=False):
        """A curses attribute for fg/bg roles (bg None = the theme background)."""
        a = curses.A_BOLD if bold else 0
        mode = _colors["mode"]
        if mode == "none":
            if reverse_if_plain:
                a |= curses.A_REVERSE
            elif fg in ("dim", "faint", "border"):
                a |= curses.A_DIM
            return a
        f = self.color(fg)
        b = self.color(bg or "bg")
        if mode == "8" and fg in ("dim", "faint"):
            a |= curses.A_DIM
        key = (f if f is not None else -1, b if b is not None else _colors["default_bg"])
        pairs = _colors["pairs"]
        if key not in pairs:
            n = _colors["next"]
            if n >= curses.COLOR_PAIRS:
                return a
            try:
                curses.init_pair(n, *key)
            except curses.error:
                return a
            pairs[key] = n
            _colors["next"] = n + 1
        return a | curses.color_pair(pairs[key])

    def background(self):
        return self.attr("text")

    # -- drawing ---------------------------------------------------------
    def put(self, y, x, text, fg="text", bg=None, bold=False, plain_reverse=False):
        """Draw text at row y, column x (from the margin), clipped to the area."""
        if not (0 <= y < self.h) or x >= self.W or not text:
            return
        if x < 0:
            text, x = text[-x:], 0
        text = text[: self.W - x]
        col = self.L + x
        a = self.attr(fg, bg, bold, plain_reverse)
        last = col + len(text) == self.w and y == self.h - 1
        try:
            if last:                       # the very last cell: curses can't addstr it
                if len(text) > 1:
                    self.scr.addnstr(y, col, text[:-1], len(text) - 1, a)
                self.scr.insstr(y, self.w - 1, text[-1], a)
            else:
                self.scr.addnstr(y, col, text, len(text), a)
        except curses.error:
            pass

    def frame(self, color="border"):
        W, H = self.W, self.h
        if W < 3 or H < 3:
            return
        self.put(0, 0, G["tl"] + G["h"] * (W - 2) + G["tr"], color)
        for y in range(1, H - 1):
            self.put(y, 0, G["v"], color)
            self.put(y, W - 1, G["v"], color)
        self.put(H - 1, 0, G["bl"] + G["h"] * (W - 2) + G["br"], color)

    def header(self, parts, right=None):
        """Title pieces [(text, role, bold)] in the top line, and an optional
        (text, role) at its right end. The left side is cut to make room."""
        room = self.W - 4
        right_text = f" {right[0]} " if right else ""
        left_room = max(0, room - len(right_text) - 1)
        x = 2
        self.put(0, x, " ", "border")
        x += 1
        for text, role, bold in parts:
            if x - 3 + len(text) > left_room:
                text = text[: max(0, left_room - (x - 3) - 1)] + G["more"]
            self.put(0, x, text, role, bold=bold)
            x += len(text)
            if x - 3 >= left_room:
                break
        self.put(0, x, " ", "border")
        if right:
            self.put(0, self.W - 2 - len(right_text), right_text, right[1], bold=True)

    def footer(self, keys):
        keys = keys[: max(0, self.W - 6)]       # tests check nothing is ever cut
        self.put(self.h - 1, 2, f" {keys} ", "dim")

    def note(self):
        """The force-quit warning that fits."""
        for text in FORCE_QUIT_NOTES:
            if len(text) <= self.W - 4:
                return text
        return FORCE_QUIT_NOTES[-1][: max(0, self.W - 4)]

    def meter(self, y, label, frac, role, right):
        self.put(y, 2, label, "dim")
        x0 = 7
        width = max(4, self.W - x0 - len(right) - 4)
        frac = min(1.0, max(0.0, frac))
        style = THEMES[self.theme]["meter"]
        on, half, off = ((G["dots_on"], G["dots_half"], G["dots_off"]) if style == "dots"
                         else (G["bar_on"], G["bar_half"], G["bar_off"]))
        halves = int(frac * width * 2 + 0.5)
        full, extra = divmod(halves, 2)
        self.put(y, x0, on * full, role)
        if extra:
            self.put(y, x0 + full, half, role)
        rest = width - full - extra
        self.put(y, x0 + full + extra, off * rest, "faint")
        self.put(y, x0 + width + 2, right, "dim")

    def pill(self, y, x, text, fg, bg):
        """A short status on a coloured background. Returns the next free x."""
        label = f" {text} "
        self.put(y, x, label, fg, bg, bold=True, plain_reverse=True)
        return x + len(label)


_bg = {}   # window -> background attribute last set (so it only changes when needed)


def begin(scr, theme):
    p = Painter(scr, theme)
    want = p.background()
    if _bg.get(id(scr)) != want:
        try:
            scr.bkgd(" ", want)
        except curses.error:
            pass
        scr.clear()
        _bg[id(scr)] = want
    scr.erase()
    return p


def end(scr):
    cardstar_layout.park(scr)
    scr.refresh()


def forget_background():
    """After another screen drew in the same window."""
    _bg.clear()


# ---- main screen ---------------------------------------------------------
STATE_WORDS = {"CONNECTED": ("linked", "ok"), "CONNECTING": ("connecting", "warn"),
               "RECONNECTING": ("retrying", "warn"), "DISCONNECTING": ("closing", "warn"),
               "FAILED": ("failed", "bad"), "DISCONNECTED": ("offline", "dim"),
               "IDLE": ("offline", "dim")}
TITLES = {"IDLE": "Not connected", "CONNECTING": "Connecting", "RECONNECTING": "Reconnecting",
          "DISCONNECTING": "Hanging up", "DISCONNECTED": "Disconnected", "FAILED": "Failed",
          "CONNECTED": "Standing by"}


def clock(seconds: int) -> str:
    seconds = max(0, int(seconds))
    h, rest = divmod(seconds, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def wrap(text: str, width: int, lines: int):
    """Split text over at most `lines` lines of `width`, word by word."""
    out, line = [], ""
    for word in text.split():
        while len(word) > width:                   # one very long word
            if line:
                out.append(line)
                line = ""
            out.append(word[:width])
            word = word[width:]
        if not line:
            line = word
        elif len(line) + 1 + len(word) <= width:
            line += " " + word
        else:
            out.append(line)
            line = word
    if line:
        out.append(line)
    if len(out) > lines:
        out = out[:lines]
        out[-1] = out[-1][: max(0, width - 1)] + G["more"]
    return out


def keys_main(c, narrow: bool) -> str:
    sep = f" {G['sep']} "
    if c.tx:
        return sep.join(("space stop", "q quit"))
    if c.connected:
        parts = (("spc talk", f"{G['pm']} vol", "d", "q") if narrow
                 else ("space talk", "0-9 cmd", f"{G['pm']} vol", "d", "q"))
    else:
        parts = (("c connect", "s setup", "q") if narrow
                 else ("c connect", "s setup", f"{G['pm']} vol", "q quit"))
    return sep.join(parts)


def draw_main(scr, c) -> None:
    """The main screen for every state: idle, connecting, failed, linked,
    receiving and transmitting."""
    cfg = c.cfg
    p = begin(scr, cfg.get("theme", DEFAULT_THEME))
    W, H, sep = p.W, p.h, f" {G['sep']} "
    now = time.monotonic()
    tx, connected = c.tx, c.connected
    rx = c.rx and not tx

    p.frame("tx" if tx else "border")
    title = [] if p.narrow else [("CardStar", "text", True), ("  ", "text", False)]
    title.append((str(cfg.get("node", "")), "accent", True))
    if connected and c.codec:
        title += [(sep, "dim", False), (c.codec, "dim", False)]
    word, role = ("live", "tx") if tx else STATE_WORDS.get(c.status, ("offline", "dim"))
    p.header(title, (f"{G['dot']} {word}", role))
    p.footer(keys_main(c, p.narrow))

    # Rows between the frame lines: a top block (state), a bottom block
    # (meter, command), and the force-quit note on the last of them.
    inner = W - 4                          # text width inside the frame
    vol = f"vol {c.rx_vol}/5" + ("" if p.narrow else " auto")
    notice = getattr(c, "notice", "")
    top, bottom = [], []
    if tx:
        left = max(0, cardstar_layout_tx_timeout() - int(now - c.tx_since))
        gain = f"{cfg.get('mic_gain', 4.0):g}{G['times']}"
        sub = (f"{clock(now - c.tx_since)}{sep}stop in {clock(left)}" if p.narrow
               else f"{clock(now - c.tx_since)}{sep}auto-stop {clock(left)}{sep}gain {gain}")
        top = [("pill", "TX", "Transmitting"), ("dim", sub)]
        best = min(100, int(c.tx_best * 100 // 32767))
        bottom = [("meter", "mic", c.tx_peak / 32767, "tx", f"pk {best}%")]
    elif connected:
        since = clock(now - c.since) if c.since is not None else "0:00"
        if rx:
            top = [("pill", "RX", "Receiving"), ("dim", f"{since}{sep}{vol}")]
        else:
            top = [("ring", TITLES["CONNECTED"]), ("dim", f"linked {since}{sep}{vol}")]
        level = getattr(c, "rx_peak", 0) / 32767 if rx else 0.0
        bottom = [("meter", "rx", level, "rx", f"{int(level * 100 + 0.5):3d}%"), ("cmd",)]
        if c.dtmf:
            bottom.append(("dim", f"sent {c.dtmf}"))
    else:
        top = [("state", TITLES.get(c.status, c.status.title()))]
        top += [("dim", line) for line in wrap(c.detail or "", inner - 2, 2)]
    detail = notice or (c.detail if connected and c.detail and
                        c.detail != f"Node {cfg.get('node', '')}" else "")
    if detail:
        top.append(("warn", detail))

    rows = H - 3                           # rows 1 .. H-3; H-2 is the note
    while len(top) + len(bottom) > rows and len(bottom) > 1 and bottom[-1][0] == "dim":
        bottom.pop()                       # "sent ..." goes first
    while len(top) + len(bottom) > rows and len(top) > 2:
        top.pop(1 if top[-1][0] == "warn" and len(top) > 2 else -1)
    while len(top) + len(bottom) > rows and bottom:
        bottom.pop()
    gap = rows - len(top) - len(bottom)
    y = 1 + min(2, (gap + 1) // 2)

    sub_x = 4
    for item in top:
        kind = item[0]
        if kind == "pill":
            fg, bg = ("tx_fg", "tx_bg") if item[1] == "TX" else ("rx_fg", "rx_bg")
            x = p.pill(y, 2, f"{G['dot']} {item[1]}", fg, bg)
            p.put(y, x + 1, item[2], "text", bold=True)
            sub_x = x + 1
        elif kind == "ring":
            p.put(y, 2, G["ring"], "dim")
            p.put(y, 4, item[1], "text", bold=True)
        elif kind == "state":
            p.put(y, 2, G["dot"] if c.status != "IDLE" else G["ring"], role)
            p.put(y, 4, item[1], "text", bold=True)
        elif kind == "warn":
            p.put(y, 4, item[1][: inner - 2], "warn")
        else:
            p.put(y, sub_x, item[1][: W - sub_x - 2], "dim")
        y += 1

    y = H - 2 - len(bottom)
    for item in bottom:
        kind = item[0]
        if kind == "meter":
            p.meter(y, item[1], item[2], item[3], item[4])
        elif kind == "cmd":
            p.put(y, 2, "cmd", "dim")
            if c.typed:
                shown = c.typed[-(inner - 18):] if not p.narrow else c.typed[-(inner - 6):]
                p.put(y, 7, shown, "text", bold=True)
                p.put(y, 7 + len(shown), G["cursor"], "accent")
                if not p.narrow:
                    p.put(y, W - 12, "enter send", "dim")
            else:
                p.put(y, 7, "0-9 * # enter" if p.narrow else "0-9 * # then enter", "faint")
        else:
            p.put(y, 2, item[1][:inner], "dim")
        y += 1
    p.put(H - 2, 2, p.note(), "dim")
    end(scr)


def cardstar_layout_tx_timeout() -> int:
    """TX_TIMEOUT lives in cardstar.py; read it without an import cycle."""
    main = sys.modules.get("cardstar") or sys.modules.get("__main__")
    return getattr(main, "TX_TIMEOUT", 120)


# ---- setup screen ----------------------------------------------------------
def keys_setup(editing: bool, narrow: bool) -> str:
    sep = f" {G['sep']} "
    esc = "esc" if narrow else f"esc {'back' if editing else 'quit'}"
    if narrow:
        return sep.join(("ent next", G["updown"], G["leftright"], esc))
    return sep.join(("enter next", G["updown"], f"{G['leftright']} pick", esc))


def draw_setup(scr, theme, rows, at, message, hint, editing) -> None:
    """rows: [(label, shown value, is_choice)] for the visible fields."""
    p = begin(scr, theme)
    W, H = p.W, p.h
    p.frame()
    title = [] if p.narrow else [("CardStar", "text", True), ("  ", "text", False)]
    title.append(("Setup", "accent", True))
    p.header(title, (f"{at + 1}/{len(rows)}", "dim"))
    p.footer(keys_setup(editing, p.narrow))

    note = H >= 10
    room = H - 3 - (1 if note else 0)      # field rows: 1 .. room
    room = max(1, room)
    first = max(0, min(at - room + 1, len(rows) - room))
    label_w = 10
    vx = 3 + label_w + 1
    for i, (label, value, choice) in enumerate(rows[first:first + room], first):
        y = 1 + i - first
        sel = i == at
        if sel:
            p.put(y, 1, " " * (W - 2), "text", "sel_bg")
            p.put(y, 1, G["sel"], "accent", "sel_bg")
        bg = "sel_bg" if sel else None
        p.put(y, 3, f"{label.lower():<{label_w}}"[:label_w], "accent" if sel else "dim", bg, bold=sel)
        space = W - vx - 2
        if choice and sel:
            value = f"{G['left']} {value} {G['right']}"
        if sel and not choice:
            shown = value[-(space - 1):] if space > 1 else ""
            p.put(y, vx, shown, "text", bg, bold=True)
            p.put(y, vx + len(shown), G["cursor"], "accent", bg)
        else:
            p.put(y, vx, value[-space:] if space > 0 else "", "text", bg, bold=sel)
    if first + room < len(rows):
        p.put(room, W - 4, G["more"], "dim")
    if note:
        p.put(H - 3, 2, p.note(), "faint")
    if message:
        p.put(H - 2, 2, message[: W - 4], "warn", bold=True)
    else:
        p.put(H - 2, 2, hint[: W - 4], "dim")
    end(scr)


def draw_secret(scr, theme, secret, message, editing) -> None:
    """The secret in full, wrapped, after the user pressed Left/Right on it."""
    p = begin(scr, theme)
    W, H = p.W, p.h
    p.frame()
    p.header([("Secret shown", "warn", True)], (f"{len(secret)} chars", "dim"))
    p.footer(keys_setup(editing, p.narrow))
    if editing and not secret:
        p.put(1, 2, "(saved secret is never shown)", "dim")
    else:
        text, wide = secret + G["cursor"], max(1, W - 4)
        for row, start in enumerate(range(0, len(text), wide)):
            if 1 + row < H - 2:
                p.put(1 + row, 2, text[start:start + wide], "text", bold=True)
    p.put(H - 2, 2, (message or f"{G['leftright']} hide")[: W - 4],
          "warn" if message else "dim", bold=bool(message))
    end(scr)
