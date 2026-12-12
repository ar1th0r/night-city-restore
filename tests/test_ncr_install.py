"""Private setup tests: synthetic archives and mocked installs, never user PATH/data."""

import hashlib
import io
import json
import os
import stat
import subprocess
import tempfile
import unittest
import zipfile
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from night_city_restore.setup import install as installer
from ncr_vortex import runtime


class ArchiveTests(unittest.TestCase):
    def test_pinned_download_hash_is_checked_before_extraction(self):
        class Response(io.BytesIO):
            url = "https://nodejs.org/dist/v24.24.0/node-v24.24.0-win-x64.zip"
        with tempfile.TemporaryDirectory(prefix="ncr-download-") as temporary:
            target = Path(temporary) / "node.zip"
            manifest = json.loads((installer.RESOURCES / "node-runtime.json").read_text())
            manifest["sha256"] = hashlib.sha256(b"synthetic archive").hexdigest()
            with patch.object(installer.urllib.request, "urlopen", return_value=Response(b"synthetic archive")):
                installer.download_node(manifest, target)
            self.assertEqual(target.read_bytes(), b"synthetic archive")
            target.unlink()
            with patch.object(installer.urllib.request, "urlopen", return_value=Response(b"wrong archive")):
                with self.assertRaisesRegex(ValueError, "checksum"):
                    installer.download_node(manifest, target)

    def test_archive_rejects_traversal_symlinks_and_foreign_prefix_before_writes(self):
        with tempfile.TemporaryDirectory(prefix="ncr-extract-") as temporary:
            root = Path(temporary).resolve()
            for name in ("node-v24.24.0-win-x64/../escape", "another/node.exe", "node-v24.24.0-win-x64/link"):
                archive = root / "input.zip"
                with zipfile.ZipFile(archive, "w") as output:
                    item = zipfile.ZipInfo(name)
                    if name.endswith("/link"):
                        item.create_system = 3; item.external_attr = (stat.S_IFLNK | 0o777) << 16
                    output.writestr(item, b"not executable")
                with self.assertRaises(ValueError):
                    installer.extract_node(archive, root / "node", "v24.24.0")
                self.assertFalse((root / "node").exists())
                self.assertFalse((root / "escape").exists())

    def test_valid_synthetic_archive_extracts_without_execution(self):
        with tempfile.TemporaryDirectory(prefix="ncr-extract-") as temporary:
            root = Path(temporary).resolve()
            archive = root / "input.zip"
            with zipfile.ZipFile(archive, "w") as output:
                output.writestr("node-v24.24.0-win-x64/node.exe", b"synthetic executable bytes")
                output.writestr("node-v24.24.0-win-x64/LICENSE", b"synthetic license")
            installer.extract_node(archive, root / "node", "v24.24.0")
            self.assertEqual((root / "node/node.exe").read_bytes(), b"synthetic executable bytes")

    def test_archived_bridge_manifest_matches_all_preserved_files(self):
        archive = Path(__file__).resolve().parents[1] / "archive/vortex-bridge-2026-12-11.zip"
        with zipfile.ZipFile(archive) as source:
            manifest = json.loads(source.read("ARCHIVE-MANIFEST.json"))
            self.assertIsNone(source.testzip())
            for name, expected in manifest["files"].items():
                self.assertEqual(hashlib.sha256(source.read(name)).hexdigest(), expected)
            self.assertIn("vortex-bridge/owner.py", manifest["files"])
            self.assertIn("vortex-bridge/index.js", manifest["files"])


@unittest.skipUnless(os.name == "nt", "Windows private ACL setup required")
class PrivateSetupTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ncr-private-setup-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        self.package = self.root / "package"
        self.package.mkdir(); (self.package / "pyproject.toml").write_text("# synthetic package\n")
        self.target = self.root / "managed-tools"

    def fake_extract(self, archive, destination, version):
        destination.mkdir(parents=True)
        (destination / "node.exe").write_bytes(b"not executed")
        npm = destination / "node_modules/npm/bin/npm-cli.js"
        npm.parent.mkdir(parents=True); npm.write_text("// not executed")

    def fake_venv(self, folder):
        python = folder / "Scripts/python.exe"
        python.parent.mkdir(parents=True); python.write_bytes(b"not executed")

    def mocked_install(self, probe_error=None):
        version = json.loads((installer.RESOURCES / "node-runtime.json").read_text())["version"]
        def fake_run(command, **kwargs):
            self.assertFalse(any(str(part).lower().endswith("vortex.exe") for part in command))
            return subprocess.CompletedProcess(command, 0, stdout=version + "\n", stderr="")
        with (patch.object(installer, "download_node", side_effect=lambda spec, path: path.write_bytes(b"synthetic zip")),
              patch.object(installer, "extract_node", side_effect=self.fake_extract),
              patch.object(installer, "run", side_effect=fake_run) as called,
              patch.object(installer, "probe_runtime", side_effect=probe_error),
              patch.object(installer.venv, "EnvBuilder") as builder,
              patch.object(installer, "add_user_path", side_effect=AssertionError("No actual PATH updates in tests")),
              redirect_stdout(io.StringIO())):
            builder.return_value.create.side_effect = self.fake_venv
            release = installer.install(self.package, self.target, register_path=False)
            commands = [call.args[0] for call in called.call_args_list]
        self.assertTrue(any("--ignore-scripts" in command for command in commands))
        return release

    def test_private_install_publishes_only_complete_release_and_relative_launchers(self):
        release = self.mocked_install()
        pointer = json.loads((self.target / "current.json").read_text())
        self.assertEqual(pointer["release"], release.name)
        self.assertTrue((release / "complete.json").is_file())
        launcher = (self.target / "bin/ncr-vortex.cmd").read_text()
        self.assertIn("%~dp0..\\versions\\", launcher)
        self.assertIn("-m ncr_vortex", launcher)
        self.assertNotIn(str(self.root), launcher)
        with patch.object(runtime, "install_root", return_value=self.target), patch.dict(os.environ, {"NCR_VORTEX_RUNTIME": ""}):
            self.assertEqual(runtime.default_runtime(), release / "runtime")
        self.assertFalse((self.target / ".setup.lock").exists())

    def test_failed_runtime_probe_preserves_previous_pointer_and_launchers(self):
        previous = self.mocked_install()
        pointer = (self.target / "current.json").read_bytes()
        launchers = (self.target / "bin/ncr.cmd").read_bytes()
        with self.assertRaisesRegex(ValueError, "synthetic failure"):
            self.mocked_install(ValueError("synthetic failure"))
        self.assertEqual((self.target / "current.json").read_bytes(), pointer)
        self.assertEqual((self.target / "bin/ncr.cmd").read_bytes(), launchers)
        self.assertTrue((previous / "complete.json").exists())

    def test_unmanaged_target_is_not_modified(self):
        self.target.mkdir(); important = self.target / "keep.txt"; important.write_bytes(b"keep")
        with self.assertRaisesRegex(ValueError, "ownership marker"):
            installer.install(self.package, self.target, register_path=False)
        self.assertEqual(important.read_bytes(), b"keep")
        self.assertEqual(list(self.target.iterdir()), [important])

    def test_new_private_root_sets_current_user_owner_before_validation(self):
        from ncr_vortex import windows
        root = self.root / "new-private-root"
        root.mkdir()
        windows.protect_created_directory(root)
        script = ("$a=[IO.Directory]::GetAccessControl($env:NCR_TEST_ACL_ROOT); "
                  "[Console]::WriteLine($a.GetOwner([Security.Principal.SecurityIdentifier]).Value+'|'+"
                  "$a.AreAccessRulesProtected+'|'+@($a.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier])).Count)")
        result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                                env={**os.environ, "NCR_TEST_ACL_ROOT": str(root)}, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(result.stdout.strip(), windows.user_sid() + "|True|1")
        windows.private_directory(root)

    def test_new_private_root_removes_explicit_foreign_grants(self):
        from ncr_vortex import windows
        root = self.root / "new-root-with-extra-grant"
        root.mkdir()
        subprocess.run(["icacls", str(root), "/grant:r", "*S-1-1-0:(OI)(CI)R"],
                       check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        with self.assertRaises(ValueError):
            windows.private_directory(root)
        windows.protect_created_directory(root)
        windows.private_directory(root)


if __name__ == "__main__": unittest.main()
