"""Documented source launchers and normal package imports."""

import subprocess
import sys
import unittest
import io
import os
import runpy
import shutil
import tempfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from ncr.setup import install

ROOT = Path(__file__).resolve().parents[1]


class LayoutTests(unittest.TestCase):
    def test_source_launchers_work_from_an_unrelated_directory(self):
        commands = ([sys.executable, "-B", str(ROOT / "ncr.py"), "--version"],
                    [sys.executable, "-B", str(ROOT / "ncr-vortex.py"), "--version"],
                    [sys.executable, "-B", str(ROOT / "src/ncr/setup"), "--help"])
        for command in commands:
            with self.subTest(command=Path(command[2]).name):
                result = subprocess.run(command, cwd=ROOT.parent, capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_vortex_import_first_uses_normal_package_imports(self):
        result = subprocess.run([sys.executable, "-B", "-c",
                                 "import ncr_vortex; from ncr_vortex import database; "
                                 "assert callable(database.Offline)"],
                                cwd=ROOT / "src", capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_public_module_names_work_from_the_checkout(self):
        for module in ("ncr", "ncr-vortex"):
            for option in ("--help", "--version"):
                with self.subTest(module=module, option=option):
                    result = subprocess.run([sys.executable, "-B", "-m", module, option], cwd=ROOT,
                                            capture_output=True, text=True, timeout=30)
                    self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                    if option == "--version":
                        from ncr.version import __version__
                        self.assertEqual(result.stdout.strip(), f"{module} {__version__}")

    def test_core_package_imports_from_the_checkout_without_shadowing(self):
        result = subprocess.run([sys.executable, "-B", "-c",
                                 "import ncr; from ncr import cli; "
                                 "from ncr.core import files; "
                                 "assert callable(cli.main) and callable(files.digest)"],
                                cwd=ROOT, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    @unittest.skipUnless(os.name == "nt", "Windows batch launchers required")
    def test_batch_launchers_forward_arguments_from_a_source_path_with_spaces(self):
        with tempfile.TemporaryDirectory(prefix="ncr-source-launchers-") as temporary:
            root = Path(temporary)
            source = root / "Source with spaces"
            source.mkdir()
            shutil.copytree(ROOT / "src", source / "src", ignore=shutil.ignore_patterns("__pycache__"))
            for name in ("ncr.py", "ncr-vortex.py", "ncr.cmd", "ncr-vortex.cmd", "setup.cmd"):
                shutil.copyfile(ROOT / name, source / name)
            for name in ("ncr.cmd", "ncr-vortex.cmd", "setup.cmd"):
                for option, expected in (("--help", 0), ("--invalid-test-option", 2)):
                    with self.subTest(launcher=name, option=option):
                        result = subprocess.run(["cmd", "/d", "/c", str(source / name), option], cwd=root,
                                                capture_output=True, text=True, timeout=30)
                        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)

    @unittest.skipUnless(os.name == "nt", "Windows private setup required")
    def test_setup_source_entry_selects_the_checkout_without_installing(self):
        with tempfile.TemporaryDirectory(prefix="ncr-setup-entry-") as temporary:
            target = Path(temporary) / "unused-target"
            with (patch.object(install, "install", return_value=target) as mocked,
                  patch.object(sys, "argv", ["setup", "--target", str(target), "--no-path"]),
                  redirect_stdout(io.StringIO()), self.assertRaises(SystemExit) as result):
                runpy.run_path(str(ROOT / "src/ncr/setup/__main__.py"), run_name="__main__")
            self.assertEqual(result.exception.code, 0)
            mocked.assert_called_once_with(ROOT, target, register_path=False)
            self.assertFalse(target.exists())
