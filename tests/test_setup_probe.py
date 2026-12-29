import unittest

from app.setup_probe import probe


def laugh(t, score=.2, role="microphone"):
    return dict(peak=t, score=score, role=role, category="laughter")


def line(a, b, text="Пойдём туда?", role="discord"):
    return dict(start=a, end=b, text=text, role=role)


class SetupProbeTests(unittest.TestCase):
    def test_chain_leads_into_strong_peak(self):
        events = [laugh(31), laugh(24, .08), laugh(27, .1)]
        r = probe([line(10, 14)], events, 20, 40)
        self.assertEqual((r["first"], r["anchor"]), (24, 31))
        self.assertEqual(r["proposals"]["early"], 9.7)

    def test_disconnected_and_end_excluded(self):
        r = probe([], [laugh(21), laugh(29, .8), laugh(40, 1)], 20, 40)
        self.assertEqual(r["first"], 29)
        self.assertNotIn("early", r["proposals"])

    def test_no_false_reaction_or_lyrics(self):
        r = probe([dict(line(10, 21), review=["unclear"])], [laugh(22, role="game")], 20, 30)
        self.assertFalse(r["detected"])
        self.assertNotIn("early", r["proposals"])
        self.assertNotIn("bridge", r["proposals"])

    def test_boundaries_and_limit(self):
        self.assertEqual(probe([], [laugh(2)], 1, 22)["proposals"]["early"], 0)
        self.assertEqual(probe([], [laugh(52)], 50, 166)["proposals"]["early"], 46)
        self.assertNotIn("early", probe([], [laugh(52)], 50, 170)["proposals"])
        with self.assertRaises(ValueError):
            probe([], [], 1, 122)

    def test_question_and_response(self):
        r = probe([line(17, 19), line(20, 22, "Я уже на месте", "microphone")],
                  [laugh(23)], 20, 35)
        self.assertEqual(r["proposals"]["bridge"], 16.7)
        self.assertEqual(r["link"]["setup"], 17)
