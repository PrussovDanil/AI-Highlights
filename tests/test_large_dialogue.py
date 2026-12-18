import unittest
from unittest.mock import patch

from app.large_dialogue import WEIGHTS, large_chat


class LargeDialogueTests(unittest.TestCase):
    def test_isolated_weights(self):
        with patch("app.large_dialogue.local_model") as load:
            with large_chat("Vulkan0") as chat:
                self.assertIs(chat, load.return_value.__enter__.return_value.chat)
            load.assert_called_once_with(1, "Vulkan0", weights=WEIGHTS)
            load.return_value.__exit__.assert_called_once()

    def test_no_unmonitored_inference(self):
        from app.large_dialogue import compare_recording
        with self.assertRaises(ValueError):
            list(compare_recording([], [], {}, 10, lambda: None))

    def test_both_orders(self):
        from unittest.mock import Mock
        from app.large_dialogue import compare_recording
        from app.resources import Guard
        rows = [dict(peak=i) for i in range(4)]
        texts = [[str(i)] for i in range(4)]
        labels = {0: 2, 1: 7, 2: 1, 3: 6}
        guard = Mock(spec=Guard)
        with patch("app.inference.managed") as managed, patch("time.sleep"):
            chat = managed.return_value.__enter__.return_value
            chat.return_value = dict(A="подкол", B="повтор", winner="A")
            results = list(compare_recording(rows, texts, labels, 10, guard))
        self.assertEqual(len(results), 2)
        self.assertEqual(chat.call_count, 4)
        self.assertEqual(guard.call_count, 4)
        for row in results:
            self.assertIsNone(row["decision"]["winner"])
