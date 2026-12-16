import unittest

from app.quiet_humor import quiet_candidates
from app.settings import Laughter


def row(t, text, role="microphone"):
    return dict(start=t, end=t+1, text=text, role=role)


def laugh(t, score, role="discord"):
    return dict(peak=t, category="laughter", role=role, score=score)


class QuietTests(unittest.TestCase):
    def setUp(self):
        self.plan = [row(2, "Сейчас попробую"), row(4, "Не получилось.")]

    def find(self, lines, *events):
        return quiet_candidates(lines, list(events), 1, 40, Laughter())

    def test_peak_boundaries_and_tracks(self):
        self.assertFalse(self.find(self.plan)[0]["weak"])
        self.assertTrue(self.find(self.plan, laugh(1, .05))[0]["weak"])
        self.assertFalse(self.find(self.plan, laugh(6, .1), laugh(4, .6, "game"))[0]["weak"])
        self.assertEqual(self.find(self.plan, laugh(4, .1)), [])

    def test_credit_removed_and_reaction_kept(self):
        rows = self.plan + [row(3, "Субтитры сделал Someone"), row(6, "Ладно.")]
        found, = self.find(rows[::-1])
        self.assertEqual((found["start"], found["end"]), (1, 8))
        self.assertEqual(found["cues"], [dict(kind="failed_plan", setup=2, payoff=4)])

    def test_question_then_reinterpretation(self):
        lines = [row(2, "Вот банальность."), row(4, "Анальность?", "discord")]
        self.assertEqual(self.find(lines)[0]["cues"][0]["kind"], "misheard")
        self.assertEqual(self.find([lines[0], row(4, "Банальность?", "discord")]), [])

    def test_replacement(self):
        rows = [row(2, "На машине"), row(3, "Нет.", "discord"), row(4, "На самокате")]
        self.assertEqual(self.find(rows)[0]["cues"][0]["kind"], "replacement")
        self.assertEqual(self.find([rows[0], row(3, "Нет."), rows[2]]), [])

    def test_question_sequence(self):
        rows = [row(2, "Все заходим"), row(3, "Куда заходим?", "discord"), row(4, "В музей?")]
        self.assertEqual(self.find(rows[:2]), [])
        self.assertEqual(self.find(rows)[0]["cues"][0]["payoff"], 4)

    def test_unrelated_and_late(self):
        self.assertEqual(self.find([row(2, "Смотри"), row(20, "Ой")]), [])
        self.assertEqual(self.find([row(2, "Смотри"), row(3, "Ой", "discord")]), [])
        self.assertEqual(self.find([row(2, "Смотри"), row(3, "Ой", "game")]), [])

    def test_merge_does_not_drop_turns(self):
        groups = self.find(self.plan + [row(6, "А как?"), row(7, "Не знаю."),
                                        row(27, "Достать оттуда?"), row(28, "Достал, так сказать.")])
        self.assertEqual([len(g["cues"]) for g in groups], [2, 1])
        self.assertEqual(groups[1]["cues"][0]["kind"], "echo")

    def test_validation(self):
        for bad in (float("nan"), -1, 2):
            with self.assertRaises(ValueError):
                self.find(self.plan, laugh(2, bad))
        with self.assertRaises(ValueError):
            quiet_candidates([], [], 10, 2, Laughter())
