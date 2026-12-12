"""Synthetic snapshot schema, inspection and offline capture regressions."""

import copy
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack, nullcontext, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from night_city_restore import cli as ncr
from night_city_restore.core import mods
import ncr_vortex
from tests import test_ncr as fixtures
from night_city_restore.core.snapshot import load_state


def observation(game, staging):
    return {"selection": "active", "generation": 3, "roots": {"game": str(game), "staging": str(staging)},
            "view": {"vortexVersion": "2.12.0", "exporterVersion": "0.3.0",
                     "observedAt": "2026-12-11T00:00:00Z", "payload": {
                         "profile": {"id": "stable", "name": "Synthetic Stable", "active": True},
                         "needToDeploy": True, "mods": [
                             {"id": "a.dot", "managerRecord": True, "entryPresent": True, "enabled": True,
                              "installationPath": "mod package", "installationState": "installed", "name": "Alpha"},
                             {"id": "disabled", "managerRecord": False, "entryPresent": True, "enabled": False},
                             {"id": "absent", "managerRecord": True, "entryPresent": False, "enabled": None,
                              "installationPath": "other", "installationState": "installed"}]}}}


class MetadataTests(unittest.TestCase):
    setUp = fixtures.NightCityRestoreTests.setUp
    write = staticmethod(fixtures.NightCityRestoreTests.write)
    snapshot = fixtures.NightCityRestoreTests.snapshot
    cli = fixtures.NightCityRestoreTests.cli

    def run_capture(self, provider=None, *extra, expected=0):
        provider = provider or (lambda *args: observation(self.game, self.stage))
        output = io.StringIO()
        with patch.object(ncr, "capture_profile", side_effect=lambda *a, **k: provider(*a)), redirect_stdout(output), redirect_stderr(output):
            result = ncr.main(["--safe", "--sync-vortex", "--game", str(self.game), "--steam", str(self.steam),
                               "--staging", str(self.stage), "--settings", str(self.settings),
                               "--store", str(self.store), *extra])
        self.assertEqual(result, expected, output.getvalue())
        return output.getvalue()

    def test_schema2_roundtrip_and_file_only_apply(self):
        self.run_capture()
        snapshot = self.snapshot()
        _, state, _ = load_state(self.store, snapshot.name)
        self.assertEqual(state["schema"], 2)
        metadata = mods.load_component(snapshot, state)
        self.assertEqual([row["enabled"] for row in metadata["mods"]], [True, False, None])
        self.assertEqual(metadata["profile"]["id"], "stable")
        self.assertEqual(metadata["fileBinding"], mods.binding(state))
        self.cli("--verify", snapshot.name)
        self.mod.write_bytes(b"changed live mod")
        self.cli("--apply", snapshot.name)
        self.assertEqual(self.mod.read_bytes(), b"test mod")
        self.assertTrue(os.path.samefile(self.mod, self.staged_mod))

    def test_schema1_unchanged_readable_and_restorable(self):
        self.cli("--safe")
        snapshot = self.snapshot()
        _, state, _ = load_state(self.store, snapshot.name)
        self.assertEqual(state["schema"], 1)
        self.assertNotIn("components", state)
        self.assertFalse((snapshot / "mods.json").exists())
        self.cli("--verify", snapshot.name)
        self.cli("--apply", snapshot.name, "--output-game", self.root / "standalone")

    def test_missing_corrupt_unsupported_or_rebound_metadata_fails_before_apply(self):
        self.run_capture()
        snapshot = self.snapshot()
        state = ncr.read_json(snapshot / "state.json")
        metadata = (snapshot / "mods.json").read_bytes()
        for fault in ("missing", "hash", "version", "path", "binding", "schema"):
            with self.subTest(fault=fault):
                changed = copy.deepcopy(state)
                (snapshot / "mods.json").write_bytes(metadata)
                if fault == "missing":
                    (snapshot / "mods.json").unlink()
                elif fault == "hash":
                    (snapshot / "mods.json").write_bytes(metadata.replace(b"Alpha", b"Omega"))
                elif fault in ("version", "binding"):
                    document = json.loads(metadata)
                    document["formatVersion" if fault == "version" else "fileBinding"] = 2 if fault == "version" else "0" * 64
                    data = mods.encoded(document)
                    (snapshot / "mods.json").write_bytes(data)
                    changed["components"]["mods"].update(size=len(data), sha256=hashlib.sha256(data).hexdigest())
                elif fault == "path":
                    changed["components"]["mods"]["path"] = "../mods.json"
                else:
                    changed["schema"] = 1
                ncr.write_json(snapshot / "state.json", changed)
                self.cli("--apply", snapshot.name, "--dry-run", expected=1)
                self.assertEqual(self.mod.read_bytes(), b"test mod")
                self.assertFalse(list(self.store.glob("restore-*")))
        ncr.write_json(snapshot / "state.json", state)
        (snapshot / "mods.json").write_bytes(metadata)

    def test_capture_changes_reject_publication(self):
        for target in (self.mod, self.settings, self.game.parent.parent / "appmanifest_1091500.acf"):
            original = target.read_bytes()
            def change(*args):
                target.write_bytes(original + b"changed")
                return observation(self.game, self.stage)
            self.run_capture(change, expected=1)
            self.assertFalse(list(self.store.glob("state-*")))
            self.assertFalse(list(self.store.glob("*.partial")))
            target.write_bytes(original)

    def test_failed_or_cancelled_capture_does_not_publish(self):
        for error, code in ((ValueError("metadata changed"), 1), (TimeoutError("busy deadline"), 1),
                            (KeyboardInterrupt(), 130)):
            self.run_capture(lambda *args: (_ for _ in ()).throw(error), expected=code)
            self.assertFalse(list(self.store.glob("state-*")))
            self.assertFalse(list(self.store.glob("*.partial")))
            self.assertFalse((self.store / ".ncr.lock").exists())

    def test_invalid_component_is_removed_before_publication(self):
        broken = observation(self.game, self.stage)
        broken["view"]["payload"]["mods"][0]["installationPath"] = "../escape"
        self.run_capture(lambda *args: broken, expected=1)
        self.assertFalse(list(self.store.glob("state-*")))
        self.assertFalse(list(self.store.glob("*.partial")))

    def test_existing_process_guard_blocks_provider_before_start(self):
        with patch.object(ncr, "guard_processes", side_effect=ValueError("Close Vortex")):
            def unexpected(*args):
                self.fail("Capture must not start when an existing client is open")
            self.run_capture(unexpected, expected=1)


class SnapshotModsTests(unittest.TestCase):
    setUp = fixtures.NightCityRestoreTests.setUp
    write = staticmethod(fixtures.NightCityRestoreTests.write)
    snapshot = fixtures.NightCityRestoreTests.snapshot
    cli = fixtures.NightCityRestoreTests.cli
    run_capture = MetadataTests.run_capture

    def inspect(self, name, *options, expected=0, store=None):
        output, error = io.StringIO(), io.StringIO()
        forbidden = AssertionError("Snapshot inspection must not discover, launch or lock an installation")
        with (patch.object(ncr, "steam_root", side_effect=forbidden),
              patch.object(ncr, "game_paths", side_effect=forbidden),
              patch.object(ncr, "guard_processes", side_effect=forbidden),
              patch.object(ncr, "capture_profile", side_effect=forbidden),
              patch.object(ncr, "lock", side_effect=forbidden),
              patch.object(ncr.subprocess, "Popen", side_effect=forbidden),
              redirect_stdout(output), redirect_stderr(error)):
            result = ncr.main(["--mods", name, "--store", str(store or self.store), *options])
        self.assertEqual(result, expected, output.getvalue() + error.getvalue())
        return output.getvalue(), error.getvalue()

    def replace_component(self, snapshot, value):
        data = mods.encoded(value)
        (snapshot / "mods.json").write_bytes(data)
        state = ncr.read_json(snapshot / "state.json")
        state["components"]["mods"].update(formatVersion=value["formatVersion"], size=len(data),
                                          sha256=hashlib.sha256(data).hexdigest())
        ncr.write_json(snapshot / "state.json", state)

    def test_both_component_formats_and_read_only_historical_inspection(self):
        self.run_capture()
        snapshot = self.snapshot()
        metadata = ncr.read_json(snapshot / "mods.json")
        metadata["profile"]["name"] = "Synthetic Grüße 東京"
        metadata["mods"][0]["version"] = "1.0"
        for version in (1, 2):
            if version == 2:
                metadata.update(formatVersion=2, handoff={"method": "closed-db-copy-v1", "databaseSha256": "0" * 64})
                metadata["source"]["exporterVersion"] = "0.4.0-offline"
            self.replace_component(snapshot, metadata)
            before = {p.relative_to(snapshot).as_posix(): (p.stat().st_size, p.stat().st_mtime_ns, p.read_bytes())
                      for p in snapshot.rglob("*") if p.is_file()}
            # Today's live files differ; the report must still use the captured observation.
            self.mod.write_bytes(b"new live bytes")
            output, error = self.inspect(snapshot.name, "--json")
            self.assertEqual(error, "")
            report = json.loads(output)
            self.assertEqual(report["formatVersion"], 1)
            self.assertEqual(report["metadataFormat"], version)
            self.assertEqual(report["coverage"], "captured-profile")
            self.assertEqual(report["profile"]["name"], "Synthetic Grüße 東京")
            self.assertEqual(report["counts"], {"enabled": 1, "disabled": 1, "unspecified": 1,
                                                "managerRecords": 2, "profileOnlyReferences": 1})
            rows = {row["id"]: row for row in report["mods"]}
            self.assertEqual(rows["a.dot"]["stagingFiles"], 1)
            self.assertEqual(rows["a.dot"]["recordedHardlinks"], 1)
            self.assertIsNone(rows["disabled"]["installed"])
            self.assertIsNone(rows["disabled"]["stagingFiles"])
            self.assertEqual(rows["absent"]["stagingPayload"], "not-captured")
            self.assertIsNone(rows["absent"]["enabled"])
            self.assertFalse(rows["absent"]["effectiveEnabled"])
            human, _ = self.inspect(snapshot.name)
            self.assertIn("Enabled (1)", human)
            self.assertIn("Explicitly disabled (1)", human)
            self.assertIn("No profile entry (effectively disabled) (1)", human)
            self.assertIn("Manager record missing", human)
            after = {p.relative_to(snapshot).as_posix(): (p.stat().st_size, p.stat().st_mtime_ns, p.read_bytes())
                     for p in snapshot.rglob("*") if p.is_file()}
            self.assertEqual(after, before)
            self.assertFalse((self.store / ".ncr.lock").exists())

    def test_legacy_state_reports_unknown_instead_of_an_empty_mod_list(self):
        self.cli("--safe")
        snapshot = self.snapshot()
        output, _ = self.inspect(snapshot.name, "--json")
        report = json.loads(output)
        self.assertEqual(report["coverage"], "legacy-files-only")
        self.assertIsNone(report["profile"])
        self.assertIsNone(report["metadataFormat"])
        self.assertIsNone(report["counts"]["enabled"])
        self.assertIsNone(report["counts"]["disabled"])
        self.assertGreater(report["fileCounts"]["staging"], 0)
        human, _ = self.inspect(snapshot.name)
        self.assertIn("Profile: not captured (legacy state)", human)
        self.assertIn("status: unknown", human)
        self.assertNotIn("Enabled (0)", human)
        self.assertFalse((snapshot / "mods.json").exists())

    def test_captured_empty_profile_is_distinct_from_legacy_unknown(self):
        captured = observation(self.game, self.stage)
        captured["view"]["payload"]["profile"].update(name="Vanilla", active=False)
        captured["selection"] = "explicit"
        captured["view"]["payload"]["mods"] = []
        self.run_capture(lambda *args: captured)
        report = json.loads(self.inspect(self.snapshot().name, "--json")[0])
        self.assertEqual(report["coverage"], "captured-profile")
        self.assertEqual(report["counts"]["enabled"], 0)
        self.assertEqual(report["counts"]["disabled"], 0)
        self.assertEqual(report["profile"]["selection"], "explicit")
        self.assertFalse(report["profile"]["active"])
        human, _ = self.inspect(self.snapshot().name)
        self.assertIn("active at capture: no", human)

    def test_payload_prefix_empty_folder_and_unattributed_files(self):
        self.write(self.stage / "mod package extra/unattributed.bin", b"extra")
        (self.stage / "other").mkdir()
        captured = observation(self.game, self.stage)
        captured["view"]["payload"]["mods"].append({"id": "missing", "managerRecord": True,
            "entryPresent": True, "enabled": True, "installationState": "installed", "installationPath": "missing"})
        self.run_capture(lambda *args: captured)
        report = json.loads(self.inspect(self.snapshot().name, "--json")[0])
        rows = {row["id"]: row for row in report["mods"]}
        self.assertEqual(rows["a.dot"]["stagingFiles"], 1)
        self.assertEqual(rows["absent"]["stagingPayload"], "empty-directory")
        self.assertEqual(rows["missing"]["status"], "enabled")
        self.assertEqual(rows["missing"]["stagingPayload"], "not-captured")
        self.assertEqual(rows["missing"]["recordedHardlinks"], 0)
        self.assertEqual(report["unattributedStagingFiles"], 1)

    def test_invalid_required_component_fails_without_partial_or_legacy_output(self):
        self.run_capture()
        snapshot = self.snapshot()
        original_state = (snapshot / "state.json").read_bytes()
        original_metadata = (snapshot / "mods.json").read_bytes()
        for fault in ("missing", "hash", "unsupported", "binding"):
            with self.subTest(fault=fault):
                (snapshot / "state.json").write_bytes(original_state)
                (snapshot / "mods.json").write_bytes(original_metadata)
                if fault == "missing":
                    (snapshot / "mods.json").unlink()
                elif fault == "hash":
                    (snapshot / "mods.json").write_bytes(original_metadata.replace(b"Alpha", b"Omega"))
                else:
                    metadata = json.loads(original_metadata)
                    metadata["formatVersion" if fault == "unsupported" else "fileBinding"] = 99 if fault == "unsupported" else "0" * 64
                    self.replace_component(snapshot, metadata)
                output, error = self.inspect(snapshot.name, "--json", expected=1)
                self.assertEqual(output, "")
                self.assertIn("ncr:", error)

    def test_report_hashes_metadata_once_but_does_not_hash_game_payloads(self):
        self.run_capture()
        snapshot = self.snapshot()
        from night_city_restore.core import snapshot as snapshots
        original_digest = snapshots.digest
        def metadata_only(path):
            self.assertEqual(path, snapshot / "mods.json")
            return original_digest(path)
        exe = snapshot / "game" / ncr.EXE
        exe.write_bytes(b"x" * exe.stat().st_size)
        with patch.object(snapshots, "digest", side_effect=metadata_only) as hashed:
            output, _ = self.inspect(snapshot.name, "--json")
        self.assertEqual(json.loads(output)["coverage"], "captured-profile")
        self.assertEqual(hashed.call_count, 1)

    def test_missing_store_invalid_name_and_empty_name_never_fall_through_to_save(self):
        missing = self.root / "nonexistent-store"
        for name in ("state-missing", "../state-escape", ""):
            self.inspect(name, expected=1, store=missing)
            self.assertFalse(missing.exists())

    def test_invalid_cli_combinations_fail_before_snapshot_or_installation_access(self):
        cases = (["--mods"], ["--mods", "state-example", "--safe"],
                 ["--mods", "state-example", "--sync-vortex"], ["--mods", "state-example", "--game-version", "2.5"],
                 ["--mods", "state-example", "--game", "missing"], ["--mods", "state-example", "--dry-run"],
                 ["--mods", "state-example", "--output-game", "missing"], ["--mods", "state-example", "--vortex-data", "missing"])
        for argv in cases:
            with patch.object(ncr, "snapshot_report", side_effect=AssertionError("No reads before validation")), redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as result:
                    ncr.main(argv)
                self.assertEqual(result.exception.code, 2)


class MetadataValidationTests(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "Windows package runtime required")
    def test_vortex_package_import_works_without_cli_imports(self):
        result = subprocess.run([sys.executable, "-B", "-c",
                                 "from ncr_vortex import capture_profile; "
                                 "assert callable(capture_profile)"],
                                cwd=Path(__file__).resolve().parents[1], capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_untrusted_fields_types_paths_and_limits(self):
        state = {"files": {}, "folders": {}, "links": {}, "settings": None}
        good = mods.component(observation(Path("game"), Path("staging")), state)
        changes = [lambda v: v.update(formatVersion=True), lambda v: v.update(secret="private"),
                   lambda v: v["mods"][0].update(enabled="false"),
                   lambda v: v["mods"][2].update(enabled=False),
                   lambda v: v["mods"][0].update(installationPath="CON"),
                   lambda v: v["mods"][2].update(installationPath="MOD PACKAGE"),
                   lambda v: v["mods"].append(v["mods"][0]),
                   lambda v: v["profile"].update(active=False),
                   lambda v: v["handoff"].update(generation=True),
                   lambda v: v["mods"][0].update(name="x" * 4097),
                   lambda v: v["source"].update(observedAt="yesterday")]
        for change in changes:
            value = copy.deepcopy(good)
            change(value)
            with self.assertRaises(ValueError):
                mods.validate(value)
        self.assertEqual(mods.validate(good), good)

    def test_invalid_cli_combinations_fail_before_provider_or_discovery(self):
        for argv in (["--apply", "state-example", "--sync-vortex", "--vortex-profile", "id"], ["--plan", "--sync-vortex"],
                     ["--safe", "--sync-vortex", "--game-version", "2.0"], ["--safe", "--vortex-profile", "id"],
                     ["--safe", "--sync-vortex", "--vortex-profile", ""]):
            with patch.object(ncr, "capture_profile") as provider, redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as result:
                    ncr.main(argv)
                self.assertEqual(result.exception.code, 2)
                provider.assert_not_called()


class ProviderRoutingTests(unittest.TestCase):
    def test_provider_validates_roots_and_selection_without_installation_access(self):
        from ncr_vortex import database
        with tempfile.TemporaryDirectory(prefix="ncr-provider-") as temporary:
            root = Path(temporary).resolve()
            result = observation(root / "game", root / "staging")
            selected = {**result["view"]["payload"]["profile"], "mods": result["view"]["payload"]["mods"]}
            view = {"profiles": [selected], "activeProfileId": "stable", "nextProfileId": "stable",
                    "gamePath": str(root / "game"), "stagingPattern": str(root / "staging"), "needToDeploy": True}
            view["registrations"] = {row["id"]: {
                "id": row["id"], "state": row["installationState"], "type": "",
                "installationPath": row["installationPath"], "attributes": {"name": row["name"]} if "name" in row else {},
                "rules": [], "fileOverrides": [], "enabledINITweaks": []}
                for row in selected["mods"] if row["managerRecord"]}
            with (patch.object(database, "Offline") as factory, patch.object(database, "inventory", return_value={}),
                  patch.object(database, "lease", return_value=nullcontext()), ExitStack() as resources):
                provider = factory.return_value
                provider.database = root / "data/state.v2"
                provider.data = root / "data"
                provider.copied.return_value = nullcontext((root / "copy", {}, "0" * 64))
                provider.run.return_value = view
                with redirect_stderr(io.StringIO()) as output:
                    saved = ncr_vortex.capture_profile(None, None, root / "game", root / "staging", root / "store", resources=resources)
                self.assertEqual(saved["selection"], "active")
                self.assertEqual(saved["handoff"]["method"], "closed-db-copy-v1")
                self.assertIn("Vortex remains closed", output.getvalue())
                with redirect_stderr(io.StringIO()), self.assertRaisesRegex(ValueError, "paths"):
                    ncr_vortex.capture_profile(None, "stable", root / "different", root / "staging", root / "store", resources=resources)



if __name__ == "__main__":
    unittest.main()
