"""Plan and reverse same-volume file moves for an NCR restore."""

import json
import os
import re
import stat
from dataclasses import dataclass, field
from pathlib import Path
from uuid import uuid4

from night_city_restore.core.files import absolute, exists, inspect, path_key, read_json, relative

RESTORE_ID = re.compile(r"restore-[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}")
FILE_GROUPS = {"settings", "steam"}


@dataclass
class RestoreDelta:
    name: str
    root: Path
    files: dict = field(default_factory=dict)
    links: dict = field(default_factory=dict)
    generated: dict = field(default_factory=dict)
    remove: list = field(default_factory=list)
    mkdir: list = field(default_factory=list)
    report: list = field(default_factory=list)
    unchanged: int = 0
    legacy: bool = False

    def workspace(self, run: str) -> Path:
        prefix = "ncrb" if self.legacy else "ncr"
        return self.root.with_name(f".{self.root.name}.{prefix}-{run}")

    def saved(self, run, section, rel):
        return self.workspace(run) / section / (self.root.name if rel == Path() else rel)

    def journal_paths(self):
        new = [*self.files, *self.links, *self.generated]
        return {key: [path.as_posix() for path in paths]
                for key, paths in (("remove", self.remove), ("mkdir", self.mkdir), ("new", new))}

    @property
    def copy_bytes(self):
        return sum(record["size"] for _, record in self.files.values())


def journal_write(path: Path, record: dict) -> None:
    pending = path.with_suffix(f".{uuid4().hex}.tmp")
    try:
        with pending.open("x", encoding="utf-8") as file:
            json.dump(record, file, ensure_ascii=False, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        pending.replace(path)
    finally:
        pending.unlink(missing_ok=True)


def pending_error(path: Path, run: str) -> ValueError:
    store = path.parent.parent if path.parent.name == run else path.parent
    return ValueError(f'An earlier restore was interrupted. Run --undo {run} --store "{store}" '
                      "with the original path overrides before continuing.")


def check_pending_restore(store: Path, game: Path, ignore: str | None = None) -> None:
    # Old journals have no pointer beside the target, so check the selected store as well.
    for path in [*store.glob("restore-*.json"), *store.glob("restore-*/restore-*.json")]:
        run = path.stem
        if run == ignore or not RESTORE_ID.fullmatch(run):
            continue
        record = read_json(absolute(path))
        if (record.get("status") in ("installing", "undoing")
                and Path(record["groups"]["game"]["root"]) == game):
            raise pending_error(path, run)


def restore_journal(store, run):
    old = absolute(store / f"{run}.json")
    new = absolute(store / run / f"{run}.json")
    if exists(old) and exists(new):
        raise ValueError("Ambiguous restore journals; preserve both and inspect their ownership.")
    return new if exists(new) else old


def check_pending_target(root: Path, ignore: str | None = None) -> None:
    # Workspaces on the destination volume let us find interrupted restores from other stores.
    if not root.parent.is_dir():
        return
    prefix = f".{root.name}.ncr-"
    for workspace in root.parent.iterdir():
        name = workspace.name
        run = name[len(prefix):]
        if (not name.casefold().startswith(prefix.casefold())
                or run == ignore or not RESTORE_ID.fullmatch(run)):
            continue
        pointer = workspace / "journal.json"
        if not exists(pointer):
            continue
        raw = Path(read_json(absolute(pointer))["journal"])
        if not raw.is_absolute() or raw.name != f"{run}.json":
            raise ValueError(f"Invalid restore journal reference in {pointer}")
        try:
            record = read_json(absolute(raw))
        except FileNotFoundError as error:
            raise ValueError(f"Missing restore journal {raw}. Recover the store before changing {root}.") from error
        if record.get("status") in ("installing", "undoing"):
            raise pending_error(raw, run)


def apply_changes(run, plan):
    for delta, paths in plan:
        for path in paths["remove"]:
            backup = delta.saved(run, "before", path)
            backup.parent.mkdir(parents=True, exist_ok=True)
            if exists(backup):
                raise ValueError(f"Recovery file already exists: {backup}")
            absolute(delta.root / path).rename(absolute(backup))
        for path in paths["mkdir"]:
            absolute(delta.root / path).mkdir()
        for path in paths["new"]:
            target = delta.root / path
            if exists(target):
                raise ValueError(f"File appeared during restore: {target}")
            absolute(delta.saved(run, "prepared", path)).rename(absolute(target))


def reverse_changes(run, plan):
    # A missing prepared file means it was installed. An existing backup means
    # its original was moved. This also handles a restore interrupted mid-run.
    for delta, paths in reversed(plan):
        for path in reversed(paths["new"]):
            prepared = absolute(delta.saved(run, "prepared", path))
            target = delta.root / path
            if exists(prepared):
                continue
            if exists(target):
                if not stat.S_ISREG(inspect(absolute(target)).st_mode):
                    raise ValueError(f"Expected a recovery file at {target}. Move the conflicting path aside.")
                absolute(target).rename(prepared)
            else:
                prepared.touch(exist_ok=False)
        for path in reversed(paths["mkdir"]):
            target = delta.root / path
            if exists(target) and stat.S_ISDIR(inspect(absolute(target)).st_mode):
                target.rmdir()
        for path in reversed(paths["remove"]):
            backup = delta.saved(run, "before", path)
            if exists(backup):
                target = delta.root / path
                if exists(target):
                    raise ValueError(f"Move this conflicting path aside before retrying --undo: {target}")
                absolute(backup).rename(absolute(target))


def saved_paths(group: str, values: dict) -> dict[str, list[Path]]:
    paths = {}
    for kind in ("remove", "mkdir", "new"):
        entries = values[kind]
        if not isinstance(entries, list):
            raise ValueError(f"Invalid {group} {kind} list in the recovery journal.")
        parsed = []
        for name in entries:
            if name == "." and (kind == "mkdir") != (group in FILE_GROUPS):
                parsed.append(Path())
            elif group not in FILE_GROUPS:
                parsed.append(relative(name))
            else:
                raise ValueError(f"Invalid path in {group} recovery journal.")
        if len({path_key(rel) for rel in parsed}) != len(parsed):
            raise ValueError(f"Duplicate paths in the {group} recovery journal.")
        paths[kind] = parsed
    if group in FILE_GROUPS and paths["mkdir"]:
        raise ValueError(f"Unexpected directory in the {group} recovery journal.")
    return paths
