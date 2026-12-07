# CardStar - how much CPU the audio work takes at 8 and 16 kHz.
# Copyright (C) 2026 TheBeardedHamm
# SPDX-License-Identifier: GPL-2.0-only
"""Run on the device:  python3 tests/bench_16k.py
or, with CardStar installed:  python3 bench_16k.py /usr/share/APPLaunch/apps/cardstar

Times CardStar's own per-frame audio work (decode, volume, mic gain, encode)
for 20 ms frames, and checks that pacat will open 16 kHz playback and
recording for a moment. Reads no settings, makes no network connection."""
import array
import math
import os
import subprocess
import sys
import time

here = os.path.dirname(os.path.abspath(__file__))
app = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(here), "src")
vendor = os.path.join(app, "vendor")
if not os.path.isdir(vendor):
    vendor = os.path.join(os.path.dirname(app), "vendor")
sys.path[:0] = [app, vendor]

import cardstar  # noqa: E402
from iax2.codecs import get_codec  # noqa: E402
from iax2.formats import Format  # noqa: E402

FRAMES = 500


def frame(rate):
    n = rate // 50
    return array.array("h", (int(6000 * math.sin(2 * math.pi * 440 * k / rate))
                             for k in range(n))).tobytes()


def bench(rate, fmt):
    codec = get_codec(int(fmt))
    pcm = frame(rate)
    wire = codec.encode(pcm)
    ag = cardstar.AutoGain()
    t = time.perf_counter()
    for _ in range(FRAMES):                       # receive side
        p = codec.decode(wire)
        p = ag.process(p, 12000)
        cardstar.boost(p, 1.5)
    rx = (time.perf_counter() - t) / FRAMES
    t = time.perf_counter()
    for _ in range(FRAMES):                       # transmit side
        codec.encode(cardstar.mic_boost(pcm, 6.0))
    tx = (time.perf_counter() - t) / FRAMES
    guess = 0.0
    if rate == 16000:                             # only the first second of a slin16 call
        g = cardstar.ByteOrderGuess()
        t = time.perf_counter()
        for _ in range(50):
            g.feed(wire)
            g.decided = None
        guess = (time.perf_counter() - t) / 50
    return rx, tx, guess


def pacat_ok(rate):
    ok = []
    for mode in ("--playback", "--record"):
        cmd = ["pacat", mode, "--raw", "--format=s16le", f"--rate={rate}", "--channels=1"]
        try:
            p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                 stderr=subprocess.PIPE)
        except FileNotFoundError:
            return "pacat not found"
        if mode == "--playback":
            p.stdin.write(bytes(rate // 5))        # 0.1 s of silence
            p.stdin.flush()
        time.sleep(0.6)
        alive = p.poll() is None
        p.kill()
        err = p.stderr.read().decode(errors="replace").strip()
        ok.append(f"{mode[2:]} {'OK' if alive else 'FAILED ' + err[:80]}")
    return ", ".join(ok)


for rate, fmt in ((8000, Format.ULAW), (16000, Format.SLIN16)):
    rx, tx, guess = bench(rate, fmt)
    load = (rx + tx) / 0.020 * 100
    print(f"{rate // 1000:>2} kHz: receive {rx * 1e6:6.0f} us/frame, send {tx * 1e6:6.0f} us/frame"
          f" -> {load:4.1f}% of one core while talking and listening")
    if guess:
        print(f"        byte-order check {guess * 1e6:.0f} us/frame, first ~0.2-1 s of sound only"
              f" ({guess / 0.020 * 100:.1f}% while it runs)")
    print(f"        pacat at {rate} Hz: {pacat_ok(rate)}")
