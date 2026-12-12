"""Documented source launchers and normal package imports."""

import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class LayoutTests(unittest.TestCase):
    def test_source_launchers_work_from_an_unrelated_directory(self):
        commands = ([sys.executable, "-B", str(ROOT / "ncr.py"), "--version"],
                    [sys.executable, "-B", str(ROOT / "ncr-vortex"), "--version"],
                    [sys.executable, "-B", str(ROOT / "ncr_install.py"), "--help"],
                    [sys.executable, "-B", str(ROOT / "ncr_setup.py"), "--help"])
        for command in commands:
            with self.subTest(command=Path(command[2]).name):
                result = subprocess.run(command, cwd=ROOT.parent, capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_vortex_import_first_uses_normal_package_imports(self):
        result = subprocess.run([sys.executable, "-B", "-c",
                                 "import ncr_vortex; from ncr_vortex import database; "
                                 "assert callable(database.Offline)"],
                                cwd=ROOT, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
