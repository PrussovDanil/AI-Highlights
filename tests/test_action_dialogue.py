import unittest

from app.action_dialogue import analyze, judge, patterns, prepare, speech_patterns, unusual


class ActionDialogueTests(unittest.TestCase):
    def setUp(self):
        self.windows = [dict(start=9.5+4*i, end=15.5+4*i, abilities=[], team_kills=[],
                             event_links=[]) for i in range(8)]
        self.turn = dict(start=38, end=39, role="microphone", text="Опять промахнулся",
                         note="private", cause="hidden")

    def test_slot_repeats_ignore_seams_and_other_slots(self):
        self.windows[5]["abilities"] = [dict(at=33.9, slot=1), dict(at=34, slot=1)]
        self.windows[6]["abilities"] = [dict(at=34, slot=1), dict(at=36, slot=2)]
        self.assertFalse(any(h["repeated"] for h in patterns(40, self.windows)))
        self.windows[7]["abilities"] = [dict(at=39, slot=1)]
        self.assertEqual(patterns(40, self.windows)[0],
                         dict(signal="slot_1", times=[-6.1, -1], repeated=True))

    def test_persistent_health_is_not_a_repeated_action(self):
        self.windows[6]["event_links"] = [dict(at=t, event="low_health") for t in (34, 37)]
        self.assertFalse(patterns(40, self.windows)[0]["repeated"])

    def test_rare_burst_against_control_maxima(self):
        sample = [dict(signal="slot_2", times=[-25, -12, -8, -1], repeated=True)]
        other = [dict(signal="team_kill", times=[-10, -8, -3], repeated=True)]
        self.assertEqual(unusual(sample, [[]]*20)["size"], 3)
        self.assertTrue(unusual(sample, [[]]*20)["unusual"])
        self.assertFalse(unusual(sample, [other]*2 + [[]]*18)["unusual"])
        self.assertFalse(unusual([], [[]]*20)["unusual"])
        with self.assertRaises(ValueError):
            unusual(sample, [])

    def test_blind_payload_and_cue(self):
        payload = prepare(40, [self.turn, dict(self.turn, review=True)], self.windows)
        def chat(prompt, body, schema):
            self.assertEqual(set(body), {"lines"})
            self.assertEqual(len(body["lines"]), 1)
            self.assertEqual(set(body["lines"][0]), {"at", "channel", "id", "text"})
            return dict(cause="game", action="repeat", line="1", reason="повтор")
        self.assertEqual(judge(chat, payload, include_hud=False)["speech_cue"], -2)

    def test_duration_and_repetition_require_an_action_in_same_clause(self):
        def cues(text):
            return [x["kind"] for x in speech_patterns([dict(id=2, at=-4, text=text)])]
        self.assertEqual(cues("Последние две ульты не попадал"), ["repeat"])
        self.assertEqual(cues("Как же долго он стрелял!"), ["long"])
        self.assertFalse(cues("Опять чай. Стрелял?"))
        self.assertFalse(cues("Первый раз попал"))

    def test_abstain_and_invalid_id(self):
        payload = prepare(40, [], self.windows)
        reply = dict(cause="both", action="long", line="0", reason="нет")
        self.assertEqual(judge(lambda *a: reply, payload, include_hud=True)["cause"], "unknown")
        with self.assertRaises(ValueError):
            judge(lambda *a: dict(reply, line="1"), payload, include_hud=True)

    def test_both_modes_are_hypotheses(self):
        seen = []

        def chat(prompt, body, schema):
            seen.append("hud" in body)
            return dict(cause="game", action="repeat", line="1", reason="повтор")

        report = analyze(chat, 40, [self.turn], self.windows, [[]]*20)
        self.assertEqual(seen, [False, True])
        self.assertFalse(report["cause_confirmed"])
        self.assertEqual(report["mentions"][0]["line"], 1)
