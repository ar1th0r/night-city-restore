"""Compound apply/undo on synthetic game trees and LevelDB; never starts Vortex."""

import copy
import io
import os
import shutil
import subprocess
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from night_city_restore import cli as ncr
from night_city_restore.core import mods
from night_city_restore.core import restore as central
from night_city_restore.core.files import digest
from ncr_vortex import database as db
from ncr_vortex.managed import Managed, profile_name_matches
from tests import test_ncr as fixtures
from tests import test_ncr_vortex_db as native


@unittest.skipUnless(native.AVAILABLE, "Windows, Node and existing classic-level@3.0.0 runtime required")
class ManagedApplyTests(unittest.TestCase):
    setUp = fixtures.NightCityRestoreTests.setUp
    write = staticmethod(fixtures.NightCityRestoreTests.write)
    snapshot = fixtures.NightCityRestoreTests.snapshot
    prepare = native.OfflineTests.prepare
    seed = native.OfflineTests.seed

    def command(self, *args, expected=0, capture=False, selectors=True):
        options = ["--game", str(self.game), "--steam", str(self.steam), "--staging", str(self.stage),
                   "--settings", str(self.settings), "--store", str(self.store)]
        if selectors:
            options += ["--vortex-data", str(self.provider.data), "--vortex-runtime", str(native.RUNTIME),
                        "--vortex-node", native.NODE, "--vortex-exe", str(self.fake_exe)]
            if not capture:
                options += ["--vortex-backups", str(self.provider.backups)]
        output = io.StringIO()
        with (redirect_stdout(output), redirect_stderr(output),
              patch("ncr_vortex.deploy.channel_root", return_value=self.root / "no-deploy-channel")):
            self.assertEqual(ncr.main([*options, *map(str, args)]), expected, output.getvalue())
        return output.getvalue()

    def captured(self, blobs=False, *, staging_files=None, legacy=True, prepare_hook=None):
        self.prepare(blobs)
        if prepare_hook:
            prepare_hook(self)
        self.write(self.stage / "beta/disabled.txt", b"disabled package")
        (self.stage / "absent/empty").mkdir(parents=True)
        for path, contents in (staging_files or {}).items():
            self.write(self.stage / path, contents)
        self.command("--safe", "--sync-vortex", capture=True)
        self.snap = self.snapshot()
        if legacy:
            # Keep the existing strict-preflight suite as format 2 compatibility coverage.
            state = ncr.read_json(self.snap / "state.json")
            metadata = ncr.read_json(self.snap / "mods.json")
            metadata["formatVersion"] = 2
            metadata["source"]["exporterVersion"] = "0.4.0-offline"
            for row in metadata["mods"]:
                row.pop("registration", None)
            ManagedApplyTests.replace_metadata(self, state, metadata)
        self.before = self.provider.read()
        self.stage_bytes = {p.relative_to(self.stage).as_posix(): digest(p)
                            for p in self.stage.rglob("*") if p.is_file()}
        return self.snap.name

    def changed_game(self):
        self.mod.unlink()  # Avoid modifying the shared hardlink source.
        self.write(self.mod, b"pre-apply mod")
        self.write(self.game / "new/user-file.txt", b"pre-apply extra")
        self.write(self.settings, b"pre-apply settings")

    def journal(self):
        records = list(self.store.glob("restore-*/restore-*.json"))
        self.assertEqual(len(records), 1)
        return records[0], ncr.read_json(records[0])

    def assert_stage(self):
        self.assertEqual(self.stage_bytes, {p.relative_to(self.stage).as_posix(): digest(p)
                                         for p in self.stage.rglob("*") if p.is_file()})

    def test_existing_profile_name_gets_zero_suffix_and_survives_undo(self):
        name = self.captured()
        self.seed([("persistent###profiles###empty###name", name.upper())])
        before = self.provider.read()
        original_files = central.scan({"game": self.game, "staging": self.stage, "settings": self.settings})[0]
        preview = self.command("--apply", name, "--sync-vortex", "--dry-run")
        self.assertIn(f"Vortex profile: create {name}-0 (", preview)
        self.assertEqual(self.provider.read(), before)
        self.assertFalse(list(self.store.glob("restore-*")))
        output = self.command("--apply", name, "--sync-vortex")
        journal, record = self.journal()
        profile = record["vortex"]["plan"]["profile"]
        self.assertEqual(profile["name"], name + "-0")
        self.assertEqual(record["state"], name)
        self.assertNotIn(profile["id"], {p["id"] for p in before["profiles"]})
        self.assertIn(f"Created and selected Vortex profile: {name}-0 (", output)
        self.command("--undo", record["id"], "--yes")
        after = self.provider.read()
        after.pop("logicalDigest"); before.pop("logicalDigest")
        self.assertEqual(after, before)
        self.assertEqual(original_files, central.scan({"game": self.game, "staging": self.stage, "settings": self.settings})[0])
        self.assertEqual(ncr.read_json(journal)["status"], "undone")

    def test_repeated_apply_uses_first_free_suffix_and_distinct_ids(self):
        name = self.captured()
        self.seed([("persistent###profiles###empty###name", name),
                   ("persistent###profiles###older-zero", {"id": "older-zero", "gameId": "cyberpunk2077", "name": name + "-0"}),
                   ("persistent###profiles###older-two", {"id": "older-two", "gameId": "cyberpunk2077", "name": name.upper() + "-2"})])
        before = self.provider.read()
        self.command("--apply", name, "--sync-vortex")
        first_path, first = self.journal()
        self.assertEqual(first["vortex"]["plan"]["profile"]["name"], name + "-1")
        self.command("--apply", name, "--sync-vortex")
        second_path = next(p for p in self.store.glob("restore-*/restore-*.json") if p != first_path)
        second = ncr.read_json(second_path)
        first_profile, second_profile = (r["vortex"]["plan"]["profile"] for r in (first, second))
        self.assertEqual(second_profile["name"], name + "-3")
        self.assertNotEqual(first_profile["id"], second_profile["id"])
        self.command("--undo", second["id"], "--yes")
        self.assertEqual(self.provider.read()["activeProfileId"], first_profile["id"])
        self.command("--undo", first["id"], "--yes")
        after = self.provider.read()
        after.pop("logicalDigest"); before.pop("logicalDigest")
        self.assertEqual(after, before)

    def test_uuid_collision_refuses_before_mutation_even_for_another_game(self):
        from types import SimpleNamespace
        name = self.captured()
        collision = "a" * 32
        self.seed([("persistent###profiles###" + collision, {"id": collision, "gameId": "other", "name": "Foreign profile"})])
        before = db.inventory(self.provider.database)
        with patch("ncr_vortex.managed.uuid4", return_value=SimpleNamespace(hex=collision)):
            self.assertIn("profile-id-collision", self.command("--apply", name, "--sync-vortex", expected=1))
        self.assertEqual(db.inventory(self.provider.database), before)
        self.assertFalse(list(self.store.glob("restore-*")))

    def test_name_limit_and_foreign_game_names_do_not_break_selection(self):
        from uuid import uuid4
        self.captured()
        long_name = "state-" + "a" * 250
        first_label = long_name[:254] + "-0"
        self.seed([("persistent###profiles###empty###name", long_name),
                   ("persistent###profiles###old-label", {"id": "old-label", "gameId": "cyberpunk2077", "name": first_label.upper()}),
                   ("persistent###profiles###other-game###name", "state-free")])
        for base, expected in ((long_name, long_name[:254] + "-1"), ("state-free", "state-free")):
            with self.subTest(base=base):
                with self.provider.copied() as (copied, _, _):
                    result = self.provider.run("managed-plan", copied, {"id": uuid4().hex, "name": base, "mods": [], "now": 1})
                self.assertEqual(result["profile"]["name"], expected)
                self.assertTrue(profile_name_matches(base, expected))
                self.assertLessEqual(len(expected), 256)
        for label in ("state-unrelated-0", "state-free-01", "state-free-foo", "-" + "9" * 255):
            self.assertFalse(profile_name_matches("state-free", label))

    def test_round_trip_raw_flags_offline_selection_and_scoped_undo(self):
        name = self.captured()
        self.changed_game()
        # Additional current instances must remain installed but omitted from the new profile.
        self.seed([("persistent###mods###cyberpunk2077###additional",
                    {"id": "additional", "state": "installed", "installationPath": "additional"})])
        self.write(self.stage / "additional/keep.txt", b"retain library")
        self.stage_bytes["additional/keep.txt"] = digest(self.stage / "additional/keep.txt")
        with patch("ncr_vortex.deploy.start_vortex", side_effect=AssertionError("No launch authorized")):
            output = self.command("--apply", name, "--sync-vortex")
        self.assertIn("Vortex remains closed", output)
        journal, record = self.journal()
        self.assertEqual((record["schema"], record["status"], record["vortex"]["phase"]), (3, "applied", "selected"))
        profile = record["vortex"]["plan"]["profile"]
        self.assertEqual(profile["name"], name)
        self.assertNotEqual(profile["id"], "stable")
        self.assertEqual(profile["features"], {})
        self.assertTrue(profile["modState"]["alpha.dot"]["enabled"])
        self.assertFalse(profile["modState"]["beta"]["enabled"])
        self.assertFalse(profile["modState"]["orphan"]["enabled"])
        self.assertNotIn("absent", profile["modState"])
        self.assertNotIn("additional", profile["modState"])
        view = self.provider.read()
        self.assertEqual(view["activeProfileId"], profile["id"])
        self.assertEqual(view["nextProfileId"], profile["id"])
        self.assertTrue(view["needToDeploy"])
        self.assertEqual(next(p for p in view["profiles"] if p["id"] == "stable")["name"], "Synthetic Stable")
        self.assertTrue(os.path.samefile(self.mod, self.staged_mod))
        self.assertEqual(self.settings.read_bytes(), b"original settings")
        self.assert_stage()
        self.assertNotIn("SYNTHETIC-SECRET", journal.read_text())
        self.assertFalse((self.provider.backups / "pending.json").exists())
        # Scoped inverse must retain unrelated later DB edits and original profile flags.
        self.seed([("persistent###profiles###empty###name", "Unrelated user edit")])
        self.command("--undo", record["id"], "--yes")
        undone = self.provider.read()
        self.assertEqual((undone["activeProfileId"], undone["nextProfileId"], undone["needToDeploy"]),
                         ("stable", "stable", False))
        self.assertNotIn(profile["id"], [p["id"] for p in undone["profiles"]])
        self.assertEqual(next(p for p in undone["profiles"] if p["id"] == "empty")["name"], "Empty")
        saved = next(p for p in self.before["profiles"] if p["id"] == "stable")
        stable = next(p for p in undone["profiles"] if p["id"] == "stable")
        self.assertEqual([m for m in stable["mods"] if m["id"] != "additional"], saved["mods"])
        self.assertEqual(self.mod.read_bytes(), b"pre-apply mod")
        self.assertEqual(self.settings.read_bytes(), b"pre-apply settings")
        self.assertEqual((self.game / "new/user-file.txt").read_bytes(), b"pre-apply extra")
        self.assertEqual(ncr.read_json(journal)["status"], "undone")
        self.assert_stage()

    def test_parent_blob_round_trip_restores_exact_logical_database(self):
        name = self.captured(blobs=True)
        self.command("--apply", name, "--sync-vortex")
        _, record = self.journal()
        self.command("--undo", record["id"], "--yes")
        actual = self.provider.read(); actual.pop("logicalDigest"); expected = dict(self.before); expected.pop("logicalDigest")
        self.assertEqual(actual, expected)

    def test_native_leaf_update_after_new_profile_does_not_overlap_a_profile_blob(self):
        name = self.captured()
        self.command("--apply", name, "--sync-vortex")
        _, record = self.journal()
        profile_id = record["vortex"]["plan"]["profile"]["id"]
        self.seed([(f"persistent###profiles###{profile_id}###modState###beta###enabled", True)])
        profile = next(p for p in self.provider.read()["profiles"] if p["id"] == profile_id)
        self.assertTrue(next(m for m in profile["mods"] if m["id"] == "beta")["enabled"])
        self.assertIn("require confirmation", self.command("--undo", record["id"], expected=1))

    def test_dry_run_no_backup_profile_or_original_database_change(self):
        name = self.captured()
        original = db.inventory(self.provider.database)
        self.changed_game()
        self.command("--apply", name, "--sync-vortex", "--dry-run")
        self.assertEqual(original, db.inventory(self.provider.database))
        self.assertFalse(self.provider.backups.exists())
        self.assertFalse(list(self.store.glob("restore-*/restore-*.json")))
        self.assertEqual(self.mod.read_bytes(), b"pre-apply mod")
        self.assert_stage()

    def test_empty_profile_and_absent_selectors_are_reversible(self):
        name = self.captured()
        # Empty means no status entries; installed library records still require matching payloads.
        state = ncr.read_json(self.snap / "state.json")
        metadata = ncr.read_json(self.snap / "mods.json")
        metadata["profile"].update(id="empty", name="Empty", active=False, selection="explicit")
        metadata["mods"] = [dict(m, entryPresent=False, enabled=None)
                            for m in metadata["mods"] if m["managerRecord"]]
        self.replace_metadata(state, metadata)
        self.command("--apply", name, "--sync-vortex")
        _, record = self.journal()
        self.assertEqual(record["vortex"]["plan"]["profile"]["modState"], {})
        self.command("--undo", record["id"], "--yes")
        self.assertEqual(self.provider.read(), self.before)

    def replace_metadata(self, state, metadata):
        payload = mods.encoded(metadata)
        (self.snap / "mods.json").write_bytes(payload)
        state["components"]["mods"].update(formatVersion=metadata["formatVersion"], size=len(payload),
                                            sha256=digest(self.snap / "mods.json"))
        ncr.write_json(self.snap / "state.json", state)

    def test_enabled_orphan_rejected_without_new_profile(self):
        name = self.captured()
        state = ncr.read_json(self.snap / "state.json")
        metadata = ncr.read_json(self.snap / "mods.json")
        next(m for m in metadata["mods"] if m["id"] == "orphan")["enabled"] = True
        self.replace_metadata(state, metadata)
        self.assertIn("enabled-orphan", self.command("--apply", name, "--sync-vortex", expected=1))
        self.assertEqual(self.provider.read(), self.before)

    def test_planned_profile_exceeding_reader_limits_is_rejected_before_mutation(self):
        name = self.captured()
        self.seed([(f"persistent###profiles###extra-{i}", {"id": f"extra-{i}",
                    "gameId": "cyberpunk2077", "name": f"Extra {i}"}) for i in range(254)])
        original = db.inventory(self.provider.database)
        self.command("--apply", name, "--sync-vortex", expected=1)
        self.assertEqual(original, db.inventory(self.provider.database))
        self.assertEqual(len(self.provider.read()["profiles"]), 256)
        self.assertFalse((self.game / ncr.MARKER).exists())
        self.assertFalse(list(self.store.glob("restore-*/restore-*.json")))

    def test_strict_preflight_rejects_changed_disabled_payload_without_mutation(self):
        name = self.captured()
        self.write(self.stage / "beta/disabled.txt", b"updated disabled mod")
        original = db.inventory(self.provider.database)
        self.command("--apply", name, "--sync-vortex", expected=1)
        self.assertEqual(original, db.inventory(self.provider.database))
        self.assertFalse(list(self.store.glob("restore-*/restore-*.json")))
        self.assertFalse(list(self.provider.backups.glob("vortex-*")))
        self.assertFalse((self.game / ncr.MARKER).exists())

    def test_changed_or_removed_root_manifest_backups_are_preserved_through_apply_and_undo(self):
        name = self.captured(staging_files={
            "vortex.deployment.msgpack": b"captured binary manifest",
            "vortex.deployment.redmod.msgpack": b"captured typed manifest",
            "vortex.deployment.json": b"captured legacy manifest"})
        self.write(self.stage / "vortex.deployment.msgpack", b"new deployment manifest with different size")
        (self.stage / "vortex.deployment.redmod.msgpack").unlink()
        self.write(self.stage / "vortex.deployment.json", b"current legacy backup")
        self.stage_bytes["vortex.deployment.msgpack"] = digest(self.stage / "vortex.deployment.msgpack")
        self.stage_bytes["vortex.deployment.json"] = digest(self.stage / "vortex.deployment.json")
        del self.stage_bytes["vortex.deployment.redmod.msgpack"]
        original_db = db.inventory(self.provider.database)
        output = self.command("--apply", name, "--sync-vortex", "--dry-run")
        self.assertIn("Keeping current Vortex staging manifest state", output)
        self.assertEqual(original_db, db.inventory(self.provider.database))
        self.assertFalse(self.provider.backups.exists())
        self.changed_game()
        self.command("--apply", name, "--sync-vortex")
        _, record = self.journal()
        self.assertEqual(record["post"]["groups"]["staging"]["files"].keys(), self.stage_bytes.keys())
        self.assert_stage()
        self.command("--undo", record["id"], "--yes")
        self.assert_stage()
        self.assertEqual(self.provider.read(), self.before)
        self.assertEqual((self.snap / "staging/vortex.deployment.msgpack").read_bytes(), b"captured binary manifest")

    def test_corrupt_saved_manifest_is_still_rejected_when_live_manifest_is_exempt(self):
        name = self.captured(staging_files={"vortex.deployment.msgpack": b"saved manifest"})
        (self.snap / "staging/vortex.deployment.msgpack").write_bytes(b"X" * len(b"saved manifest"))
        self.write(self.stage / "vortex.deployment.msgpack", b"new runtime manifest")
        output = self.command("--apply", name, "--sync-vortex", "--dry-run", expected=1)
        self.assertIn("checksum or size mismatch", output)
        self.assertFalse((self.game / ncr.MARKER).exists())

    def test_manifest_name_inside_mod_and_unknown_root_files_remain_strict(self):
        name = self.captured(staging_files={"beta/vortex.deployment.msgpack": b"actual mod package file",
                                           "__vortex_staging_folder": b"synthetic owner marker"})
        self.write(self.stage / "beta/vortex.deployment.msgpack", b"changed mod file")
        self.command("--apply", name, "--sync-vortex", "--dry-run", expected=1)
        self.write(self.stage / "beta/vortex.deployment.msgpack", b"actual mod package file")
        self.write(self.stage / "__vortex_staging_folder", b"different staging owner")
        self.command("--apply", name, "--sync-vortex", "--dry-run", expected=1)
        self.assertFalse((self.game / ncr.MARKER).exists())

    def test_root_manifest_name_owned_by_a_manager_instance_is_not_exempt(self):
        name = self.captured(staging_files={"vortex.deployment.msgpack": b"owned package bytes"})
        state = ncr.read_json(self.snap / "state.json")
        metadata = ncr.read_json(self.snap / "mods.json")
        next(m for m in metadata["mods"] if m["id"] == "beta")["installationPath"] = "vortex.deployment.msgpack"
        self.replace_metadata(state, metadata)
        self.seed([("persistent###mods###cyberpunk2077###beta###installationPath", "vortex.deployment.msgpack")])
        self.write(self.stage / "vortex.deployment.msgpack", b"changed owned package")
        self.assertIn("checksum or size mismatch", self.command("--apply", name, "--sync-vortex", expected=1))
        self.assertFalse((self.game / ncr.MARKER).exists())

    def test_root_manifest_used_by_recorded_game_link_is_not_exempt(self):
        name = self.captured(staging_files={"vortex.deployment.msgpack": b"linked content"})
        state = ncr.read_json(self.snap / "state.json")
        metadata = ncr.read_json(self.snap / "mods.json")
        self.write(self.snap / "game/manual/staging-control.bin", b"linked content")
        state["files"]["game"]["manual/staging-control.bin"] = state["files"]["staging"]["vortex.deployment.msgpack"]
        state["links"]["manual/staging-control.bin"] = "vortex.deployment.msgpack"
        metadata["fileBinding"] = mods.binding(state)
        self.replace_metadata(state, metadata)
        self.write(self.stage / "vortex.deployment.msgpack", b"different content")
        self.assertIn("checksum or size mismatch", self.command("--apply", name, "--sync-vortex", expected=1))
        self.assertFalse((self.game / ncr.MARKER).exists())

    def test_root_manifest_replaced_by_directory_is_rejected(self):
        name = self.captured(staging_files={"vortex.deployment.msgpack": b"old manifest"})
        (self.stage / "vortex.deployment.msgpack").unlink()
        (self.stage / "vortex.deployment.msgpack").mkdir()
        self.assertIn("not a directory", self.command("--apply", name, "--sync-vortex", expected=1))

    def test_strict_preflight_rejects_unexpected_payload_files(self):
        name = self.captured()
        self.write(self.stage / "beta/unexpected.txt", b"extra file in shared namespace")
        output = self.command("--apply", name, "--sync-vortex", expected=1)
        self.assertIn("Shared staging payload differs", output)

    def test_registry_version_path_overlap_and_selection_mismatch_fail_before_files(self):
        cases = [
            ("persistent###mods###cyberpunk2077###alpha.dot###attributes###version", "2", "manager-version-mismatch"),
            ("persistent###mods###cyberpunk2077###beta###state", "uninstalled", "manager-instance-mismatch"),
            ("persistent###mods###cyberpunk2077###beta###installationPath", "elsewhere", "manager-instance-mismatch"),
            ("persistent###mods###cyberpunk2077###extra", {"id": "extra", "state": "installed", "installationPath": "beta"}, "overlap"),
            ("settings###profiles###activeProfileId", "other-game", "foreign-active-game"),
            ("settings###profiles###activeProfileId", "missing", "missing-active-profile"),
            ("settings###profiles###nextProfileId", "empty", "pending-profile-switch"),
            ("persistent###profiles###stable###features", {"local_saves": True}, "unsupported-profile-features"),
        ]
        name = self.captured()
        baseline = copy.deepcopy(self.state)
        for key, value, message in cases:
            with self.subTest(message=message):
                # Each attempted mutation is isolated in a fresh DB backup/restore.
                backup = self.provider.backup()
                self.seed([(key, value)])
                self.assertIn(message, self.command("--apply", name, "--sync-vortex", expected=1))
                self.assertFalse((self.game / ncr.MARKER).exists())
                self.provider.mutate(restore=backup)
        self.assertEqual(self.state, baseline)

    def test_metadata_missing_legacy_apply_still_works(self):
        self.prepare()
        self.command("--safe", selectors=False)
        name = self.snapshot().name
        original = db.inventory(self.provider.database)
        self.assertIn("captured profile metadata", self.command("--apply", name, "--sync-vortex", expected=1))
        self.assertEqual(original, db.inventory(self.provider.database))
        self.command("--apply", name, selectors=False)
        _, record = self.journal()
        self.assertEqual(record["schema"], 3)
        self.command("--undo", record["id"], "--yes", selectors=False)

    def test_historical_component_format_one_is_accepted(self):
        name = self.captured()
        state = ncr.read_json(self.snap / "state.json")
        metadata = ncr.read_json(self.snap / "mods.json")
        metadata["formatVersion"] = 1
        metadata["source"]["exporterVersion"] = "0.3.0"
        metadata["handoff"] = {"method": "owned-session-v1", "generation": 1}
        self.replace_metadata(state, metadata)
        self.command("--apply", name, "--sync-vortex")
        self.assertEqual(self.journal()[1]["status"], "applied")

    def test_file_failure_reverses_without_creating_profile(self):
        name = self.captured()
        self.changed_game()
        original_apply = central.activate
        calls = 0
        def partial(journal, desired, get_source, guard):
            nonlocal calls
            calls += 1
            if calls == 1:
                original_apply(journal, {"schema": 1, "groups": {"settings": desired["groups"]["settings"]}}, get_source, guard)
                raise ValueError("synthetic activation interruption")
            return original_apply(journal, desired, get_source, guard)
        with patch.object(central, "activate", side_effect=partial):
            self.command("--apply", name, "--sync-vortex", expected=1)
        self.assertEqual(self.provider.read(), self.before)
        self.assertEqual(self.settings.read_bytes(), b"pre-apply settings")
        self.assertEqual(self.mod.read_bytes(), b"pre-apply mod")
        self.assertEqual(self.journal()[1]["status"], "undone")

    def test_lost_commit_ack_reverses_profile_and_files(self):
        name = self.captured()
        self.changed_game()
        original = db.Offline.run
        def interrupted(provider, mode, *args, **kwargs):
            result = original(provider, mode, *args, **kwargs)
            if mode == "managed-write": raise ValueError("synthetic lost commit acknowledgement")
            return result
        with patch.object(db.Offline, "run", interrupted):
            self.command("--apply", name, "--sync-vortex", expected=1)
        self.assertEqual(self.provider.read(), self.before)
        self.assertEqual(self.journal()[1]["status"], "undone")
        self.assertEqual(self.mod.read_bytes(), b"pre-apply mod")
        self.assert_stage()

    def test_unresolved_metadata_inverse_keeps_typed_pending_then_explicit_undo(self):
        name = self.captured()
        self.changed_game()
        original = db.Offline.run
        def interrupted(provider, mode, *args, **kwargs):
            if mode == "scope-write": raise ValueError("synthetic inverse failure")
            result = original(provider, mode, *args, **kwargs)
            if mode == "managed-write": raise ValueError("synthetic lost acknowledgement")
            return result
        with patch.object(db.Offline, "run", interrupted):
            output = self.command("--apply", name, "--sync-vortex", expected=1)
        self.assertIn("Recovery incomplete", output)
        path, record = self.journal()
        self.assertEqual(record["status"], "installing")
        pending = ncr.read_json(self.provider.backups / "pending.json")
        self.assertEqual((pending["schema"], pending["kind"]), (2, "managed-apply"))
        self.assertNotIn("backup", pending)
        with self.assertRaisesRegex(ValueError, "unresolved"):
            self.provider.mutate(restore="vortex-20261211T000000Z-12345678")
        self.command("--undo", record["id"], "--yes")
        self.assertEqual(self.provider.read(), self.before)
        self.assertEqual(ncr.read_json(path)["status"], "undone")
        self.assertFalse((self.provider.backups / "pending.json").exists())

    def test_lost_original_lease_retains_pending_without_unleased_recovery_read(self):
        name = self.captured()
        self.changed_game()
        original_acquire = Managed.acquire
        attempts = 0
        def lose_after_commit(managed):
            nonlocal attempts
            attempts += 1
            if attempts == 2:
                raise ValueError("synthetic competing opener after commit")
            return original_acquire(managed)
        with patch.object(Managed, "acquire", lose_after_commit):
            output = self.command("--apply", name, "--sync-vortex", expected=1)
        self.assertIn("Recovery incomplete", output)
        self.assertIn("lease was lost", output)
        _, record = self.journal()
        self.assertEqual(record["status"], "installing")
        self.assertTrue((self.provider.backups / "pending.json").is_file())
        self.command("--undo", record["id"], "--yes")
        self.assertEqual(self.provider.read(), self.before)
        self.assertEqual(self.mod.read_bytes(), b"pre-apply mod")

    def test_changed_profile_selection_game_and_profile_folder_block_undo(self):
        name = self.captured()
        self.command("--apply", name, "--sync-vortex")
        _, record = self.journal()
        profile = record["vortex"]["plan"]["profile"]
        # Each conflict must be detected before either metadata or game is reverted.
        self.write(self.game / "unexpected.txt", b"preserve later game edit")
        self.assertIn("require confirmation", self.command("--undo", record["id"], expected=1))
        self.assertEqual(self.provider.read()["activeProfileId"], profile["id"])
        (self.game / "unexpected.txt").unlink()
        folder = self.provider.data / "cyberpunk2077/profiles" / profile["id"]
        self.write(folder / "user-file", b"preserve profile-local data")
        self.assertIn("require confirmation", self.command("--undo", record["id"], expected=1))
        (folder / "user-file").unlink()
        self.seed([("settings###profiles###nextProfileId", "empty")])
        self.assertIn("require confirmation", self.command("--undo", record["id"], expected=1))
        self.assertTrue(os.path.samefile(self.mod, self.staged_mod))

    def test_settings_and_empty_directory_changes_block_undo(self):
        name = self.captured()
        self.command("--apply", name, "--sync-vortex")
        _, record = self.journal()
        before = self.provider.read()
        self.write(self.settings, b"later settings")
        self.command("--undo", record["id"], expected=1)
        self.assertEqual(self.provider.read(), before)
        self.write(self.settings, b"original settings")
        (self.game / "later-empty-folder").mkdir()
        self.command("--undo", record["id"], expected=1)
        self.assertEqual(self.provider.read(), before)
        (self.game / "later-empty-folder").rmdir()
        self.command("--undo", record["id"], "--yes")

    def test_corrupt_backup_refuses_undo_before_metadata_or_files_change(self):
        name = self.captured()
        self.command("--apply", name, "--sync-vortex")
        _, record = self.journal()
        original = self.provider.read()
        backup = self.store / record["id"] / "vortex/state.v2/CURRENT"
        backup.write_bytes(b"corrupt synthetic backup")
        self.command("--undo", record["id"], expected=1)
        self.assertEqual(self.provider.read(), original)
        self.assertTrue((self.game / ncr.MARKER).exists())

    def test_typed_pending_and_deploy_coordination_block_new_apply(self):
        name = self.captured()
        db.private(self.provider.backups)
        db.publish(self.provider.backups / "pending.json", {"schema": 1, "backup": "unresolved-synthetic"})
        self.assertIn("unresolved", self.command("--apply", name, "--sync-vortex", expected=1))
        self.assertFalse((self.game / ncr.MARKER).exists())
        (self.provider.backups / "pending.json").unlink()
        channel = self.root / "no-deploy-channel"
        db.private(channel)
        (channel / ".ncr.lock").write_text("synthetic coordinator")
        self.assertIn("deployment coordinator", self.command("--apply", name, "--sync-vortex", expected=1))

    def test_sync_steam_remains_part_of_managed_recovery(self):
        name = self.captured()
        # Existing Steam fixture contains a matching synthetic executable/depot manifest.
        fixtures.write_depot(self.cache / self.current.filename, self.current, {
            fixtures.EXE.as_posix(): b"build-251", "bin/x64/d3d12on7/LICENSE.txt": b"test license"})
        fixtures.write_appinfo(self.steam, {fixtures.APP: {"depots": {
            "branches": {"public": {"buildid": "455"}},
            "1091501": {"manifests": {"public": {"gid": "123"}}}}}})
        self.command("--apply", name, "--sync-vortex", "--sync-steam")
        _, record = self.journal()
        self.assertIn("steam", record["groups"])
        self.command("--undo", record["id"], "--yes")
        self.assertEqual(self.provider.read(), self.before)

    def test_apply_only_selector_restrictions_fail_before_discovery(self):
        cases = [["--apply", "state-test", "--sync-vortex", "--output-game", "unused"],
                 ["--apply", "state-test", "--sync-vortex", "--vortex-profile", "unused"],
                 ["--undo", "restore-test", "--sync-vortex"],
                 ["--apply", "state-test", "--sync-vortex", "--deploy"]]
        for args in cases:
            with self.subTest(args=args), redirect_stderr(io.StringIO()), patch.object(ncr, "steam_root") as discover:
                with self.assertRaises(SystemExit) as error: ncr.main(args)
                self.assertEqual(error.exception.code, 2)
                discover.assert_not_called()

    def test_source_roots_mismatch_and_process_guard_are_fail_closed(self):
        name = self.captured()
        self.seed([("settings###mods###installPath###cyberpunk2077", str(self.root / "other"))])
        self.assertIn("roots differ", self.command("--apply", name, "--sync-vortex", expected=1))
        with patch.object(ncr, "guard_processes", side_effect=ValueError("synthetic Vortex is running")):
            self.assertIn("Vortex is running", self.command("--apply", name, "--sync-vortex", expected=1))


@unittest.skipUnless(native.AVAILABLE, "Windows, Node and existing classic-level@3.0.0 runtime required")
class PackageReconstructionTests(unittest.TestCase):
    setUp = fixtures.NightCityRestoreTests.setUp
    write = staticmethod(fixtures.NightCityRestoreTests.write)
    snapshot = fixtures.NightCityRestoreTests.snapshot
    prepare = native.OfflineTests.prepare
    seed = native.OfflineTests.seed
    command = ManagedApplyTests.command
    journal = ManagedApplyTests.journal
    replace_metadata = ManagedApplyTests.replace_metadata

    def captured(self, **kwargs):
        return ManagedApplyTests.captured(self, legacy=False, **kwargs)

    def registry(self):
        with db.lease(self.provider.database), self.provider.copied() as (copied, _, _):
            return self.provider.run("capture", copied)["registrations"]

    def inventory(self):
        return central.scan({"game": self.game, "staging": self.stage, "settings": self.settings,
                             "profiles": self.provider.data / "cyberpunk2077/profiles"})[0]

    def remove_alpha(self):
        # Delete only the generated test registration. Leave the old profile's reference intact.
        script = """
const path=require('node:path'),req=require('node:module').createRequire(path.join(process.argv[2],'package.json'));
const {ClassicLevel}=req('classic-level');
(async()=>{const db=new ClassicLevel(process.argv[1],{keyEncoding:'utf8',valueEncoding:'utf8'});
try {await db.open();const ops=[];for await(const key of db.keys()) {
if(key.startsWith('persistent###mods###cyberpunk2077###alpha.dot###')) ops.push({type:'del',key});}
await db.batch(ops,{sync:true});}finally{await db.close();}})().catch(()=>process.exitCode=1);
"""
        subprocess.run([native.NODE, "-e", script, str(self.provider.database), str(native.RUNTIME)],
                       check=True, capture_output=True, timeout=20)
        self.mod.unlink()
        shutil.rmtree(self.staged_mod.parents[3])

    def assert_undo(self, record, before_files, before_registry, active_profile="stable"):
        self.command("--undo", record["id"], "--yes")
        self.assertEqual(self.inventory(), before_files)
        self.assertEqual(self.registry(), before_registry)
        self.assertEqual(self.provider.read()["activeProfileId"], active_profile)

    def test_removed_package_registration_and_links_return_then_undo_restores_absence(self):
        name = self.captured()
        self.remove_alpha()
        before, registry = self.inventory(), self.registry()
        snapshot_bytes = (self.snap / "game/vortex.deployment.json").read_bytes()
        self.command("--apply", name, "--sync-vortex")
        _, record = self.journal()
        mapping = next(row for row in record["vortex"]["plan"]["packages"] if row["sourceId"] == "alpha.dot")
        target = self.stage / mapping["installationPath"] / "archive/pc/mod/mod.archive"
        self.assertEqual(target.read_bytes(), b"test mod")
        self.assertTrue(os.path.samefile(target, self.mod))
        self.assertFalse(os.path.samefile(target, self.snap / "staging/mod package/archive/pc/mod/mod.archive"))
        self.assertNotIn("alpha.dot", self.registry())
        self.assertTrue(record["vortex"]["plan"]["profile"]["modState"][mapping["id"]]["enabled"])
        manifest = ncr.read_json(self.game / "vortex.deployment.json")
        self.assertEqual(manifest["files"][0]["source"], mapping["installationPath"])
        self.assertEqual((self.snap / "game/vortex.deployment.json").read_bytes(), snapshot_bytes)
        self.assert_undo(record, before, registry)
        self.assertFalse((self.stage / mapping["installationPath"]).exists())

    def test_updated_package_coexists_with_snapshot_version_and_undo_returns_v2(self):
        name = self.captured()
        self.seed([("persistent###mods###cyberpunk2077###alpha.dot###attributes###version", "2")])
        self.write(self.staged_mod, b"updated version two")
        before, registry = self.inventory(), self.registry()
        self.command("--apply", name, "--sync-vortex")
        _, record = self.journal()
        cloned = next(row for row in record["vortex"]["plan"]["packages"] if row["sourceId"] == "alpha.dot")
        self.assertEqual(self.registry()["alpha.dot"], registry["alpha.dot"])
        self.assertEqual(self.registry()[cloned["id"]]["attributes"]["version"], "1")
        self.assertEqual(self.staged_mod.read_bytes(), b"updated version two")
        self.assertEqual(self.mod.read_bytes(), b"test mod")
        self.assertFalse(os.path.samefile(self.mod, self.staged_mod))
        self.assertNotIn("alpha.dot", record["vortex"]["plan"]["profile"]["modState"])
        self.assert_undo(record, before, registry)
        self.assertTrue(os.path.samefile(self.mod, self.staged_mod))

    def test_additional_live_package_is_preserved_during_reconstruction_and_undo(self):
        name = self.captured()
        self.remove_alpha()
        self.seed([("persistent###mods###cyberpunk2077###later", {
            "id": "later", "state": "installed", "type": "", "installationPath": "later"})])
        self.write(self.stage / "later/payload.bin", b"extra current package")
        before, registry = self.inventory(), self.registry()
        self.command("--apply", name, "--sync-vortex")
        _, record = self.journal()
        self.assertEqual(self.registry()["later"], registry["later"])
        self.assertEqual((self.stage / "later/payload.bin").read_bytes(), b"extra current package")
        self.assertNotIn("later", record["vortex"]["plan"]["profile"]["modState"])
        self.assert_undo(record, before, registry)

    def test_disabled_missing_package_is_rebuilt_without_being_deployed(self):
        name = self.captured()
        (self.stage / "beta/disabled.txt").unlink()
        before, registry = self.inventory(), self.registry()
        self.command("--apply", name, "--sync-vortex")
        _, record = self.journal()
        row = next(row for row in record["vortex"]["plan"]["packages"] if row["sourceId"] == "beta")
        self.assertFalse(record["vortex"]["plan"]["profile"]["modState"][row["id"]]["enabled"])
        self.assertEqual((self.stage / row["installationPath"] / "disabled.txt").read_bytes(), b"disabled package")
        self.assertFalse((self.game / "disabled.txt").exists())
        self.assert_undo(record, before, registry)

    def test_dry_run_and_corrupt_saved_payload_never_mutate_live_data(self):
        name = self.captured()
        self.remove_alpha()
        before, registry = self.inventory(), self.provider.read()
        preview = self.command("--apply", name, "--sync-vortex", "--dry-run")
        self.assertIn("Package reconstruction: 1 registrations", preview)
        self.assertFalse(list(self.store.glob("restore-*")))
        self.assertEqual(self.inventory(), before)
        self.assertEqual(self.provider.read(), registry)
        self.write(self.snap / "staging/mod package/archive/pc/mod/mod.archive", b"corrupt saved bytes")
        self.command("--apply", name, "--sync-vortex", expected=1)
        self.assertFalse(list(self.store.glob("restore-*")))
        self.assertEqual(self.inventory(), before)
        self.assertEqual(self.provider.read(), registry)

    def test_rule_ids_tags_type_and_installer_choices_are_mapped_without_editing_old_instances(self):
        def custom(test):
            test.seed([
                ("persistent###mods###cyberpunk2077###alpha.dot###type", "custom-synthetic"),
                ("persistent###mods###cyberpunk2077###alpha.dot###attributes###installerChoices", {"option": "chosen"}),
                ("persistent###mods###cyberpunk2077###alpha.dot###rules", [
                    {"type": "after", "reference": {"id": "beta", "idHint": "beta", "tag": "beta-tag"}}]),
                ("persistent###mods###cyberpunk2077###beta###attributes###referenceTag", "beta-tag")])
        name = self.captured(prepare_hook=custom)
        self.write(self.stage / "beta/disabled.txt", b"new beta bytes")
        before, registry = self.inventory(), self.registry()
        self.command("--apply", name, "--sync-vortex")
        _, record = self.journal()
        mapping = {row["sourceId"]: row["id"] for row in record["vortex"]["plan"]["packages"]}
        current = self.registry()
        alpha, beta = current[mapping["alpha.dot"]], current[mapping["beta"]]
        self.assertEqual(alpha["type"], "custom-synthetic")
        self.assertEqual(alpha["attributes"]["installerChoices"], {"option": "chosen"})
        self.assertEqual(alpha["rules"][0]["reference"], {
            "id": mapping["beta"], "idHint": mapping["beta"], "tag": beta["attributes"]["referenceTag"]})
        self.assertNotEqual(beta["attributes"]["referenceTag"], "beta-tag")
        self.assertEqual(current["alpha.dot"], registry["alpha.dot"])
        self.assertEqual(current["beta"], registry["beta"])
        self.assert_undo(record, before, registry)

    def test_repeated_apply_reuses_package_and_newest_first_undo_preserves_it(self):
        name = self.captured()
        self.remove_alpha()
        before, registry = self.inventory(), self.registry()
        self.command("--apply", name, "--sync-vortex")
        first_path, first = self.journal()
        invalid = copy.deepcopy(first["vortex"]["plan"])
        invalid["schema"] = 1
        with db.lease(self.provider.database), self.provider.copied() as (copied, _, _):
            with self.assertRaisesRegex(ValueError, "helper failed"):
                self.provider.run("managed-status", copied, {"plan": invalid})
        output = self.command("--apply", name, "--sync-vortex")
        self.assertIn("Package reconstruction: 0 registrations, 0 files", output)
        second_path = next(p for p in self.store.glob("restore-*/restore-*.json") if p != first_path)
        second = ncr.read_json(second_path)
        package = first["vortex"]["plan"]["packages"][0]
        self.command("--undo", second["id"], "--yes")
        self.assertIn(package["id"], self.registry())
        self.assert_undo(first, before, registry)

    def test_lost_native_acknowledgement_rolls_back_rebuilt_packages_and_registration(self):
        name = self.captured()
        self.remove_alpha()
        before, registry = self.inventory(), self.registry()
        original = db.Offline.run
        def lost_ack(provider, mode, *args, **kwargs):
            result = original(provider, mode, *args, **kwargs)
            if mode == "managed-write":
                raise ValueError("synthetic lost acknowledgement after commit")
            return result
        with patch.object(db.Offline, "run", lost_ack):
            self.command("--apply", name, "--sync-vortex", expected=1)
        _, record = self.journal()
        self.assertEqual(record["status"], "undone")
        self.assertEqual(self.inventory(), before)
        self.assertEqual(self.registry(), registry)
        self.assertFalse((self.provider.backups / "pending.json").exists())

    def test_failed_registration_inverse_leaves_pending_and_resumes_with_central_undo(self):
        name = self.captured()
        self.remove_alpha()
        before, registry = self.inventory(), self.registry()
        original = Managed.edit
        def fail_after_commit(managed, *args, **kwargs):
            original(managed, *args, **kwargs)
            raise ValueError("synthetic failure after registration")
        with patch.object(Managed, "edit", fail_after_commit), patch.object(
                Managed, "restore_central", side_effect=ValueError("synthetic inverse failure")):
            self.command("--apply", name, "--sync-vortex", expected=1)
        path, record = self.journal()
        self.assertEqual(record["status"], "installing")
        self.assertTrue((self.provider.backups / "pending.json").exists())
        self.assert_undo(record, before, registry)
        self.assertEqual(ncr.read_json(path)["status"], "undone")
        self.assertFalse((self.provider.backups / "pending.json").exists())

    def test_occupied_reconstruction_identity_is_preserved_while_using_another_identity(self):
        name = self.captured()
        self.remove_alpha()
        self.command("--apply", name, "--sync-vortex")
        first_path, record = self.journal()
        package = record["vortex"]["plan"]["packages"][0]
        saved = self.registry()[package["id"]]
        self.command("--undo", record["id"], "--yes")
        self.seed([("persistent###mods###cyberpunk2077###" + package["id"], saved)])
        self.write(self.stage / package["installationPath"] / "foreign.txt", b"retain this occupied namespace")
        before, registry = self.inventory(), self.registry()
        self.command("--apply", name, "--sync-vortex")
        second_path = next(p for p in self.store.glob("restore-*/restore-*.json") if p != first_path)
        second = ncr.read_json(second_path)
        new_package = second["vortex"]["plan"]["packages"][0]
        self.assertNotEqual(new_package["id"], package["id"])
        self.assertEqual(self.registry()[package["id"]], registry[package["id"]])
        self.assertEqual((self.stage / package["installationPath"] / "foreign.txt").read_bytes(), b"retain this occupied namespace")
        self.assertEqual(self.mod.read_bytes(), b"test mod")
        self.assert_undo(second, before, registry)

    def test_updated_reconstructed_dependency_gets_new_identity_and_referring_rules(self):
        def custom(test):
            test.seed([("persistent###mods###cyberpunk2077###alpha.dot###rules",
                        [{"type": "after", "reference": {"id": "beta"}}])])
        name = self.captured(prepare_hook=custom)
        self.write(self.stage / "beta/disabled.txt", b"beta version two")
        initial, initial_registry = self.inventory(), self.registry()
        self.command("--apply", name, "--sync-vortex")
        first_path, first = self.journal()
        old = {p["sourceId"]: p for p in first["vortex"]["plan"]["packages"]}
        self.seed([("persistent###mods###cyberpunk2077###" + old["beta"]["id"] + "###attributes###version", "3")])
        self.write(self.stage / old["beta"]["installationPath"] / "disabled.txt", b"beta version three")
        before, registry = self.inventory(), self.registry()
        self.command("--apply", name, "--sync-vortex")
        second_path = next(p for p in self.store.glob("restore-*/restore-*.json") if p != first_path)
        second = ncr.read_json(second_path)
        new = {p["sourceId"]: p for p in second["vortex"]["plan"]["packages"]}
        for key in ("alpha.dot", "beta"):
            self.assertNotEqual(new[key]["id"], old[key]["id"])
            self.assertEqual(self.registry()[old[key]["id"]], registry[old[key]["id"]])
        alpha = self.registry()[new["alpha.dot"]["id"]]
        self.assertEqual(alpha["rules"][0]["reference"]["id"], new["beta"]["id"])
        self.assertEqual((self.stage / old["beta"]["installationPath"] / "disabled.txt").read_bytes(), b"beta version three")
        self.assert_undo(second, before, registry, first["vortex"]["plan"]["profile"]["id"])
        self.assert_undo(first, initial, initial_registry)

    def test_empty_package_directory_and_absent_profile_flag_are_reconstructed(self):
        name = self.captured()
        shutil.rmtree(self.stage / "absent")
        before, registry = self.inventory(), self.registry()
        self.command("--apply", name, "--sync-vortex")
        _, record = self.journal()
        package = next(p for p in record["vortex"]["plan"]["packages"] if p["sourceId"] == "absent")
        self.assertTrue((self.stage / package["installationPath"] / "empty").is_dir())
        self.assertNotIn(package["id"], record["vortex"]["plan"]["profile"]["modState"])
        self.assert_undo(record, before, registry)

    def test_invalid_registration_and_collection_reconstruction_fail_before_live_mutation(self):
        name = self.captured()
        state = ncr.read_json(self.snap / "state.json")
        metadata = ncr.read_json(self.snap / "mods.json")
        alpha = next(m for m in metadata["mods"] if m["id"] == "alpha.dot")
        self.remove_alpha()
        before, registry = self.inventory(), self.registry()
        alpha["registration"]["attributes"]["secret"] = "SYNTHETIC-SECRET"
        self.replace_metadata(state, metadata)
        self.command("--apply", name, "--sync-vortex", expected=1)
        del alpha["registration"]["attributes"]["secret"]
        alpha["registration"]["type"] = "collection"
        self.replace_metadata(state, metadata)
        self.assertIn("Collection", self.command("--apply", name, "--sync-vortex", expected=1))
        self.assertFalse(list(self.store.glob("restore-*")))
        self.assertEqual(self.inventory(), before)
        self.assertEqual(self.registry(), registry)


if __name__ == "__main__":
    unittest.main()
