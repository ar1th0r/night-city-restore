"""Import and launcher compatibility across source and installed layouts."""

import importlib
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

import ncr

ROOT = Path(__file__).resolve().parents[1]


class LayoutTests(unittest.TestCase):
    def test_legacy_imports_alias_the_execution_modules(self):
        modules = {
            "ncr": "night_city_restore.cli",
            **{f"ncr_{name}": f"night_city_restore.core.{name}" for name in
               ("files", "snapshot", "mods", "restore", "recovery", "processes")},
            "ncr_steam": "night_city_restore.steam.plans",
            "ncr_depots": "night_city_restore.steam.depots",
            "ncr_depot_login": "night_city_restore.steam.login",
            "ncr_install": "night_city_restore.setup.install",
            "ncr_setup": "night_city_restore.setup.path",
            "ncr_version": "night_city_restore.version",
        }
        for old, new in modules.items():
            with self.subTest(module=old):
                self.assertIs(importlib.import_module(old), importlib.import_module(new))
        with patch("ncr_files.digest") as digest:
            from night_city_restore.core import files
            files.digest(Path("synthetic"))
            digest.assert_called_once()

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
                                 "from ncr_vortex_loader import load_vortex; "
                                 "assert load_vortex() is ncr_vortex; "
                                 "assert callable(database.Offline)"],
                                cwd=ROOT, capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
