import unittest

from app.dialogue_humor import dialogue_cues, reaction_exchange


def line(t, text, speaker="microphone"):
    return dict(at=t, channel=speaker, text=text)


class HumorTests(unittest.TestCase):
    def test_exchange_does_not_assume_simultaneous_reply(self):
        lead = line(-1, "Почему?", "discord")
        self.assertEqual(reaction_exchange([line(2, "Потому"), lead]), [2, 1])
        self.assertFalse(reaction_exchange([lead, line(-1, "Потому")]))
        self.assertFalse(reaction_exchange([lead, line(6, "Потому")]))

    def test_echo_across_tracks(self):
        a = line(-4, "Тихая прогулка!")
        b = line(-1, "Тихая прогулка?", "discord")
        self.assertEqual(dialogue_cues([a, b]), [dict(kind="echo", refs=[1, 2])])
        self.assertFalse(dialogue_cues([a, a]))

    def test_negation(self):
        self.assertEqual(dialogue_cues([line(-4, "Не заходи"), line(-2, "Заходи")]),
                         [dict(kind="negation", refs=[1, 2])])
        self.assertFalse(dialogue_cues([line(-4, "Не заходи"), line(-2, "Не заходи")]))

    def test_gap_and_reaction_window(self):
        self.assertFalse(dialogue_cues([line(-16, "Шучу"), line(-10, "Белая лошадь"),
                                        line(-2, "Белая лошадь", "discord"), line(6, "Переведи")]))

    def test_cues_are_not_labels(self):
        rows = [line(-3, "Ну да, конечно"), line(-2, "Я хотел сказать"),
                line(0, "Как ты сказал?", "discord")]
        self.assertEqual([x["kind"] for x in dialogue_cues(rows)], ["irony", "correction", "wording"])
