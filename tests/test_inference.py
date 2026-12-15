import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import contextmanager
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch

from app.inference import managed
from app.resources import Guard, Sample, ResourceError, emergency, unchecked

COOL = Sample(48, 41, 1, 5000, 6000, 10000)


@contextmanager
def probe(folder):
    def compute(block):
        path = folder / str(block)
        with path.open("a") as stream:
            stream.write("x")
        if block == 0:
            return os.getpid()
        if block == 2 or path.stat().st_size == 1:
            time.sleep(5)
        return os.getpid()
    yield compute


@contextmanager
def child_probe(folder):
    child = subprocess.Popen([sys.executable, "-c", "import time;time.sleep(30)"])
    try:
        yield lambda: child.pid
    finally:
        child.terminate()
        child.wait()


class WorkerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.reading = COOL
        self.guard = Guard(lambda: self.reading)
        self.guard.poll()
        log = patch("app.resources.write_event")
        log.start()
        self.addCleanup(log.stop)
        log = patch("app.inference.write_event")
        log.start()
        self.addCleanup(log.stop)

    def test_thresholds(self):
        self.assertFalse(emergency(replace(COOL, gpu_c=74, cpu_c=84)))
        self.assertTrue(emergency(replace(COOL, gpu_c=75)))
        self.assertTrue(emergency(replace(COOL, cpu_c=85)))

    def trigger(self, block, count=1, lost=False):
        path = self.path / str(block)

        def simulate():
            for i in range(count):
                deadline = time.monotonic()+6
                while not path.exists() or path.stat().st_size < i+1:
                    if time.monotonic() > deadline:
                        return
                    time.sleep(.02)
                self.reading = replace(COOL, gpu_c=0 if lost else 76)
                self.guard.poll()
                time.sleep(.2)
                self.reading = COOL
                self.guard.poll()
        thread = threading.Thread(target=simulate, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 7)

    def test_restart_only_current_block(self):
        with managed(self.guard, probe, self.path) as run:
            first = run(0)
            self.trigger(1)
            second = run(1)
            self.assertNotEqual(first, second)
            self.assertNotEqual(first, os.getpid())
            self.assertEqual((self.path / "0").read_text(), "x")
            self.assertEqual((self.path / "1").read_text(), "xx")

    def test_retry_limit(self):
        with self.assertRaisesRegex(ResourceError, "Повторное"):
            with managed(self.guard, probe, self.path) as run:
                self.trigger(2, 2)
                run(2)
        self.assertEqual((self.path / "2").read_text(), "xx")

    def test_missing_sensor_never_retries(self):
        with self.assertRaises(ResourceError):
            with managed(self.guard, probe, self.path) as run:
                self.trigger(1, lost=True)
                run(1)
        self.assertEqual((self.path / "1").read_text(), "x")

    def test_soft_pause_preserves_worker_and_stale_data_stops_it(self):
        with managed(self.guard, probe, self.path) as run:
            pid = run(0)
            self.reading = replace(COOL, gpu_c=70)
            self.guard.poll()
            self.assertFalse(run.interrupted.wait(.2))
            self.reading = COOL
            self.guard.poll()
            self.assertEqual(pid, run(0))
            with self.guard.lock:
                self.guard.updated -= 10
            self.assertTrue(run.interrupted.wait(2))
            with self.assertRaises(ResourceError):
                run(0)

    @unittest.skipUnless(os.name == "nt", "Windows job object")
    def test_descendant_exits_on_emergency(self):
        import ctypes
        from ctypes import wintypes
        kernel = ctypes.WinDLL("kernel32")
        kernel.OpenProcess.restype = wintypes.HANDLE
        with managed(self.guard, child_probe, self.path) as run:
            pid = run()
            handle = wintypes.HANDLE(kernel.OpenProcess(0x100000, False, pid))
            self.assertTrue(handle)
            try:
                self.reading = replace(COOL, cpu_c=85)
                self.guard.poll()
                self.assertEqual(kernel.WaitForSingleObject(handle, 3000), 0)
            finally:
                kernel.CloseHandle(handle)

    def test_standard(self):
        with managed(unchecked, probe, self.path) as run:
            self.assertEqual(run(0), os.getpid())
