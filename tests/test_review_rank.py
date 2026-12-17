import unittest

from app.review_rank import rerank, signals


class ReviewRankTest(unittest.TestCase):
    def setUp(self):
        self.scenes = [dict(start=i, end=i+10, score=50) for i in range(0, 40, 10)]
        self.events = [dict(role="discord", category="laughter", peak=t, score=.2)
                       for t in (1, 2, 11, 21, 31, 32)]
        self.reviews = [dict(s, rating=r) for s, r in zip(self.scenes, [8, 2, None, None])]

    def test_learns_repeat_and_keeps_original_ids(self):
        ranked = rerank(self.scenes, self.events, self.reviews, .1)
        self.assertEqual([x["position"] for x in ranked], [4, 3])
        self.assertGreater(ranked[0]["priority"], ranked[1]["priority"])
        self.assertNotIn("priority", self.scenes[0])

    def test_same_peak_and_invalid_evidence(self):
        first = self.events[0]
        events = [first, dict(first, role="microphone"), dict(first, peak=10),
                  dict(first, peak=4, feedback="rejected"), dict(first, peak=7, role="game"),
                  dict(first, peak=8, score=.06, tier="candidate")]
        self.assertEqual(signals(self.scenes[0], events, .1), (1, 2, False))

    def test_rejects_misaligned_reviews(self):
        with self.assertRaises(ValueError):
            rerank(self.scenes, [], self.reviews[::-1], .1)
        with self.assertRaises(ValueError):
            rerank(self.scenes, [], self.reviews[:-1], .1)

    def test_no_history(self):
        result = rerank(self.scenes[2:], [], self.reviews[2:], .1)
        self.assertEqual([x["priority"] for x in result], [50, 50])
