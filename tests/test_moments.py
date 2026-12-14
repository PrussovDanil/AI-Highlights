import unittest

from app.moments import extra_scenes


def line(t, text, role="discord", review=False):
    return dict(start=t, end=t + 1, text=text, role=role, review=review)


def event(category, role="game", **extra):
    return dict(start=4, end=5, peak=4.5, category=category, role=role, **extra)


class MomentTests(unittest.TestCase):
    def test_quiet_dialogue_and_deduplication(self):
        lines = [line(2, "Кто это сделал?"), line(4, "Ты.", "microphone"),
                 line(6, "И правда.")]
        scene, = extra_scenes(lines, [], [], 0, 10)
        self.assertLessEqual(scene["start"], 2)
        self.assertGreaterEqual(scene["end"], 7)
        self.assertTrue(any("ответ" in reason for reason in scene["reasons"]))
        self.assertFalse(extra_scenes(lines, [], [scene], 0, 10))

    def test_game_requires_speech(self):
        events = [event("gunfire")]
        self.assertFalse(extra_scenes([], events, [], 0, 10))
        lines = [line(4, "Назад")]
        scene, = extra_scenes(lines, events, [], 0, 10)
        self.assertEqual(scene["kind"], "speech")
        for bad in [event("gunfire", feedback="rejected"), event("glass"),
                    event("impact"), event("explosion")]:
            self.assertFalse(extra_scenes(lines, [bad], [], 0, 10))

    def test_laughter_and_bad_transcript_excluded(self):
        self.assertFalse(extra_scenes([line(4, "Ого!", review=True)], [], [], 0, 10))
        laugh = event("laughter", "discord")
        self.assertFalse(extra_scenes([line(4, "Ого!")], [laugh], [], 0, 10))
        laugh["feedback"] = "rejected"
        self.assertTrue(extra_scenes([line(4, "Ого!")], [laugh], [], 0, 10))

    def test_independent_stories_respect_window(self):
        scenes = extra_scenes([line(1, "Представь себе"), line(18, "И такой поворот")],
                              [], [], 1, 20)
        self.assertEqual(len(scenes), 2)
        self.assertEqual(scenes[0]["start"], 1)
        self.assertEqual(scenes[1]["end"], 20)
        self.assertLess(scenes[0]["end"], scenes[1]["start"])
