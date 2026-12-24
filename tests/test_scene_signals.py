import unittest

from app.scene_signals import audio_events, augment
from app.sounds import GAME
from app.verified import DETAIL


def patch(t, **scores):
    return dict(at=t, scores=dict.fromkeys(GAME, 0.) | scores)


class SceneSignalsTest(unittest.TestCase):
    def test_merge_and_clip(self):
        bands = [patch(-2, alarm=1), patch(-1, alarm=.5, impact=.49),
                 patch(-.52, alarm=.8), patch(.8, alarm=.9)]
        self.assertEqual(audio_events(bands, -1, 1), [
            dict(start=-1, end=-.04, signal="alarm"),
            dict(start=.32, end=1, signal="alarm")])

    def test_bad_clock_and_score(self):
        for bands in [[patch(0), patch(0)], [patch(0, beep=float("nan"))],
                      [patch(0, speech=1)], [patch(float("inf"))]]:
            with self.assertRaises(ValueError):
                audio_events(bands, -1, 1)

    def test_modalities_do_not_mutate_speech(self):
        body = dict(phrases={}, roles={})
        for signals in ({"video": []}, {"audio": []}, {"video": [], "audio": []}):
            call = augment(lambda *args: args, signals)
            prompt, result, schema = call(DETAIL, body, {})
            self.assertNotIn("только на речь", prompt)
            self.assertEqual(result, dict(phrases={}, roles={}, **signals))
            self.assertEqual(body, dict(phrases={}, roles={}))

    def test_reject_unrelated_fields(self):
        for bad in ({"author": []}, {"audio": [{"comment": "x"}]},
                    {"video": [dict(start=1, end=0, signal="turn")]}):
            with self.assertRaises(ValueError):
                augment(print, bad)
