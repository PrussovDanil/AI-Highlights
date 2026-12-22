import unittest

import numpy as np

from app.action_dialogue import judge
from app.game_evidence import describe, gunfire_bands
from app.movement_context import detect


class EvidenceTest(unittest.TestCase):
    def test_sample_clock_and_channel(self):
        a = np.zeros((2, 521))
        a[1, 423] = .7
        bands = gunfire_bands(a, role="game", audio_start=7, video_start=7.5)
        self.assertEqual(bands[1], dict(at=.46, score=.7))
        with self.assertRaises(ValueError):
            gunfire_bands(a, role="discord", audio_start=7, video_start=7.5)

    def test_flash_requires_local_audio(self):
        event = dict(start=1, end=4, kind="fire", flashes=[1.5, 2.3])
        for time, score, match in [(1.9, .6, True), (3.8, .95, False), (1.5, .1, False)]:
            rows = describe([event], [dict(at=time, score=score)], 3, 5)
            self.assertEqual(rows[0]["start"], -2)
            self.assertEqual("совпала" in rows[0]["signal"], match)
        with self.assertRaises(ValueError):
            describe([dict(event, flashes=[0])], [], 3, 5)

    def test_overlapping_patches_do_not_count_shots(self):
        rows = describe([], [dict(at=t, score=.8) for t in (0, .48, .96)], 1, 2)
        self.assertEqual(len(rows), 1)
        self.assertEqual((rows[0]["start"], rows[0]["end"]), (-1, .44))

    def test_brief_surge_and_badges(self):
        flow = np.zeros((40, 3, 3))
        flow[:15, 0, :] = [-4, 0, .5]
        flow[:15, 2, :] = [4, 0, .5]
        frames = [dict(targets=[(118+i/2, 60, 18)], light=0, bright=0) for i in range(41)]
        self.assertFalse(detect(flow, frames))
        flow[25:] = flow[:15]
        self.assertEqual(detect(flow, frames)[0]["kind"], "pursuit")
        for i, frame in enumerate(frames):
            frame["targets"] = [(119+16*(i%2), 40, 18)]
        self.assertFalse(detect(flow, frames))

    def test_only_observations_reach_chat(self):
        def chat(prompt, body, schema):
            self.assertEqual(body["observations"], [dict(start=-2, end=0, signal="turn")])
            return dict(line="0", cause="unknown", action="none", reason="")
        judge(chat, dict(lines=[], hud=[]), include_hud=True,
              observations=[dict(start=-2, end=0, signal="turn", author="hidden")])
