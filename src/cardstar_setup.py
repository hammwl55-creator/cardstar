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
import cardstar_ui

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
    ("theme", "Theme", "Left/Right: neon or minimal", 7),
]
# Settings picked with Left/Right. The first choice is the default, and is
# what a settings file from CardStar 0.1.x (without these keys) gets.
CHOICES = {
    "login": ["secret", "private"],     # private = Ampersand "private put" node, no secret
    "codec": ["ulaw", "slin16"],        # slin16 is offered first, ulaw kept as fallback
    "theme": ["neon", "minimal"],       # 0.3.0 looks; files from before 0.3.0 get neon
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
        if cfg["theme"] not in CHOICES["theme"]:   # a look is never worth losing settings
            cfg["theme"] = CHOICES["theme"][0]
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
        cfg["screen"] = screen_value(data.get("screen", "auto"))
        return cfg
    except (OSError, ValueError, AttributeError):
        return None


def screen_value(value) -> str:
    """The settings file's "screen": "auto", or a size such as "53x12"."""
    return value.strip().lower() if cardstar_layout.parse_size(value) else "auto"


def read_setting(name: str, default):
    """One setting straight from the file, even when the rest of the file is
    missing or incomplete (as on the first-run screen)."""
    try:
        with open(CONFIG_FILE, encoding="utf-8") as f:
            data = json.load(f)
        value = data.get(name, default)
    except (OSError, ValueError, AttributeError):
        return default
    if name == "screen":
        return screen_value(value)
    if name == "compact":
        return cardstar_layout.config_value(value)
    return value


def read_compact():
    """Just the "compact" setting ("auto", True or False)."""
    return read_setting("compact", "auto")


def save(cfg: dict) -> None:
    make_private()
    if "compact" not in cfg:               # never drop the setting
        cfg = dict(cfg, compact=read_compact())
    if "screen" not in cfg:                # file-only setting: keep it too
        cfg = dict(cfg, screen=read_setting("screen", "auto"))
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
    """The key help on the setup screen (Esc leaves the app on first run,
    goes back to the main screen when changing settings)."""
    return cardstar_ui.keys_setup(editing, narrow=False)


def _draw(scr, values, at, message, editing, reveal) -> None:
    fields = visible(values)
    theme = values.get("theme", CHOICES["theme"][0])
    name, _label, hint, _longest = fields[at]
    if name == "secret":
        value = values["secret"]
        if reveal:                          # the whole secret, wrapped
            cardstar_ui.draw_secret(scr, theme, value, message, editing)
            return
        lr = cardstar_ui.G["leftright"]
        if editing and not value:
            hint = f"Blank keeps it. {lr} = show"
        else:
            hint = f"{len(value)} characters. {lr} = show"
    rows = []
    for name, label, _hint, _max in fields:
        value = values.get(name, CHOICES[name][0] if name in CHOICES else "")
        if name == "secret":
            value = cardstar_ui.G["mask"] * len(value)
            if editing and not value:
                value = "(unchanged)" if fields[at][0] != "secret" else ""
        rows.append((label, value, name in CHOICES))
    cardstar_ui.draw_setup(scr, theme, rows, at, message, hint, editing)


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
    cardstar_ui.forget_background()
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
            if name == "theme":
                cardstar_ui.forget_background()   # repaint in the new look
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
            cfg["screen"] = (old.get("screen", "auto") if old else read_setting("screen", "auto"))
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
