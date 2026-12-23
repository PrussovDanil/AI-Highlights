import json
import unittest
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from app import multipass, night, verified
from app.local_llm import LocalModel


class VerificationTests(unittest.TestCase):
    def setUp(self):
        self.lines = [dict(at=-4, channel="microphone", text="Я хотел уйти. Можно было уйти."),
                      dict(at=-1, channel="discord", text="Да")]
        self.source = multipass.evidence(self.lines, {})

    def test_veto_and_uncertainty(self):
        roles = dict(goal="p1", action="p2", outcome="p3", missed="p2")
        chat = Mock(return_value=dict(goal="unknown", action="yes", outcome="yes", missed="yes"))
        result = verified.verify(chat, self.source, roles)
        self.assertEqual(result["accepted"], {})
        self.assertEqual(result["rejected"], dict(goal="unknown", action="hypothetical",
                                                  outcome="short", missed="conflict"))

    def test_no_intention_as_outcome(self):
        roles = dict(goal="p1", action="0", outcome="p1", missed="0")
        result = verified.verify(Mock(return_value=dict.fromkeys(roles, "yes")), self.source, roles)
        self.assertEqual(result["accepted"], {"goal": "p1"})
        self.assertEqual(result["rejected"], {"outcome": "intention"})

    def test_context_boundaries_and_flags(self):
        segment = dict(role="microphone", review=[], words=[
            dict(start=39, end=40, word="cut"), dict(start=40, end=41, word="early"),
            dict(start=70, end=71, word=" late"), dict(start=79, end=81, word="overlap")])
        tracks = dict(microphone=dict(segments=[segment, segment | dict(review=["timing"])]),
                      discord=dict(segments=[]))
        self.assertEqual(verified.history(tracks, 100, 80, 60)[0]["text"], "early late")
        self.assertEqual(verified.history(tracks, 100, 80, 30)[0]["text"], "late")
        with self.assertRaises(ValueError):
            verified.history(tracks, 100, 80, 15)

    def test_long_text_and_separate_history(self):
        chat = Mock(return_value=dict(contrast="?", ref="p1", why="я"*250, cause="game"))
        earlier = [dict(at=-35, channel="discord", text="привет", comment="hidden")]
        verified.explain(chat, self.source, {}, earlier, {})
        _, body, schema = chat.call_args.args
        self.assertEqual(body["phrases"], self.source["phrases"])
        self.assertNotIn("hidden", str(body))
        self.assertNotIn("привет", str(body["phrases"]))
        self.assertEqual(schema["properties"]["why"]["maxLength"], 320)
        chat.return_value["why"] = "x"*321
        with self.assertRaises(ValueError):
            verified.explain(chat, self.source, {}, [], {})

    def test_completion_budget_is_opt_in(self):
        api = LocalModel(1, "")
        api.request = Mock(return_value=dict(content="{}"))
        api.chat("", {}, {})
        self.assertEqual(api.request.call_args.args[1]["n_predict"], 256)
        api.chat("", {}, {}, max_tokens=verified.TOKENS)
        self.assertEqual(api.request.call_args.args[1]["n_predict"], 640)
        with self.assertRaises(ValueError):
            api.chat("", {}, {}, max_tokens=10000)

    def test_separate_checkpoint_for_audit_and_resume(self):
        scenes = {"a": self.lines}
        calls = []

        def chat(prompt, body, schema):
            calls.append(body)
            if "outcome" in schema["properties"] and "proposed" not in body:
                return dict(goal="p1", action="p2", outcome="p3", missed="0")
            return {k: v.get("enum", ["test"])[0] for k, v in schema["properties"].items()}

        with TemporaryDirectory() as tmp, patch("app.night.verify_device"), \
                patch("app.night.awake", return_value=nullcontext()), \
                patch("app.night.monitor", return_value=nullcontext(Mock())), \
                patch("app.night.managed", return_value=nullcontext(chat)), \
                patch("app.night.Session.check"), patch("app.night.Session.wait"):
            folder = Path(tmp)
            args = dict(folder=folder, scenes=scenes, minutes=1, smoke=False, terms={}, detailed=True)
            self.assertEqual(night.run(**args)["ok"], 14)
            self.assertEqual(night.run(**args)["reused"], 14)
            self.assertEqual(len(calls), 14)
            self.assertEqual(set(calls[4]["roles"]), {"goal", "action", "outcome"})
            self.assertEqual(set(calls[5]["roles"]), {"goal"})
            self.assertIn("исключено", (folder / "review.html").read_text(encoding="utf8"))
            self.assertEqual(json.loads((folder / "8-a-audit.json").read_bytes())["state"], "ok")
