import unittest

from app.deadlock_sequences import sequence


def example():
    return dict(onset=10, tracks=["discord"], visual=dict(
        start=5.5, end=11.5, event_links=[], speech_reports=[], team_kills=[],
        abilities=[dict(at=6, slot=1), dict(at=8, slot=3)]))


class SequenceTest(unittest.TestCase):
    def test_provenance_and_speech_phases(self):
        line = dict(start=9, end=11, text="Я кнопки перепутал", role="discord")
        result = sequence(example(), [line, dict(line, review=["timing"]),
                                      dict(line, role="game"), dict(line, start=3, end=5),
                                      dict(line, start=15, end=16)])
        before, overlap, later = result["speech"]
        self.assertEqual((before["phase"], overlap["phase"], later["phase"]),
                         ("setup", "overlaps_laugh_start", "after_laugh_start"))
        self.assertFalse(before["links"] or later["links"])
        link, = overlap["links"]
        self.assertEqual(link["step"], 1)
        self.assertTrue(link["context_only"])
        self.assertFalse(link["actor_confirmed"] or result["cause_confirmed"])
        self.assertEqual(result["tracks"], ["discord"])

    def test_no_order_in_same_frame_or_after_laugh(self):
        for at in (5.99, 6, 6.1, 10, 10.5):
            e = example()
            e["visual"]["abilities"][1]["at"] = at
            self.assertIsNone(sequence(e, []))
        with self.assertRaises(ValueError):
            sequence(dict(example(), onset=float("nan")), [])

    def test_kill_and_death_are_not_a_steal(self):
        e = example()
        e["visual"].update(abilities=[], team_kills=[dict(at=8, player_credit="ally")],
                           event_links=[dict(at=9.75, event="death", cues=[])])
        result = sequence(e, [dict(role="microphone", start=9, end=10,
                                   text="Я не перепутал кнопки")])
        self.assertTrue(result["close_to_laugh"])
        self.assertEqual(result["steps"][0]["events"][0]["player_credit"], "ally")
        self.assertFalse(result["speech"][0]["links"])

    def test_reports_share_no_duplicate_links(self):
        e = example()
        line = dict(start=8.5, end=9, role="microphone", text="Ультой мимо")
        e["visual"]["speech_reports"] = [dict(line, kind="ability_failure_report", delayed=False)]
        link, = sequence(e, [line])["speech"][0]["links"]
        self.assertEqual(link["step"], 1)
        self.assertFalse(link["actor_confirmed"])
