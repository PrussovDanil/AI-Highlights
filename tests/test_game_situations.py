import unittest

from app.game_situations import situations
from app.situation_profile import blind_sample, compare, fit, margin


def line(at, text, role="microphone"):
    return dict(start=at, end=at+1, role=role, text=text)


class SituationTests(unittest.TestCase):
    def test_blind_quartiles(self):
        scores = list(range(71))
        ids = blind_sample(scores, 5, 24)
        self.assertEqual(len(set(ids)), 20)
        for i in range(4):
            self.assertEqual(sum(i*71//4 <= 70-j < (i+1)*71//4 for j in ids), 5)
        self.assertEqual(ids, blind_sample(scores, 5, 24))
        self.assertEqual(len(set(blind_sample([0.]*20, 5, 24))), 20)
        with self.assertRaises(ValueError):
            blind_sample(scores, 18, 24)
        with self.assertRaises(ValueError):
            blind_sample([float("nan")]*20, 5, 24)

    def setUp(self):
        self.tiles = [dict(start=9.5+4*i, end=15.5+4*i, abilities=[], event_links=[],
                           team_kills=[]) for i in range(8)]

    def kinds(self, *lines):
        result = situations(40, self.tiles, list(lines))
        self.assertFalse(result["cause_confirmed"])
        return [h["kind"] for h in result["hypotheses"]]

    def test_escape_requires_more_than_danger(self):
        hp = line(36, "У меня 64 хп")
        escape = line(39, "Я выжил")
        self.assertEqual(self.kinds(hp), [])
        self.tiles[6]["event_links"].append(dict(at=34, event="low_health"))
        self.assertEqual(self.kinds(hp), ["low_health_report"])
        self.assertIn("escape_report", self.kinds(hp, escape))
        self.tiles[7]["event_links"].append(dict(at=38, event="death"))
        self.assertNotIn("escape_report", self.kinds(hp, escape))

    def test_retrospective(self):
        follow = line(48, "Надо было уйти от башни")
        self.assertEqual(self.kinds(line(41, "Чуть не умер под башней"), follow), [])
        self.assertEqual(self.kinds(line(41, "Умер под башней"), follow),
                         ["tower_death_report", "expected_retreat"])

    def test_different_channels_and_reliable_speech(self):
        complaint = line(37, "Я обиделся")
        praise = line(42, "Молодец", "discord")
        self.assertEqual(self.kinds(praise, complaint), ["complaint_then_praise"])
        self.assertFalse(self.kinds(complaint, dict(praise, review=True)))
        self.assertFalse(self.kinds(complaint, line(42, "Молодец")))
        self.assertFalse(self.kinds(complaint, line(61, "Молодец", "discord")))

    def test_pair_exclusion(self):
        yes, no = dict(skill=True), dict(skill=False)
        rows = [(yes, "Игровое событие"), (yes, "Игра и реплика"),
                (no, "Реплика"), (no, "Чужой смех"), (yes, "Неясно")]
        model = fit(rows)
        self.assertEqual(model["counts"], [2, 2])
        self.assertGreater(margin(model, yes), margin(model, no))
        self.assertEqual(compare(rows)["wins"], 4)
        self.assertEqual(compare([(yes, c) for _, c in rows])["auc"], .5)
        with self.assertRaises(ValueError):
            fit(rows[:2])
        with self.assertRaises(ValueError):
            fit(rows + [(dict(skill=1), "Реплика")])
