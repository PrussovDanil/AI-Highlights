import unittest

import numpy as np

from app.deadlock_motion import exclude_badge
from app.movement_context import combine, detect


class MovementTest(unittest.TestCase):
    def setUp(self):
        self.frames = [dict(targets=[(118+i/2, 60, 20)], light=0, bright=0)
                       for i in range(41)]
        self.flow = np.zeros((40, 3, 3))
        self.flow[:, :, 2] = .4

    def kinds(self):
        return [e["kind"] for e in detect(self.flow, self.frames)]

    def test_forward_and_lateral(self):
        self.flow[:, 0, 0] = -4
        self.flow[:, 2, 0] = 4
        self.assertEqual(self.kinds(), ["pursuit"])
        self.flow[:, 0, 0] = 6
        self.assertEqual(self.kinds(), ["orbit"])
        self.flow[:, :, 2] = 0
        self.assertFalse(self.kinds())

    def test_turn_requires_sustained_reversal(self):
        self.flow[:, :, 0] = 6
        self.flow[10, :, 0] = -7
        self.assertNotIn("turn", self.kinds())
        self.flow[20:, :, 0] = -7
        self.assertEqual(self.kinds().count("turn"), 1)

    def test_pulse_train(self):
        self.frames[4].update(light=17, bright=50)
        self.assertFalse(self.kinds())
        self.frames[12].update(light=18, bright=25)
        self.assertEqual(self.kinds(), ["fire"])

    def test_badges_and_own_weapon(self):
        for targets in ([(127, 40, 20)], [(119, 38, 18), (136, 40, 20)],
                        [(104, 90, 15)]):
            original = [dict(f, targets=targets) for f in self.frames]
            self.assertFalse(any(f["targets"] for f in exclude_badge(original)))
            self.assertTrue(original[0]["targets"])

    def test_speech_needs_same_window_and_voice(self):
        event = dict(start=3, end=5, kind="orbit")
        voice = dict(role="discord", start=6, end=7, category="laughter")
        verdict = dict(cause="both", line="1")
        def link(start, voices):
            result = combine([event], 6, voices, [dict(id=1, at=start)], verdict)
            self.assertFalse(result["cause_confirmed"])
            return result["events"][0]
        self.assertTrue(link(-2, [voice])["agreement"])
        self.assertFalse(link(-6, [voice])["agreement"])
        self.assertFalse(link(-2, [])["agreement"])
        with self.assertRaises(ValueError):
            detect(self.flow, self.frames[:-1])
