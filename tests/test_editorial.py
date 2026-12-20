import unittest

from app.dual_preference import EDITORIAL, fit, predict, vector
from app.editorial import evidence
from app.preference_model import NAMES


def turn(start, text, role="microphone", **kwargs):
    return dict(role=role, start=start, end=start+1, text=text, **kwargs)


class EditorialTest(unittest.TestCase):
    scene = dict(start=0, peak=12, end=20)

    def test_sarcastic_reply_needs_context(self):
        line = turn(10, "Спасибо, молодец!", "discord")
        self.assertEqual(evidence(self.scene, [line]), [])
        cues = evidence(self.scene, [line, turn(7, "Я перепутал кнопки")])
        self.assertEqual({c.kind for c in cues}, {"game_miss", "ironic_reply", "pause_reply"})
        reply = next(c for c in cues if c.kind == "ironic_reply")
        self.assertEqual((reply.start, reply.end), (7, 11))
        self.assertEqual(evidence(self.scene, [line, turn(1, "Я перепутал кнопки")])[0].kind,
                         "game_miss")
        self.assertEqual(len(evidence(self.scene, [line, turn(1, "Я перепутал кнопки")])), 1)

    def test_failed_plan_and_repetition(self):
        cues = evidence(self.scene, [turn(8, "Сейчас попаду"), turn(10, "Промазал опять, промазал опять")])
        self.assertEqual({c.kind for c in cues}, {"game_miss", "failed_plan", "repeated_action"})
        self.assertFalse(evidence(self.scene, [turn(12, "Я ошибся адресом")]))
        self.assertTrue(evidence(self.scene, [turn(12, "Ну да, конечно")]))

    def test_reject_noise_and_clipped_lines(self):
        self.assertFalse(evidence(self.scene, [turn(10, "Промазал", "game"),
                                              turn(12, "Промазал", review=["timing"]),
                                              turn(19.5, "Промазал")]))
        with self.assertRaises(ValueError):
            evidence(dict(self.scene, peak=30), [])

    def test_fit_without_leaking_labels(self):
        rows = [dict(scene=self.scene, turns=[turn(11, "Я промазал" if i%2 else "Я готов")],
                     context_x=[0]*5, x=vector([0]*len(NAMES), []),
                     humor=i+1, edit=i+2, tags=["Облом"] if i%2 else []) for i in range(8)]
        model = fit(rows, editorial=True)
        self.assertEqual(model["version"], EDITORIAL)
        clean = [{k:r[k] for k in ("scene", "turns", "context_x", "x")} for r in rows]
        self.assertEqual(predict(model, clean), predict(model, rows))
        self.assertEqual(fit(rows, context=True)["version"], "dual-context-v1")
        with self.assertRaises(ValueError):
            predict(model, [dict(x=rows[0]["x"], context_x=[0]*5)])
