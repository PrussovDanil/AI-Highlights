import unittest
from dataclasses import replace
from unittest.mock import Mock, patch

from app.events import Event
from app.resources import SensorError

from app.resources import Guard, ResourceError, Sample, monitor, sample, state
from app.settings import ConfigError, _runtime

COOL = Sample(44, 40, 3, 6000, 4000, 50000)


class ResourceTests(unittest.TestCase):
    @patch("app.resources.write_event")
    @patch("app.resources.sample")
    def test_start_after_two_transient_errors(self, read, log):
        read.side_effect = [SensorError(Event.SENSOR_GPU, TimeoutError()),
                            SensorError(Event.SENSOR_CPU, OSError()), COOL]
        with monitor("gentle", 0) as guard:
            self.assertEqual(guard.samples, 1)
            self.assertEqual(guard.mode, "ready")
        self.assertEqual(read.call_count, 3)
        log.assert_any_call(Event.SENSOR_GPU)
        log.assert_any_call(Event.SENSOR_CPU)

    def test_late_success_cannot_refresh_stale_sample(self):
        guard = Guard(lambda: COOL)
        with patch("app.resources.time.monotonic", side_effect=[1, 10]):
            guard.poll()
        self.assertEqual(guard.samples, 0)
        with self.assertRaises(ResourceError):
            guard.checkpoint()

    @patch("app.resources.write_event")
    def test_recovery_waits_for_cooling(self, log):
        error = SensorError(Event.SENSOR_CPU, OSError())
        guard = Guard(Mock(side_effect=[COOL, error, replace(COOL, cpu_c=69), COOL]))
        guard.poll()
        updated = guard.updated

        def waiting(delay):
            self.assertEqual(guard.mode, "pause")
            self.assertEqual(guard.updated, updated)
            self.assertEqual(guard.samples, 1)
            return False

        with patch.object(guard.stop, "wait", side_effect=waiting):
            guard.poll()
        self.assertEqual(guard.mode, "pause")
        guard.poll()
        self.assertEqual(guard.mode, "ready")
        self.assertIsNone(guard.error)
        log.assert_any_call(Event.SENSOR_CPU)

    @patch("app.resources.write_event")
    def test_retry_budget_and_expiry(self, log):
        error = SensorError(Event.SENSOR_GPU, TimeoutError())
        guard = Guard(Mock(side_effect=error))
        with patch.object(guard.stop, "wait", return_value=False):
            guard.poll()
        self.assertEqual(guard.read.call_count, 3)
        with self.assertRaises(SensorError):
            guard.checkpoint()
        guard = Guard(Mock(side_effect=[COOL, error, COOL]))
        guard.poll()
        guard.updated -= 9
        guard.poll()
        self.assertEqual(guard.read.call_count, 2)
        self.assertEqual(guard.samples, 1)
        self.assertIsNotNone(guard.error)

    @patch("app.resources.subprocess.run")
    def test_sources(self, run):
        run.return_value.stdout = b"42, 0, 3000"
        with patch("app.resources.cpu_temperature", side_effect=OSError()):
            with self.assertRaisesRegex(SensorError, "ASUS"):
                sample(0)
        run.return_value.stdout = b"N/A, 0, 3000"
        with self.assertRaisesRegex(SensorError, "NVIDIA"):
            sample(0)

    @patch("app.resources.write_event")
    def test_hot_recovery_still_interrupts(self, log):
        guard = Guard(Mock(side_effect=[SensorError(Event.SENSOR_GPU, OSError()),
                                        replace(COOL, gpu_c=75)]))
        with patch.object(guard.stop, "wait", return_value=False):
            guard.poll()
        self.assertEqual((guard.mode, guard.generation), ("pause", 1))

    @patch("app.resources.write_event")
    def test_pre_model_cooling_only_at_start(self, log):
        readings = iter(replace(COOL, cpu_c=c) for c in (71, 69, 68, 71, 70))
        guard = Guard(lambda: next(readings))
        guard.poll(before_model=True)
        self.assertEqual(guard.mode, "pause")
        with patch.object(guard.lock, "wait", side_effect=lambda _: guard.poll()) as wait:
            guard.checkpoint()
        self.assertEqual(wait.call_count, 2)
        guard.poll()
        self.assertEqual(guard.mode, "slow")
        guard.poll(before_model=True)
        self.assertEqual(guard.mode, "slow")

    def test_thresholds(self):
        self.assertEqual(state(COOL), "ready")
        self.assertEqual(state(replace(COOL, cpu_c=69)), "ready")
        for field in (dict(cpu_c=70), dict(cpu_c=79), dict(gpu_c=65), dict(gpu_percent=61)):
            self.assertEqual(state(replace(COOL, **field)), "slow")
        for field in (dict(cpu_c=80), dict(gpu_c=70)):
            self.assertEqual(state(replace(COOL, **field)), "pause")
        for field in (dict(cpu_c=69), dict(gpu_c=59)):
            self.assertEqual(state(replace(COOL, **field), paused=True), "pause")
        self.assertEqual(state(replace(COOL, cpu_c=68, gpu_c=58), paused=True), "ready")

    def test_invalid_or_low(self):
        for field in (dict(cpu_c=0), dict(gpu_c=-1), dict(gpu_percent=101),
                      dict(ram_free_mib=1023), dict(vram_free_mib=255), dict(disk_free_mib=2047)):
            with self.assertRaises(ResourceError):
                state(replace(COOL, **field))

    @patch("app.resources.write_event")
    def test_pause_waits_until_both_cooled(self, log):
        data = iter([replace(COOL, gpu_c=71), replace(COOL, cpu_c=70), COOL])
        guard = Guard(lambda: next(data))
        guard.poll()
        with patch.object(guard.lock, "wait", side_effect=lambda _: guard.poll()) as wait:
            guard.checkpoint()
        self.assertEqual(wait.call_count, 2)
        self.assertEqual(log.call_count, 2)

    def test_proportional_delay(self):
        for mode, expected in (("ready", 0.35), ("slow", 0.75)):
            guard = Guard(lambda: COOL)
            guard.mode, guard.updated, guard.last = mode, 10, 9.5
            with (patch("app.resources.time.monotonic", side_effect=[10, 10, 10, 11, 11, 11]),
                  patch.object(guard.lock, "wait") as wait):
                guard.checkpoint()
                wait.assert_called_once()
                self.assertAlmostEqual(wait.call_args.args[0], expected)

    def test_stale_and_lost_sensor(self):
        guard = Guard(lambda: COOL)
        guard.poll()
        guard.updated -= 10
        with self.assertRaises(ResourceError):
            guard.checkpoint()
        guard.read = lambda: 1 / 0
        guard.poll()
        guard.read = lambda: COOL
        guard.poll()
        with self.assertRaises(ResourceError):
            guard.checkpoint()

    @patch("app.resources.write_event")
    @patch("app.resources.sample", side_effect=ResourceError("missing"))
    def test_no_work_on_sensor_failure(self, read, log):
        with self.assertRaises(ResourceError):
            with monitor("gentle", 0):
                self.fail("work started")
        with monitor("standard", 0) as check:
            check()
        read.assert_called_once_with(0)
        log.assert_called_once()

    @patch("app.resources.subprocess.run")
    def test_missing_nvidia_sensor(self, run):
        run.return_value.stdout = b"N/A, 5, 1234"
        with self.assertRaises(ResourceError):
            sample(0)

    @patch("app.settings.os.cpu_count", return_value=12)
    def test_profile(self, _):
        config = dict(cpu_threads=6, device="cuda", gpu_index=0, compute_type="float16", model="tiny")
        self.assertEqual(_runtime(config.copy()).cpu_threads, 6)
        self.assertEqual(_runtime(dict(config, profile="gentle")).cpu_threads, 2)
        with self.assertRaises(ConfigError):
            _runtime(dict(config, profile="typo"))
