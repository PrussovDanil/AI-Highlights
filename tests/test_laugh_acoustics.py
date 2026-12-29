import unittest

import numpy as np

from app.laugh_acoustics import acoustics


class AcousticTests(unittest.TestCase):
    def test_silence_and_dc_offset(self):
        self.assertEqual(acoustics(np.zeros(16000)), [0.] * 5)
        self.assertEqual(acoustics(np.ones(16000)), [0.] * 5)

    def test_bursts_and_gain(self):
        t = np.arange(16000) / 16000
        y = np.sin(2 * np.pi * 200 * t)
        z = y * ((t < .3) | (t > .7))
        self.assertGreater(acoustics(z)[2], acoustics(y)[2])
        np.testing.assert_allclose(acoustics(z), acoustics(.25 * z), atol=1e-6)
        self.assertLess(acoustics(y)[4], .5)

    def test_invalid_audio(self):
        for signal in [[], np.ones((16000, 2)), np.full(16000, np.nan), np.ones(80001)]:
            with self.assertRaises(ValueError):
                acoustics(signal)
