import unittest
from unittest.mock import Mock, patch
from pathlib import Path

import numpy as np
from app.track_probe import Evidence, infer, measure, probe
from app.settings import Tracks
from app.recording_priority import game_floor, game_peaks


class ProbeTests(unittest.TestCase):
    tracks = Tracks(1, 2, 3, 4)
    stereo = Evidence(1, .8)
    voice = Evidence(.4, .01)

    def test_standard_and_swapped_with_one_abstention(self):
        chat = [self.voice] * 4 + [Evidence(.9, .15)]
        game = [self.stereo] * 5
        self.assertEqual(infer(self.tracks, {2: chat, 3: game}), self.tracks)
        self.assertEqual(infer(self.tracks, {2: game, 3: chat}), Tracks(1, 3, 2, 4))

    def test_ambiguous_inputs(self):
        for value in (self.voice, self.stereo, Evidence(0, 0), Evidence(1, float("nan"))):
            with self.assertRaises(ValueError):
                infer(self.tracks, {2: [value]*5, 3: [value]*5})
        with self.assertRaises(ValueError):
            infer(self.tracks, {2: [self.voice]*4+[self.stereo], 3: [self.stereo]*5})

    def test_partial_audio_and_mono(self):
        data = np.full((128000, 2), 500, dtype="<i2")
        self.assertEqual(measure(data.tobytes()), Evidence(1, 0))
        data[:, 1] = 0
        self.assertEqual(measure(data[:-1].tobytes()), Evidence(1, 1))
        with self.assertRaises(ValueError):
            measure(b"")

    def test_only_configured_streams(self):
        checkpoint = Mock()
        with patch("app.track_probe.subprocess.check_output", return_value=bytes(512000)) as ff:
            probe(Path("sample.mp4"), 600, Tracks(2, 1, 4, 3), checkpoint)
        commands = [call.args[0] for call in ff.call_args_list]
        self.assertEqual({c[c.index("-map")+1] for c in commands}, {"0:1", "0:4"})
        self.assertEqual(checkpoint.call_count, 10)

    def test_quiet_game_requires_motion_and_event(self):
        events = [dict(role="game", category="impact", peak=30)]
        motion = [8.]*600
        db = [-63.]*600
        motion[290:320] = [25.]*30
        db[290:320] = [-44.]*30
        self.assertFalse(game_peaks(events, motion, db))
        self.assertTrue(game_peaks(events, motion, db, adaptive=True))
        self.assertFalse(game_peaks([], motion, db, adaptive=True))
        self.assertFalse(game_peaks(events, [8.]*600, db, adaptive=True))
        self.assertFalse(game_peaks(events, motion, [-100.]*600, adaptive=True))

    def test_floor_limits(self):
        self.assertEqual(game_floor([-100.] * 60), -32)
        self.assertEqual(game_floor([-75.] * 60), -60)
        self.assertEqual(game_floor([-100.]*500 + [-45.]*50), -45)
        self.assertEqual(game_floor([-12.] * 60), -32)
        with self.assertRaises(ValueError):
            game_floor([float("nan")])
