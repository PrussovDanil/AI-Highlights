import unittest

from app.laughter_probe import Patch, rescue


class RescueTests(unittest.TestCase):
    def test_preserves_old_hits(self):
        self.assertTrue(rescue([Patch(0, .05, 1, 1, 1)], require_repeat=True))

    def test_reject_competing_noise(self):
        self.assertFalse(rescue([Patch(0, .03, 0, .1, 0), Patch(.48, .04, 0, 0, .05)]))
        self.assertFalse(rescue([Patch(0, .019, 0, 0, 0)]))
        self.assertTrue(rescue([Patch(0, .02, .5, 0, 0)]))

    def test_speech_needs_support(self):
        a = Patch(0, .03, .95, 0, 0)
        self.assertFalse(rescue([a]))
        self.assertFalse(rescue([a, Patch(.96, .04, 1, 0, 0)]))
        self.assertTrue(rescue([a, Patch(.48, .04, 1, 0, 0)]))
        self.assertFalse(rescue([], require_repeat=True))
        self.assertFalse(rescue([Patch(0, .04, 0, 0, 0)], require_repeat=True))

    def test_invalid(self):
        with self.assertRaises(ValueError):
            Patch(0, float("nan"), 0, 0, 0)
        a = Patch(0, .01, 0, 0, 0)
        with self.assertRaises(ValueError):
            rescue([a, a])
        with self.assertRaises(ValueError):
            rescue([Patch(1, .08, 0, 0, 0), a])
