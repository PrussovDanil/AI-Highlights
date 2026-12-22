import unittest

import numpy as np

from app.deadlock_motion import markers
from app.relative_motion import shifts, tracks


class RelativeMotionTest(unittest.TestCase):
    def test_translation_and_no_texture(self):
        frame = np.random.default_rng(5).integers(256, size=(144, 256), dtype=np.uint8)
        data = np.stack([frame, np.roll(frame, 6, axis=1)])
        self.assertTrue((shifts(data)[0, :, 0] == 6).all())
        self.assertFalse(shifts(np.zeros_like(data)).any())

    def test_exclude_top_hud(self):
        frame = np.zeros((216, 384, 3), dtype=np.uint8)
        frame[36:40, 180:202, 0] = 220
        self.assertEqual(markers(frame), [])
        frame[80:84, 180:202, 0] = 220
        self.assertEqual(len(markers(frame)), 1)

    def test_camera_motion_vs_relative_motion(self):
        flow = np.zeros((30, 3, 3))
        flow[:, :, 2] = .4
        path = [[(110 + 5*abs(i%12-6), 65)] for i in range(31)]
        flow[:, :, 0] = np.diff([s[0][0] for s in path])[:, None]
        self.assertFalse(tracks(flow, path)[0]["candidate"])
        flow[:, :, 0] *= -1
        self.assertTrue(tracks(flow, path)[0]["candidate"])
        self.assertFalse(tracks(flow, [[(128, 60)]]*31)[0]["candidate"])
        flow[:, 2, 0] *= -1
        self.assertFalse(tracks(flow, path)[0]["candidate"])
        path[12:15] = [[], [], []]
        self.assertEqual(tracks(flow, path), [])
        with self.assertRaises(ValueError):
            tracks(flow, path[:-1])
