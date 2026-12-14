import unittest

from app.scoring import select_scenes


def sound(t: float, role: str = "microphone", category: str = "laughter", **extra) -> dict:
    return dict(start=t - 0.5, end=t + 0.5, peak=t, role=role, category=category,
                score=0.12, **extra)


def line(start: float, end: float, role: str = "discord", review: bool = False) -> dict:
    return dict(start=start, end=end, role=role, text="Реплика", review=review)


class ScoringTests(unittest.TestCase):
    def test_boundary_warning_does_not_reduce_priority(self):
        events = [sound(10, tier="confident")]
        full, = select_scenes([], events, 0, 20)
        clipped, = select_scenes([], events, 9, 11)
        self.assertEqual(full["score"], clipped["score"])
        self.assertTrue(any("границу" in note for note in clipped["doubts"]))

    def test_noise_and_rejected_laughter(self):
        noise = [sound(7, "game", name) for name in ("glass", "impact", "explosion")]
        laugh = sound(8, tier="confident")
        self.assertEqual(select_scenes([], noise + [laugh], 0, 20),
                         select_scenes([], [laugh], 0, 20))
        noise.extend([sound(7, "game", "gunfire"), sound(8, category="gasp"),
                      sound(9, tier="confident", feedback="rejected")])
        self.assertEqual(select_scenes([line(3, 7)], noise, 0, 20), [])

    def test_quiet_laughter_needs_support(self):
        weak = sound(10, tier="candidate")
        self.assertFalse(select_scenes([], [weak], 0, 20))
        self.assertFalse(select_scenes([line(7, 9, review=True)], [weak], 0, 20))
        self.assertFalse(select_scenes([], [sound(10, tier="confident", feedback="uncertain")], 0, 20))
        scene, = select_scenes([line(7, 9)], [weak], 0, 20)
        self.assertTrue(scene["doubts"])
        self.assertTrue(scene["reasons"])

    def test_shared_reaction_and_whole_sentences(self):
        sounds = [sound(13, "discord", feedback="confirmed"), sound(10, tier="confident")]
        lines = [line(15, 19, "microphone"), line(2, 6), line(7, 9)]
        scene, = select_scenes(lines, sounds, 0, 30)
        self.assertEqual(scene["peak"], 13)
        self.assertLessEqual(scene["start"], 2)
        self.assertGreaterEqual(scene["end"], 19)
        self.assertTrue(any("Discord" in r for r in scene["reasons"]))
        self.assertTrue(0 <= scene["score"] <= 100)

    def test_independent_jokes_ranked_and_split_at_pause(self):
        sounds = [sound(18, feedback="confirmed"), sound(10, tier="confident")]
        later, earlier = select_scenes([line(12, 17), line(6, 9)], sounds, 0, 30)
        self.assertGreater(later["score"], earlier["score"])
        self.assertEqual(later["peak"], 18)
        self.assertLessEqual(earlier["end"], later["start"])
        self.assertLessEqual(later["start"], 12)

    def test_source_window(self):
        sounds = [sound(t, tier="confident") for t in (8, 10, 12, 13)]
        scene, = select_scenes([line(8, 15)], sounds, 10, 13)
        self.assertEqual((scene["start"], scene["end"]), (10, 13))
        self.assertTrue(scene["doubts"])
        with self.assertRaises(ValueError):
            select_scenes([], [], 10, 10)

    def test_padding_does_not_include_tail_of_unrelated_phrase(self):
        lines = [line(1, 5.4), line(5.6, 14)]
        scene, = select_scenes(lines, [sound(20, tier="confident")], 0, 30)
        self.assertGreaterEqual(scene["start"], 5.4)
        self.assertLessEqual(scene["start"], 5.6)
