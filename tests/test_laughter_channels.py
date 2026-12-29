import unittest

from app.laughter_channels import channel_features, expected_hits


class ChannelTests(unittest.TestCase):
    def test_different_roles_overlapping(self):
        events = [dict(start=1, end=4, category="laughter", role="microphone", score=.3),
                  dict(start=2, end=6, category="laughter", role="discord", score=.8),
                  dict(start=3, end=6, category="laughter", role="game", score=1),
                  dict(start=2, end=4, category="shout", role="microphone", score=1)]
        rows = channel_features(iter(events), 1, 5)
        self.assertEqual(rows["merged"], [.8, 4., 1.])
        self.assertEqual(rows["microphone"], [.3, 3., 1.])
        self.assertEqual(rows["discord"], [.8, 3., 1.])
        self.assertEqual(rows["current"], [.8, .3, .8, 4., 1.])
        self.assertEqual(rows["separate"], [.3, 3., 1., .8, 3., 1.])

    def test_missing_activity(self):
        self.assertEqual(channel_features([], 0, 10)["separate"], [0.] * 6)
        with self.assertRaises(ValueError):
            channel_features([], 1, 0)

    def test_tied_cutoff(self):
        self.assertEqual(expected_hits([1, 0, 0], [True, False, True], 2), 1.5)
        self.assertEqual(expected_hits([0, 1, 0], [True, True, False], 2), 1.5)
        self.assertEqual(expected_hits([1, 2], [True, False], 1), 0)
        self.assertEqual(expected_hits([1, 2], [True, False], 2), 1)

    def test_missing_labels_and_invalid_inputs(self):
        for scores, labels, limit in [([], [], 1), ([1], [None], 1), ([1], [], 1),
                                      ([float("nan")], [True], 1), ([1], [False], 0)]:
            with self.assertRaises(ValueError):
                expected_hits(scores, labels, limit)
