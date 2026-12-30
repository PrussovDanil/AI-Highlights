from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from app.notify_api import ApiError
from app.notify_review import Review
from app.recording_cache import atomic_json, signature
from app.review_offer import prepare


class ReviewTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.active = self.root/"active.json"
        self.api = Mock()
        self.seq = 100

        def call(method, **kwargs):
            self.seq += 1
            return {"message_id": self.seq}

        self.api.call.side_effect = call
        self.review = Review(self.api, 1, 2, self.active)
        p = patch("app.review_offer.collection", return_value=self.root)
        p.start()
        self.addCleanup(p.stop)
        local = patch("app.notify_review.collection", return_value=self.root)
        local.start()
        self.addCleanup(local.stop)
        self.key = self.make(2)

    def make(self, count, existing=True, module="workspace.gap20"):
        rows = [dict(start=i, end=i+1) for i in range(count)]
        key = signature(rows)[:20]
        atomic_json(self.root/"plan.json", rows)
        for i in range(count):
            (self.root/f"{i+1:02}.mp4").write_bytes(b"test")
        ids = list(range(1, count+1)) if existing else None
        button = prepare(module, key, 1, 2, ids, self.active)
        self.assertEqual(button["inline_keyboard"][0][0]["callback_data"], "review:"+key)
        return key

    def press(self, data, mid=0, owner=1):
        msg = {"chat": {"id": 1, "type": "private"}, "message_id": mid}
        query = {"data": data, "id": "q", "message": msg, "from": {"id": owner, "is_bot": False}}
        self.review.handle({"callback_query": query}, False)

    def text(self, text):
        self.seq += 1
        self.review.handle({"message": {"message_id": self.seq, "text": text}}, True)

    def test_owner_stale_skip_edit(self):
        self.press("review:"+self.key, owner=3)
        self.assertFalse(self.active.exists())
        self.press("review:"+self.key)
        mid = self.review.load()["current"]
        self.press("rate:7", mid)
        self.press("rate:9", mid)
        self.assertEqual(self.review.load()["index"], 1)
        self.press("rate:skip", self.review.load()["current"])
        self.assertIsNone(self.review.load()["answers"][1]["answer"])
        self.text("/back")
        self.text("10")
        self.assertEqual([x["answer"] for x in self.review.load()["answers"]], ["7", "10"])

    def test_laughter_is_not_an_edit_score(self):
        self.press("review:"+self.make(4, module="workspace.laugh20"))
        keys = self.api.call.call_args.kwargs["reply_markup"]["inline_keyboard"]
        self.assertEqual([r[0]["text"] for r in keys[:3]], ["Есть смех", "Нет смеха", "Не уверен"])
        mid = self.review.load()["current"]
        self.text("6")
        self.press("rate:8", mid)
        self.assertEqual(self.review.load()["index"], 0)
        self.press("rate:2", mid)
        self.text("3")
        self.text("1")
        self.press("rate:skip", self.review.load()["current"])
        self.assertEqual([x["answer"] for x in self.review.load()["answers"]], ["2", "3", "1", None])

    def test_comment_and_switch(self):
        self.press("review:"+self.key)
        self.press("rate:note", self.review.load()["current"])
        self.text("Комментарий")
        self.text("0")
        self.text("8")
        self.press("review:"+self.make(3))
        self.assertEqual(self.review.load()["index"], 0)
        self.press("review:"+self.key)
        state = Review(self.api, 1, 2, self.active).load()
        self.assertEqual(state["index"], 1)
        self.assertEqual(state["answers"][0], dict(answer="8", note="Комментарий"))
        self.assertIsNone(Review(self.api, 2, 1, self.active).load())

    def test_upload_after_click(self):
        key = self.make(1, False)
        self.api.video.assert_not_called()
        self.api.video.return_value = {"message_id": 55}
        self.press("review:"+key)
        self.text("/review")
        self.api.video.assert_called_once()
        self.assertEqual(self.review.load()["messages"], [55])

    def test_recovery(self):
        self.press("review:"+self.key)
        with patch.object(self.api, "call", side_effect=ApiError(0)), self.assertRaises(ApiError):
            self.text("6")
        self.assertTrue(self.review.load()["pending"])
        self.review.resume()
        self.assertEqual(self.review.load()["answers"][0]["answer"], "6")
        self.assertFalse(self.review.load()["pending"])
