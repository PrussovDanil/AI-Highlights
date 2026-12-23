import unittest

from app.cause_replay import quoted_turn, replay


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.sources = {"L1": {"text": "Хотел уйти, но упал в воду"}, "V1": {}}
        self.turn = dict(goal="хотел уйти", outcome="упал в воду", goal_ref="L1", outcome_ref="L1")
        self.answers = {k: dict(answer="yes", ref="L1") for k in ("game", "speech", "adds")}
        self.row = dict(answers=self.answers, turn=self.turn)

    def test_requires_game_and_contribution(self):
        self.assertEqual(replay(self.row, self.sources), "both")
        self.answers["adds"]["answer"] = "no"
        self.assertEqual(replay(self.row, self.sources), "game")

    def test_contribution_alone_is_insufficient(self):
        self.answers["game"]["ref"] = "0"
        self.assertEqual(replay(self.row, self.sources), "speech")
        self.answers["speech"]["answer"] = "unknown"
        self.assertEqual(replay(self.row, self.sources), "unknown")

    def test_literal_turn(self):
        self.assertTrue(quoted_turn(self.turn, self.sources))
        for goal in ("хотел", "упал в воду", "хотел уй"):
            self.assertFalse(quoted_turn(dict(self.turn, goal=goal), self.sources))
        self.turn["goal_ref"] = "V1"
        self.assertEqual(replay(self.row, self.sources, require_turn=True), "speech")

    def test_bad_vote(self):
        for bad in (dict(ref="V1"), dict(ref="L2"), dict(answer="maybe")):
            self.answers["speech"] = dict(answer="yes", ref="L1") | bad
            with self.assertRaises(ValueError):
                replay(self.row, self.sources)
