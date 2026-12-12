"""Validate and verify the on-disk snapshot format."""

import hashlib
import re
import stat
from dataclasses import asdict
from pathlib import Path

from night_city_restore.core.files import absolute, digest, exists, inspect, path_key, read_json, regular_file, relative, tree
from night_city_restore.steam.plans import APP, EXE, VersionPlan

STATE_ID = re.compile(r"state-[a-zA-Z0-9._-]+(?<![.])")
MARKER = ".ncr-applied.json"
LEGACY_MARKER = ".ncrb-applied.json"


def validate_record(record):
    if (not isinstance(record, dict) or type(record.get("size")) is not int or record["size"] < 0
            or not re.fullmatch(r"[0-9a-f]{64}", str(record.get("sha256")))):
        raise ValueError("Invalid file record in snapshot.")


def read_snapshot(store, name):
    """Return validated snapshot records and its optional historical mod component."""
    if not STATE_ID.fullmatch(name):
        raise ValueError("Pass a state-* directory name from the snapshot store.")
    path = absolute(store / name)
    state = read_json(absolute(path / "state.json"))
    if not isinstance(state, dict) or type(state.get("schema")) is not int or state["schema"] not in (1, 2) or state["id"] != name or state["app"] != APP:
        raise ValueError(f"Invalid or incompatible snapshot: {path}")
    metadata = None
    if state["schema"] == 2:
        from night_city_restore.core.mods import load_component
        metadata = load_component(path, state)
    elif "components" in state or exists(path / "mods.json"):
        raise ValueError("Profile metadata requires snapshot schema 2.")
    VersionPlan.from_json(state)
    paths = state["paths"]
    if (not isinstance(paths, dict) or set(paths) != {"game", "staging", "settings"}
            or any(not isinstance(value, str) or not Path(value).is_absolute() for value in paths.values())):
        raise ValueError(f"Invalid restore paths in {path / 'state.json'}")
    indexed = {}
    for group in ("game", "staging"):
        actual, folders = tree(path / group)
        expected = {}
        for name, record in state["files"][group].items():
            validate_record(record)
            rel = relative(name)
            key = path_key(rel)
            if key in expected or key not in actual or actual[key] != (rel, record["size"]):
                raise ValueError(f"Snapshot file is missing, duplicated, or the wrong size: {group}/{name}")
            expected[key] = (rel, record)
        if expected.keys() != actual.keys():
            raise ValueError(f"Unexpected files in {path / group}")
        saved_dirs = state["folders"][group]
        if not isinstance(saved_dirs, list):
            raise ValueError(f"Invalid snapshot directory list for {group}.")
        expected_dirs = {relative(name) for name in saved_dirs}
        if len({path_key(folder) for folder in expected_dirs}) != len(saved_dirs):
            raise ValueError(f"Duplicate snapshot directories in {group}.")
        if not expected_dirs.issubset(set(folders)):
            raise ValueError(f"Snapshot directories are missing from {path / group}")
        indexed[group] = expected
    settings = path / "UserSettings.json"
    if state["settings"] is None:
        if exists(settings):
            raise ValueError("Unexpected UserSettings.json in snapshot.")
    else:
        validate_record(state["settings"])
        regular_file(settings)
    if path_key(EXE) not in indexed["game"] or {MARKER, LEGACY_MARKER} & indexed["game"].keys():
        raise ValueError("Invalid game directory in snapshot.")
    for dest, src in state["links"].items():
        if indexed["game"][dest][1] != indexed["staging"][src][1]:
            raise ValueError(f"Mismatched checksums for hardlink {dest}")
    return path, state, indexed, metadata


def load_state(store, name):
    """Preserve the existing three-value reader contract for restore/verify callers."""
    path, state, indexed, _ = read_snapshot(store, name)
    return path, state, indexed


def verify_file(path, record, steam_sha1=None):
    info = inspect(path)
    if not stat.S_ISREG(info.st_mode) or info.st_size != record["size"]:
        raise ValueError(f"Snapshot checksum or size mismatch: {path}")
    if steam_sha1 is None:
        sha256 = digest(path)
    else:
        depot_hash, snapshot_hash = hashlib.sha1(), hashlib.sha256()
        with path.open("rb") as file:
            for block in iter(lambda: file.read(4 * 1024 * 1024), b""):
                depot_hash.update(block)
                snapshot_hash.update(block)
        if depot_hash.hexdigest() != steam_sha1:
            raise ValueError(f"Snapshot file differs from its Steam depot: {path}. Restore without --sync-steam.")
        sha256 = snapshot_hash.hexdigest()
    if sha256 != record["sha256"]:
        raise ValueError(f"Snapshot checksum or size mismatch: {path}")


def verify(store, name):
    path, state, indexed = load_state(store, name)
    for group, files in indexed.items():
        for rel, record in files.values():
            verify_file(path / group / rel, record)
    if state["settings"] is not None:
        verify_file(path / "UserSettings.json", state["settings"])
    print(f"All SHA-256 checksums match: {path}")


def snapshot_marker(state, index, **extra):
    return {"state": state["id"], **asdict(VersionPlan.from_json(state)),
            "exe_sha256": index[path_key(EXE)][1]["sha256"], **extra}
