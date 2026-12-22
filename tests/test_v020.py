# CardStar - checks for 0.2.0: old settings unchanged, private-node login, slin16.
# Copyright (C) 2026 TheBeardedHamm
# SPDX-License-Identifier: GPL-2.0-only
"""Run from the project folder:  python3 -m unittest discover -s tests -v

The real CardStar Client calls small IAX2 servers on 127.0.0.1. A fake pacat
(a sine-wave "mic", a speaker that saves what it is given) and a throwaway
settings folder are used. Every address, node, user and secret is made up."""
import array
import asyncio
import json
import math
import os
import shutil
import struct
import sys
import tempfile
import textwrap
import time
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(os.path.dirname(HERE), "src")
sys.path[:0] = [SRC, os.path.join(os.path.dirname(HERE), "vendor")]

import cardstar  # noqa: E402
import cardstar_setup as setup  # noqa: E402
import iax2  # noqa: E402
from iax2.codecs.slin import WIRE  # noqa: E402
from iax2.constants import ControlType  # noqa: E402

USER, SECRET, NODE, MY_NODE = "testuser", "made-up-secret", "12345", "1234"
# Exactly what CardStar 0.1.7 writes (no login / codec / my_node keys).
OLD_017 = {"host": "127.0.0.1", "port": 4569, "username": USER, "secret": SECRET,
           "node": NODE, "caller_id": "", "mic_gain": 4.0, "compact": "auto"}

FAKE_PACAT = r'''#!PYTHON -I
import math, os, struct, sys, time
args = sys.argv[1:]
rate = int(next(a for a in args if a.startswith("--rate="))[7:])
out = os.environ["FAKE_PACAT_DIR"]
with open(os.path.join(out, "args.log"), "a") as f:
    f.write(" ".join(args) + "\n")
if "--record" in args:                      # the "mic": a 600 Hz tone, 20 ms at a time
    n, i = rate // 50, 0
    while True:
        sys.stdout.buffer.write(b"".join(struct.pack("<h", int(6000 * math.sin(
            2 * math.pi * 600 * (i * n + k) / rate))) for k in range(n)))
        sys.stdout.flush()
        i += 1
        time.sleep(0.02)
else:                                       # the "speaker": keep what is played
    with open(os.path.join(out, f"played-{rate}.raw"), "ab") as f:
        while True:
            b = sys.stdin.buffer.read(640)
            if not b:
                break
            f.write(b)
            f.flush()
'''


def tone(rate, ms, i0=0):
    """Speech-like test sound: two tones mixed, as 16-bit samples."""
    n = rate * ms // 1000
    return [int(5000 * math.sin(2 * math.pi * 440 * (i0 + k) / rate)
                + 3000 * math.sin(2 * math.pi * 700 * (i0 + k) / rate)) for k in range(n)]


def pack(samples, little):
    return struct.pack(("<" if little else ">") + "%dh" % len(samples), *samples)


class FakeServer:
    """An IAX2 node. auth: "md5", "plaintext" or None (guest, like a private
    node on an Ampersand hub). send_order: byte order of the slin16 it sends."""

    def __init__(self, formats, auth="md5", send_order="little", offgrid=False):
        self.prefs = [int(f) for f in formats]   # like Ampersand: caller's first choice wins
        self.mask = 0
        for f in formats:
            self.mask |= int(f)
        self.auth, self.send_order, self.offgrid = auth, send_order, offgrid
        self.info = None
        self.format = None
        self.voice = []
        self.controls = []

    async def start(self):
        kw = dict(capability=self.mask, prefs=self.prefs)
        if self.auth is None:
            kw.update(allow_guest=True)
        else:
            methods = iax2.AuthMethod.PLAINTEXT if self.auth == "plaintext" else iax2.AuthMethod.MD5
            kw.update(users={USER: iax2.Credentials(username=USER, secret=SECRET, methods=methods)})
        self.ep = iax2.Endpoint(host="127.0.0.1", port=0, require_calltoken=False, **kw)
        await self.ep.start()
        self.port = self.ep.local_address[1]
        self.task = asyncio.create_task(self.serve())

    async def serve(self):
        async for call in self.ep.incoming():
            self.info = call.info
            prefs = [call.info.format] + list(call.info.codec_prefs or []) + [
                int(iax2.Format.SLIN16), int(iax2.Format.ULAW)]
            fmt = next(int(f) for f in prefs if f & self.mask & call.info.capability)
            await call.answer(format=fmt)
            self.format = call.format             # what was really agreed
            call.on_audio = lambda af: self.voice.append(af.payload)

            async def events(call=call):
                async for ev in call.events():
                    if isinstance(ev, iax2.ControlEvent):
                        self.controls.append(ev.control)
            asyncio.create_task(events())
            await asyncio.sleep(0.4)
            loop = asyncio.get_running_loop()
            t0 = loop.time()
            # offgrid: like amp-hub's cached greeting, the first frame is stamped
            # "now" (off the 20 ms grid) and the rest follow the grid: 43, 60, 80...
            grid0 = (int(call.session._ms_since_offset()) // 20 + 2) * 20
            for i in range(60):                        # 1.2 s of sound, then nothing
                if fmt == int(iax2.Format.SLIN16):
                    payload = pack(tone(16000, 20, i * 320), self.send_order == "little")
                else:
                    payload = call._tx_codec.encode(pack(tone(8000, 20, i * 160), True))
                if self.offgrid:
                    ts = grid0 - 17 if i == 0 else grid0 + 20 * (i - 1)
                    call.session.send(iax2.FrameType.VOICE, fmt, payload, ts=ts,
                                      samples=call._tx_codec.samples(payload))
                else:
                    call.send_audio(payload)
                await asyncio.sleep(max(0.0, t0 + (i + 1) * 0.02 - loop.time()))

    async def close(self):
        self.task.cancel()
        await self.ep.close()


class V020Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp()
        self._saved = setup.CONFIG_DIR, setup.CONFIG_FILE, os.environ.get("PATH")
        setup.CONFIG_DIR = os.path.join(self.dir, "cardstar")
        setup.CONFIG_FILE = os.path.join(setup.CONFIG_DIR, "config")
        bindir = os.path.join(self.dir, "bin")
        os.makedirs(bindir)
        with open(os.path.join(bindir, "pacat"), "w") as f:
            f.write(FAKE_PACAT.replace("PYTHON", sys.executable))
        os.chmod(os.path.join(bindir, "pacat"), 0o755)
        os.environ["PATH"] = bindir + ":" + os.environ.get("PATH", "")
        os.environ["FAKE_PACAT_DIR"] = self.dir
        WIRE["little"] = False

    def tearDown(self):
        setup.CONFIG_DIR, setup.CONFIG_FILE, path = self._saved
        os.environ["PATH"] = path
        WIRE["little"] = False
        shutil.rmtree(self.dir, ignore_errors=True)

    def write(self, data):
        os.makedirs(setup.CONFIG_DIR, mode=0o700, exist_ok=True)
        with open(setup.CONFIG_FILE, "w") as f:
            json.dump(data, f)
        os.chmod(setup.CONFIG_FILE, 0o600)

    def played(self, rate):
        p = os.path.join(self.dir, f"played-{rate}.raw")
        if not os.path.exists(p):
            return array.array("h")
        with open(p, "rb") as f:
            return array.array("h", f.read())

    def pacat_args(self):
        p = os.path.join(self.dir, "args.log")
        if not os.path.exists(p):
            return ""
        with open(p) as f:
            return f.read()

    def call(self, server, cfg, talk=False, listen=2.2):
        """Connect the real Client, optionally talk 0.5 s, and hang up."""
        result = {}

        async def go():
            await server.start()
            cfg["port"] = server.port
            async with iax2.Endpoint(host="127.0.0.1", port=0) as ep:
                c = cardstar.Client(ep, cfg)
                c.start_connect()
                await asyncio.wait_for(c._task, 10)
                result.update(status=c.status, detail=c.detail, codec=c.codec, rate=c.rate)
                if c.connected:
                    await asyncio.sleep(listen)
                    result["little"] = WIRE["little"]
                    if talk:
                        for _ in range(50):
                            if c.mic_live:
                                break
                            await asyncio.sleep(0.05)
                        c.toggle_ptt()
                        await asyncio.sleep(0.5)
                        c.toggle_ptt()
                        await asyncio.sleep(0.3)
                await c.disconnect()
                await asyncio.sleep(0.3)
            await server.close()
        asyncio.run(go())
        return result


class TestOldSettingsUnchanged(V020Base):
    """A settings file from 0.1.x keeps working, and calls exactly as before."""

    def test_old_file_loads_as_secret_and_ulaw(self):
        self.write(OLD_017)
        cfg = setup.load()
        self.assertIsNotNone(cfg)
        self.assertEqual((cfg["login"], cfg["codec"], cfg["slin_byte_order"]),
                         ("secret", "ulaw", "auto"))
        for k in ("host", "username", "secret", "node", "caller_id"):
            self.assertEqual(cfg[k], OLD_017[k])

    def test_old_file_dials_the_same_way(self):
        self.write(OLD_017)
        args = setup.dial_args(setup.load())
        self.assertEqual(args, {"username": USER, "secret": SECRET})
        self.write(dict(OLD_017, caller_id="5551234"))
        self.assertEqual(setup.dial_args(setup.load())["caller_number"], "5551234")

    def test_old_file_call_is_md5_login_ulaw_only(self):
        self.write(OLD_017)
        srv = FakeServer([iax2.Format.ULAW, iax2.Format.SLIN16])   # server could do slin16
        r = self.call(srv, setup.load(), talk=True)
        self.assertEqual(r["status"], "CONNECTED", r)
        self.assertEqual(srv.info.username, USER)
        self.assertEqual(srv.info.capability, int(iax2.Format.ULAW))   # offered ulaw only
        self.assertEqual(srv.format, int(iax2.Format.ULAW))
        self.assertEqual(r["codec"], "ULAW")
        self.assertIn("--rate=8000", self.pacat_args())
        self.assertNotIn("--rate=16000", self.pacat_args())
        self.assertEqual(srv.controls, [ControlType.RADIO_KEY, ControlType.RADIO_UNKEY])
        self.assertTrue(srv.voice and all(len(v) == 160 for v in srv.voice))   # 20 ms ulaw

    def test_plain_text_login_still_refused(self):
        self.write(OLD_017)
        r = self.call(FakeServer([iax2.Format.ULAW], auth="plaintext"), setup.load())
        self.assertEqual(r["status"], "FAILED")
        self.assertIn("plain-text", r["detail"])

    def test_wrong_secret_still_says_login_refused(self):
        self.write(dict(OLD_017, secret="not-the-secret"))
        r = self.call(FakeServer([iax2.Format.ULAW]), setup.load())
        self.assertEqual((r["status"], r["detail"]), ("FAILED", "Login refused - s=setup"))

    def test_saving_keeps_old_values(self):
        self.write(OLD_017)
        setup.save(setup.load())
        with open(setup.CONFIG_FILE) as f:
            data = json.load(f)
        for k in ("host", "username", "secret", "node", "caller_id", "compact"):
            self.assertEqual(data[k], OLD_017[k])
        self.assertEqual((data["login"], data["codec"]), ("secret", "ulaw"))

    def test_bad_new_values_are_refused(self):
        for bad in (dict(login="sideways"), dict(codec="opus"), dict(login="private", my_node="")):
            with self.subTest(bad=bad):
                self.write(dict(OLD_017, **bad))
                self.assertIsNone(setup.load())


class TestPrivateNode(V020Base):
    PRIVATE = dict(OLD_017, login="private", my_node=MY_NODE, username="", secret="")

    def test_private_node_calls_as_its_number_with_no_secret(self):
        self.write(self.PRIVATE)
        srv = FakeServer([iax2.Format.ULAW], auth=None)
        r = self.call(srv, setup.load())
        self.assertEqual(r["status"], "CONNECTED", r)
        self.assertEqual((srv.info.username, srv.info.calling_number, srv.info.called_number),
                         ("radio", MY_NODE, NODE))

    def test_private_node_needs_no_username_or_secret_in_file(self):
        self.write({k: v for k, v in self.PRIVATE.items() if k not in ("username", "secret")})
        self.assertIsNotNone(setup.load())

    def test_hub_asking_for_a_password_is_explained(self):
        self.write(self.PRIVATE)
        r = self.call(FakeServer([iax2.Format.ULAW], auth="md5"), setup.load())
        self.assertEqual(r["status"], "FAILED")
        self.assertIn("private node", r["detail"])

    def test_title_shows_the_private_node(self):
        self.assertEqual(cardstar.who(dict(self.PRIVATE)), f"node {MY_NODE}")


class TestSlin16(V020Base):
    AMPERSAND = dict(OLD_017, login="private", my_node=MY_NODE, codec="slin16")
    ASTERISK = dict(OLD_017, codec="slin16")

    def check_tone(self, samples, rate):
        """The played sound is the 440+700 Hz mix, not byte-swapped noise."""
        a = [s for s in samples if s]
        self.assertGreater(len(a), rate // 2, "too little sound played")
        mid = a[len(a) // 4: len(a) // 4 + 1600]
        self.assertLess(cardstar.ByteOrderGuess.roughness(mid), 0.6)

    def test_ampersand_slin16_little_endian(self):
        self.write(self.AMPERSAND)
        srv = FakeServer([iax2.Format.SLIN16, iax2.Format.ULAW], auth=None, send_order="little")
        r = self.call(srv, setup.load(), talk=True)
        self.assertEqual((r["codec"], r["rate"]), ("SLIN16", 16000))
        self.assertEqual(srv.info.capability, int(iax2.Format.SLIN16) | int(iax2.Format.ULAW))
        self.assertEqual(srv.info.format, int(iax2.Format.SLIN16))          # asked for slin16 first
        self.assertIn("--rate=16000", self.pacat_args())
        self.assertTrue(r["little"])
        self.check_tone(self.played(16000), 16000)
        # our mic went out in the same (little-endian) order, 20 ms = 640 bytes
        self.assertTrue(srv.voice and all(len(v) == 640 for v in srv.voice))
        mic = array.array("h", b"".join(srv.voice))
        if sys.byteorder != "little":
            mic.byteswap()
        self.assertLess(cardstar.ByteOrderGuess.roughness(mic[:3200]), 0.6)

    def test_asterisk_slin16_big_endian_is_detected(self):
        self.write(self.ASTERISK)
        srv = FakeServer([iax2.Format.SLIN16, iax2.Format.ULAW], auth="md5", send_order="big")
        r = self.call(srv, setup.load(), talk=True)
        self.assertEqual(r["codec"], "SLIN16")
        self.assertFalse(r["little"])
        self.check_tone(self.played(16000), 16000)
        mic = array.array("h", b"".join(srv.voice))
        if sys.byteorder == "little":
            mic.byteswap()
        self.assertLess(cardstar.ByteOrderGuess.roughness(mic[:3200]), 0.6)

    def test_wrong_first_guess_is_corrected_without_noise(self):
        # A secret login guesses big-endian; this server is an Ampersand hub.
        self.write(self.ASTERISK)
        srv = FakeServer([iax2.Format.SLIN16, iax2.Format.ULAW], auth="md5", send_order="little")
        r = self.call(srv, setup.load())
        self.assertTrue(r["little"])
        played = self.played(16000)
        self.check_tone(played, 16000)
        # Read the wrong way round, every 20 ms would be harsh noise. Played sound
        # (after CardStar's volume boost) must be smooth all the way through.
        for i in range(0, len(played) - 320, 320):
            chunk = played[i:i + 320]
            if any(chunk):
                self.assertLess(cardstar.ByteOrderGuess.roughness(chunk), 0.6,
                                f"noise from the wrong byte order reached the speaker at {i}")

    def test_fixed_byte_order_setting_is_obeyed(self):
        self.write(dict(self.ASTERISK, slin_byte_order="little"))
        srv = FakeServer([iax2.Format.SLIN16, iax2.Format.ULAW], auth="md5", send_order="little")
        r = self.call(srv, setup.load())
        self.assertTrue(r["little"])
        self.check_tone(self.played(16000), 16000)

    def test_server_without_slin16_falls_back_to_ulaw(self):
        self.write(self.AMPERSAND)
        srv = FakeServer([iax2.Format.ULAW], auth=None)
        r = self.call(srv, setup.load())
        self.assertEqual((r["codec"], r["rate"]), ("ULAW", 8000))
        self.assertIn("--rate=8000", self.pacat_args())

    def test_idle_after_sound_is_exact_silence(self):
        for cfg, order in ((self.AMPERSAND, "little"), (OLD_017, "little")):
            with self.subTest(codec=cfg.get("codec", "ulaw")):
                for f in os.listdir(self.dir):
                    if f.startswith("played-"):
                        os.unlink(os.path.join(self.dir, f))
                self.write(cfg)
                auth = None if cfg.get("login") == "private" else "md5"
                srv = FakeServer([iax2.Format.SLIN16, iax2.Format.ULAW] if cfg.get("codec")
                                 else [iax2.Format.ULAW], auth=auth, send_order=order)
                self.call(srv, setup.load(), listen=3.0)
                rate = 16000 if cfg.get("codec") else 8000
                played = self.played(rate)
                tail = played[-rate // 2:]                       # the last 0.5 s, hub silent
                self.assertTrue(len(tail) and not any(tail), "idle was not exact silence")


class TestOffGridGreeting(V020Base):
    """0.2.1: an Ampersand hub's cached greeting starts off the 20 ms grid.
    0.2.0 played the first frame and silently dropped everything after it."""

    def heard_seconds(self, rate):
        played = self.played(rate)
        loud = [i for i, s in enumerate(played) if abs(s) > 1000]
        return (loud[-1] - loud[0]) / rate if loud else 0.0

    def test_old_settings_ulaw(self):
        self.write(OLD_017)
        r = self.call(FakeServer([iax2.Format.ULAW], offgrid=True), setup.load())
        self.assertEqual(r["codec"], "ULAW")
        self.assertGreater(self.heard_seconds(8000), 1.0)

    def test_private_node_slin16(self):
        self.write(TestSlin16.AMPERSAND)
        r = self.call(FakeServer([iax2.Format.SLIN16, iax2.Format.ULAW], auth=None, offgrid=True),
                      setup.load())
        self.assertEqual(r["codec"], "SLIN16")
        self.assertGreater(self.heard_seconds(16000), 1.0)
        self.check_tone_smooth(self.played(16000))

    def check_tone_smooth(self, played):
        for i in range(0, len(played) - 320, 320):
            chunk = played[i:i + 320]
            if any(chunk):
                self.assertLess(cardstar.ByteOrderGuess.roughness(chunk), 0.6)


class TestByteOrderGuess(unittest.TestCase):
    def test_silence_decides_nothing(self):
        g = cardstar.ByteOrderGuess()
        for _ in range(100):
            self.assertIsNone(g.feed(bytes(640)))

    def test_decides_each_way(self):
        for little in (True, False):
            g = cardstar.ByteOrderGuess()
            got = None
            for i in range(20):
                got = g.feed(pack(tone(16000, 20, i * 320), little))
            self.assertIs(got, little)


class TestHonestDisplay(unittest.TestCase):
    def test_your_link_codec(self):
        # 0.3.0: the codec of your own link is in the header, after the node.
        sys.path.insert(0, HERE)
        from test_compact import FakeWin, client
        import cardstar_ui
        for codec in ("ULAW", "SLIN16"):
            win = FakeWin()
            cardstar.draw(win, client(status="CONNECTED", connected=True,
                                      since=time.monotonic(), codec=codec))
            self.assertIn(f"12345 {cardstar_ui.G['sep']} {codec}", win.lines()[0])


if __name__ == "__main__":
    unittest.main()
