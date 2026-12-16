import unittest
from unittest.mock import Mock

from app.scene_meaning import assess, extend_context, rerank, shortlist
from app.scene_review import GAME_GAIN, preview_mix


CLIP = dict(start=10, end=40, peak=25, score=50, priority=51, adjustment=1)
LINES = [dict(start=12, end=14, text="Субтитры сделал автор", role="discord"),
         dict(start=20, end=21, text="Где чемодан?", role="discord"),
         dict(start=24, end=26, text="Чемодан уехал.", role="microphone")]


class MeaningTests(unittest.TestCase):
    def test_recurring_exchange_extends_but_respects_next_pick(self):
        lines = LINES + [dict(LINES[1], start=32, end=35), dict(LINES[2], start=38, end=44)]
        c = dict(CLIP, laugh_tracks=0)
        item, = rerank([c], [dict(c, kind="unknown")], lines, [], .1)
        self.assertIn("recurring_topic", item["evidence"])
        other = dict(c, start=46, end=64, peak=50)
        first, second = shortlist([item, other], lines, [], 65, count=2)
        self.assertEqual(first["end"], 42)
        self.assertLess(first["end"], second["start"])

    def test_unknown_does_not_count_as_routine(self):
        unknown, = rerank([CLIP], [dict(CLIP, kind="unknown")], [], [], .1)
        routine, = rerank([CLIP], [dict(CLIP, kind="routine")], [], [], .1)
        self.assertEqual(unknown["evidence"], {})
        self.assertGreater(unknown["priority"], routine["priority"])

    def test_pointers_and_response(self):
        chat = Mock(return_value=dict(kind="reply", setup=1, payoff=2))
        answer = assess(CLIP, LINES, chat)
        self.assertEqual((answer["setup"], answer["payoff"]), (20, 24))
        e = dict(role="discord", category="laughter", peak=26, score=.15)
        item, = rerank([CLIP], [dict(CLIP, **answer)], LINES, [e], .1)
        self.assertIn("timed_reaction", item["evidence"])
        self.assertIn("callback", item["evidence"])
        self.assertEqual(item["priority"]-item["score"], 1)
        self.assertEqual(CLIP["score"], 50)

    def test_rejects_unreliable_evidence(self):
        chat = Mock(return_value=dict(kind="story", setup=2, payoff=1))
        self.assertEqual(assess(CLIP, LINES, chat)["kind"], "unknown")
        chat.return_value["payoff"] = 3
        with self.assertRaises(ValueError):
            assess(CLIP, LINES, chat)
        with self.assertRaises(ValueError):
            rerank([CLIP], [dict(CLIP, start=1, kind="routine")], LINES, [], .1)
        with self.assertRaises(ValueError):
            rerank([CLIP], [], LINES, [], .1)
        self.assertEqual(assess(CLIP, [], chat), {"kind": "unknown"})

    def test_linked_line_and_reaction_stay_in_bounds(self):
        extra = dict(LINES[1], start=42, end=44)
        event = dict(role="discord", category="laughter", peak=47, end=49)
        extended = extend_context(CLIP, LINES+[extra], [event], 0, 48)
        self.assertEqual(extended["end"], 48)
        self.assertEqual(extend_context(CLIP, LINES, [event], 0, 60), CLIP)

    def test_game_only_attenuation_uses_configured_indices(self):
        streams = [dict(role="game", index=6), dict(role="discord", index=2),
                   dict(role="other", index=3), dict(role="microphone", index=4)]
        self.assertAlmostEqual(GAME_GAIN, .501187, places=6)
        self.assertEqual(preview_mix(streams), "[0:6]volume=0.501187234[game];"
                         "[0:4][0:2][game]amix=inputs=3:normalize=1[mix]")
        with self.assertRaises(ValueError):
            preview_mix(streams[1:])
        with self.assertRaises(ValueError):
            preview_mix(streams + streams[:1])
