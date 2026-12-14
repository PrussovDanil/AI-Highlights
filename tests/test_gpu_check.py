import io
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from app import gpu_check


class GpuCheckTest(unittest.TestCase):
    def test_missing_model(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            with self.assertRaisesRegex(RuntimeError, "Missing local"):
                gpu_check.check_model(Path(folder))

    def test_missing_packages(self) -> None:
        with tempfile.TemporaryDirectory() as folder, patch("sys.prefix", folder):
            with self.assertRaisesRegex(RuntimeError, "cudnn"):
                gpu_check.configure_cuda()

    @patch("sys.argv", ["gpu_check", "--model", "models/tiny"])
    @patch("sys.stderr", new_callable=io.StringIO)
    @patch("subprocess.run")
    def test_worker(self, run, stderr) -> None:
        run.return_value.returncode = 0
        self.assertEqual(gpu_check.main(), 0)
        self.assertIn("--worker", run.call_args.args[0])
        self.assertIn(str(Path("models/tiny")), run.call_args.args[0])
        run.return_value.returncode = 99
        self.assertEqual(gpu_check.main(), 1)
        self.assertIn("99", stderr.getvalue())
        run.side_effect = subprocess.TimeoutExpired("python", 120)
        self.assertEqual(gpu_check.main(), 1)
        self.assertIn("timed out", stderr.getvalue())
