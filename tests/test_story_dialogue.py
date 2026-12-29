import unittest

from app.reaction_stories import stories
from app.story_dialogue import linked_start, topic_break


def line(t, text, role="microphone"):
    return dict(start=t, end=t+1, role=role, text=text)


class StoryDialogueTests(unittest.TestCase):
    def test_reply_and_delayed_agreement(self):
        lines = [line(12, "Принёс заряд?", "discord"), line(24, "Ну как бы да")]
        self.assertEqual(linked_start(lines, 20, 26, 40), 11.7)
        self.assertEqual(linked_start(lines, 20, 26, 139), 20)

    def test_no_link_across_unrelated_speech(self):
        lines = [line(12, "Принёс заряд?", "discord"), line(20, "Кстати, отходим"),
                 line(23, "Ну конечно")]
        self.assertEqual(linked_start(lines, 19, 26, 40), 19)

    def test_tactical_call_changes_topic(self):
        lines = [line(28, "Заказали пиццу"), line(32, "Пиццу с сыром", "discord"),
                 line(35, "Оп, слева противник")]
        self.assertEqual(topic_break(lines, 30, 36), 35)
        windows = [dict(start=t-16, end=t+10, peak=t) for t in (30, 36)]
        hits = [dict(peak=t, role="microphone", category="laughter",
                     tier="confident", score=.4) for t in (30, 36)]
        self.assertEqual(len(stories(windows, lines, hits, 60, dialogue=False)), 1)
        a, b = stories(windows, lines, hits, 60)
        self.assertEqual((a["end"], b["start"]), (35, 35))
        self.assertLess(a["peak"], a["end"])
        self.assertLessEqual(b["start"], b["peak"])
        self.assertEqual(windows[0]["end"], 40)

    def test_shared_subject_preserves_story(self):
        lines = [line(28, "Башня горит"), line(35, "Смотри, слева башня")]
        self.assertIsNone(topic_break(lines, 30, 36))

    def test_unrelated_or_flagged_speech_does_not_extend(self):
        lines = [line(12, "Совсем другой разговор"), line(20, "Здесь пусто")]
        self.assertEqual(linked_start(lines, 18, 24, 40), 18)
        lines.insert(1, dict(line(16, "Ты здесь?", "discord"), review=["bad"]))
        self.assertEqual(linked_start(lines, 18, 24, 40), 18)
