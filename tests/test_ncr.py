"""Exercise file restore, Steam manifest import, and recovery on temporary trees."""

import hashlib
import io
import json
import os
import struct
import subprocess
import sys
import tempfile
import unittest
from contextlib import ExitStack, redirect_stdout
from itertools import count
from pathlib import Path
from unittest.mock import MagicMock, patch

from night_city_restore import cli as cb
from night_city_restore.core import files
from night_city_restore.core import recovery
from night_city_restore.core import restore
from night_city_restore.version import __version__
from night_city_restore.steam import login as depot_login
from night_city_restore.setup.path import add_user_path
from night_city_restore.steam.plans import APP, EXE, Depot, acf_get, installed, parse_acf, relative


class DepotLoginTests(unittest.TestCase):
    def test_qr_refresh_replaces_the_current_display(self):
        def frame(dark_row):
            return [" " * 18] * 2 + [dark_row] * 5 + [" " * 18] * 2

        first = frame(" " * 4 + "██" * 4 + " " * 6)
        refreshed = frame(" " * 6 + "██" * 4 + " " * 4)
        lines = [depot_login.QR_HEADER, *first, "", depot_login.QR_REFRESH,
                 depot_login.QR_HEADER, *refreshed, "Lost connection to Steam. Reconnecting",
                 "Got 12 licenses for account!", "Using app branch: 'public'."]
        for encoding in ("utf-8", "cp850"):
            with self.subTest(encoding=encoding):
                payload = "\r\n".join(lines).encode(encoding)
                script = f"import sys; sys.stdout.buffer.write({payload!r})"
                terminal = io.StringIO()
                with (redirect_stdout(terminal),
                      patch.object(depot_login, "console_byte_encoding", return_value="cp850")):
                    result = depot_login.download_attempt([sys.executable, "-c", script], None, redraw=True)

                self.assertEqual(result, depot_login.DownloadResult(0, False))
                output = terminal.getvalue()
                self.assertEqual(output.count("\x1b[?1049h"), 1)
                self.assertEqual(output.count("\x1b[H\x1b[2J"), 2)
                self.assertNotIn(depot_login.QR_HEADER, output)
                self.assertNotIn(depot_login.QR_REFRESH, output)
                self.assertNotIn("\ufffd", output)
                self.assertIn("         \n   ████  \n   ████  \n   ▀▀▀▀  \n         ", output)
                self.assertIn("\x1b[?1049lGot 12 licenses", output)

    def test_quitting_during_the_qr_prompt_closes_the_display_and_child(self):
        frame = "\n".join([depot_login.QR_HEADER, "      ", "  ██  ", "      ", ""])
        script = f"import sys, time; sys.stdout.buffer.write({frame.encode('utf-8')!r}); sys.stdout.flush(); time.sleep(20)"
        terminal = io.StringIO()
        start = subprocess.Popen
        children = []

        def capture_child(*args, **kwargs):
            child = start(*args, **kwargs)
            children.append(child)
            return child

        def interrupt_after_drawing(text):
            if text == "\x1b[?1049h":
                raise KeyboardInterrupt
            return io.StringIO.write(terminal, text)

        with (redirect_stdout(terminal), patch.object(terminal, "write", side_effect=interrupt_after_drawing),
              patch.object(depot_login.subprocess, "Popen", side_effect=capture_child),
              self.assertRaises(KeyboardInterrupt)):
            depot_login.download_attempt([sys.executable, "-c", script], None, redraw=True)

        self.assertIsNotNone(children[0].poll())
        self.assertIn("\x1b[?1049l", terminal.getvalue())

    def test_interrupted_steam_login_retries_until_cancelled(self):
        script = (
            "import sys; print(\"Failed to authenticate with Steam: "
            "Exception of type 'SteamKit2.AsyncJobFailedException' was thrown.\"); "
            "print('Error: InitializeSteam failed'); sys.exit(1)"
        )
        command = [sys.executable, "-c", script]
        terminal = io.StringIO()
        with (ExitStack() as resources, redirect_stdout(terminal),
              patch.object(depot_login, "sleep", side_effect=[None, KeyboardInterrupt]),
              self.assertRaises(KeyboardInterrupt)):
            depot_login.DepotLogin(resources).download(command)

        self.assertEqual(terminal.getvalue().count("Retrying in 5 seconds"), 2)

    def test_a_depot_error_after_login_is_not_retried(self):
        script = (
            "import sys; print('Got 12 licenses for account!'); "
            "print('Error: App is not available from this account.'); sys.exit(1)"
        )
        command = [sys.executable, "-c", script]
        with (ExitStack() as resources, redirect_stdout(io.StringIO()), patch.object(depot_login, "sleep") as pause,
              self.assertRaises(ValueError)):
            depot_login.DepotLogin(resources).download(command)

        pause.assert_not_called()

    def test_followup_depots_reuse_sign_in_and_retry_if_steam_rejects_it(self):
        stub = """
import sys
from pathlib import Path

assert "-remember-password" in sys.argv
account_store = Path(sys.argv[2])
assert not Path("account.config").exists()
if "-qr" in sys.argv:
    account_store.touch()
    print("Success! Next time you can login with -username account_test -remember-password instead of -qr.")
else:
    assert account_store.is_file()
    assert sys.argv[sys.argv.index("-username") + 1] == "account_test"
    if "reject" in sys.argv:
        print("Access token was rejected (Expired).")
        print("Error: InitializeSteam failed")
        sys.exit(1)
print("Total downloaded from depot " + sys.argv[1])
"""
        terminal = io.StringIO()
        with ExitStack() as resources, redirect_stdout(terminal):
            account_store = Path(resources.enter_context(tempfile.TemporaryDirectory())) / "account.config"
            login = depot_login.DepotLogin(resources)
            for depot in ("base", "language", "reject"):
                login.download([sys.executable, "-c", stub, depot, str(account_store)])
            self.assertFalse((login.cwd / "account.config").exists())

        self.assertFalse(login.cwd.exists())
        output = terminal.getvalue()
        self.assertEqual(output.count("Steam sign-in approved."), 2)
        self.assertEqual(output.count("Steam could not reuse the sign-in"), 1)
        self.assertEqual(output.count("Total downloaded from depot"), 3)
        self.assertNotIn("account_test", output)


class PathSetupTests(unittest.TestCase):
    def test_setup_preserves_user_entries_and_is_idempotent(self):
        registry = MagicMock()
        registry.REG_SZ = 1
        registry.REG_EXPAND_SZ = 2
        registry.KEY_QUERY_VALUE = 1
        registry.KEY_SET_VALUE = 2
        original = r"%LOCALAPPDATA%\Programs;C:\Other Tool"
        folder = r"C:\Tools\Night City Restore"
        expected = f"{original};{folder}"
        registry.QueryValueEx.side_effect = [(original, 2), (f'{original};"{folder.swapcase()}\\"', 2)]
        registry.ExpandEnvironmentStrings.side_effect = (
            lambda value: value.replace("%LOCALAPPDATA%", r"C:\Users\Tester\AppData\Local")
        )

        with patch.dict(sys.modules, {"winreg": registry}):
            self.assertTrue(add_user_path(folder))
            self.assertFalse(add_user_path(folder))

        registry.CreateKeyEx.assert_called_with(registry.HKEY_CURRENT_USER, "Environment", 0, 3)
        key = registry.CreateKeyEx.return_value.__enter__.return_value
        registry.SetValueEx.assert_called_once_with(key, "Path", 0, 2, expected)


def varint(number):
    encoded = bytearray()
    while number > 127:
        encoded.append((number & 127) | 128)
        number >>= 7
    return bytes(encoded) + bytes([number])


def field(tag, data):
    if isinstance(data, int):
        return varint(tag << 3) + varint(data)
    return varint((tag << 3) | 2) + varint(len(data)) + data


def write_depot(path, depot, files, chunked=None):
    payload = bytearray()
    for name, value in files.items():
        content_hash = hashlib.sha1(value).digest() if value else bytes(20)
        record = field(1, name.encode()) + field(2, len(value)) + field(5, content_hash)
        offset = 0
        for data in (chunked or {}).get(name, ()):
            chunk = field(1, hashlib.sha1(data).digest()) + b"\x15" + bytes(4)
            chunk += field(3, offset) + field(4, len(data)) + field(5, len(data))
            record += field(6, chunk)
            offset += len(data)
        payload.extend(field(1, record))
    metadata = field(1, int(depot.depot)) + field(2, int(depot.manifest))
    path.write_bytes(struct.pack("<II", 0x71F617D0, len(payload)) + payload
                     + struct.pack("<II", 0x1F4812BE, len(metadata)) + metadata)


def write_appinfo(steam, apps, sharded=False):
    keys = {}

    def keyvalues(mapping):
        body = bytearray()
        for key, value in mapping.items():
            idx = keys.setdefault(key, len(keys))
            if isinstance(value, dict):
                body.extend(b"\0" + struct.pack("<I", idx) + keyvalues(value))
            else:
                body.extend(b"\1" + struct.pack("<I", idx) + str(value).encode() + b"\0")
        return bytes(body) + b"\x08"

    records = {int(app): keyvalues({"appinfo": data}) for app, data in apps.items()}
    table = b"".join(key.encode() + b"\0" for key in keys)
    if sharded:
        body, index = bytearray(), bytearray()
        for app, data in records.items():
            index.extend(struct.pack("<4I", app, len(body), len(data) + 20, 0))
            body.extend(bytes(20) + data)
        header = struct.pack("<11I", 0x0756442A, 1, 0, 1, len(records), len(index),
                             len(keys), len(table), len(body), 0, 0)
        path = steam / "appcache/appinfo/appinfo_0.vdf"
        content = header + index + table + body
    else:
        body = b"".join(struct.pack("<II", app, len(data) + 60) + bytes(60) + data for app, data in records.items())
        body += bytes(4)
        path = steam / "appcache/appinfo.vdf"
        content = struct.pack("<IIQ", 0x07564429, 1, 16 + len(body)) + body
        content += struct.pack("<I", len(keys)) + table
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)


class NightCityRestoreTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="ncr-tests-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name).resolve()
        guard = patch.object(cb, "guard_processes")
        guard.start()
        self.addCleanup(guard.stop)
        self.steam = self.root / "Mock Steam"
        self.game = self.steam / "steamapps/common/Cyberpunk 2077"
        self.stage = self.root / "Vortex/staging"
        self.settings = self.root / "settings/UserSettings.json"
        self.store = self.root / "backups"
        self.cache = self.steam / "depotcache"
        self.cache.mkdir(parents=True)
        self.current = Depot(APP, "1091501", "123")
        self.old = Depot(APP, "1091501", "124")
        app = self.game.parent.parent / "appmanifest_1091500.acf"
        self.write(app, b'"AppState" { "appid" "1091500" "buildid" "455" "installdir" "Cyberpunk 2077"'
                   b' "StateFlags" "4" "StagingSize" "0" "TargetBuildID" "455" "AutoUpdateBehavior" "1"'
                   b' "UserConfig" { "language" "german" } "MountedConfig" { "language" "german" }'
                   b' "SharedDepots" { "228988" "228980" }'
                   b' "InstalledDepots" { "1091501" { "manifest" "123" } } }')
        self.write(self.game / EXE, b"build-251")
        self.license = self.game / "bin/x64/d3d12on7/LICENSE.txt"
        self.write(self.license, b"test license")
        self.mod = self.game / "archive/pc/mod/mod.archive"
        self.staged_mod = self.stage / "mod package/archive/pc/mod/mod.archive"
        self.write(self.staged_mod, b"test mod")
        self.mod.parent.mkdir(parents=True)
        os.link(self.staged_mod, self.mod)
        self.write(self.game / "manual/config.ini", b"private config")
        self.write(self.settings, b"original settings")
        cb.write_json(self.game / "vortex.deployment.json", {
            "gameId": "cyberpunk2077", "stagingPath": str(self.stage), "targetPath": str(self.game),
            "files": [{"source": "mod package", "relPath": r"archive\pc\mod\mod.archive", "target": ""}],
        })

    @staticmethod
    def write(path, data):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def cli(self, *args, expected=0):
        # Exercise the entry point without depending on which Windows apps are open.
        source = str(Path(__file__).resolve().parents[1] / "src")
        command = (f"import sys; sys.path.insert(0, {source!r}); "
                   "from unittest.mock import patch; from night_city_restore import cli as ncr; "
                   "patch.object(ncr, 'guard_processes').start(); raise SystemExit(ncr.main())")
        result = subprocess.run(
            [sys.executable, "-B", "-c", command, "--steam", str(self.steam),
             "--staging", str(self.stage), "--settings", str(self.settings),
             "--store", str(self.store), *map(str, args)],
            cwd=Path(__file__).resolve().parents[1], capture_output=True, encoding="utf-8", errors="replace",
            env={**os.environ, "PYTHONUTF8": "1"},
        )
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        return result.stdout + result.stderr

    def snapshot(self):
        states = list(self.store.glob("state-*"))
        self.assertEqual(len(states), 1)
        return states[0]

    def test_safe_start_launches_the_game_executable_directly(self):
        executable = self.game / EXE
        argv = ["ncr", "--safe-start", "--steam", str(self.steam), "--store", str(self.store)]
        with (patch.object(sys, "argv", argv), patch.object(cb, "guard_processes"),
              patch.object(cb.subprocess, "Popen") as start, redirect_stdout(io.StringIO())):
            self.assertEqual(cb.main(), 0)
        start.assert_called_once_with([str(executable)], cwd=executable.parent)
        self.assertFalse(self.store.exists())

    def test_safe_start_refuses_to_launch_while_blocked(self):
        with (patch.object(cb, "guard_processes", side_effect=ValueError("Close Steam")),
              patch.object(cb.subprocess, "Popen") as start):
            with self.assertRaisesRegex(ValueError, "Close Steam"):
                cb.safe_start(self.game, self.store)
            self.game.with_name(f".{self.game.name}{cb.LOCK_FILENAME}").touch()
            with self.assertRaisesRegex(ValueError, "restore lock"):
                cb.safe_start(self.game, self.store)
        start.assert_not_called()

    def test_raw_round_trip_preserves_previous_and_vortex_hardlink(self):
        (self.stage / "empty").mkdir()
        output = self.cli("--safe")
        self.assertIn("Backing up game:   0%", output)
        self.assertIn("Backing up game: 100%", output)
        self.assertIn("Backing up staging: 100%", output)
        state = self.snapshot()
        self.assertIn("All SHA-256 checksums match", self.cli("--verify", state.name))
        self.mod.write_bytes(b"live mod")
        self.settings.write_bytes(b"later settings")
        self.license.unlink()
        self.write(self.game / "extra.tmp", b"new file")
        original_exe = (self.game / EXE).stat().st_ino
        preview = self.root / "Test game"
        self.cli("--apply", state.name, "--output-game", preview)
        self.assertEqual((preview / self.mod.relative_to(self.game)).read_bytes(), b"test mod")
        self.assertEqual(self.mod.read_bytes(), b"live mod")
        dry_run = self.cli("--apply", state.name, "--dry-run")
        self.assertIn(f"add: {self.license.relative_to(self.game)}", dry_run)
        self.assertIn("remove: extra.tmp", dry_run)
        self.assertIn("Snapshot data to copy: 37 bytes.", dry_run)
        self.assertFalse(self.license.exists())
        self.assertTrue((self.game / "extra.tmp").exists())
        self.assertFalse(list(self.store.glob("restore-*/restore-*.json")))
        applied = self.cli("--apply", state.name)
        run = next(line.split()[-1] for line in applied.splitlines() if line.startswith("Undo ID:"))
        self.assertEqual((self.game / EXE).stat().st_ino, original_exe)
        self.assertTrue(os.path.samefile(self.mod, self.staged_mod))
        self.assertFalse(os.path.samefile(self.mod, state / "game" / self.mod.relative_to(self.game)))
        self.assertEqual(self.mod.read_bytes(), b"test mod")
        self.assertEqual(self.settings.read_bytes(), b"original settings")
        self.assertTrue((self.stage / "empty").is_dir())
        self.assertEqual(self.license.read_bytes(), b"test license")
        self.assertFalse((self.game / "extra.tmp").exists())
        self.assertTrue((self.game / ".ncr-applied.json").is_file())
        self.assertIn("depot plan recorded by the last restore", self.cli("--plan"))
        previous = self.store / run / "originals/staging/mod package"
        game_originals = self.store / run / "originals/game"
        self.assertEqual((previous / self.mod.relative_to(self.game)).read_bytes(), b"live mod")
        self.assertEqual((game_originals / "extra.tmp").read_bytes(), b"new file")
        self.assertFalse((previous / EXE).exists())
        self.cli("--undo", run, "--yes")
        self.assertEqual(self.mod.read_bytes(), b"live mod")
        self.assertTrue(os.path.samefile(self.mod, self.staged_mod))
        self.assertEqual(self.settings.read_bytes(), b"later settings")
        self.assertTrue((self.game / "extra.tmp").is_file())
        self.assertFalse(self.license.exists())
        self.assertFalse((self.game / cb.MARKER).exists())

    def test_cli_name_and_tool_version_without_steam(self):
        for command in ([sys.executable, "-B", "-m", "ncr"], ["cmd", "/d", "/c", "ncr.cmd"]):
            if command[0] == "cmd" and os.name != "nt":
                continue
            with self.subTest(command=command):
                result = subprocess.run([*command, "--version"], cwd=Path(__file__).resolve().parents[1],
                                        capture_output=True, text=True, check=True)
                self.assertEqual(result.stdout.strip(), f"ncr {__version__}")
        self.assertIn("usage: ncr ", self.cli("--help"))
        self.assertIn("--game-version", self.cli("--help"))
        self.assertIn("ncr: error:", self.cli("--game-version", "42", expected=2))
        self.assertFalse(self.store.exists())

    def test_insufficient_space_leaves_snapshot_unpublished_and_restore_untouched(self):
        from collections import namedtuple
        from types import SimpleNamespace
        usage = namedtuple("DiskUsage", "total used free")(10**12, 10**12, 0)
        self.store.mkdir()
        args = SimpleNamespace(steam=self.steam, game=self.game, staging=self.stage,
                               settings=self.settings, store=self.store, manifests=None,
                               content=None, downloader=None, keep_file=[], version=None, depots=None)
        acf = self.game.parent.parent / "appmanifest_1091500.acf"
        with patch.object(files.shutil, "disk_usage", return_value=usage):
            with self.assertRaisesRegex(ValueError, "Not enough free space"):
                cb.save(args, self.game, acf)
        self.assertFalse(list(self.store.iterdir()))

        self.cli("--safe")
        state = self.snapshot()
        self.license.unlink()
        args.apply, args.output_game, args.dry_run, args.sync_steam = state.name, None, False, False
        with (patch.object(files.shutil, "disk_usage", return_value=usage),
              redirect_stdout(io.StringIO()), self.assertRaisesRegex(ValueError, "Not enough free space")):
            cb.apply(args, self.game)
        self.assertFalse(self.license.exists())
        self.assertFalse(list(self.store.glob("restore-*/restore-*.json")))
        self.assertFalse(list(self.game.parent.glob("*.ncr-restore-*")))

    def test_cancelled_backup_is_retryable(self):
        from types import SimpleNamespace
        self.store.mkdir()
        args = SimpleNamespace(steam=self.steam, game=self.game, staging=self.stage,
                               settings=self.settings, store=self.store, manifests=None,
                               content=None, downloader=None, keep_file=[], version=None, depots=None)
        acf = self.game.parent.parent / "appmanifest_1091500.acf"
        with (patch.object(cb, "copy_checked", side_effect=KeyboardInterrupt),
              redirect_stdout(io.StringIO()), self.assertRaises(KeyboardInterrupt)):
            cb.save(args, self.game, acf)
        self.assertFalse(list(self.store.iterdir()))
        self.cli("--safe")
        self.cli("--verify", self.snapshot().name)

    def test_path_overrides_and_overlap_checks(self):
        self.cli("--safe", "--game", self.game)
        state = self.snapshot()
        self.assertIn("Paths must not overlap",
                      self.cli("--apply", state.name, "--output-game", self.game / "nested", expected=1))
        alternate_game = self.root / "another game"
        alternate_game.mkdir()
        self.assertIn("saved game path does not match",
                      self.cli("--apply", state.name, "--game", alternate_game, expected=1))
        alternate_stage = self.root / "alternate stage"
        self.assertIn("saved staging path does not match",
                      self.cli("--apply", state.name, "--staging", alternate_stage, expected=1))
        self.assertFalse((self.game / "nested").exists())

    def test_same_size_corrupt_staging_file_is_detected_before_restore(self):
        self.cli("--safe")
        state = self.snapshot()
        (state / "staging" / self.staged_mod.relative_to(self.stage)).write_bytes(b"test bad")
        self.assertIn("checksum", self.cli("--apply", state.name, expected=1))
        self.assertTrue(os.path.samefile(self.mod, self.staged_mod))
        self.assertFalse(list(self.store.glob("restore-*/restore-*.json")))

    def test_previous_restore_marker_is_read_and_excluded_from_backups(self):
        self.cli("--safe")
        state = self.snapshot()
        self.cli("--apply", state.name)
        (self.game / cb.MARKER).rename(self.game / cb.LEGACY_MARKER)
        self.assertIn("depot plan recorded by the last restore", self.cli("--plan"))
        other = self.root / "second-store"
        self.cli("--safe", "--store", other)
        fresh = next(other.glob("state-*"))
        self.assertFalse((fresh / "game" / cb.LEGACY_MARKER).exists())
        self.cli("--verify", fresh.name, "--store", other)

    def test_can_undo_a_previous_version_journal(self):
        self.cli("--safe")
        state = self.snapshot()
        self.mod.write_bytes(b"live mod")
        run = "restore-20261211T000000Z-12345678"
        journal = self.store / f"{run}.json"
        stage = recovery.RestoreDelta("staging", self.stage, legacy=True)
        game = recovery.RestoreDelta("game", self.game, legacy=True)
        stage_rel = self.staged_mod.relative_to(self.stage)
        game_rel = self.mod.relative_to(self.game)
        stage.files[stage_rel] = (state / "staging" / stage_rel, {})
        stage.remove.append(stage_rel)
        game.links[game_rel] = stage_rel
        game.generated[Path(cb.LEGACY_MARKER)] = b""
        game.remove.append(game_rel)
        for delta in (stage, game):
            delta.workspace(run).mkdir()
        self.write(stage.saved(run, "prepared", stage_rel), b"test mod")
        link = game.saved(run, "prepared", game_rel)
        link.parent.mkdir(parents=True)
        os.link(stage.saved(run, "prepared", stage_rel), link)
        # Only the ownership field is read by this legacy undo fixture.
        self.write(game.saved(run, "prepared", Path(cb.LEGACY_MARKER)), __import__("json").dumps({"restore": run}).encode())
        plan = [(d, recovery.saved_paths(d.name, d.journal_paths())) for d in (stage, game)]
        recovery.apply_changes(run, plan)
        cb.write_json(journal, {"id": run, "status": "applied", "groups": {
            d.name: {"root": str(d.root), **d.journal_paths()} for d in (stage, game)}})
        self.cli("--undo", run)
        self.assertEqual(self.mod.read_bytes(), b"live mod")
        self.assertTrue(os.path.samefile(self.mod, self.staged_mod))
        self.assertFalse((self.game / cb.LEGACY_MARKER).exists())

    def test_hardlinked_download_cannot_enter_a_snapshot(self):
        original = self.root / "external"
        linked = self.root / "cache-file"
        original.write_bytes(b"cache")
        os.link(original, linked)
        with self.assertRaisesRegex(ValueError, "hardlinked download"):
            cb.copy_checked(linked, self.root / "snapshot-file", 5, move=True)
        self.assertTrue(os.path.samefile(original, linked))
        self.assertFalse((self.root / "snapshot-file").exists())

    def test_steam_sync_refuses_an_unfinished_update(self):
        state = self.historical_snapshot()
        acf = self.game.parent.parent / "appmanifest_1091500.acf"
        busy = acf.read_bytes().replace(b'"StateFlags" "4"', b'"StateFlags" "6"')
        acf.write_bytes(busy)
        self.assertIn("unfinished operation", self.cli("--apply", state.name, "--sync-steam", expected=1))
        self.assertEqual(acf.read_bytes(), busy)
        self.assertFalse(list(self.store.glob("restore-*/restore-*.json")))

    def test_stale_backup_lock_and_partial_leave_an_existing_snapshot_readable(self):
        self.cli("--safe")
        snapshot = self.snapshot()
        partial = self.store / ".ncr-state-interrupted.partial"
        self.write(partial / "game" / EXE, b"unfinished")
        lock = self.store / cb.LOCK_FILENAME
        lock.write_text("pid=0\n", encoding="ascii")
        self.assertIn("stale lock", self.cli("--safe", expected=1))
        self.cli("--verify", snapshot.name)
        lock.unlink()
        self.cli("--safe")
        self.assertEqual(len(list(self.store.glob("state-*"))), 2)
        self.assertEqual((partial / "game" / EXE).read_bytes(), b"unfinished")

    def test_vortex_copy_deployment_remains_independent(self):
        self.mod.unlink()
        self.write(self.mod, self.staged_mod.read_bytes())
        self.assertIn("without matching hardlinks", self.cli("--safe"))
        state = self.snapshot()
        self.assertEqual(cb.read_json(state / "state.json")["links"], {})
        self.mod.unlink()
        self.cli("--apply", state.name)
        self.assertEqual(self.mod.read_bytes(), self.staged_mod.read_bytes())
        self.assertFalse(os.path.samefile(self.mod, self.staged_mod))

    @unittest.skipUnless(os.name == "nt", "Windows junction")
    def test_rejects_junction_inside_game_without_reading_its_contents(self):
        separate = self.root / "separate"
        self.write(separate / "fixture.bin", b"outside game")
        junction = self.game / "junction"
        result = subprocess.run(["cmd", "/d", "/c", "mklink", "/J", str(junction), str(separate)],
                                capture_output=True, check=False)
        if result.returncode:
            self.skipTest("Junction creation is unavailable")
        self.addCleanup(junction.rmdir)
        self.assertIn("Symbolic link or junction", self.cli("--safe", expected=1))
        self.assertFalse(list(self.store.glob("state-*")))
        self.assertEqual((separate / "fixture.bin").read_bytes(), b"outside game")

    def test_backup_progress_updates_during_a_single_large_file(self):
        source = self.root / "archive.bin"
        size = 8 * 1024**2
        self.write(source, bytes(size))
        terminal = io.StringIO()
        with (redirect_stdout(terminal), patch.object(terminal, "isatty", return_value=True),
              patch.object(files, "monotonic", side_effect=count())):
            with cb.BackupProgress("game", 1, size) as progress:
                cb.copy_checked(source, self.root / "copy.bin", size, on_bytes=progress.add_bytes)
                progress.finish_file()

        updates = terminal.getvalue().split("\r")
        self.assertTrue(any("50% (4.0/8.0 MiB, 0/1 files)" in update for update in updates))
        self.assertTrue(updates[-1].endswith("100% (8.0/8.0 MiB, 1/1 files)\n"))

    def historical_fixture(self):
        new = {EXE.as_posix(): b"build-251", "only-new.bin": b"modern",
               "archive/shared.archive": b"unchanged", "engine/custom.ini": b"stock"}
        old = {EXE.as_posix(): b"build-250", "archive/shared.archive": b"unchanged",
               "engine/custom.ini": b"old stock"}
        for path, data in new.items():
            self.write(self.game / path, data)
        self.write(self.game / "engine/custom.ini", b"my modification")
        self.write(self.game / "r6/cache/modded/tweakdb.bin", b"new-cache")
        write_depot(self.cache / self.current.filename, self.current, new)
        write_depot(self.cache / self.old.filename, self.old, old)
        write_appinfo(self.steam, {APP: {"depots": {
            "branches": {"public": {"buildid": "455"}, "rollback_demo": {"buildid": "432", "description": "Patch 7.4"}},
            "1091501": {"manifests": {"public": {"gid": "123"}, "rollback_demo": {"gid": "124"}}},
        }}})

    def test_historical_console_import_checks_content_and_keeps_configuration(self):
        self.historical_fixture()
        console = self.old.content_dir(self.steam / "steamapps/content")
        self.write(console / EXE, b"wrong-250")
        self.assertIn(self.old.console, self.cli("--safe", "--game-version", "7.4", "--keep-file",
                                                "engine/custom.ini", expected=1))
        self.assertFalse(list(self.store.glob("state-*")))
        self.write(console / EXE, b"build-250")
        self.cli("--safe", "--game-version", "432", "--keep-file", "engine/custom.ini")
        state = self.snapshot()
        files = state / "game"
        self.assertEqual((files / EXE).read_bytes(), b"build-250")
        self.assertEqual((files / "engine/custom.ini").read_bytes(), b"my modification")
        self.assertEqual((files / "manual/config.ini").read_bytes(), b"private config")
        self.assertFalse((files / "only-new.bin").exists())
        self.assertFalse((files / "r6/cache/modded/tweakdb.bin").exists())
        self.assertTrue((console / EXE).is_file())
        self.assertEqual(cb.read_json(state / "state.json")["build"], "432")
        self.cli("--verify", state.name)

    def test_download_moves_private_cache_only_and_checks_binary_manifest(self):
        self.historical_fixture()
        from types import SimpleNamespace
        self.store.mkdir()
        args = SimpleNamespace(steam=self.steam, game=self.game, staging=self.stage,
                               settings=self.settings, store=self.store, manifests=None,
                               content=None, downloader=Path("mock.exe"), keep_file=["engine/custom.ini"],
                               version="rollback_demo", depots=None)
        acf = self.game.parent.parent / "appmanifest_1091500.acf"

        def fake_download(sources, depot, *options):
            self.assertEqual(depot, self.old)
            self.assertEqual(sources.branches[depot], "rollback_demo")
            flag, filelist = options[-2:]
            self.assertEqual(flag, "-filelist")
            self.assertEqual(Path(filelist).read_text().splitlines(), [EXE.as_posix()])
            self.write(sources.cache(depot) / EXE, b"build-250")

        terminal = io.StringIO()
        with patch.object(cb.DepotSources, "download", fake_download), redirect_stdout(terminal):
            cb.save(args, self.game, acf)
        self.assertIn("Downloading files for depot 1 of 1.", terminal.getvalue())
        self.assertIn("All required Steam files are available. Building the snapshot.", terminal.getvalue())
        self.assertIn("Snapshot saved:", terminal.getvalue())
        self.assertEqual((self.snapshot() / "game" / EXE).read_bytes(), b"build-250")
        self.assertFalse((cb.DepotSources(args, self.game).cache(self.old) / EXE).exists())

    def historical_snapshot(self):
        self.historical_fixture()
        console = self.old.content_dir(self.steam / "steamapps/content")
        self.write(console / EXE, b"build-250")
        self.write(console / "engine/custom.ini", b"old stock")
        self.cli("--safe", "--game-version", "rollback_demo")
        return self.snapshot()

    def test_historical_download_reuses_shifted_chunks_and_builds_empty_marker(self):
        self.historical_fixture()
        from types import SimpleNamespace

        archive = "archive/chunked.archive"
        original = [b"1111", b"SKIP", b"MOVE"]
        target = [b"MOVE", b"CACH", b"NEED"]
        self.write(self.game / archive, b"".join(original))
        executable = (self.game / EXE).read_bytes()
        write_depot(self.cache / self.current.filename, self.current,
                    {EXE.as_posix(): executable, archive: b"".join(original)}, {archive: original})
        write_depot(self.cache / self.old.filename, self.old,
                    {EXE.as_posix(): executable, archive: b"".join(target), "mods/.stub": b""}, {archive: target})
        self.store.mkdir()
        args = SimpleNamespace(steam=self.steam, game=self.game, staging=self.stage,
                               settings=self.settings, store=self.store, manifests=None,
                               content=None, downloader=Path("mock.exe"), keep_file=[],
                               version="rollback_demo", depots=None)
        cache = cb.DepotSources(args, self.game).cache(self.old)
        self.write(cache / archive, b"....CACH....")
        acf = self.game.parent.parent / "appmanifest_1091500.acf"

        def fake_download(sources, depot, *options):
            self.assertEqual(depot, self.old)
            self.assertEqual(Path(options[-1]).read_text().splitlines(), [archive])
            self.assertEqual((cache / archive).read_bytes(), b"MOVECACH....")
            with (cache / archive).open("r+b") as output:
                output.seek(8)
                output.write(b"NEED")

        terminal = io.StringIO()
        with patch.object(cb.DepotSources, "download", fake_download), redirect_stdout(terminal):
            cb.save(args, self.game, acf)

        state = self.snapshot()
        self.assertIn("Estimated Steam download: 4 bytes.", terminal.getvalue())
        self.assertEqual((state / "game" / archive).read_bytes(), b"MOVECACHNEED")
        self.assertEqual((state / "game/mods/.stub").read_bytes(), b"")
        self.assertEqual((self.game / archive).read_bytes(), b"1111SKIPMOVE")
        verified = self.cli("--verify", state.name)
        self.assertIn("All SHA-256 checksums match", verified)

    def test_sync_steam_records_the_target_branch_and_is_reversible(self):
        state = self.historical_snapshot()
        acf = self.game.parent.parent / "appmanifest_1091500.acf"
        original = acf.read_bytes()
        preview = self.cli("--apply", state.name, "--sync-steam", "--dry-run")
        self.assertIn("Steam install record target: rollback_demo, build 432", preview)
        self.assertEqual(acf.read_bytes(), original)
        self.assertEqual((self.game / EXE).read_bytes(), b"build-251")

        applied = self.cli("--apply", state.name, "--sync-steam")
        run = next(line.split()[-1] for line in applied.splitlines() if line.startswith("Undo ID:"))
        app = parse_acf(acf.read_text(encoding="utf-8-sig"))["AppState"]
        build, language, depots = installed(acf.read_text(encoding="utf-8-sig"))
        self.assertEqual((build, language, depots), ("432", "german", [self.old]))
        self.assertEqual(acf_get(app, "TargetBuildID"), "432")
        self.assertEqual(acf_get(app, "AutoUpdateBehavior"), "1")
        self.assertEqual(acf_get(app, "SharedDepots"), {"228988": "228980"})
        self.assertEqual(acf_get(app, "SizeOnDisk"), str(len(b"build-250unchangedold stock")))
        for field in ("UserConfig", "MountedConfig"):
            self.assertEqual(acf_get(app, field), {"language": "german", "BetaKey": "rollback_demo"})
        self.assertEqual((self.game / EXE).read_bytes(), b"build-250")
        self.cli("--undo", run, "--yes")
        self.assertEqual(acf.read_bytes(), original)
        self.assertEqual((self.game / EXE).read_bytes(), b"build-251")

    def test_sync_steam_rejects_a_modified_depot_file_even_with_a_valid_snapshot(self):
        state = self.historical_snapshot()
        acf = self.game.parent.parent / "appmanifest_1091500.acf"
        original = acf.read_bytes()
        path = "archive/shared.archive"
        changed = b"bad bytes"
        self.write(state / "game" / path, changed)
        metadata = cb.read_json(state / "state.json")
        metadata["files"]["game"][path]["sha256"] = hashlib.sha256(changed).hexdigest()
        cb.write_json(state / "state.json", metadata)
        self.cli("--verify", state.name)
        self.assertIn("differs from its Steam depot", self.cli("--apply", state.name, "--sync-steam", expected=1))
        self.assertEqual(acf.read_bytes(), original)
        self.assertEqual((self.game / EXE).read_bytes(), b"build-251")
        self.assertFalse(list(self.store.glob("restore-*/restore-*.json")))

    def test_corrupted_snapshot_cannot_change_active_files(self):
        self.cli("--safe")
        state = self.snapshot()
        (state / "game" / EXE).write_bytes(b"build-xxx")
        self.assertIn("checksum", self.cli("--verify", state.name, expected=1))
        self.assertIn("checksum", self.cli("--apply", state.name, expected=1))
        self.assertEqual((self.game / EXE).read_bytes(), b"build-251")
        self.assertFalse(list(self.store.glob("restore-*/restore-*.json")))

    def test_store_uses_the_supplied_directory(self):
        self.store = self.store / "states"
        self.cli("--safe")
        state = self.snapshot()
        self.cli("--verify", state.name, "--store", self.store.parent, expected=1)
        self.assertIn("All SHA-256 checksums match", self.cli("--verify", state.name))

    def test_failed_live_restore_reverses_the_file_moves(self):
        from types import SimpleNamespace
        self.cli("--safe")
        state = self.snapshot()
        self.mod.write_bytes(b"live mod")
        exe = self.game / EXE
        exe.write_bytes(b"build-999")
        args = SimpleNamespace(apply=state.name, output_game=None, dry_run=False, sync_steam=False, store=self.store,
                               staging=self.stage, settings=self.settings)
        rename = Path.replace
        failed = False

        def fail_when_installing_exe(source, target):
            nonlocal failed
            if target == exe and "prepared" in source.parts and not failed:
                failed = True
                raise OSError("simulated failure installing the game executable")
            return rename(source, target)

        with (patch.object(Path, "replace", fail_when_installing_exe), redirect_stdout(io.StringIO()),
              self.assertRaisesRegex(OSError, "simulated failure")):
            cb.apply(args, self.game)
        self.assertEqual(exe.read_bytes(), b"build-999")
        self.assertEqual(self.mod.read_bytes(), b"live mod")
        self.assertTrue(os.path.samefile(self.mod, self.staged_mod))
        self.assertFalse((self.game / cb.MARKER).exists())
        self.assertEqual(cb.read_json(next(self.store.glob("restore-*/restore-*.json")))["status"], "undone")

    def test_interrupted_restore_is_recovered_using_the_journal(self):
        from types import SimpleNamespace
        self.cli("--safe")
        state = self.snapshot()
        self.mod.write_bytes(b"live mod")
        args = SimpleNamespace(apply=state.name, output_game=None, dry_run=False, sync_steam=False, store=self.store,
                               staging=self.stage, settings=self.settings)

        activate = restore.activate
        calls = 0
        def partial_restore(journal, desired, get_source, guard):
            nonlocal calls
            calls += 1
            if calls == 1:
                activate(journal, {"schema": 1, "groups": {"staging": desired["groups"]["staging"]}}, get_source, guard)
                raise OSError("interrupted during restore")
            raise OSError("auto-recovery interrupted")

        with (patch.object(restore, "activate", partial_restore),
              redirect_stdout(io.StringIO()), self.assertRaisesRegex(ValueError, "auto-recovery interrupted")):
            cb.apply(args, self.game)
        journal = next(self.store.glob("restore-*/restore-*.json"))
        self.assertEqual(self.staged_mod.read_bytes(), b"test mod")
        self.assertIn(f"--undo {journal.stem}", self.cli("--apply", state.name, expected=1))
        other = self.root / "other-store"
        self.assertIn(f"--undo {journal.stem}", self.cli("--safe-start", "--store", other, expected=1))
        self.assertIn(str(self.store), self.cli("--safe", "--store", other, expected=1))
        self.cli("--undo", journal.stem, "--yes")
        self.assertEqual(self.staged_mod.read_bytes(), b"live mod")
        self.assertTrue(os.path.samefile(self.mod, self.staged_mod))
        self.assertEqual(cb.read_json(journal)["status"], "undone")

    def test_file_and_directory_changes_are_reversible(self):
        file_to_restore = self.game / "file"
        dir_to_restore = self.game / "folder"
        self.write(file_to_restore, b"snapshot file")
        (dir_to_restore / "empty").mkdir(parents=True)
        self.cli("--safe")
        state = self.snapshot()
        file_to_restore.unlink()
        self.write(file_to_restore / "extra.txt", b"live extra")
        (dir_to_restore / "empty").rmdir()
        dir_to_restore.rmdir()
        dir_to_restore.write_bytes(b"live file")
        applied = self.cli("--apply", state.name)
        run = next(line.split()[-1] for line in applied.splitlines() if line.startswith("Undo ID:"))
        self.assertEqual(file_to_restore.read_bytes(), b"snapshot file")
        self.assertTrue((dir_to_restore / "empty").is_dir())
        self.cli("--undo", run, "--yes")
        self.assertEqual((file_to_restore / "extra.txt").read_bytes(), b"live extra")
        self.assertEqual(dir_to_restore.read_bytes(), b"live file")

    def test_rejects_windows_relative_path_aliases(self):
        for path in ("../outside", r"C:\file", "/file", "abc/con.txt", "foo.", "foo /bar", "a//b"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                relative(path)

    def test_branch_from_sharded_cache_preserves_language_and_matches_dlc(self):
        app = self.game.parent.parent / "appmanifest_1091500.acf"
        acf = app.read_text()
        acf = acf.replace('"manifest" "123" }', '"manifest" "123" }'
                          ' "1091506" { "manifest" "200" }'
                          ' "2138330" { "manifest" "300" "dlcappid" "2138330" }')
        app.write_text(acf)
        branches = {
            "public": {"buildid": "455"}, "rollback_demo": {"buildid": "432", "description": "Patch 7.4",
                                                           "timebuildupdated": "300"},
            "pre_dlc": {"buildid": "400", "description": "Patch 6.1", "timebuildupdated": "100"},
            "unknown_demo": {"buildid": "433", "timebuildupdated": "400"},
        }
        write_appinfo(self.steam, {
            APP: {"depots": {
                "branches": branches,
                "1091501": {"manifests": {"rollback_demo": {"gid": "124"}, "pre_dlc": {"gid": "125"},
                                         "unknown_demo": {"gid": "126"}}},
                "1091506": {"manifests": {"rollback_demo": {"gid": "201"}, "pre_dlc": {"gid": "202"},
                                         "unknown_demo": {"gid": "203"}}},
            }},
            "2138330": {"common": {"steam_release_date": "200"}, "depots": {
                "2138330": {"manifests": {"rollback_demo": {"gid": "301"}}},
            }},
        }, sharded=True)
        self.assertIn("pre_dlc", self.cli("--branches"))
        patch = self.cli("--plan", "--game-version", "7.4", "--json")
        self.assertEqual(patch, self.cli("--plan", "--game-version", "432", "--json"))
        self.assertEqual(patch, self.cli("--plan", "--game-version", "rollback_demo", "--json"))
        self.assertEqual([d["manifest"] for d in json.loads(patch)["depots"]], ["124", "201", "301"])
        older = json.loads(self.cli("--plan", "--game-version", "6.1", "--json"))
        self.assertEqual([d["manifest"] for d in older["depots"]], ["125", "202"])
        self.assertIn("no manifest for installed depot", self.cli("--plan", "--game-version", "433", expected=1))
        self.assertIn("unavailable", self.cli("--plan", "--game-version", "7.8", expected=1))

    def test_explicit_manifest_plan_does_not_require_a_cached_branch(self):
        expected = {"version": "8.9", "build": "987", "branch": None, "depots": [
            {"app": APP, "depot": "1091501", "manifest": "125"},
            {"app": "2138330", "depot": "2138330", "manifest": "325"},
        ]}
        plan = self.root / "plan.json"
        cb.write_json(plan, expected)
        self.assertEqual(json.loads(self.cli("--plan", "--depots", plan, "--json")), expected)


if __name__ == "__main__":
    unittest.main()
