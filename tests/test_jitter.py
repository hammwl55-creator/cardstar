# CardStar - the jitter buffer with an off-grid first frame (2026-12-07 regression).
# Copyright (C) 2026 TheBeardedHamm
# SPDX-License-Identifier: GPL-2.0-only
"""Run from the project folder:  python3 -m unittest discover -s tests -v

amp-hub sends a cached TTS greeting the moment it answers: the first voice
frame is stamped "now" (e.g. 43 ms), the rest follow its 20 ms grid (60, 80...).
The buffer used to anchor on 43 and discard every later frame as late."""
import os
import sys
import types
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "vendor"))

from iax2.jitterbuffer import JitterBuffer  # noqa: E402


def run(stream, step=5, tail=1000, min_delay=200, max_delay=500):
    """stream: [(arrival_ms, timestamp)]. Returns (played timestamps, stats)."""
    jb = JitterBuffer(20, min_delay, max_delay)
    played, i = [], 0
    for now in range(0, stream[-1][0] + tail, step):
        while i < len(stream) and stream[i][0] <= now:
            jb.put(types.SimpleNamespace(timestamp=stream[i][1]), stream[i][0])
            i += 1
        played += [f.timestamp for f in jb.get(now) if f is not None]
    return played, jb.stats


def steady(first_ts, n, t0=100):
    return [(t0 + 20 * k, first_ts + 20 * k) for k in range(n)]


def fixture(name):
    with open(os.path.join(HERE, "fixtures", name)) as f:
        return [tuple(map(int, l.split("\t"))) for l in f if l.strip() and not l.startswith("#")]


class TestOffGridStart(unittest.TestCase):
    def test_first_frame_off_grid(self):            # 43, 60, 80, ...
        stream = [(80, 43)] + steady(60, 100, t0=100)
        played, st = run(stream)
        self.assertEqual(played, [ts for _, ts in stream])
        self.assertEqual(st.late, 0)
        self.assertEqual(st.realigned, 1)

    def test_two_off_grid_frames(self):             # 62, 63, 80, ...
        stream = [(82, 62), (103, 63)] + steady(80, 100, t0=122)
        played, st = run(stream)
        self.assertEqual(played, [ts for _, ts in stream])
        self.assertEqual(st.late, 0)

    def test_off_grid_after_a_pause(self):          # a later burst starting off-grid
        stream = steady(0, 50) + [(3000, 2903)] + steady(2920, 50, t0=3020)
        played, st = run(stream)
        self.assertEqual(played, [ts for _, ts in stream])
        self.assertEqual(st.late, 0)

    def test_captured_hub_greetings_play_in_full(self):
        for name in ("hub-greeting-offgrid-1.tsv", "hub-greeting-offgrid-2.tsv"):
            with self.subTest(fixture=name):
                stream = fixture(name)
                self.assertNotEqual(stream[0][1] % 20, 0)        # really off-grid
                played, st = run(stream)
                self.assertEqual(len(played), len(stream))
                self.assertEqual(st.late, 0)


class TestUnchanged(unittest.TestCase):
    def test_steady_stream_unchanged(self):
        stream = steady(0, 200)
        played, st = run(stream)
        self.assertEqual(played, [ts for _, ts in stream])
        self.assertEqual((st.late, st.lost, st.realigned), (0, st.lost, 0))

    def test_really_late_frame_still_dropped(self):
        # frame 100 is held back 600 ms: its turn has long passed when it arrives
        stream = [(a, ts) for a, ts in steady(0, 60) if ts != 100] + [(800, 100)]
        stream.sort()
        played, st = run(stream)
        self.assertNotIn(100, played)
        self.assertEqual(st.late, 1)
        self.assertEqual(played, [ts for _, ts in steady(0, 60) if ts != 100])

    def test_duplicate_still_dropped(self):
        stream = steady(0, 20)
        stream.insert(5, stream[4])
        played, st = run(stream)
        self.assertEqual(played, [ts for _, ts in steady(0, 20)])
        self.assertEqual(st.duplicates, 1)

    def test_reordered_frames_still_play_in_order(self):
        stream = steady(0, 40)
        stream[10], stream[11] = (stream[10][0], stream[11][1]), (stream[11][0], stream[10][1])
        played, st = run(stream)
        self.assertEqual(played, [ts for _, ts in steady(0, 40)])
        self.assertEqual(st.late, 0)


if __name__ == "__main__":
    unittest.main()
