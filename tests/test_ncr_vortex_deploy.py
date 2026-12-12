"""Synthetic deployment protocol and CLI tests; never start the real Vortex application."""

import io
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

import ncr_vortex_loader
from ncr_vortex import cli, deploy as native

NODE = shutil.which("node.exe") or shutil.which("node")

# Only this fake host creates links, always below the generated test tree.
HOST = r"""
const fs=require('node:fs'),path=require('node:path'),Module=require('node:module');
const config=JSON.parse(process.env.NCR_TEST_HOST);
const state={app:{appVersion:'2.12.0'},settings:{profiles:{activeProfileId:config.profile||'test'},
 gameMode:{discovered:{cyberpunk2077:{path:config.game}}},mods:{}},
 persistent:{profiles:{test:{gameId:'cyberpunk2077',modState:{alpha:{enabled:config.enabled!==false}}}},
 mods:{cyberpunk2077:{alpha:{state:'installed'}}},deployment:{needToDeploy:{cyberpunk2077:true}}},
 session:{base:{activity:config.busy?{mods:['deployment']}:{}}}};
const original=Module._load;
Module._load=function(name,...args){if(name==='@nexusmods/vortex-api')return {selectors:{installPathForGame:()=>config.staging}};return original.call(this,name,...args)};
const api={log:(_level,message,detail)=>console.error(detail?.message||message),getState:()=>state,getPath:()=>config.data,events:{emit:(event,callback,profile,progress,options)=>{
 if(event!=='deploy-mods'||profile!=='test'||options.manual!==true)throw new Error('Bad native call');
 fs.writeFileSync(config.trace,'called');
 if(config.hang)return true;
 if(config.fail){setTimeout(()=>callback(new Error('synthetic native failure')),20);return true;}
 const source=path.join(config.staging,'alpha/init.lua'),target=path.join(config.game,'init.lua');
 if(state.persistent.profiles.test.modState.alpha.enabled){if(!fs.existsSync(target))fs.linkSync(source,target);}
 else if(fs.existsSync(target))fs.unlinkSync(target);
 state.persistent.deployment.needToDeploy.cyberpunk2077=false;
 setTimeout(()=>callback(null),20);return true;}}};
require(config.entry).default({api,requireVersion:()=>{},once:cb=>cb()});
setInterval(()=>{},1000);
"""


@unittest.skipUnless(os.name == "nt", "Windows Vortex launch arguments")
class VortexStartTests(unittest.TestCase):
    def test_default_data_starts_without_user_data_override_or_database_access(self):
        with tempfile.TemporaryDirectory(prefix="ncr-start-args-") as temporary:
            root = Path(temporary).resolve()
            data = root / "roaming/Vortex"
            executable = root / "Vortex.exe"
            with patch.dict(os.environ, {"APPDATA": str(root / "roaming"), "NODE_OPTIONS": "synthetic-untrusted"}), \
                 patch.object(native.subprocess, "Popen") as launch, redirect_stderr(io.StringIO()), \
                 patch("ncr_vortex.database.lease", side_effect=AssertionError("No database lease during deployment")):
                native.start_vortex(executable, data)
                self.assertEqual(launch.call_args.args[0], [str(executable)])
                self.assertNotIn("NODE_OPTIONS", launch.call_args.kwargs["env"])

    def test_explicit_distinct_data_root_keeps_required_override(self):
        with tempfile.TemporaryDirectory(prefix="ncr-start-args-") as temporary:
            root = Path(temporary).resolve()
            data = root / "distinct-vortex-data"
            executable = root / "Vortex.exe"
            with patch.dict(os.environ, {"APPDATA": str(root / "roaming")}), \
                 patch.object(native.subprocess, "Popen") as launch, redirect_stderr(io.StringIO()):
                native.start_vortex(executable, data)
                self.assertEqual(launch.call_args.args[0], [str(executable), "--user-data", str(data)])


class CliDeploymentTests(unittest.TestCase):
    def invoke(self, args):
        output, diagnostic = io.StringIO(), io.StringIO()
        with redirect_stdout(output), redirect_stderr(diagnostic):
            code = cli.main(args)
        return code, output.getvalue(), diagnostic.getvalue()

    def test_explicit_deploy_does_not_open_offline_database(self):
        with patch.object(native, "deploy", return_value={"state": "succeeded"}) as called, \
             patch("ncr_vortex.database.Offline", side_effect=AssertionError("Database must not open")):
            code, output, _ = self.invoke(["deploy", "test"])
        self.assertEqual(code, 0); self.assertEqual(json.loads(output)["state"], "succeeded")
        self.assertTrue(called.call_args.kwargs["start"])

    def test_save_with_deploy_reports_partial_failure_without_rollback(self):
        provider = Mock(); provider.mutate.return_value = {"changed": 1, "backup": "synthetic-backup"}
        with patch.object(native, "paths", return_value=(Path("synthetic"), Path("fake.exe"))), \
             patch.object(native, "check_extension"), patch("ncr_vortex.database.Offline", return_value=provider), \
             patch.object(native, "deploy", side_effect=ValueError("synthetic timeout")):
            code, output, diagnostic = self.invoke(["enable", "test", "alpha", "--deploy"])
        self.assertEqual(code, 1); self.assertIn("profile changes were saved", diagnostic)
        result = json.loads(output); self.assertEqual(result["backup"], "synthetic-backup")
        self.assertEqual(result["deployment"]["state"], "failed-or-unknown")
        provider.mutate.assert_called_once_with("test", [{"id": "alpha", "enabled": True}])

    def test_offline_enable_neither_prompts_nor_launches_and_noop_deploy_is_explicit(self):
        provider = Mock(); provider.mutate.return_value = {"changed": 0, "backup": None}
        with patch("ncr_vortex.database.Offline", return_value=provider), patch.object(native, "deploy") as called:
            self.assertEqual(self.invoke(["enable", "test", "alpha"])[0], 0)
            called.assert_not_called()
        with patch.object(native, "paths", return_value=(Path("synthetic"), Path("fake.exe"))), \
             patch.object(native, "check_extension"), patch("ncr_vortex.database.Offline", return_value=provider), \
             patch.object(native, "deploy", return_value={"state": "succeeded"}) as called:
            self.assertEqual(self.invoke(["disable", "test", "alpha", "--deploy"])[0], 0)
            called.assert_called_once()

    def test_missing_extension_fails_before_mutation(self):
        with patch.object(native, "paths", return_value=(Path("synthetic"), Path("fake.exe"))), \
             patch.object(native, "check_extension", side_effect=ValueError("not installed")), \
             patch("ncr_vortex.database.Offline") as provider:
            self.assertEqual(self.invoke(["enable", "test", "alpha", "--deploy"])[0], 1)
            provider.assert_not_called()

    def test_oversized_deploy_flags_fail_before_mutation(self):
        provider = Mock()
        ids = ["synthetic-" + str(i) + "x" * 220 for i in range(120)]
        with patch.object(native, "paths", return_value=(Path("synthetic"), Path("fake.exe"))), \
             patch.object(native, "check_extension"), patch("ncr_vortex.database.Offline", return_value=provider):
            code, _, diagnostic = self.invoke(["enable", "test", *ids, "--deploy"])
        self.assertEqual(code, 1); self.assertIn("Too many flags", diagnostic)
        provider.mutate.assert_not_called()

    @unittest.skipUnless(NODE, "Node required for extension controller tests")
    def test_extension_controller_native_api_contract(self):
        result = subprocess.run([NODE, "--test", str(Path(__file__).parent / "vortex/test-core.cjs")],
                                capture_output=True, text=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


@unittest.skipUnless(os.name == "nt" and NODE, "Windows ACL and Node required")
class DeploymentProtocolTests(unittest.TestCase):
    def setUp(self):
        self.stack = ExitStack(); self.addCleanup(self.stack.close)
        temporary = self.stack.enter_context(tempfile.TemporaryDirectory(prefix="ncr-deploy-test-"))
        self.root = Path(temporary).resolve()
        self.game = self.root / "game"; self.game.mkdir()
        self.stage = self.root / "staging"; (self.stage / "alpha").mkdir(parents=True)
        (self.stage / "alpha/init.lua").write_bytes(b"synthetic deployment payload")
        self.data = self.root / "vortex-data"; self.data.mkdir()
        self.exe = self.root / "Vortex.exe"; self.exe.write_bytes(b"never executed")
        self.stack.enter_context(patch.dict(os.environ, {"LOCALAPPDATA": str(self.root / "local")}))
        self.stack.enter_context(patch.object(native, "product_version", return_value="2.12.0"))
        self.stack.enter_context(patch.object(native, "guard_processes"))
        self.stack.enter_context(redirect_stderr(io.StringIO()))
        self.stack.enter_context(patch.object(native, "start_vortex", side_effect=AssertionError("No actual Vortex starts")))
        native.install_extension(self.data, self.exe)

    def host(self, **options):
        config = {"data": str(self.data), "game": str(self.game), "staging": str(self.stage),
                  "entry": str(native.EXTENSION / "index.js"), "trace": str(self.root / "called.txt"), **options}
        process = subprocess.Popen([NODE, "-e", HOST], env={**os.environ, "NCR_TEST_HOST": json.dumps(config)},
                                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        def finish():
            if process.poll() is None: process.terminate()
            _, diagnostic = process.communicate(timeout=10)
            if diagnostic:
                self.fail(diagnostic.decode(errors="replace"))
        self.stack.callback(finish)
        return process

    def deploy(self, **kwargs):
        return native.deploy("test", data=self.data, executable=self.exe, timeout=10, **kwargs)

    def test_real_private_file_handshake_deploys_synthetic_hardlink_and_reports_success(self):
        self.host()
        def guards(names):
            if names == {"vortex.exe"}: raise ValueError("Synthetic existing Vortex host")
        with patch.object(native, "guard_processes", side_effect=guards):
            result = self.deploy(expected=[{"id": "alpha", "enabled": True}], start=True)
        self.assertEqual(result["state"], "succeeded")
        self.assertTrue(os.path.samefile(self.stage / "alpha/init.lua", self.game / "init.lua"))
        self.assertEqual(native.status()["state"], "succeeded")
        self.assertNotIn("token", native.status())
        self.assertFalse((native.channel_root() / ".ncr.lock").exists())
        self.assertFalse(self.game.with_name(".game.ncr.lock").exists())

    def test_disabled_native_deploy_removes_only_synthetic_game_link(self):
        os.link(self.stage / "alpha/init.lua", self.game / "init.lua")
        self.host(enabled=False)
        self.assertEqual(self.deploy(expected=[{"id": "alpha", "enabled": False}])["state"], "succeeded")
        self.assertFalse((self.game / "init.lua").exists())
        self.assertTrue((self.stage / "alpha/init.lua").exists())

    def test_wrong_profile_and_expected_flag_fail_without_native_call(self):
        self.host(profile="other")
        with self.assertRaisesRegex(ValueError, "Select this profile"):
            self.deploy()
        self.assertFalse((self.root / "called.txt").exists())

    def test_native_failure_is_not_reported_as_success(self):
        self.host(fail=True)
        with self.assertRaisesRegex(ValueError, "synthetic native failure"):
            self.deploy()
        self.assertFalse((self.game / "init.lua").exists())

    def test_target_lock_blocks_commit_and_preserves_existing_lock(self):
        locked = self.game.with_name(".game.ncr.lock"); locked.write_text("synthetic other operation")
        self.host()
        with self.assertRaisesRegex(ValueError, "lock already exists"):
            self.deploy()
        self.assertFalse((self.root / "called.txt").exists())
        self.assertEqual(locked.read_text(), "synthetic other operation")

    def test_missing_journal_blocks_commit(self):
        workspace = self.game.with_name(".game.ncr-restore-20261211T000000Z-aabbccdd"); workspace.mkdir()
        (workspace / "journal.json").write_text(json.dumps({"journal": str(self.root / "restore-20261211T000000Z-aabbccdd.json")}))
        self.host()
        with self.assertRaisesRegex(ValueError, "Missing restore journal"):
            self.deploy()
        self.assertFalse((self.root / "called.txt").exists())

    def test_timeout_without_host_cancels_without_queued_future_deploy(self):
        ticks = iter([0, 20])
        with patch.object(native.time, "monotonic", side_effect=lambda: next(ticks)):
            with self.assertRaisesRegex(ValueError, "timed out"):
                self.deploy()
        self.assertEqual(native.status()["state"], "cancelled")
        self.assertFalse((self.root / "called.txt").exists())

    def test_failed_start_reports_exit_code_and_cancels_without_commit(self):
        launched = Mock(); launched.poll.return_value = 42
        with patch.object(native, "start_vortex", return_value=launched) as called:
            with self.assertRaisesRegex(ValueError, "exit code 42"):
                self.deploy(start=True)
            called.assert_called_once()
        self.assertEqual(native.status()["state"], "cancelled")

    def test_timeout_after_commit_retains_uncertainty_and_blocks_retry(self):
        process = self.host(hang=True)
        with self.assertRaisesRegex(ValueError, "timed out"):
            self.deploy()
        self.assertTrue((self.root / "called.txt").exists())
        self.assertEqual(native.status()["state"], "running")
        with self.assertRaisesRegex(ValueError, "unresolved"):
            self.deploy()
        with patch.object(native, "guard_processes", side_effect=ValueError("Close Vortex")):
            with self.assertRaisesRegex(ValueError, "Close Vortex"):
                native.status(clear=True)
        process.terminate(); process.wait(timeout=10)
        self.assertTrue(native.status(clear=True)["cleared"])
        self.assertFalse((native.channel_root() / "current.json").exists())
        self.assertTrue(list(native.channel_root().glob("*/claim.json")))

    def test_unprotected_protocol_root_is_rejected_before_publication(self):
        root = native.channel_root(); root.mkdir(parents=True)
        with self.assertRaisesRegex(ValueError, "owner/protection"):
            self.deploy()
        self.assertFalse((root / "current.json").exists())

    def test_extension_install_is_idempotent_and_refuses_modified_files(self):
        self.assertFalse(native.install_extension(self.data, self.exe)["installed"])
        target = self.data / "plugins" / native.EXTENSION_ID / "index.js"
        target.write_bytes(b"keep modified extension")
        with self.assertRaisesRegex(ValueError, "differs"):
            native.install_extension(self.data, self.exe)
        self.assertEqual(target.read_bytes(), b"keep modified extension")


if __name__ == "__main__": unittest.main()
