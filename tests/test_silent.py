import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

from app.settings import Laughter
from app.silent import RATE, FPS, SECONDS, HEIGHT, WIDTH, silent_windows, visual_turns, sample_frames


class SilentTests(unittest.TestCase):
    def setUp(self):
        self.tracks = {r: dict(origin_seconds="60", samples=RATE*26, status="no_speech",
                               vad=[], segments=[], unrecognized=[]) for r in ("microphone", "discord")}
        self.frames = np.zeros((SECONDS*FPS, HEIGHT, WIDTH), dtype=np.uint8)

    def windows(self, *events):
        return silent_windows(self.tracks, list(events), Laughter())

    def test_coverage_and_edges(self):
        self.assertEqual(self.windows(), [61, 69, 77])
        self.tracks["discord"].update(status="speech", vad=[dict(start=RATE*4, end=RATE*8)])
        self.assertEqual(self.windows(), [69, 77])
        self.tracks["microphone"]["unrecognized"] = [dict(start=70, end=73)]
        self.assertEqual(self.windows(), [74])

    def test_weak_laugh_blocks_whole_event(self):
        e = dict(role="discord", category="laughter", start=68, end=72, score=.05)
        self.assertEqual(self.windows(e), [73])
        self.assertEqual(self.windows(dict(e, role="game")), [61, 69, 77])
        self.assertEqual(self.windows(dict(e, score=.04)), [61, 69, 77])

    def test_missing_or_desynced(self):
        for data in [dict(status="missing"), dict(origin_seconds="61"),
                     dict(samples=0), dict(vad=[dict(start=-2, end=8)])]:
            with self.subTest(data=data), self.assertRaises(ValueError):
                old = self.tracks["discord"]
                self.tracks["discord"] = dict(old, **data)
                try:
                    self.windows()
                finally:
                    self.tracks["discord"] = old

    def test_idle_menu_and_hard_cut(self):
        self.frames[:, :8] = 205
        self.frames[10:] = 130
        self.assertEqual(visual_turns(self.frames, 5), [])

    def test_motion_to_stop(self):
        self.frames[:14:2] = 120
        events = visual_turns(self.frames, 100)
        self.assertIn("stop", [x["kind"] for x in events])
        self.assertTrue(all(100 <= x["peak"] < 108 for x in events))
        self.assertTrue(all(b["peak"]-a["peak"] >= 2 for a,b in zip(events, events[1:])))

    def test_reverse_translation(self):
        image = np.random.default_rng(3).integers(0, 256, (HEIGHT, WIDTH), dtype=np.uint8)
        for i in range(len(self.frames)):
            self.frames[i] = np.roll(image, 6*abs(i-15), axis=1)
        self.assertIn("reverse", [x["kind"] for x in visual_turns(self.frames, 0)])

    def test_short_read_and_shape(self):
        with patch("app.silent.subprocess.run") as run:
            run.return_value.stdout = b""
            with self.assertRaises(ValueError):
                sample_frames(Path("test.mp4"), 0)
        with self.assertRaises(ValueError):
            visual_turns(self.frames[:-1], 0)

    def test_sampling_is_spaced_and_ignores_voices(self):
        from app.silent import activity_sample
        peaks = [dict(peak=t, role="game") for t in (2, 10, 12, 56, 60)]
        peaks.append(dict(peak=100, role="discord"))
        self.assertEqual(activity_sample([1, 9, 49, 100], peaks, 3), [9])
        self.assertEqual(activity_sample([1, 9, 50, 100], peaks, 3), [9, 50])

    def test_isolated_burst(self):
        self.frames[9:12:2] = 150
        self.frames[21:24:2] = 150
        self.assertIn("burst", [x["kind"] for x in visual_turns(self.frames, 0)])

    def test_menu_animation_confined_to_center(self):
        self.frames[:14:2, 20:52, 40:88] = 200
        self.assertEqual(visual_turns(self.frames, 0), [])

    def test_guarded_scan(self):
        from types import SimpleNamespace
        from app.silent import scan_windows
        with self.assertRaises(ValueError):
            scan_windows(Path("test.mp4"), [], SimpleNamespace(profile="standard"))
        with patch("app.resources.monitor") as monitor, patch("app.silent.sample_frames") as reader:
            reader.return_value = self.frames
            result = scan_windows(Path("test.mp4"), [20, 10, 20],
                                  SimpleNamespace(profile="gentle", gpu_index=0))
            self.assertEqual(reader.call_count, 2)
            self.assertEqual(monitor.return_value.__enter__.return_value.call_count, 2)
            self.assertEqual(result, [])
