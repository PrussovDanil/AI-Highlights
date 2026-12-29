import unittest

from app.voice_evidence import audio_order, evidence


def hit(a, b, score=.4, role="microphone", kind="laughter"):
    return dict(start=a, end=b, score=score, role=role, category=kind)


class VoiceTests(unittest.TestCase):
    def test_union_clipped_without_double_counting(self):
        events = [hit(3, 6, .7, "discord"), hit(1, 5), hit(3, 4),
                  hit(7, 10), hit(6, 7, .9, "game"), hit(6, 7, .8, kind="shout")]
        row = evidence(events, 2, 8)
        self.assertEqual(row.features(), [.7, .4, .7, 5., 2.])
        self.assertEqual(row.reaction, .8)

    def test_boundary_and_other_channels(self):
        row = evidence([hit(0, 1), hit(2, 3), hit(1, 2, role="other")], 1, 2)
        self.assertEqual(row.features(), [0.] * 5)

    def test_invalid_input(self):
        for event in [hit(2, 1), hit(1, 2, float("nan")), hit(-1, 1)]:
            with self.assertRaises(ValueError):
                evidence([event], 0, 2)
        with self.assertRaises(ValueError):
            evidence([], 2, 2)

    def test_preserve_silent_leaders_and_full_tail(self):
        scenes = [dict(start=i, end=i+1, base=base) for i, base in enumerate(
            [{}, {"game": .8}, {"dialogue": 1}, {"laugh": .8}, {"baseline": .5}, {}])]
        args = ([[0.] * 5, [1.] * 5], [False, True])
        order = audio_order(scenes, [hit(3, 4), hit(5, 6)], *args, depth=1)
        self.assertEqual(set(order[:4]), {1, 2, 3, 4})
        self.assertEqual(order[0], 3)
        self.assertEqual(order[4:], [5, 0])
        self.assertEqual(audio_order([], [], *args), [])
        with self.assertRaises(ValueError):
            audio_order(scenes, [], *args, depth=-1)
