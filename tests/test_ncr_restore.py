"""Central restore points after synthetic mod/deployment edits; no real client data."""

import errno
import io
import os
import stat
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from night_city_restore import cli as ncr
from night_city_restore.core import restore as central
from ncr_vortex import database as db
from tests import test_ncr as fixtures
from tests import test_ncr_vortex_db as native
from tests import test_ncr_vortex_apply as managed_fixtures


@unittest.skipUnless(native.AVAILABLE, "Windows, Node and existing classic-level@3.0.0 runtime required")
class CentralRestoreTests(unittest.TestCase):
    setUp = fixtures.NightCityRestoreTests.setUp
    write = staticmethod(fixtures.NightCityRestoreTests.write)
    snapshot = fixtures.NightCityRestoreTests.snapshot
    prepare = native.OfflineTests.prepare
    seed = native.OfflineTests.seed
    captured = managed_fixtures.ManagedApplyTests.captured
    command = managed_fixtures.ManagedApplyTests.command
    changed_game = managed_fixtures.ManagedApplyTests.changed_game
    journal = managed_fixtures.ManagedApplyTests.journal

    def roots(self):
        return {"game": self.game, "staging": self.stage, "settings": self.settings,
                "profiles": self.provider.data / "cyberpunk2077/profiles"}

    def later(self, record):
        self.seed([
            ("persistent###mods###cyberpunk2077###new-mod", {"id": "new-mod", "state": "installed", "installationPath": "new-mod"}),
            ("persistent###mods###cyberpunk2077###beta###state", "uninstalled"),
            (f"persistent###profiles###{record['vortex']['plan']['profile']['id']}###modState###beta###enabled", True),
            ("persistent###deployment###needToDeploy###cyberpunk2077", False),
            ("persistent###deployment###deploymentCounter###cyberpunk2077", 3),
            ("persistent###deployment###purged###cyberpunk2077", False),
            ("persistent###profiles###later-profile", {"id": "later-profile", "gameId": "cyberpunk2077", "name": "Created later"})])
        self.write(self.stage / "new-mod/payload.bin", b"newly installed package")
        self.write(self.staged_mod, b"updated existing package")
        (self.stage / "beta/disabled.txt").unlink()
        self.write(self.game / "new-mod/runtime.txt", b"newly deployed file")
        self.license.unlink()
        self.write(self.game / fixtures.EXE, b"changed executable after apply")
        self.write(self.settings, b"settings edited later")
        self.write(self.stage / "vortex.deployment.msgpack", b"later native manifest")
        self.write(self.game / "vortex.deployment.json", b"later native game manifest")
        self.write(self.roots()["profiles"] / "later-profile/profile.txt", b"new profile-local data")

    def test_exact_undo_after_install_uninstall_enable_and_native_deployment_edits(self):
        name = self.captured(staging_files={"vortex.deployment.msgpack": b"captured metadata"})
        self.changed_game()
        self.seed([("persistent###mods###cyberpunk2077###preexisting-extra", {
            "id": "preexisting-extra", "state": "installed", "installationPath": "preexisting-extra"})])
        self.write(self.stage / "preexisting-extra/local.bin", b"not present in target snapshot")
        self.write(self.stage / "vortex.deployment.msgpack", b"actual before-apply metadata")
        original_files = central.scan(self.roots())[0]
        original_db = self.provider.read()
        self.command("--apply", name, "--sync-vortex")
        journal, record = self.journal()
        point = journal.parent
        self.assertEqual(point, self.store / record["id"])
        self.assertTrue(list((point / "reused").iterdir()))
        self.assertTrue(list((point / "originals").rglob("local.bin")))
        for root in self.roots().values():
            workspace = central.pointer(root, record["id"])
            self.assertFalse((workspace / "before").exists())
            self.assertFalse((workspace / "prepared").exists())
        self.later(record)
        current_files = central.scan(self.roots())[0]
        current_db = db.inventory(self.provider.database)
        preview = self.command("--undo", record["id"], "--dry-run")
        self.assertIn("Vortex metadata changed: True", preview)
        self.assertEqual(current_files, central.scan(self.roots())[0])
        self.assertEqual(current_db, db.inventory(self.provider.database))
        refused = self.command("--undo", record["id"], expected=1)
        self.assertIn("require confirmation", refused)
        self.assertEqual(current_files, central.scan(self.roots())[0])
        with patch.object(central.sys.stdin, "isatty", return_value=True), patch("builtins.input", return_value="n"):
            self.assertIn("cancelled", self.command("--undo", record["id"]))
        self.assertEqual(current_files, central.scan(self.roots())[0])
        self.command("--undo", record["id"], "--yes")
        self.assertEqual(original_files, central.scan(self.roots())[0])
        restored_db = self.provider.read()
        restored_db.pop("logicalDigest"); original_db.pop("logicalDigest")
        self.assertEqual(restored_db, original_db)
        saved = ncr.read_json(journal)
        preserved = point / saved["undo_backup"]
        saved_current = ncr.read_json(preserved / "inventory.json")
        self.assertEqual(central.plain(saved_current), current_files)
        for group in saved_current["groups"].values():
            for row in group["files"].values():
                ncr.verify_file(preserved / row["source"], row)
        self.assertTrue((preserved / "vortex/state.v2/CURRENT").is_file())

    def test_snapshot_references_survive_source_path_deletion_and_live_hardlink_edits(self):
        name = self.captured()
        self.command("--apply", name, "--sync-vortex")
        _, record = self.journal()
        source = self.snap / "game" / fixtures.EXE
        os.chmod(source, stat.S_IWRITE | stat.S_IREAD)
        source.unlink()
        self.write(self.game / fixtures.EXE, b"later replaced game")
        self.write(self.staged_mod, b"later edit through deployed hardlink")
        self.command("--undo", record["id"], "--yes")
        self.assertEqual((self.game / fixtures.EXE).read_bytes(), b"build-251")
        self.assertEqual(self.staged_mod.read_bytes(), b"test mod")
        self.assertTrue(os.path.samefile(self.mod, self.staged_mod))

    def test_readonly_staging_links_and_independent_original_game_files_keep_attributes(self):
        name = self.captured()
        self.mod.unlink()
        self.write(self.mod, b"independent original game content")
        os.chmod(self.mod, stat.S_IREAD)
        os.chmod(self.staged_mod, stat.S_IREAD)
        expected = central.scan(self.roots())[0]
        self.command("--apply", name, "--sync-vortex")
        _, record = self.journal()
        self.assertTrue(os.path.samefile(self.mod, self.staged_mod))
        self.assertTrue(self.staged_mod.stat().st_file_attributes & 1)
        self.command("--undo", record["id"], "--yes")
        self.assertEqual(expected, central.scan(self.roots())[0])
        self.assertFalse(os.path.samefile(self.mod, self.staged_mod))

    def test_corrupt_pinned_original_is_rejected_before_overwriting_current_data(self):
        name = self.captured()
        self.command("--apply", name, "--sync-vortex")
        journal, record = self.journal()
        inv = ncr.read_json(journal.parent / "inventory.json")
        row = inv["groups"]["game"]["files"][fixtures.EXE.as_posix()]
        source = journal.parent / row["source"]
        os.chmod(source, stat.S_IREAD | stat.S_IWRITE)
        source.write_bytes(b"X" * row["size"])
        self.write(self.game / fixtures.EXE, b"keep this later version")
        self.command("--undo", record["id"], "--yes", expected=1)
        self.assertEqual((self.game / fixtures.EXE).read_bytes(), b"keep this later version")
        self.assertEqual(ncr.read_json(journal)["status"], "applied")

    def test_cross_volume_strategy_never_renames_store_payloads_into_live_targets(self):
        name = self.captured()
        self.changed_game()
        original = Path.replace
        def cross_volume(source, target):
            target = Path(target)
            if source.is_relative_to(self.store) and not target.is_relative_to(self.store):
                raise OSError(errno.EXDEV, "simulated cross-volume rename")
            return original(source, target)
        with patch.object(Path, "replace", cross_volume):
            self.command("--apply", name, "--sync-vortex")
            _, record = self.journal()
            self.later(record)
            self.command("--undo", record["id"], "--yes")
        self.assertEqual(self.mod.read_bytes(), b"pre-apply mod")

    def test_failed_activation_and_failed_rollback_leave_resumable_central_point(self):
        name = self.captured()
        self.changed_game()
        original = central.activate
        calls = 0
        def interruption(journal, desired, get_source, guard):
            nonlocal calls
            calls += 1
            if calls == 1:
                original(journal, {"schema": 1, "groups": {"settings": desired["groups"]["settings"]}}, get_source, guard)
                raise OSError("synthetic activation interruption")
            raise OSError("synthetic rollback interruption")
        with patch.object(central, "activate", interruption):
            self.assertIn("Recovery incomplete", self.command("--apply", name, "--sync-vortex", expected=1))
        _, record = self.journal()
        self.assertEqual(record["status"], "installing")
        self.command("--undo", record["id"], "--yes")
        self.assertEqual(self.settings.read_bytes(), b"pre-apply settings")
        self.assertEqual(self.mod.read_bytes(), b"pre-apply mod")

    def test_undo_requires_confirmation_even_without_later_edits(self):
        name = self.captured()
        self.command("--apply", name, "--sync-vortex")
        _, record = self.journal()
        current = central.scan(self.roots())[0]
        with patch.object(central.sys.stdin, "isatty", return_value=True), patch("builtins.input", return_value="") as prompt:
            output = self.command("--undo", record["id"])
        self.assertIn("cancelled", output)
        self.assertIn(record["created_at"], prompt.call_args.args[0])
        self.assertEqual(current, central.scan(self.roots())[0])

    def test_absent_settings_and_original_profile_files_are_exactly_restored(self):
        self.settings.unlink()
        name = self.captured()
        original_profile = self.roots()["profiles"] / "stable/options.ini"
        self.write(original_profile, b"pre-apply profile-local file")
        expected = central.scan(self.roots())[0]
        self.command("--apply", name, "--sync-vortex")
        _, record = self.journal()
        self.write(self.settings / "new-directory/file.txt", b"replaced absent file with directory")
        self.write(original_profile, b"edited profile-local file")
        self.command("--undo", record["id"], "--yes")
        self.assertEqual(expected, central.scan(self.roots())[0])

    def test_unrelated_game_and_account_database_edits_survive_scoped_recovery(self):
        name = self.captured()
        self.command("--apply", name, "--sync-vortex")
        _, record = self.journal()
        values = {"persistent###profiles###other-game###name": "Other-game user edit",
                  "confidential###account###token": "UPDATED-SYNTHETIC-SECRET"}
        self.seed(list(values.items()))
        self.seed([("persistent###deployment###needToDeploy###cyberpunk2077", False)])
        self.command("--undo", record["id"], "--yes")
        script = """
const path=require('node:path');const req=require('node:module').createRequire(path.join(process.argv[2],'package.json'));
const {ClassicLevel}=req('classic-level');const db=new ClassicLevel(process.argv[1],{createIfMissing:false,keyEncoding:'utf8',valueEncoding:'utf8'});
(async()=>{try{await db.open();const r={};for(const k of JSON.parse(process.argv[3]))r[k]=JSON.parse(await db.get(k));console.log(JSON.stringify(r));}finally{await db.close();}})();
"""
        import json
        with db.lease(self.provider.database), self.provider.copied() as (copied, _, _):
            result = subprocess.run([native.NODE, "-e", script, str(copied), str(native.RUNTIME), json.dumps(list(values))],
                                    capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), values)

    def test_interrupted_undo_resumes_without_second_confirmation_or_losing_current_backup(self):
        name = self.captured()
        self.changed_game()
        self.command("--apply", name, "--sync-vortex")
        path, record = self.journal()
        self.later(record)
        original = db.Offline.run
        def fail_write(provider, mode, *args, **kwargs):
            if mode == "scope-write":
                raise ValueError("synthetic metadata recovery interruption")
            return original(provider, mode, *args, **kwargs)
        with patch.object(db.Offline, "run", fail_write):
            self.command("--undo", record["id"], "--yes", expected=1)
        intermediate = ncr.read_json(path)
        self.assertEqual(intermediate["status"], "undoing")
        preserved = intermediate["undo_backup"]
        self.command("--undo", record["id"])
        self.assertEqual(ncr.read_json(path)["undo_backup"], preserved)
        self.assertEqual(ncr.read_json(path)["status"], "undone")
        self.assertEqual(self.mod.read_bytes(), b"pre-apply mod")

    def test_change_during_pre_undo_backup_aborts_before_activation(self):
        from ncr_vortex.managed import Managed
        name = self.captured()
        self.command("--apply", name, "--sync-vortex")
        journal, record = self.journal()
        original_save = Managed.save_current
        arrived = self.game / "arrived-during-backup.txt"

        def late_file(provider, directory):
            result = original_save(provider, directory)
            self.write(arrived, b"not present in the preserved current inventory")
            return result

        with patch.object(Managed, "save_current", late_file):
            output = self.command("--undo", record["id"], "--yes", expected=1)
        self.assertIn("Live data changed", output)
        self.assertEqual(arrived.read_bytes(), b"not present in the preserved current inventory")
        self.assertEqual(ncr.read_json(journal)["status"], "applied")
        self.assertEqual(self.provider.read()["activeProfileId"], record["vortex"]["plan"]["profile"]["id"])

    def test_newer_cross_store_restore_blocks_old_undo_even_if_marker_disappears(self):
        name = self.captured()
        self.command("--apply", name, "--sync-vortex")
        _, record = self.journal()
        other = self.root / "other-store"
        other.mkdir()
        # A plain-file snapshot can be taken from this synthetic installation.
        self.command("--safe", "--store", other, selectors=False)
        next_state = next(other.glob("state-*"))
        self.command("--apply", next_state.name, "--store", other, selectors=False)
        (self.game / ncr.MARKER).unlink()
        self.assertIn("most recently applied", self.command("--undo", record["id"], "--yes", expected=1))

    def test_existing_schema_two_journal_keeps_legacy_reader_and_rejects_preview(self):
        from types import SimpleNamespace
        import hashlib
        import json
        from night_city_restore.core import recovery
        from ncr_vortex.managed import Managed
        name = self.captured()
        snapshot, state, indexed, metadata = ncr.read_snapshot(self.store, name)
        run = "restore-20261211T000000Z-aabbccdd"
        path = self.store / (run + ".json")
        args = SimpleNamespace(dry_run=False, vortex_data=self.provider.data, vortex_runtime=native.RUNTIME,
                               vortex_node=Path(native.NODE), vortex_exe=self.fake_exe,
                               vortex_backups=self.provider.backups, staging=self.stage, settings=self.settings)
        marker = ncr.snapshot_marker(state, indexed["game"], restore=run)
        contents = (json.dumps(marker, indent=2) + "\n").encode()
        game = recovery.RestoreDelta("game", self.game)
        game.generated[Path(ncr.MARKER)] = contents
        stage = recovery.RestoreDelta("staging", self.stage)
        for delta in (stage, game):
            delta.workspace(run).mkdir()
        self.write(game.saved(run, "prepared", Path(ncr.MARKER)), contents)
        with patch("ncr_vortex.deploy.channel_root", return_value=self.root / "no-channel"), Managed(args, self.game, lambda: None) as managed:
            managed.validate_stage(snapshot, state, indexed, metadata, ncr.inspection(self.stage, True))
            post = {"game": {**state["files"]["game"], ncr.MARKER: {
                "size": len(contents), "sha256": hashlib.sha256(contents).hexdigest()}}}
            value = managed.prepare(path, post)
            value["folders"] = state["folders"]["game"]
            record = {"schema": 2, "id": run, "state": name, "status": "installing",
                      "groups": {d.name: {"root": str(d.root), **d.journal_paths()} for d in (stage, game)}, "vortex": value}
            recovery.journal_write(path, record)
            for delta in (stage, game):
                recovery.journal_write(delta.workspace(run) / "journal.json", {"journal": str(path)})
            managed.publish_pending(path)
            recovery.apply_changes(run, [(d, recovery.saved_paths(d.name, d.journal_paths())) for d in (stage, game)])
            managed.edit()
            managed.clear_pending()
            record["status"] = "applied"
            record["vortex"]["phase"] = "selected"
            recovery.journal_write(path, record)
        before = self.provider.read()
        self.assertIn("legacy undo was not executed", self.command("--undo", run, "--dry-run", expected=1))
        self.assertEqual(self.provider.read(), before)
        self.command("--undo", run)
        self.assertEqual(self.provider.read(), self.before)
        self.assertEqual(ncr.read_json(path)["status"], "undone")


if __name__ == "__main__":
    unittest.main()
