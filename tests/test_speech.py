import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from app.speech import groups, readable, recognize


def segment(text: str = "Привет") -> SimpleNamespace:
    word = SimpleNamespace(start=0.1, end=0.55, probability=0.9, word=text)
    return SimpleNamespace(start=0, end=0.6, text=text, words=[word],
                           avg_logprob=-0.1, no_speech_prob=0.05)


class SpeechTests(unittest.TestCase):
    def setUp(self) -> None:
        self.plan = {
            "origin_seconds": "1199/2",
            "vad": [{"start": 3200, "end": 19200}, {"start": 80000, "end": 96000}],
        }
        self.audio = bytes(96000)

    def test_gaps_and_clock(self) -> None:
        model = Mock()
        model.transcribe.side_effect = [([], None), ([segment()], None)]
        track = recognize(model, "discord", self.audio, self.plan)
        self.assertEqual(track["unrecognized"], [{"start": 599.7, "end": 600.7}])
        self.assertEqual(track["segments"][0]["words"][0]["start"], 604.6)
        self.assertEqual(track["segments"][0]["role"], "discord")

    def test_overlapping_roles_are_independent(self) -> None:
        model = Mock()
        model.transcribe.return_value = ([segment("Да да да да да")], None)
        tracks = {r: recognize(model, r, self.audio, self.plan) for r in ("microphone", "discord")}
        text = readable(tracks)
        self.assertEqual(text.count("00:09:59.700"), 2)
        self.assertEqual(text.count("[проверить]"), 4)
        self.assertIn("Discord", text)
        self.assertIn("Микрофон", text)

    def test_silence_skips_decode(self) -> None:
        model = Mock()
        track = recognize(model, "discord", self.audio, {"origin_seconds": "0", "vad": []})
        model.transcribe.assert_not_called()
        self.assertEqual(track["segments"], [])

    def test_zero_duration_word_needs_review(self) -> None:
        model = Mock()
        item = segment()
        item.words[0].end = item.words[0].start
        model.transcribe.return_value = ([item], None)
        track = recognize(model, "microphone", self.audio, self.plan)
        self.assertIn("timing", track["segments"][0]["review"])

    def test_short_pause_preserved(self) -> None:
        intervals = [{"start": 0, "end": 16000}, {"start": 24000, "end": 40000},
                     {"start": 42000, "end": 450000}]
        self.assertEqual(groups(intervals), [(0, 40000), (42000, 450000)])

    def test_slang_is_a_hint_not_a_rewrite(self):
        from app.speech import vocabulary, DECODING
        model = Mock()
        model.transcribe.return_value = ([segment("пароход")], None)
        track = recognize(model, "discord", self.audio, self.plan, hints=vocabulary())
        self.assertIn("ультанул", model.transcribe.call_args.kwargs["hotwords"])
        self.assertEqual(track["segments"][0]["text"], "пароход")
        self.assertNotIn("hotwords", DECODING)

    def test_custom_slang(self):
        import tempfile
        from pathlib import Path
        from app.speech import vocabulary
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "terms.txt"
            path.write_text("# Игроки\nУЛЬТА\nЛэш\nлэш\n", "utf-8-sig")
            self.assertTrue(vocabulary(path).endswith(", Лэш"))
            path.write_text("x" * 100, "utf8")
            with self.assertRaises(ValueError):
                vocabulary(path)
