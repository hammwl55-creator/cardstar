# CardStar - settings file and setup screen.
# Copyright (C) 2026 TheBeardedHamm
# SPDX-License-Identifier: GPL-2.0-only
"""Settings live in ~/.config/cardstar/config (folder 700, file 600).
Nothing here prints or logs any setting."""
import asyncio
import curses
import json
import os
import re
import tempfile

import cardstar_layout

CONFIG_DIR = os.path.expanduser("~/.config/cardstar")
CONFIG_FILE = os.path.join(CONFIG_DIR, "config")
DEFAULT_PORT = 4569   # the standard IAX2 port; used if the port is left blank
# Software microphone gain (a multiplier on what the mic records).
DEFAULT_MIC_GAIN = 4.0
MIN_MIC_GAIN, MAX_MIC_GAIN = 1.0, 10.0

# name, label, hint, longest allowed
FIELDS = [
    ("host", "Server", "Name or IP address of your server", 253),
    ("port", "Port", "Blank = 4569", 5),
    ("login", "Login", "Left/Right: secret or private node", 7),
    ("username", "Username", "Your IAX2 login name", 64),
    ("secret", "Secret", "Saved as plain text in a private file", 128),
    ("my_node", "My node", "Your private node number on the hub", 20),
    ("node", "Node", "Node number to connect to", 20),
    ("caller_id", "Caller ID", "Optional - may be left blank", 64),
    ("codec", "Audio", "Left/Right: ulaw, or slin16 (16 kHz)", 6),
    ("mic_gain", "Mic gain", "1 to 10, blank = 4 (normal)", 4),
]
# Settings picked with Left/Right. The first choice is the default, and is
# what a settings file from CardStar 0.1.x (without these keys) gets.
CHOICES = {
    "login": ["secret", "private"],     # private = Ampersand "private put" node, no secret
    "codec": ["ulaw", "slin16"],        # slin16 is offered first, ulaw kept as fallback
}
BYTE_ORDERS = ["auto", "little", "big"]  # slin16 wire order; file-only setting
# The IAX2 user name a private node calls in with (as in "private put ... radio@...").
PRIVATE_USERNAME = "radio"


def visible(values) -> list:
    """The fields that apply to the chosen login mode."""
    private = values.get("login") == "private"
    hide = {"username", "secret", "caller_id"} if private else {"my_node"}
    return [f for f in FIELDS if f[0] not in hide]
FORCE_QUIT_NOTE = "Esc/Home held 5s kills; TX may linger"
SHOW_HIDE_KEYS = (curses.KEY_LEFT, curses.KEY_RIGHT, "\t")   # on the secret field


def check(name: str, value: str) -> str:
    """Return a short complaint about a value, or "" if it is fine."""
    if name in CHOICES:
        if value not in CHOICES[name]:
            return f"{name} must be one of: {', '.join(CHOICES[name])}"
    elif name == "my_node":
        if not (value.isascii() and value.isdigit()):
            return "My node is needed (digits only)"
    elif name == "host":
        if not value or any(c.isspace() for c in value):
            return "Server is needed (no spaces)"
    elif name == "port":
        if value and not (value.isascii() and value.isdigit() and 0 < int(value) < 65536):
            return "Port must be 1-65535"
    elif name == "username":
        if not value.strip():
            return "Username is needed"
    elif name == "secret":
        if not value:
            return "Secret is needed"
    elif name == "node":
        if not (value.isascii() and value.isdigit()):
            return "Node number is needed (digits only)"
    elif name == "mic_gain":
        if value and not (re.fullmatch(r"[0-9]+(\.[0-9]*)?", value)
                          and MIN_MIC_GAIN <= float(value) <= MAX_MIC_GAIN):
            return "Mic gain must be 1 to 10"
    return ""


def clamp_gain(value) -> float:
    """A usable gain from whatever is in the file (missing = the default)."""
    try:
        gain = float(value)
    except (TypeError, ValueError):
        return DEFAULT_MIC_GAIN
    if gain != gain:                       # "nan"
        return DEFAULT_MIC_GAIN
    return min(MAX_MIC_GAIN, max(MIN_MIC_GAIN, gain))


def make_private() -> None:
    os.makedirs(CONFIG_DIR, mode=0o700, exist_ok=True)
    os.chmod(CONFIG_DIR, 0o700)


def load():
    """The saved settings, or None if there are none or they are damaged."""
    try:
        make_private()
        os.chmod(CONFIG_FILE, 0o600)
        with open(CONFIG_FILE, encoding="utf-8") as f:
            data = json.load(f)
        cfg = {name: data.get(name, "") for name, *_ in FIELDS}
        for name, options in CHOICES.items():   # 0.1.x files: today's behaviour
            if name not in data:
                cfg[name] = options[0]
        cfg["port"] = str(cfg["port"])
        gain = clamp_gain(data.get("mic_gain"))
        cfg["mic_gain"] = ""               # checked separately, just above
        if not all(isinstance(v, str) for v in cfg.values()):
            return None
        if any(check(name, cfg[name]) for name, *_ in visible(cfg)):
            return None
        cfg["port"] = int(cfg["port"] or DEFAULT_PORT)
        cfg["mic_gain"] = gain
        cfg["compact"] = cardstar_layout.config_value(data.get("compact", "auto"))
        order = data.get("slin_byte_order", "auto")
        cfg["slin_byte_order"] = order if order in BYTE_ORDERS else "auto"
        return cfg
    except (OSError, ValueError, AttributeError):
        return None


def read_compact():
    """Just the "compact" setting ("auto", True or False), even when the rest
    of the file is missing or incomplete (as on the first-run screen)."""
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            data = json.load(f)
        return cardstar_layout.config_value(data.get("compact", "auto"))
    except (OSError, ValueError, AttributeError):
        return "auto"


def save(cfg: dict) -> None:
    make_private()
    if "compact" not in cfg:               # never drop the setting
        cfg = dict(cfg, compact=read_compact())
    fd, tmp = tempfile.mkstemp(dir=CONFIG_DIR, prefix=".config-")  # mode 600
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(cfg, f, indent=2)
            f.write("\n")
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, CONFIG_FILE)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


def footer_keys(editing: bool) -> str:
    # First run: Esc leaves the app. Editing: Esc goes back to the main screen.
    return f"Enter=next Up/Down=move Esc={'back' if editing else 'quit'}"


def _draw(scr, values, at, message, editing, reveal) -> None:
    fields = visible(values)
    scr.erase()
    h, w = scr.getmaxyx()

    def put(y, x, text, attr=0):
        if 0 <= y < h:
            try:
                scr.addnstr(y, x, text, max(0, w - x - 1), attr)
            except curses.error:
                pass

    name, _label, hint, _longest = fields[at]
    if name == "secret":
        value = values["secret"]
        count = f"{len(value)} characters"
        if reveal:                          # the whole secret, wrapped
            put(0, 0, f"Secret shown - {count}", curses.A_BOLD)
            if editing and not value:
                put(1, 0, "(saved secret is never shown)")
            else:
                text, wide = value + "_", max(1, w - 1)
                for row, start in enumerate(range(0, len(text), wide)):
                    if 1 + row < h - 2:
                        put(1 + row, 0, text[start:start + wide])
            put(h - 2, 0, message or "Left/Right = hide", curses.A_BOLD if message else 0)
            put(h - 1, 0, footer_keys(editing), curses.A_DIM)
            cardstar_layout.park(scr)
            scr.refresh()
            return
        if editing and not value:
            hint = "Blank keeps it. Left/Right = show"
        else:
            hint = f"{count}. Left/Right = show"

    footer = []
    if h >= 9:
        footer.append((message or hint, curses.A_BOLD if message else 0))
    footer.append((message if message and h < 9
                   else cardstar_layout.force_quit_note(FORCE_QUIT_NOTE), 0))
    footer.append((footer_keys(editing), curses.A_DIM))
    rows = max(1, h - len(footer))          # fields visible; scrolls if short
    first = max(0, min(at - rows + 1, len(fields) - rows))

    y = 0
    if rows > len(fields):
        put(y, 0, "CardStar setup", curses.A_BOLD)
        y += 1
    room = max(1, w - 14)
    for i, (name, label, _hint, _max) in enumerate(fields[first:first + rows], first):
        value = values.get(name, CHOICES[name][0] if name in CHOICES else "")
        if name in CHOICES:
            shown = f"< {value} >" if i == at else value
            put(y, 0, f"{label:<10}: ", curses.A_BOLD if i == at else 0)
            put(y, 12, shown[-room:])
            y += 1
            continue
        if name == "secret":
            shown = "*" * len(value)
            if editing and not value:
                shown = "(unchanged)"
        else:
            shown = value
        if i == at:
            shown = (shown if shown != "(unchanged)" else "")[-(room - 1):] + "_"
        put(y, 0, f"{label:<10}: ", curses.A_BOLD if i == at else 0)
        put(y, 12, shown[-room:])
        y += 1
    for text, attr in footer:
        put(y, 0, text, attr)
        y += 1
    cardstar_layout.park(scr)
    scr.refresh()


async def setup_screen(scr, old, stop):
    """Ask for the settings. Returns the saved settings, or None if cancelled.
    `old` is None on first run (every field starts empty)."""
    values = {name: "" for name, *_ in FIELDS}
    for name, options in CHOICES.items():
        values[name] = options[0]
    if old:
        for name in values:
            if name != "secret":        # the secret is never put back on screen
                values[name] = str(old.get(name, values[name]))
        values["mic_gain"] = f"{clamp_gain(old.get('mic_gain')):g}"[:4]
    at, message, reveal = 0, "", False
    scr.nodelay(True)
    scr.bkgd(" ", 0)
    scr.clear()
    while not stop.is_set():
        fields = visible(values)
        at = min(at, len(fields) - 1)
        reveal = reveal and fields[at][0] == "secret"   # hide on leaving it
        _draw(scr, values, at, message, bool(old), reveal)
        try:
            key = scr.get_wch()
        except curses.error:           # nothing typed
            await asyncio.sleep(0.03)
            continue
        name, _label, _hint, longest = fields[at]
        if key == "\x1b":
            return None
        if name in CHOICES and key in (curses.KEY_LEFT, curses.KEY_RIGHT):
            opts = CHOICES[name]
            step = 1 if key == curses.KEY_RIGHT else -1
            values[name] = opts[(opts.index(values[name]) + step) % len(opts)]
            message = ""
            scr.clear()
            continue
        if name == "secret" and key in SHOW_HIDE_KEYS:
            reveal = not reveal
            scr.clear()
            continue
        if key in ("\n", "\r", curses.KEY_ENTER):
            message = ""
            if at < len(fields) - 1:
                at += 1
                continue
            cfg = dict(values)
            cfg["secret"] = cfg["secret"].strip()   # stray spaces from pasting
            if old and not cfg["secret"]:
                cfg["secret"] = old.get("secret", "")
            bad = [(i, check(f[0], cfg[f[0]])) for i, f in enumerate(fields)]
            bad = [(i, why) for i, why in bad if why]
            if bad:
                at, message = bad[0]
                continue
            cfg["port"] = int(cfg["port"] or DEFAULT_PORT)
            cfg["mic_gain"] = clamp_gain(cfg["mic_gain"] or DEFAULT_MIC_GAIN)
            cfg["compact"] = old.get("compact", "auto") if old else read_compact()
            cfg["slin_byte_order"] = old.get("slin_byte_order", "auto") if old else "auto"
            try:
                save(cfg)
            except OSError:
                message = "Could not save the settings file"
                continue
            return cfg
        if key == curses.KEY_UP:
            at, message = max(0, at - 1), ""
        elif key in (curses.KEY_DOWN, "\t"):
            at, message = min(len(fields) - 1, at + 1), ""
        elif key in ("\x7f", "\b", curses.KEY_BACKSPACE):
            if name not in CHOICES:
                values[name] = values[name][:-1]
        elif name in CHOICES:
            continue                       # chosen with Left/Right, not typed
        elif isinstance(key, str) and key.isprintable() and len(values[name]) < longest:
            values[name] += key
            message = ""
    return None


def caller_args(caller_id: str) -> dict:
    """Digits are sent as a caller number, anything else as a caller name."""
    caller_id = caller_id.strip()
    if not caller_id:
        return {}
    if re.fullmatch(r"[0-9+*#]+", caller_id):
        return {"caller_number": caller_id}
    return {"caller_name": caller_id}


def dial_args(cfg: dict) -> dict:
    """Who we say we are when we call: an IAX2 login (user + secret), or a
    private node (its number, no secret) on an Ampersand hub."""
    if cfg.get("login") == "private":
        return {"username": PRIVATE_USERNAME, "caller_number": cfg["my_node"]}
    return {"username": cfg["username"], "secret": cfg["secret"],
            **caller_args(cfg["caller_id"])}
