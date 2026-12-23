import unittest

from app.backend_metrics import compare, summarize
from app.local_llm import CUDA_SERVER, SERVER, server_for


class BackendTests(unittest.TestCase):
    def setUp(self):
        self.calls = [dict(digest="a", predicted_n=2, predicted_ms=100, elapsed=0.2),
                      dict(digest="b", predicted_n=4, predicted_ms=400, elapsed=0.6)]

    def test_weighted_generation_speed(self):
        first, second = compare(self.calls, self.calls)
        self.assertEqual(first, second)
        self.assertEqual(first.tokens_per_second, 12)
        self.assertAlmostEqual(first.median_seconds, 0.4)
        self.assertAlmostEqual(first.active_seconds, 0.8)

    def test_order_and_length(self):
        for other in (self.calls[::-1], self.calls[:1]):
            with self.assertRaises(ValueError):
                compare(self.calls, other)

    def test_invalid_samples(self):
        for change in (dict(predicted_ms=0), dict(elapsed=float("nan")), dict(predicted_n=-1)):
            with self.assertRaises(ValueError):
                summarize([self.calls[0] | change])
        with self.assertRaises(ValueError):
            summarize([])

    def test_device_selection(self):
        self.assertEqual(server_for("none"), SERVER)
        self.assertEqual(server_for("Vulkan0"), SERVER)
        self.assertEqual(server_for("CUDA0"), CUDA_SERVER)
        self.assertNotEqual(CUDA_SERVER.parent, SERVER.parent)
