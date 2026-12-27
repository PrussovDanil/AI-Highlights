import unittest

from app.settings import Tracks
from app.vertical import filters, title_lines


class VerticalTests(unittest.TestCase):
    tracks = Tracks(1, 2, 3, 4)

    def test_titles(self):
        self.assertEqual(title_lines("  не заметил  "), ["НЕ ЗАМЕТИЛ"])
        self.assertEqual(title_lines("первобытный страх"), ["ПЕРВОБЫТНЫЙ", "СТРАХ"])
        with self.assertRaises(ValueError):
            title_lines("  ")

    def test_one_banner(self):
        g = filters(["100%:video"], 26, 5.9, [1], self.tracks)
        self.assertIn("split=2[tiktok][copy]", g)
        self.assertIn("[copy][badge]overlay", g)
        self.assertNotIn("100%", g)
        self.assertIn("[0:1]asplit=2", g)
        self.assertNotIn("[1:a", g)

    def test_three_track_mix(self):
        g = filters(["TITLE"], 12, 5.9, [1, 2, 3, 4], self.tracks)
        self.assertNotIn("[0:4]", g)
        self.assertIn("[0:3]volume=", g)
        self.assertIn("[mix]asplit", g)

    def test_short_or_ambiguous(self):
        for length, audio in [(4, [1]), (20, [1, 2])]:
            with self.assertRaises(ValueError):
                filters(["TITLE"], length, 5.9, audio, self.tracks)
        self.assertNotIn("asplit", filters(["TITLE"], 6, 5.9, [], self.tracks))
