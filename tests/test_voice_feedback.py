import hashlib
import json
import unittest

from app.humor_feedback import HEADER, parse
from app.voice_feedback import merge_note, unpack


class VoiceNotesTest(unittest.TestCase):
    def setUp(self):
        self.selection = b'[{"start":1,"end":9}]'
        self.clip = dict(id=1, time="00:00:01.000 — 00:00:09.000", audio="eA==")
        self.data = dict(version=1, selection=hashlib.sha256(self.selection).hexdigest(),
                         ratings="", clips=[self.clip])

    def test_voice_only(self):
        rows, clips = unpack(self.selection, self.data)
        self.assertEqual(clips, {1: b"x"})
        self.assertFalse(merge_note(rows[1], " "))
        row = merge_note(rows[1], "До этого\nпроиграли")
        parsed, = parse(json.loads(self.selection), HEADER+"\n"+row)
        self.assertEqual(parsed[4], "Голосом — До этого проиграли")
        self.assertIsNone(parsed[3])
        self.assertIsNone(parsed[5])

    def test_preserve_cause_and_comment(self):
        row = unpack(self.selection, self.data)[0][1]+" · причина Реплика — Текст"
        self.data["ratings"] = HEADER+"\n"+row
        text = merge_note(unpack(self.selection, self.data)[0][1], "Добавка")
        parsed, = parse(json.loads(self.selection), HEADER+"\n"+text)
        self.assertEqual(parsed[4], "Текст / Голосом — Добавка")
        self.assertEqual(parsed[9], "Реплика")

    def test_reject_bad_binding(self):
        for patch in (dict(selection="other"), dict(clips=[self.clip]*2),
                      dict(clips=[dict(self.clip, time="changed")]),
                      dict(clips=[dict(self.clip, id=0)]), dict(clips=[dict(self.clip, audio="!")])):
            with self.assertRaises(ValueError):
                unpack(self.selection, self.data | patch)
