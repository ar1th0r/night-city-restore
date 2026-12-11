"""Offline Vortex 2.12 adapter: checked copies, bounded Node helper, backed-up writes."""

import ctypes
import hashlib
import json
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from ncr_files import absolute, capacity, copy_checked, digest, disjoint, fingerprint, lock, read_json, regular_file
from ncr_processes import guard_processes
from ncr_steam import product_version
from .runtime import default_node, default_runtime

BACKUP_ID = re.compile(r"vortex-\d{8}T\d{6}Z-[a-f0-9]{8}")
MAX_DB = 1024 * 1024 * 1024


def closed():
    guard_processes({"vortex.exe"})


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode()


def publish(path, value):
    temporary = path.with_name(path.name + "." + uuid4().hex + ".tmp")
    try:
        with temporary.open("xb") as stream:
            stream.write(json_bytes(value)); stream.flush(); os.fsync(stream.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def private(path):
    from . import windows as security
    if not path.exists():
        path.mkdir(parents=True)
        from .windows import user_sid
        subprocess.run(["icacls", str(path), "/inheritance:r", "/grant:r", f"*{user_sid()}:(OI)(CI)F"],
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True)
    security.private_directory(path)


@contextmanager
def lease(database):
    """Deny sharing of the existing LOCK file; never create or write it."""
    database = absolute(database)
    regular_file(database / "LOCK")
    closed()
    if os.name != "nt":
        raise ValueError("Offline Vortex operations require Windows.")
    from ctypes import wintypes as w
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    create = kernel.CreateFileW
    create.argtypes = [w.LPCWSTR, w.DWORD, w.DWORD, ctypes.c_void_p, w.DWORD, w.DWORD, w.HANDLE]
    create.restype = w.HANDLE
    close = kernel.CloseHandle; close.argtypes = [w.HANDLE]; close.restype = w.BOOL
    handle = create(str(database / "LOCK"), 0x80000000, 0, None, 3, 0x80, None)
    if handle == w.HANDLE(-1).value:
        raise ValueError("Vortex database is locked or inaccessible; close Vortex before continuing.")
    try:
        closed()
        yield
    finally:
        close(handle)


def inventory(database):
    database = absolute(database)
    result = {}; total = 0
    for path in sorted(database.iterdir()):
        if path.name == "LOCK":
            regular_file(path); continue
        meta = regular_file(absolute(path))
        total += meta.st_size
        if total > MAX_DB or len(result) >= 10000:
            raise ValueError("Vortex database exceeds the supported copy limits.")
        before = fingerprint(meta)
        result[path.name] = {"size": meta.st_size, "sha256": digest(path), "fingerprint": list(before)}
        if before != fingerprint(regular_file(path)):
            raise ValueError("Vortex database changed while being inspected.")
    if "CURRENT" not in result:
        raise ValueError("Vortex database has no CURRENT record.")
    current = (database / "CURRENT").read_bytes()
    if not re.fullmatch(rb"MANIFEST-[0-9]+\r?\n", current) or current.decode().strip() not in result:
        raise ValueError("Invalid Vortex database manifest reference.")
    return result


def content_records(records):
    return {name: {key: row[key] for key in ("size", "sha256")} for name, row in records.items()}


def copy_database(source, target, records):
    target.mkdir()
    for name, row in records.items():
        copy_checked(source / name, target / name, row["size"], sha256=row["sha256"])
    if inventory(source) != records:
        raise ValueError("Vortex database changed while being copied.")
    return hashlib.sha256(json_bytes(content_records(records))).hexdigest()


class Offline:
    def __init__(self, *, data=None, runtime=None, node=None, executable=None, backups=None):
        if os.name != "nt":
            raise ValueError("Offline Vortex operations require Windows.")
        self.data = absolute(data or Path(os.environ["APPDATA"]) / "Vortex")
        self.database = absolute(self.data / "state.v2")
        self.runtime = absolute(runtime or default_runtime())
        selected_node = node or default_node(self.runtime) or shutil.which("node.exe") or shutil.which("node")
        if not selected_node:
            raise ValueError("Node.js is required for offline Vortex access; use --vortex-node EXE.")
        self.node = absolute(Path(selected_node))
        if self.node.name.casefold() != "node.exe":
            raise ValueError("--vortex-node must identify node.exe, never Vortex.exe.")
        regular_file(self.node)
        executable = absolute(executable or Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Vortex/Vortex.exe")
        regular_file(executable)
        version = product_version(executable)
        if version not in ("2.12.0", "2.12.0.0"):
            raise ValueError("Offline Vortex access currently requires verified Vortex 2.12.0 executable metadata.")
        self.backups = absolute(backups or Path(os.environ["LOCALAPPDATA"]) / "NightCityRestore/vortex-backups")
        disjoint(self.data, self.backups)
        self.helper = absolute(Path(__file__).parent / "resources/offline.cjs")
        regular_file(self.helper)
        try:
            package = read_json(self.runtime / "node_modules/classic-level/package.json")
        except FileNotFoundError:
            raise ValueError("classic-level@3.0.0 was not found; select its installed runtime with --vortex-runtime DIR.") from None
        if package.get("version") != "3.0.0":
            raise ValueError("Install classic-level@3.0.0 in the explicitly selected Vortex runtime directory.")

    @contextmanager
    def copied(self, source=None):
        source = self.database if source is None else source
        records = inventory(source)
        with tempfile.TemporaryDirectory(prefix="ncr-offline-") as temporary:
            root = absolute(Path(temporary))
            # TemporaryDirectory creates the root first; protect it before copying private database bytes.
            from . import windows
            from .windows import user_sid
            subprocess.run(["icacls", str(root), "/inheritance:r", "/grant:r", f"*{user_sid()}:(OI)(CI)F"],
                           stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, check=True)
            windows.private_directory(root)
            copied = root / "state.v2"
            source_digest = copy_database(source, copied, records)
            yield copied, records, source_digest

    def run(self, mode, database, request=None, *, commit=False):
        environment = {key: value for key, value in os.environ.items()
                       if not key.startswith(("NODE_", "NCR_BRIDGE_", "ELECTRON_", "VORTEX_E2E"))}
        command = [str(self.node), str(self.helper), mode, str(database), str(self.runtime)]
        if not commit:
            result = subprocess.run(command, input=json_bytes(request or {}), stdout=subprocess.PIPE,
                                    stderr=subprocess.PIPE, timeout=30, env=environment,
                                    creationflags=subprocess.CREATE_NO_WINDOW)
            if result.returncode or len(result.stdout) > 8 * 1024 * 1024:
                raise ValueError("Offline LevelDB helper failed; no successful result was accepted.")
            return self.decode(result.stdout)
        # A two-step handshake lets Python recheck process guards after the native DB lock is held.
        process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                   env=environment, creationflags=subprocess.CREATE_NO_WINDOW)
        lines = queue.Queue()
        def collect():
            for line in iter(lambda: process.stdout.readline(8193), b""):
                lines.put(line)
            lines.put(b"")
        thread = threading.Thread(target=collect, daemon=True); thread.start()
        try:
            process.stdin.write(json_bytes(request)); process.stdin.flush()
            try: ready = lines.get(timeout=30)
            except queue.Empty: raise TimeoutError("Offline writer did not acquire the database in time.") from None
            if self.decode(ready) != {"ready": True}:
                raise ValueError("Offline writer could not validate the current database; backup retained.")
            closed()
            process.stdin.write(b"commit\n"); process.stdin.flush()
            try: result = self.decode(lines.get(timeout=30))
            except queue.Empty: raise TimeoutError("Offline write verification timed out; backup retained.") from None
            process.wait(timeout=10)
            if process.returncode or result.get("verified") is not True:
                raise ValueError("Offline write was not verified; restore the recorded backup before further writes.")
            return result
        finally:
            if process.poll() is None:
                process.kill(); process.wait(timeout=10)  # Only this Node helper, never Vortex.
            process.stdin.close(); process.stdout.close(); thread.join(timeout=2)

    @staticmethod
    def decode(data):
        try:
            def unique(pairs):
                output = {}
                for key, value in pairs:
                    if key in output: raise ValueError("Duplicate helper JSON key")
                    output[key] = value
                return output
            return json.loads(data.decode("utf-8"), object_pairs_hook=unique)
        except (ValueError, UnicodeError, RecursionError):
            raise ValueError("Offline helper did not return valid complete JSON.") from None

    def read(self):
        with lease(self.database), self.copied() as (copied, records, _):
            result = self.run("dump", copied)
            closed()
            if inventory(self.database) != records:
                raise ValueError("Vortex database changed during reading.")
            return result

    def backup_locked(self):
        private(self.backups)
        name = "vortex-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ-") + uuid4().hex[:8]
        partial = self.backups / ("." + name + ".partial")
        partial.mkdir()
        records = inventory(self.database)
        capacity([(self.backups, sum(row["size"] for row in records.values()))])
        copy_database(self.database, partial / "state.v2", records)
        publish(partial / "backup.json", {"schema": 1, "id": name, "source": str(self.database),
                                          "files": content_records(records), "lockExcluded": True})
        partial.rename(self.backups / name)
        return name

    def backup(self):
        private(self.backups)
        with lock(self.backups / ".ncr.lock"), lease(self.database):
            return self.backup_locked()

    def saved(self, name):
        if not BACKUP_ID.fullmatch(name):
            raise ValueError("Pass an exact vortex-* backup ID.")
        private(self.backups)
        root = absolute(self.backups / name)
        record = read_json(root / "backup.json")
        source = root / "state.v2"
        if (record.get("schema") != 1 or record.get("id") != name or record.get("source") != str(self.database)
                or record.get("lockExcluded") is not True or content_records(inventory(source)) != record.get("files")):
            raise ValueError("Backup identity, source or checksums do not match.")
        return source

    def mutate(self, profile=None, changes=None, restore=None):
        private(self.backups)
        with lock(self.backups / ".ncr.lock"):
            return self._mutate(profile, changes, restore)

    def _mutate(self, profile, changes, restore):
        pending = self.backups / "pending.json"
        if pending.exists() and (restore is None or read_json(pending).get("backup") != restore):
            raise ValueError("An offline write is unresolved; restore its backup before another write.")
        with ExitStack() as copies:
            with lease(self.database):
                copied, records, _ = copies.enter_context(self.copied())
                before = self.run("dump", copied)
                request = {"profileId": profile, "changes": changes, "now": int(datetime.now(timezone.utc).timestamp() * 1000)}
                if restore:
                    original_backup = self.saved(restore)
                    backup_copy, _, _ = copies.enter_context(self.copied(original_backup))
                    expected = self.run("dump", backup_copy)
                    plan = {"changed": 1, "expectedDigest": expected["logicalDigest"]}
                    request["backupCopy"] = str(backup_copy)
                else:
                    plan = self.run("plan", copied, request)
                    if plan["changed"] == 0:
                        return {"changed": 0, "backup": None}
                name = self.backup_locked()
                closed()
                if inventory(self.database) != records:
                    raise ValueError("Database changed before write; backup retained.")
                request.update(beforeDigest=before["logicalDigest"], expectedDigest=plan["expectedDigest"])
                publish(pending, {"schema": 1, "backup": name, "source": str(self.database), "expectedDigest": plan["expectedDigest"]})
                print(f"Vortex database backup: {name}", file=sys.stderr, flush=True)
            # The worker now acquires LevelDB's own lock; a lost race fails without applying the batch.
            result = self.run("restore" if restore else "write", self.database, request, commit=True)
            with lease(self.database), self.copied() as (checked, _, _):
                if self.run("dump", checked)["logicalDigest"] != plan["expectedDigest"]:
                    raise ValueError("Persistent write verification failed; restore the recorded backup.")
            pending.unlink()
            return {"changed": result["changed"], "backup": name,
                    "needToDeploy": expected["needToDeploy"] if restore else True}
