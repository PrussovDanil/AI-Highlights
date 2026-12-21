import unittest

from app.deadlock_events import observations
from app.video_motion import WIDTH, HEIGHT, FRAMES


def feed(indices, reverse=False):
    frame = bytearray(WIDTH*HEIGHT*3)
    colors = [bytes([240, 220, 205]), bytes([240, 72, 70])]
    if reverse:
        colors.reverse()
    for y in range(42, 47):
        for x, color in zip((14, 55), colors):
            pos = (WIDTH*y+x)*3
            frame[pos:pos+30] = color*10
    empty = bytes(len(frame))
    return b"".join(frame if i in indices else empty for i in range(FRAMES))


class EventsTest(unittest.TestCase):
    def test_team_credit_and_direction(self):
        line = dict(start=14, end=16, role="discord", text="Убил врага")
        event, = observations(feed(range(12, 24)), 10, 14.5, [line])["team_kills"]
        self.assertEqual(event["lead_seconds"], 1.5)
        self.assertEqual(event["player_credit"], "unknown")
        self.assertEqual(event["cues"][0]["role"], "discord")
        late, = observations(feed(range(20, 24)), 10, 14.5, [])["team_kills"]
        self.assertFalse(late["before_laugh"])
        for raw in (feed(range(24)), feed([3, 4]), feed(range(8, 24), True)):
            self.assertFalse(observations(raw, 10, 14.5, [])["team_kills"])

    def test_speech_requires_failure_and_ability(self):
        def line(text):
            return dict(start=15, end=17, role="microphone", text=text)

        lines = [line(t) for t in ["Промахнулся", "Ультанул", "Ультой не промахнулся",
                                   "Кто меня убил?", "Я почти убил его", "Хуком мимо",
                                   "Ульта не сработала", "Хотел сбить ульту, но не успел"]]
        lines.extend([dict(line("Стан мимо"), review=["timing"]),
                      dict(line("Стан мимо"), role="game")])
        reports = observations(feed([]), 10, 14.5, lines)["speech_reports"]
        self.assertEqual([s["kind"] for s in reports],
                         ["ability_failure_report"]*2+["failed_interrupt_story"])
        self.assertFalse(any(s["confirmed"] for s in reports))
