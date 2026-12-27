import unittest
from dataclasses import replace

from app.recording_progress import CpuLoad, progress_line, slow_reason
from app.resources import Guard, Sample, state


class LoadTests(unittest.TestCase):
    def test_cpu_deltas(self):
        cpu = CpuLoad()
        self.assertIsNone(cpu.update(20, 30, 45))
        self.assertEqual(cpu.update(45, 75, 100), 75)
        self.assertIsNone(cpu.update(45, 75, 100))
        self.assertIsNone(cpu.update(0, 0, 0))
        self.assertEqual(cpu.update(10, 10, 0), 0)

    def test_gpu_threshold_only_for_recording(self):
        s = Sample(51, 43, 85, 4096, 6000, 16000)
        self.assertEqual(state(s), "slow")
        self.assertEqual(state(replace(s, gpu_percent=60)), "ready")
        guard = Guard(lambda: s, gpu_slow_percent=85)
        guard.poll()
        self.assertEqual(guard.mode, "ready")
        self.assertEqual(state(replace(s, gpu_percent=86), gpu_slow_percent=85), "slow")
        self.assertEqual(state(replace(s, cpu_c=70), gpu_slow_percent=85), "slow")
        self.assertEqual(state(replace(s, gpu_c=65), gpu_slow_percent=85), "slow")
        self.assertEqual(state(replace(s, cpu_c=80), gpu_slow_percent=85), "pause")
        self.assertEqual(state(replace(s, gpu_c=70), gpu_slow_percent=85), "pause")
        with self.assertRaises(ValueError):
            state(s, gpu_slow_percent=100)

    def test_display_and_legacy_logs(self):
        p = dict(step=5, i=32, total=70, label="Диалоги 8B")
        s = dict(t=10, cpu_c=46, gpu_c=41, cpu_percent=25, gpu_percent=87,
                 gpu_slow_percent=85, state="slow")
        for width in (80, 120):
            line = progress_line(p, s, 11, width)
            self.assertLessEqual(len(line), width)
            for value in ("CPU 46° 25%", "GPU 41° 87%", "загрузка GPU"):
                self.assertIn(value, line)
        self.assertNotIn("87%", progress_line(p, s, 30))
        self.assertIn("нагрев CPU", slow_reason(dict(s, cpu_c=71, gpu_percent=78)))
        self.assertNotIn("загрузка GPU", slow_reason(dict(s, cpu_c=71, gpu_percent=78)))
        del s["cpu_percent"], s["gpu_slow_percent"]
        self.assertIn("CPU 46° —", progress_line(p, s, 11))
        self.assertIn("загрузка GPU", slow_reason(dict(s, gpu_percent=64)))
