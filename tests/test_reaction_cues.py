import unittest

from app.dialogue_rank import rank_scenes, dialogue_order
from app.joint_selection import midranks, joint_order
from app.reaction_cues import reaction_cues, ReactionCues


class RankingTest(unittest.TestCase):
    def setUp(self):
        self.scene = dict(start=0, end=25, peak=15, trusted_laugh=True, score=50)

    def test_shared_ranks(self):
        self.assertEqual(midranks([2, 1, 2, 4, 1]), [1.5, 3.5, 1.5, 0, 3.5])
        with self.assertRaises(ValueError):
            midranks([float("nan")])
        self.assertEqual(joint_order([1, 1], [1, 2], 1), [1, 0])
        self.assertEqual(joint_order([1, 1], [1, 2], 1, legacy=True), [0, 1])
        self.assertEqual(dialogue_order([1]*3, [1, 2, 3], [1]*3, [(False, False)]*3),
                         [2, 1, 0])

    def test_setback(self):
        plan = dict(start=7, end=10, role="discord", text="Хотел укрыться")
        miss = dict(start=11, end=14, role="discord", text="Я вышел не туда")
        self.assertTrue(reaction_cues(self.scene, [miss, plan]).setback)
        for change in [dict(role="microphone"), dict(review=["timing"]),
                       dict(start=17, end=18), dict(role="game")]:
            self.assertFalse(reaction_cues(self.scene, [plan, dict(miss, **change)]).setback)
        self.assertTrue(reaction_cues(self.scene, [dict(miss, text="Не попал, хотел издали")]).setback)

    def test_solo(self):
        line = dict(start=1, end=18, role="microphone",
                    text="Ой, меня здесь нет, меня здесь нет, я спрятался")
        self.assertTrue(reaction_cues(self.scene, [line]).individual)
        self.assertFalse(reaction_cues(dict(self.scene, trusted_laugh=False), [line]).individual)
        self.assertFalse(reaction_cues(self.scene, [dict(line, end=6)]).individual)
        self.assertFalse(reaction_cues(self.scene, [line, dict(line, role="discord")]).individual)
        self.assertFalse(reaction_cues(self.scene, [dict(line, text="Ой блин")]).individual)

    def test_review_size_and_deferred_order(self):
        from app.dialogue_rank import review_batch

        def batch(scores, **options):
            pred = [dict(typed=dict(edit=e, humor=10)) for e in scores]
            return review_batch([self.scene]*len(scores), [[]]*len(scores), pred, **options)

        self.assertEqual(batch([]), ([], []))
        self.assertEqual(batch([2, 4]), ([], [1, 0]))
        self.assertEqual(batch([4.749, 4.75, 9]), ([2, 1], [0]))
        self.assertEqual(batch([6]*22), (list(range(20)), [20, 21]))
        self.assertEqual(batch([6, 8], limit=1), ([1], [0]))
        with self.assertRaises(ValueError):
            batch([6], limit=21)
        with self.assertRaises(ValueError):
            batch([6], minimum=float("nan"))

    def test_edit_before_humor_before_reactions(self):
        scenes = [dict(self.scene, score=s) for s in (99, 2, 1)]
        predictions = [dict(typed=dict(edit=e, humor=h))
                       for e, h in [(5, 10), (5.01, 1), (5.01, 2)]]
        self.assertEqual(rank_scenes(scenes, [[], [], []], predictions), [2, 1, 0])
        predictions[0]["typed"]["edit"] = float("nan")
        with self.assertRaises(ValueError):
            rank_scenes(scenes, [[], [], []], predictions)

    def test_integration(self):
        pred = dict(typed=dict(edit=5, humor=6))
        line = dict(start=12, end=15, role="discord", text="Я хотел укрыться и промахнулся")
        self.assertEqual(rank_scenes([self.scene]*2, [[], [line]], [pred]*2), [1, 0])
        with self.assertRaises(ValueError):
            rank_scenes([self.scene], [], [pred])
        with self.assertRaises(ValueError):
            dialogue_order([1], [1], [1], [(False, False)], reactions=[])
        cues = [(False, False)]*10
        ranks = list(range(10, 0, -1))
        flags = [ReactionCues(False, False)]*9 + [ReactionCues(False, True)]
        self.assertEqual(dialogue_order([1]*10, [1]*10, ranks, cues, reactions=flags),
                         list(range(10)))
