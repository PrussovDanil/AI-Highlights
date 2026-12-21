import unittest

import numpy as np

from app.deadlock_actions import cooldowns, enrich, name_mask


class ActionsTest(unittest.TestCase):
    def setUp(self):
        self.frames = np.zeros((24, 720, 1280), np.uint8)
        self.visual = dict(start=10, respawn=dict(state="not_detected", at=None),
                           team_kills=[dict(at=11, feed_row=1, player_credit="unknown")])

    def test_credit_after_fade_and_ambiguity(self):
        label = self.frames[:, 140:152, 52:90]
        label[:] = 240
        label[:, 2:10, 2:10] = 10
        reference = name_mask(self.frames[0], 1)
        label[4] = 0
        for expected, i in [("player", 5), ("unknown", 6), ("ally", 7)]:
            enrich(self.visual, self.frames, 14, reference)
            self.assertEqual(self.visual["team_kills"][0]["player_credit"], expected)
            label[i] = 240
            label[i, 2:10, 20:28] = 10
        self.assertIsNone(name_mask(self.frames[4], 1))

    def test_timer_requires_change_and_ready_icon(self):
        self.frames[:8, 664:696, 713:745] = 220
        self.frames[8:, 675:685, 720:724] = 230
        self.assertEqual(cooldowns(self.frames, 10, 14), [])
        self.frames[12:, 675:685, 732:736] = 230
        event, = cooldowns(self.frames, 10, 14)
        self.assertEqual((event["slot"], event["at"]), (4, 12))
        self.assertFalse(event["cast_confirmed"])
        self.frames[7] = 0
        self.assertEqual(cooldowns(self.frames, 10, 14), [event])
        self.visual["respawn"] = dict(state="already_visible", at=None)
        enrich(self.visual, self.frames, 14, None)
        self.assertEqual(self.visual["abilities"], [])
        self.frames[:8] = 0
        self.assertEqual(cooldowns(self.frames, 10, 14), [])
        with self.assertRaises(ValueError):
            cooldowns(self.frames[:1], 10, 14)
