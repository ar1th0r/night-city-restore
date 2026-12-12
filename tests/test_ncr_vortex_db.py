"""Offline provider tests against synthetic LevelDB databases; never launch Vortex."""

import copy
import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from night_city_restore import cli as ncr
from night_city_restore.core import mods
import ncr_vortex
from ncr_vortex import database as db
from tests import test_ncr as fixtures

RUNTIME = Path(os.environ.get("NCR_VORTEX_RUNTIME", str(Path.home() / "VortexReader")))
NODE = shutil.which("node.exe") or shutil.which("node")
AVAILABLE = os.name == "nt" and NODE and (RUNTIME / "node_modules/classic-level/package.json").is_file()
SEED = """
const fs=require('node:fs'),path=require('node:path');
const req=require('node:module').createRequire(path.join(process.argv[2],'package.json'));
const {ClassicLevel}=req('classic-level'); let text='';
process.stdin.setEncoding('utf8'); process.stdin.on('data',s=>text+=s);
process.stdin.on('end',async()=>{const db=new ClassicLevel(process.argv[1],{keyEncoding:'utf8',valueEncoding:'utf8'});
try {await db.open(); await db.batch(JSON.parse(text).map(([key,value])=>({type:'put',key,value:JSON.stringify(value)})),{sync:true});}
catch(e){console.error(e.message);process.exitCode=1;}finally{await db.close();}});
"""


@unittest.skipUnless(AVAILABLE, "Windows, Node and existing classic-level@3.0.0 runtime required")
class OfflineTests(unittest.TestCase):
    setUp = fixtures.NightCityRestoreTests.setUp
    write = staticmethod(fixtures.NightCityRestoreTests.write)
    snapshot = fixtures.NightCityRestoreTests.snapshot
    cli = fixtures.NightCityRestoreTests.cli

    def prepare(self, blobs=False):
        version = patch.object(db, "product_version", return_value="2.12.0")
        version.start(); self.addCleanup(version.stop)
        guard = patch.object(db, "closed")
        guard.start(); self.addCleanup(guard.stop)
        data = self.root / "synthetic-vortex"
        data.mkdir()
        self.fake_exe = self.root / "Vortex.exe"
        self.fake_exe.write_bytes(b"not executable; version reader mocked")
        self.provider = db.Offline(data=data, runtime=RUNTIME, node=Path(NODE), executable=self.fake_exe,
                                   backups=self.root / "private-backups")
        self.state = {"persistent": {"profiles": {
            "stable": {"id": "stable", "gameId": "cyberpunk2077", "name": "Synthetic Stable",
                       "modState": {"alpha.dot": {"enabled": True, "enabledTime": 10, "disabledTime": 3},
                                    "beta": {"enabled": False, "disabledTime": 7}, "orphan": {"enabled": False}}},
            "empty": {"id": "empty", "gameId": "cyberpunk2077", "name": "Empty"},
            "other-game": {"id": "other-game", "gameId": "other", "name": "Do not export"}},
            "mods": {"cyberpunk2077": {
                "alpha.dot": {"id": "alpha.dot", "state": "installed", "installationPath": "mod package",
                              "attributes": {"name": "Synthetic Alpha", "version": "1", "secret": "SYNTHETIC-SECRET"}},
                "beta": {"id": "beta", "state": "installed", "installationPath": "beta"},
                "absent": {"id": "absent", "state": "installed", "installationPath": "absent"}}},
            "deployment": {"needToDeploy": {"cyberpunk2077": False, "other": False}}},
            "settings": {"profiles": {"activeProfileId": "stable", "nextProfileId": "stable"},
                         "mods": {"installPath": {"cyberpunk2077": str(self.stage)}},
                         "gameMode": {"discovered": {"cyberpunk2077": {"path": str(self.game)}}}},
            "confidential": {"account": {"token": "SYNTHETIC-SECRET"}}}
        rows = []
        def flatten(value, parts):
            if isinstance(value, dict) and value:
                for key, child in value.items(): flatten(child, [*parts, key])
            else: rows.append(("###".join(parts), value))
        if blobs:
            rows = [("persistent###profiles", self.state["persistent"]["profiles"])]
            rest = copy.deepcopy(self.state); del rest["persistent"]["profiles"]
            flatten(rest, [])
        else: flatten(self.state, [])
        self.seed(rows)

    def seed(self, rows):
        result = subprocess.run([NODE, "-e", SEED, str(self.provider.database), str(RUNTIME)],
                                input=json.dumps(rows), capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_read_only_copy_all_profiles_mod_union_and_original_bytes(self):
        self.prepare()
        before = db.inventory(self.provider.database)
        view = self.provider.read()
        self.assertEqual(before, db.inventory(self.provider.database))
        self.assertEqual([p["id"] for p in view["profiles"]], ["empty", "stable"])
        rows = {m["id"]: m for m in view["profiles"][1]["mods"]}
        self.assertIsNone(rows["absent"]["enabled"])
        self.assertFalse(rows["absent"]["entryPresent"])
        self.assertFalse(rows["orphan"]["managerRecord"])
        self.assertNotIn("SYNTHETIC-SECRET", json.dumps(view))

    def test_capture_schema2_component_format3_and_source_lock_lifetime(self):
        self.prepare()
        self.seed([("persistent###mods###cyberpunk2077###alpha.dot###attributes###name", None),
                   ("persistent###mods###cyberpunk2077###alpha.dot###attributes###modName", "Fallback Alpha")])
        with ExitStack() as resources:
            captured = ncr_vortex.capture_profile(self.fake_exe, None, self.game, self.stage, self.store,
                                                 resources=resources, data=self.provider.data, runtime=RUNTIME, node=Path(NODE))
            with self.assertRaisesRegex(ValueError, "locked"):
                with db.lease(self.provider.database): pass
            ncr_vortex.check_capture(captured)
            native = subprocess.run([NODE, "-e", SEED, str(self.provider.database), str(RUNTIME)],
                                    input="[]", capture_output=True, text=True, timeout=20)
            self.assertNotEqual(native.returncode, 0, "The read lease must also block the native LevelDB opener")
            # A rejected native opener can still rotate diagnostic files before locking.
            if db.inventory(self.provider.database) != captured["sourceProof"]["records"]:
                with self.assertRaisesRegex(ValueError, "changed"):
                    ncr_vortex.check_capture(captured)
            state = {"files": {}, "folders": {}, "links": {}, "settings": None}
            component = mods.component(captured, state)
            self.assertEqual(component["formatVersion"], 3)
            self.assertEqual(component["handoff"]["method"], "closed-db-copy-v1")
            self.assertNotIn(b"SYNTHETIC-SECRET", mods.encoded(component))
            self.assertEqual(next(row for row in component["mods"] if row["id"] == "alpha.dot")["name"], "Fallback Alpha")
        with db.lease(self.provider.database): pass

    def test_full_snapshot_offline_capture_and_verify(self):
        self.prepare()
        args = ["--safe", "--sync-vortex", "--game", str(self.game), "--steam", str(self.steam),
                "--staging", str(self.stage), "--settings", str(self.settings), "--store", str(self.store),
                "--vortex-data", str(self.provider.data), "--vortex-runtime", str(RUNTIME),
                "--vortex-node", NODE, "--vortex-exe", str(self.fake_exe)]
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()): self.assertEqual(ncr.main(args), 0)
        snapshot = self.snapshot()
        state = ncr.read_json(snapshot / "state.json")
        self.assertEqual(state["schema"], 2)
        self.assertEqual(state["components"]["mods"]["formatVersion"], 3)
        report = mods.snapshot_report(self.store, snapshot.name)
        self.assertEqual(report["metadataFormat"], 3)
        self.assertTrue(all("registration" not in row for row in report["mods"]))
        self.cli("--verify", snapshot.name)
        self.cli("--apply", snapshot.name, "--dry-run")

    def test_bulk_write_backup_full_restore_and_other_profile_preservation(self):
        self.prepare()
        before = self.provider.read()
        result = self.provider.mutate("stable", [{"id": "alpha.dot", "enabled": False}, {"id": "beta", "enabled": True}])
        self.assertEqual(result["changed"], 2)
        self.assertTrue((self.provider.backups / result["backup"] / "backup.json").is_file())
        after = self.provider.read()
        self.assertTrue(after["needToDeploy"])
        rows = {m["id"]: m for m in next(p for p in after["profiles"] if p["id"] == "stable")["mods"]}
        self.assertFalse(rows["alpha.dot"]["enabled"]); self.assertTrue(rows["beta"]["enabled"])
        self.assertEqual(after["profiles"][0], before["profiles"][0])
        dirty_backup = self.provider.backup()
        self.provider.mutate(restore=result["backup"])
        self.assertEqual(self.provider.read()["logicalDigest"], before["logicalDigest"])
        restored = self.provider.mutate(restore=dirty_backup)
        self.assertTrue(restored["needToDeploy"])
        self.assertEqual(self.provider.read()["logicalDigest"], after["logicalDigest"])

    def test_parent_blob_write_keeps_sibling_profile_and_opposite_timestamp(self):
        self.prepare(blobs=True)
        before = self.provider.read()
        self.provider.mutate("stable", [{"id": "alpha.dot", "enabled": False}])
        after = self.provider.read()
        self.assertEqual(before["profiles"][0], after["profiles"][0])
        script = """
const path=require('node:path'); const req=require('node:module').createRequire(path.join(process.argv[2],'package.json'));
const {ClassicLevel}=req('classic-level'); const d=new ClassicLevel(process.argv[1],{createIfMissing:false});
(async()=>{try{console.log(await d.get('persistent###profiles'));}finally{await d.close();}})().catch(()=>process.exitCode=1);
"""
        with db.lease(self.provider.database), self.provider.copied() as (copied, _, _):
            result = subprocess.run([NODE, "-e", script, str(copied), str(RUNTIME)], capture_output=True, text=True, timeout=20)
        self.assertEqual(result.returncode, 0, result.stderr)
        profiles = json.loads(result.stdout)
        self.assertEqual(profiles["other-game"], self.state["persistent"]["profiles"]["other-game"])
        self.assertEqual(profiles["stable"]["modState"]["alpha.dot"]["enabledTime"], 10)
        self.assertGreater(profiles["stable"]["modState"]["alpha.dot"]["disabledTime"], 3)
        # A restore round trip checks all unrelated persisted bytes logically, including secret and other-game fields.
        backups = list(self.provider.backups.glob("vortex-*"))
        self.provider.mutate(restore=backups[0].name)
        self.assertEqual(self.provider.read()["logicalDigest"], before["logicalDigest"])

    def test_invalid_ids_unknown_mods_and_duplicate_batch_do_not_write(self):
        self.prepare()
        before = db.inventory(self.provider.database)
        for profile, changes in (("missing", [{"id": "beta", "enabled": True}]),
                                 ("stable###name", [{"id": "beta", "enabled": True}]),
                                 ("stable", [{"id": "orphan", "enabled": True}]),
                                 ("stable", [{"id": "beta", "enabled": True}, {"id": "beta", "enabled": False}]),
                                 ("stable", [{"id": "beta", "enabled": "true"}])):
            with self.assertRaises(ValueError): self.provider.mutate(profile, changes)
            self.assertEqual(before, db.inventory(self.provider.database))

    def test_pending_failure_blocks_new_writes_and_restore_recovers(self):
        self.prepare()
        run = self.provider.run
        def fail(mode, *args, **kwargs):
            if mode == "write": raise KeyboardInterrupt()
            return run(mode, *args, **kwargs)
        with patch.object(self.provider, "run", side_effect=fail), self.assertRaises(KeyboardInterrupt):
            self.provider.mutate("stable", [{"id": "beta", "enabled": True}])
        pending = ncr.read_json(self.provider.backups / "pending.json")
        with self.assertRaisesRegex(ValueError, "unresolved"):
            self.provider.mutate("stable", [{"id": "beta", "enabled": True}])
        self.provider.mutate(restore=pending["backup"])
        self.assertFalse((self.provider.backups / "pending.json").exists())

    def test_corrupt_backup_and_running_vortex_are_rejected(self):
        self.prepare()
        name = self.provider.backup()
        (self.provider.backups / name / "state.v2/CURRENT").write_bytes(b"invalid")
        with self.assertRaises(ValueError): self.provider.mutate(restore=name)
        with patch.object(db, "closed", side_effect=ValueError("Close Vortex")), self.assertRaisesRegex(ValueError, "Close Vortex"):
            self.provider.read()

    def test_postcommit_failure_preserves_backup_and_restore_reverses_complete_batch(self):
        self.prepare()
        before = self.provider.read()["logicalDigest"]
        run = self.provider.run
        def fail(mode, *args, **kwargs):
            result = run(mode, *args, **kwargs)
            if mode == "write": raise ValueError("synthetic postcommit failure")
            return result
        with patch.object(self.provider, "run", side_effect=fail), self.assertRaisesRegex(ValueError, "postcommit"):
            self.provider.mutate("stable", [{"id": "beta", "enabled": True}])
        self.assertNotEqual(self.provider.read()["logicalDigest"], before)
        pending = ncr.read_json(self.provider.backups / "pending.json")
        with self.assertRaisesRegex(ValueError, "unresolved"):
            self.provider.mutate("stable", [{"id": "beta", "enabled": False}])
        self.provider.mutate(restore=pending["backup"])
        self.assertEqual(self.provider.read()["logicalDigest"], before)

    def test_malformed_persisted_boolean_fails_without_modifying_original(self):
        self.prepare()
        self.seed([("persistent###profiles###stable###modState###beta###enabled", "false")])
        before = db.inventory(self.provider.database)
        with self.assertRaises(ValueError): self.provider.read()
        self.assertEqual(db.inventory(self.provider.database), before)

    def test_cli_reports_implicit_disabled_and_noop_is_nonmutating(self):
        self.prepare()
        before = db.inventory(self.provider.database)
        result = self.provider.mutate("stable", [{"id": "absent", "enabled": False}])
        self.assertEqual(result, {"changed": 0, "backup": None})
        self.assertEqual(before, db.inventory(self.provider.database))
        with patch.object(db, "Offline", return_value=self.provider), redirect_stdout(io.StringIO()) as output:
            self.assertEqual(ncr_vortex.main(["list-disabled", "stable"]), 0)
        rows = json.loads(output.getvalue())
        self.assertIn("absent", [row["id"] for row in rows])


if __name__ == "__main__": unittest.main()
