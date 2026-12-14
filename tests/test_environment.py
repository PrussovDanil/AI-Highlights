import sys
import tomllib
import unittest
from pathlib import Path

import app


class EnvironmentTest(unittest.TestCase):
    def test_runtime(self) -> None:
        root = Path(__file__).resolve().parents[1]
        self.assertEqual(sys.version_info[:2], (3, 11))
        self.assertNotEqual(sys.prefix, sys.base_prefix)
        self.assertEqual(Path(app.__file__).resolve().parent, root / "app")
        project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))["project"]
        self.assertEqual(project["name"], "ai-highlights")
