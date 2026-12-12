"""Explicit native Vortex deployment; offline database operations stay independent."""

import json
import os
import re
import shutil
import subprocess
import sys
import time
from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4

from night_city_restore.core.files import absolute, disjoint, lock, read_json, regular_file
from night_city_restore.core.processes import BLOCKING, guard_processes
from night_city_restore.core.recovery import check_pending_target
from night_city_restore.steam.plans import product_version
from .database import private, publish as atomic_publish

EXTENSION = Path(__file__).parent / "extension"
EXTENSION_ID = "ncr-vortex-deploy"
FILES = ("index.js", "core.js", "info.json")
TERMINAL = {"succeeded", "failed", "cancelled"}


def publish(path, value):
    # Windows readers can briefly deny rename/delete sharing. Never publish partial JSON.
    for attempt in range(20):
        try:
            atomic_publish(path, value)
            return
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.025)


def remove(path):
    for attempt in range(20):
        try:
            path.unlink(missing_ok=True)
            return
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.025)


def channel_root():
    return absolute(Path(os.environ["LOCALAPPDATA"]) / "NightCityRestore/vortex-deploy")


def paths(data=None, executable=None):
    data = absolute(data or Path(os.environ["APPDATA"]) / "Vortex")
    executable = absolute(executable or Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "Vortex/Vortex.exe")
    regular_file(executable)
    if product_version(executable) not in ("2.12.0", "2.12.0.0"):
        raise ValueError("Native deployment currently requires Vortex 2.12.0.")
    return data, executable


def check_extension(data):
    installed = absolute(data / "plugins" / EXTENSION_ID)
    for name in FILES:
        source, target = EXTENSION / name, installed / name
        try:
            regular_file(target)
        except FileNotFoundError:
            raise ValueError("Deploy extension is missing. Run ncr-vortex install-extension while Vortex is closed.") from None
        if source.read_bytes() != target.read_bytes():
            raise ValueError("Deploy extension differs from this NCR version; update it while Vortex is closed.")
    return installed


def install_extension(data=None, executable=None):
    data, _ = paths(data, executable)
    guard_processes({"vortex.exe"})
    target = absolute(data / "plugins" / EXTENSION_ID)
    if target.exists():
        check_extension(data)
        return {"extension": str(target), "installed": False}
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = absolute(target.with_name("." + target.name + ".partial-" + uuid4().hex))
    temporary.mkdir()
    try:
        for name in FILES:
            shutil.copyfile(EXTENSION / name, temporary / name)
        guard_processes({"vortex.exe"})
        temporary.rename(target)
    finally:
        # Only files just created by this installation attempt may be removed.
        if temporary.exists():
            for name in FILES:
                (temporary / name).unlink(missing_ok=True)
            temporary.rmdir()
    return {"extension": str(target), "installed": True}


def checked_json(path):
    regular_file(absolute(path))
    if path.stat().st_size > 32768:
        raise ValueError("Oversized deployment protocol record.")
    value = read_json(path)
    if not isinstance(value, dict):
        raise ValueError("Invalid deployment protocol record.")
    return value


def current(root):
    pointer = root / "current.json"
    if not pointer.exists():
        return None
    record = checked_json(pointer)
    if record.get("schema") != 1 or not re.fullmatch(r"[a-f0-9]{32}", str(record.get("id"))):
        raise ValueError("Invalid deployment operation pointer; preserve it for diagnosis.")
    operation = absolute(root / record["id"])
    request = checked_json(operation / "request.json")
    if request.get("id") != record["id"]:
        raise ValueError("Deployment operation identity mismatch.")
    return operation, request


def response(operation, request):
    file = operation / "result.json"
    if not file.exists():
        return {"state": "waiting", "started": False}
    record = checked_json(file)
    if (record.get("schema") != 1 or record.get("id") != request["id"]
            or record.get("token") != request["token"] or record.get("profileId") != request["profileId"]):
        raise ValueError("Deployment response authentication failed.")
    return record


def status(*, clear=False):
    root = channel_root()
    if not root.exists():
        return {"state": "none"}
    private(root)
    with lock(root / ".ncr.lock"):
        active = current(root)
        if active is None:
            return {"state": "none"}
        operation, request = active
        record = response(operation, request)
        result = {key: value for key, value in record.items() if key != "token"}
        result.update(operation=request["id"], profileId=request["profileId"], records=str(operation))
        if clear:
            guard_processes({"vortex.exe"})
            if request["expires"] > int(time.time() * 1000):
                raise ValueError("Wait until this request expires before clearing its coordination pointer.")
            remove(root / "current.json")
            result["cleared"] = True
            result["warning"] = "Coordination only; deployment effects were not undone. Records retained."
        return result


def validate_profile(profile):
    if (not isinstance(profile, str) or not profile or len(profile) > 256 or "###" in profile
            or any(ord(char) < 32 for char in profile)):
        raise ValueError("Pass an exact nonempty Cyberpunk profile ID.")


def validate_expected(changes):
    if not isinstance(changes, list) or len(changes) > 20000:
        raise ValueError("Expected deploy flags must be a bounded list.")
    seen = set()
    for row in changes:
        if not isinstance(row, dict):
            raise ValueError("Invalid expected mod flags.")
        validate_profile(row.get("id"))
        if type(row.get("enabled")) is not bool or row["id"] in seen:
            raise ValueError("Invalid or duplicate expected mod flags.")
        seen.add(row["id"])
    if len(json.dumps(changes).encode("utf-8")) > 24000:
        raise ValueError("Too many flags for --deploy. Save this batch offline, then run deploy PROFILE_ID separately.")


def start_vortex(executable, data):
    environment = {key: value for key, value in os.environ.items()
                   if not key.startswith(("NODE_", "ELECTRON_", "NCR_BRIDGE_", "VORTEX_E2E"))}
    print("Starting Vortex normally for requested profile deployment; Vortex remains open.", file=sys.stderr, flush=True)
    command = [str(executable)]
    default_data = absolute(Path(os.environ["APPDATA"]) / "Vortex")
    # Vortex 2.12 opens a second persistor whenever --user-data is present, even
    # when it names the already-open default database. That conflicts with itself.
    if data != default_data:
        command.extend(["--user-data", str(data)])
    # No Electron export, private user-data copy, hidden hooks or forced shutdown.
    return subprocess.Popen(command, env=environment,
                            cwd=executable.parent, stdin=subprocess.DEVNULL,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP)


def deploy(profile, *, data=None, executable=None, backups=None, timeout=180, start=False, expected=None):
    validate_profile(profile)
    validate_expected(expected if expected is not None else [])
    if not 10 <= timeout <= 600:
        raise ValueError("Deployment timeout must be between 10 and 600 seconds.")
    data, executable = paths(data, executable)
    check_extension(data)
    backups = absolute(backups or Path(os.environ["LOCALAPPDATA"]) / "NightCityRestore/vortex-backups")
    guard_processes(BLOCKING - {"vortex.exe", "steam.exe"})
    root = channel_root()
    disjoint(data, backups, root)
    private(root); private(backups)
    with lock(root / ".ncr.lock"), lock(backups / ".ncr.lock"), ExitStack() as targets:
        if (backups / "pending.json").exists():
            raise ValueError("Resolve the pending offline database write before deployment.")
        active = current(root)
        if active and response(*active).get("state") not in TERMINAL:
            raise ValueError("Previous deployment is unresolved; run deploy-status. Do not retry blindly.")
        identifier, token = uuid4().hex, uuid4().hex + uuid4().hex
        operation = absolute(root / identifier); operation.mkdir()
        request = {"schema": 1, "id": identifier, "token": token, "profileId": profile,
                   "data": str(data), "expires": int((time.time() + timeout) * 1000),
                   "expected": expected or []}
        if len(json.dumps(request).encode("utf-8")) > 32768:
            raise ValueError("Deployment request exceeds its protocol size limit.")
        publish(operation / "request.json", request)
        publish(root / "current.json", {"schema": 1, "id": identifier})
        committed = False; last_message = None; launched = None
        deadline = time.monotonic() + timeout
        try:
            if start:
                try:
                    guard_processes({"vortex.exe"})
                except ValueError:
                    pass  # An existing host must answer through its extension; no second instance is launched.
                else:
                    launched = start_vortex(executable, data)
            while time.monotonic() < deadline:
                publish(operation / "permit.json", {"id": identifier, "token": token,
                        "until": int(time.time() * 1000) + 3000})
                record = response(operation, request)
                phase = record.get("state")
                if launched is not None and not record.get("host"):
                    exit_code = launched.poll()
                    if exit_code not in (None, 0):
                        raise ValueError(f"Vortex startup failed with exit code {exit_code}; no deploy completion received.")
                message = record.get("message", phase)
                if message != last_message:
                    print(f"Vortex deployment: {message}", file=sys.stderr, flush=True)
                    last_message = message
                if phase == "succeeded":
                    return {"state": phase, "profileId": profile, "scope": "entire-profile",
                            "operation": identifier, "verification": "vortex-callback-and-pending-flag"}
                if phase in ("failed", "unknown"):
                    raise ValueError(record.get("message", "Deployment failed or result is unknown."))
                if phase == "ready" and not committed:
                    if record.get("data") != str(data) or not re.fullmatch(r"[a-f0-9]{32}", str(record.get("host"))):
                        raise ValueError("Unexpected Vortex deployment session.")
                    roots = [absolute(Path(record[key])) for key in ("game", "staging")]
                    disjoint(*roots, backups, root)
                    for target in roots:
                        targets.enter_context(lock(target.with_name(f".{target.name}.ncr.lock")))
                        check_pending_target(target)
                    guard_processes(BLOCKING - {"vortex.exe", "steam.exe"})
                    committed = True  # Publication can race cancellation; retain uncertainty once attempted.
                    publish(operation / "commit.json", {"id": identifier, "token": token,
                            "host": record["host"], "digest": record["digest"]})
                time.sleep(0.25)
            raise ValueError("Deployment timed out; Vortex may be waiting for input. Inspect deploy-status before retrying.")
        except BaseException:
            if not committed:
                publish(operation / "cancel.json", {"id": identifier, "token": token})
                publish(operation / "result.json", {"schema": 1, "id": identifier, "token": token,
                        "profileId": profile, "state": "cancelled", "started": False})
            raise
        finally:
            remove(operation / "permit.json")
