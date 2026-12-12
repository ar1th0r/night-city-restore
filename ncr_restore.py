"""Central, content-reusing restore points and resumable exact file recovery."""

import hashlib
import json
import os
import stat
import sys
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

from ncr_files import (absolute, capacity, copy_checked, digest, disjoint, discard_tree, exists,
                       fingerprint, inspect, lock, path_key, read_json, relative, tree)
from ncr_recovery import RESTORE_ID, check_pending_restore, check_pending_target, journal_write
from ncr_snapshot import MARKER, LEGACY_MARKER, validate_record, verify_file

SCHEMA = 3
ORDER = ("staging", "profiles", "settings", "steam", "game")


def private(path):
    if os.name == "nt":
        import ncr_vortex_loader  # Register the source-checkout package; no Node process.
        from ncr_vortex.database import private as secure
        secure(path)
    else:
        path.mkdir(mode=0o700, parents=True, exist_ok=True)


def json_hash(value):
    return hashlib.sha256((json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(",", ":")) + "\n").encode()).hexdigest()


def signature(info):
    return (*fingerprint(info), stat.S_IFMT(info.st_mode), getattr(info, "st_file_attributes", 0) & 1)


def scan(roots):
    """Hash the actual scope, retaining empty directories, absence and in-scope links."""
    result, identities, signatures, hashes = {}, {}, {}, {}
    for group in ORDER:
        if group not in roots:
            continue
        root = absolute(roots[group])
        entry = {"root": str(root), "exists": exists(root), "kind": "file" if group in ("settings", "steam") else "tree",
                 "folders": [], "files": {}}
        result[group] = entry
        if not entry["exists"]:
            continue
        info = inspect(root)
        signatures[str(root)] = signature(info)
        entry["kind"] = "tree" if stat.S_ISDIR(info.st_mode) else "file"
        if entry["kind"] == "tree":
            files, folders = tree(root)
            entry["folders"] = sorted(p.as_posix() for p in folders)
            for folder in folders:
                path = absolute(root / folder)
                signatures[str(path)] = signature(inspect(path))
        else:
            files = {".": (Path(), info.st_size)}
        for rel, _ in sorted(files.values(), key=lambda item: path_key(item[0])):
            name = rel.as_posix()
            path = absolute(root / rel)
            before = inspect(path)
            key = signature(before)
            if key not in hashes:
                hashes[key] = digest(path)
            row = {"size": before.st_size, "sha256": hashes[key],
                   "readonly": bool(getattr(before, "st_file_attributes", 0) & 1)}
            if signature(inspect(path)) != signature(before):
                raise ValueError(f"File changed during recovery inventory: {path}")
            identity = (before.st_dev, before.st_ino)
            signatures[str(path)] = signature(before)
            if identity in identities:
                row["link"] = identities[identity]
            else:
                identities[identity] = {"group": group, "path": name}
            entry["files"][name] = row
    return {"schema": 1, "groups": result}, signatures


def plain(inventory):
    value = json.loads(json.dumps(inventory))
    for group in value["groups"].values():
        for row in group["files"].values():
            row.pop("source", None)
    return value


def check_stable(roots, signatures):
    found = {}
    for group, root in roots.items():
        if not exists(root):
            continue
        info = inspect(absolute(root))
        found[str(absolute(root))] = signature(info)
        if stat.S_ISDIR(info.st_mode):
            files, dirs = tree(root)
            for folder in dirs:
                path = absolute(root / folder)
                found[str(path)] = signature(inspect(path))
        else:
            files = {".": (Path(), info.st_size)}
        for rel, _ in files.values():
            path = absolute(root / rel)
            found[str(path)] = signature(inspect(path))
    if found != signatures:
        raise ValueError("Live data changed while preparing recovery; no activation was authorized.")


def candidates(snapshot, state, extra=None):
    result = {}
    for group in ("game", "staging"):
        for name, row in state["files"][group].items():
            result.setdefault((row["size"], row["sha256"]), snapshot / group / relative(name))
    if state["settings"] is not None:
        row = state["settings"]
        result.setdefault((row["size"], row["sha256"]), snapshot / "UserSettings.json")
    result.update(extra or {})
    return result


def keep_originals(directory, inventory, sources, signatures):
    """Store independent originals; pin identical saved contents without duplicating bytes."""
    cache, copied, reused = {}, 0, 0
    live_ids = {(v[3], v[2]) for v in signatures.values()}
    unique = {}
    for group in inventory["groups"].values():
        for row in group["files"].values():
            key = row["size"], row["sha256"]
            source = sources.get(key)
            try:
                info = inspect(absolute(source)) if source is not None else None
            except (OSError, ValueError):
                info = None
            if info is None or (info.st_dev, info.st_ino) in live_ids or info.st_dev != directory.stat().st_dev:
                unique[key] = row["size"]
    capacity([(directory, sum(unique.values()))])
    for name, group in inventory["groups"].items():
        root = Path(group["root"])
        for rel, row in group["files"].items():
            key = row["size"], row["sha256"]
            if key not in cache:
                candidate = sources.get(key)
                if candidate is not None:
                    try:
                        candidate = absolute(candidate)
                        verify_file(candidate, row)
                    except (OSError, ValueError):
                        candidate = None  # Optional saved-content reuse must not lose readable live originals.
                if candidate is not None:
                    info = inspect(candidate)
                    dest = directory / "reused" / row["sha256"]
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    # A snapshot accidentally linked to live data is not immutable.
                    if (info.st_dev, info.st_ino) not in live_ids and info.st_dev == directory.stat().st_dev:
                        os.link(candidate, dest)
                        reused += row["size"]
                    else:
                        copy_checked(candidate, dest, row["size"], sha256=row["sha256"])
                        copied += row["size"]
                else:
                    dest = directory / "originals" / name / (root.name if rel == "." else relative(rel))
                    capacity([(directory, row["size"])])
                    copy_checked(root if rel == "." else root / relative(rel), dest, row["size"], sha256=row["sha256"])
                    copied += row["size"]
                os.chmod(dest, stat.S_IREAD)
                cache[key] = dest.relative_to(directory).as_posix()
            row["source"] = cache[key]
    journal_write(directory / "inventory.json", inventory)
    print(f"Recovery originals: {copied:,} bytes additionally copied; {reused:,} bytes reused from saved contents.")


def load_inventory(directory, expected):
    path = absolute(directory / "inventory.json")
    value = read_json(path)
    if json_hash(value) != expected or value.get("schema") != 1 or not isinstance(value.get("groups"), dict):
        raise ValueError("Recovery inventory identity/checksum failed; no data will be overwritten.")
    if set(value["groups"]) - set(ORDER) or not {"game", "staging", "settings"} <= value["groups"].keys():
        raise ValueError("Invalid recovery scope.")
    for name, group in value["groups"].items():
        root = Path(group["root"])
        if not root.is_absolute() or absolute(root) != root or type(group["exists"]) is not bool or group["kind"] not in ("file", "tree"):
            raise ValueError("Invalid recovery root/type.")
        seen = set()
        for rel, row in group["files"].items():
            if rel == ".":
                if group["kind"] != "file":
                    raise ValueError("Invalid root file entry.")
            else:
                relative(rel)
            key = path_key(Path(rel))
            if key in seen:
                raise ValueError("Duplicate recovery path.")
            seen.add(key)
            validate_record(row)
            if type(row.get("readonly")) is not bool:
                raise ValueError("Invalid saved file attributes.")
            source = absolute(directory / relative(row["source"]))
            if not source.is_relative_to(directory) or relative(row["source"]).parts[0] not in ("originals", "reused"):
                raise ValueError("Invalid original-content reference.")
            verify_file(source, row)
        for folder in group["folders"]:
            relative(folder)
        dirs = {path_key(relative(p)) for p in group["folders"]}
        if len(dirs) != len(group["folders"]) or dirs & seen:
            raise ValueError("Duplicate or conflicting recovery directories.")
        for rel in group["files"]:
            if rel != "." and any(path_key(parent) not in dirs for parent in relative(rel).parents if parent != Path()):
                raise ValueError("Recovery file parents are absent from its directory inventory.")
        if group["kind"] == "file" and (group["folders"] or set(group["files"]) != ({"."} if group["exists"] else set())):
            raise ValueError("Invalid single-file recovery inventory.")
        if not group["exists"] and (group["files"] or group["folders"]):
            raise ValueError("Absent recovery target has contents.")
    validate_links(value)
    return value


def validate_links(inventory):
    seen = set()
    for group in ORDER:
        if group not in inventory["groups"]:
            continue
        for path, row in inventory["groups"][group]["files"].items():
            link = row.get("link")
            if link:
                target = (link["group"], link["path"])
                if target not in seen:
                    raise ValueError("Forward/cyclic recovery hardlink reference.")
                source = inventory["groups"][target[0]]["files"][target[1]]
                if any(source[k] != row[k] for k in ("size", "sha256", "readonly")):
                    raise ValueError("Recovery hardlink contents/attributes differ.")
            seen.add((group, path))


def differences(expected, current):
    changes = []
    for name in ORDER:
        if name not in expected["groups"]:
            continue
        old, new = expected["groups"][name], current["groups"][name]
        if (old["exists"], old["kind"], old["folders"]) != (new["exists"], new["kind"], new["folders"]):
            changes.append((name, "directories/type", "."))
        for path in sorted(old["files"].keys() | new["files"].keys()):
            if path not in old["files"]:
                changes.append((name, "added", path))
            elif path not in new["files"]:
                changes.append((name, "removed", path))
            elif {k: v for k, v in old["files"][path].items() if k != "source"} != {k: v for k, v in new["files"][path].items() if k != "source"}:
                changes.append((name, "changed", path))
    return changes


def pointer(root, run):
    return absolute(root.with_name(f".{root.name}.ncr-{run}"))


def pointers(roots, run, journal):
    for root in roots.values():
        workspace = pointer(root, run)
        workspace.mkdir(parents=True, exist_ok=True)
        ref = workspace / "journal.json"
        if exists(ref) and read_json(ref) != {"journal": str(journal)}:
            raise ValueError("Foreign recovery workspace ownership.")
        journal_write(ref, {"journal": str(journal)})


def writable(path):
    if exists(path) and getattr(inspect(absolute(path)), "st_file_attributes", 0) & 1:
        os.chmod(path, stat.S_IWRITE | stat.S_IREAD)


def restore_live_attributes(current, signatures, touched):
    for group in current["groups"].values():
        root = Path(group["root"])
        for rel, row in group["files"].items():
            path = root if rel == "." else root / relative(rel)
            original = signatures.get(str(path))
            if not original or (original[3], original[2]) not in touched:
                continue
            if not exists(path):
                continue
            path = absolute(path)
            now = inspect(path)
            if (now.st_dev, now.st_ino) == (original[3], original[2]):
                os.chmod(path, stat.S_IREAD if row["readonly"] else stat.S_IREAD | stat.S_IWRITE)


def discard_incoming(incoming, current, signatures):
    if not exists(incoming):
        return
    touched = set()
    try:
        files, _ = tree(absolute(incoming))
        for rel, _ in files.values():
            path = incoming / rel
            info = inspect(absolute(path))
            if getattr(info, "st_file_attributes", 0) & 1:
                touched.add((info.st_dev, info.st_ino))
                writable(path)
        discard_tree(incoming)
    finally:
        # Incoming links can share attributes with an unchanged live anchor.
        if touched:
            restore_live_attributes(current, signatures, touched)


def activate(journal, desired, get_source, guard):
    """Prepare only differences, then reconcile using same-volume atomic file replaces.

    All previous contents must already be durably recoverable in the central point.
    Target-local prepared files are temporary incoming data, never before-images.
    """
    roots = {n: Path(v["root"]) for n, v in desired["groups"].items()}
    current, signatures = scan(roots)
    changed, prepared = set(), {}
    run = journal.stem
    for name in ORDER:
        if name not in roots:
            continue
        group, live = desired["groups"][name], current["groups"][name]
        for rel, row in group["files"].items():
            comparable = {k: v for k, v in row.items() if k != "source"}
            if live["files"].get(rel) != comparable or row.get("link") and (row["link"]["group"], row["link"]["path"]) in changed:
                changed.add((name, rel))
    capacity([(roots[n].parent, row["size"]) for n, rel in changed
              for row in [desired["groups"][n]["files"][rel]] if not row.get("link")])
    try:
        for name in ORDER:
            if name not in roots:
                continue
            workspace = pointer(roots[name], run)
            ref = workspace / "journal.json"
            if read_json(absolute(ref)) != {"journal": str(journal)}:
                raise ValueError("Recovery activation pointer changed.")
            incoming = workspace / "prepared"
            if exists(incoming):
                discard_incoming(incoming, current, signatures)
            incoming.mkdir()
            for rel, row in desired["groups"][name]["files"].items():
                if (name, rel) not in changed:
                    continue
                target = incoming / (roots[name].name if rel == "." else relative(rel))
                target.parent.mkdir(parents=True, exist_ok=True)
                link = row.get("link")
                if link:
                    anchor = (link["group"], link["path"])
                    source = prepared.get(anchor)
                    if source is None:
                        source = roots[anchor[0]] / (Path() if anchor[1] == "." else relative(anchor[1]))
                    verify_file(absolute(source), row)
                    os.link(source, target)
                else:
                    copy_checked(get_source(name, rel, row), target, row["size"], sha256=row["sha256"])
                prepared[name, rel] = target
        guard()
        check_stable(roots, signatures)
        for name in ORDER:
            if name not in roots:
                continue
            root, group, live = roots[name], desired["groups"][name], current["groups"][name]
            keep = set(group["files"]) if group["exists"] and group["kind"] == live["kind"] else set()
            for rel in live["files"]:
                if rel not in keep:
                    path = absolute(root if rel == "." else root / relative(rel))
                    writable(path)
                    path.unlink()
            wanted_dirs = set(group["folders"]) if group["exists"] and group["kind"] == "tree" else set()
            for folder in sorted(live["folders"], key=lambda s: len(relative(s).parts), reverse=True):
                if folder not in wanted_dirs:
                    absolute(root / relative(folder)).rmdir()
            if live["exists"] and live["kind"] == "tree" and (not group["exists"] or group["kind"] != "tree"):
                root.rmdir()
            if group["exists"] and group["kind"] == "tree":
                root.mkdir(parents=True, exist_ok=True)
                for folder in sorted(group["folders"], key=lambda s: len(relative(s).parts)):
                    absolute(root / relative(folder)).mkdir(parents=True, exist_ok=True)
            for rel, row in group["files"].items():
                target = absolute(root if rel == "." else root / relative(rel))
                target.parent.mkdir(parents=True, exist_ok=True)
                if (name, rel) in prepared:
                    writable(target)
                    prepared[name, rel].replace(target)
        # Clearing a replaced hardlink's DOS read-only bit also changes its old
        # live aliases. Restore all desired attributes after link activation.
        for name, group in desired["groups"].items():
            for rel, row in group["files"].items():
                target = roots[name] if rel == "." else roots[name] / relative(rel)
                os.chmod(target, stat.S_IREAD if row["readonly"] else stat.S_IREAD | stat.S_IWRITE)
        guard()
        if plain(scan(roots)[0]) != plain(desired):
            raise ValueError("Restored file inventory verification failed; recover the central journal.")
    finally:
        for root in roots.values():
            incoming = pointer(root, run) / "prepared"
            discard_incoming(incoming, current, signatures)


def forward(before, snapshot, state, indexed, marker, generated, managed):
    desired = plain(before)
    sources = {}
    for name in ("staging", "game"):
        if name == "staging" and managed:
            continue
        group = desired["groups"][name]
        group.update(exists=True, kind="tree", files={}, folders=list(state["folders"][name]))
        folders = set(group["folders"])
        for rel, row in indexed[name].values():
            key = rel.as_posix()
            group["files"][key] = {**row, "readonly": False}
            sources[name, key] = snapshot / name / rel
            folders.update(p.as_posix() for p in rel.parents if p != Path())
        group["folders"] = sorted(folders)
    # Managed staging retains its actual before-images, including current-only instances.
    if managed:
        for rel, row in before["groups"]["staging"]["files"].items():
            sources["staging", rel] = generated.parent / relative(row["source"])
        if managed.packages:
            group = desired["groups"]["staging"]
            folders = set(group["folders"])
            for rel, source, record in managed.packages.files.values():
                key = rel.as_posix()
                group["files"][key] = {**record, "readonly": False}
                sources["staging", key] = source
                folders.update(p.as_posix() for p in rel.parents if p != Path())
            folders.update(p.as_posix() for p in managed.packages.folders)
            group["folders"] = sorted(folders)
    for group in desired["groups"].values():
        for row in group["files"].values():
            link = row.get("link")
            if link:
                anchor = desired["groups"].get(link["group"], {}).get("files", {}).get(link["path"])
                if anchor is None or any(anchor[k] != row[k] for k in ("size", "sha256", "readonly")):
                    row.pop("link")
    for dest, src in state["links"].items():
        game_path = indexed["game"][dest][0].as_posix()
        stage_path = indexed["staging"][src][0].as_posix()
        if managed and managed.packages:
            stage_path = managed.packages.stage_path(stage_path).as_posix()
        desired["groups"]["game"]["files"][game_path]["link"] = {"group": "staging", "path": stage_path}
        desired["groups"]["game"]["files"][game_path]["readonly"] = desired["groups"]["staging"]["files"][stage_path]["readonly"]
    contents = (json.dumps(marker, ensure_ascii=False, indent=2) + "\n").encode()
    generated.mkdir()
    (generated / "marker.json").write_bytes(contents)
    desired["groups"]["game"]["files"][MARKER] = {"size": len(contents), "sha256": hashlib.sha256(contents).hexdigest(), "readonly": False}
    sources["game", MARKER] = generated / "marker.json"
    if managed and managed.packages:
        for key, data in managed.packages.manifests.items():
            rel = indexed["game"][key][0]
            target = generated / "manifests" / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(data); stream.flush(); os.fsync(stream.fileno())
            desired["groups"]["game"]["files"][rel.as_posix()] = {
                "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "readonly": False}
            sources["game", rel.as_posix()] = target
    if state["settings"] is not None:
        desired["groups"]["settings"].update(exists=True, kind="file", folders=[], files={".": {**state["settings"], "readonly": False}})
        sources["settings", "."] = snapshot / "UserSettings.json"
    return desired, sources


def root_check(args, game, record, inventory):
    expected = {"game": game, "staging": args.staging, "settings": args.settings}
    if "steam" in inventory["groups"]:
        expected["steam"] = absolute(game.parent.parent / "appmanifest_1091500.acf")
    if "profiles" in inventory["groups"]:
        expected["profiles"] = absolute(Path(record["vortex"]["data"]) / "cyberpunk2077/profiles")
    if set(expected) != set(inventory["groups"]):
        raise ValueError("Recovery scope differs from the original operation.")
    for name, path in expected.items():
        if str(path) != inventory["groups"][name]["root"] or record["groups"][name]["root"] != str(path):
            raise ValueError(f"Use the original {name} path override for undo.")
    disjoint(args.store, *expected.values())
    return expected


def newest(journal, record, roots):
    paths = {*journal.parent.parent.glob("restore-*/restore-*.json"), *journal.parent.parent.glob("restore-*.json")}
    game = roots["game"]
    prefix = f".{game.name}.ncr-"
    if game.parent.is_dir():
        for workspace in game.parent.iterdir():
            if workspace.name.casefold().startswith(prefix.casefold()) and RESTORE_ID.fullmatch(workspace.name[len(prefix):]):
                ref = workspace / "journal.json"
                if exists(ref):
                    raw = Path(read_json(absolute(ref))["journal"])
                    if not raw.is_absolute() or raw.name != workspace.name[len(prefix):] + ".json":
                        raise ValueError("Invalid cross-store restore pointer.")
                    paths.add(absolute(raw))
    for path in paths:
        if path == journal:
            continue
        other = read_json(absolute(path))
        if (other.get("status") in ("applied", "installing", "undoing")
                and other.get("groups", {}).get("game", {}).get("root") == record["groups"]["game"]["root"]
                and other.get("created_ns", 0) > record["created_ns"]):
            raise ValueError("Undo the most recently applied restore first.")
    marker = roots["game"] / MARKER
    if record["status"] == "applied" and exists(marker):
        selected = read_json(absolute(marker)).get("restore")
        if selected and selected != record["id"]:
            # A different intact NCR marker is not a user-edit override.
            raise ValueError("Another restore owns the game marker; undo the most recent restore first.")


def apply(args, game, snapshot, state, indexed, deltas, managed, marker, guard):
    import time
    from ncr_files import identifier
    run = identifier("restore").removeprefix("state-")
    directory = absolute(args.store / run)
    journal = directory / f"{run}.json"
    roots = {"game": game, "staging": args.staging, "settings": args.settings}
    if managed:
        roots["profiles"] = absolute(managed.provider.data / "cyberpunk2077/profiles")
    if args.sync_steam:
        roots["steam"] = absolute(game.parent.parent / "appmanifest_1091500.acf")
    disjoint(args.store, *roots.values())
    with ExitStack() as extra_locks:
        # The orchestrator already owns game/staging/settings/optional Steam locks.
        if managed:
            target = roots["profiles"]
            extra_locks.enter_context(lock(target.with_name(f".{target.name}.ncr.lock")))
            check_pending_target(target)
        print("Recording the complete pre-apply inventory and original contents.", flush=True)
        before, signatures = scan(roots)
        private(directory)
        keep_originals(directory, before, candidates(snapshot, state), signatures)
        check_stable(roots, signatures)
        marker = {**marker, "restore": run}
        desired, sources = forward(before, snapshot, state, indexed, marker, directory / "generated", managed)
        for delta in deltas:
            if delta.name == "steam" and delta.generated:
                contents = delta.generated[Path()]
                target = directory / "generated/steam.acf"
                with target.open("xb") as stream:
                    stream.write(contents); stream.flush(); os.fsync(stream.fileno())
                desired["groups"]["steam"].update(exists=True, kind="file", folders=[], files={
                    ".": {"size": len(contents), "sha256": hashlib.sha256(contents).hexdigest(), "readonly": False}})
                sources["steam", "."] = target
        validate_links(desired)
        created = datetime.now(timezone.utc).isoformat()
        record = {"schema": SCHEMA, "id": run, "state": state["id"], "status": "prepared",
                  "created_at": created, "created_ns": time.time_ns(), "inventory_sha256": json_hash(before),
                  "groups": {n: {"root": str(p)} for n,p in roots.items()}, "post": plain(desired)}
        if managed:
            record["vortex"] = managed.prepare_central(journal)
        journal_write(journal, record)
        pointers(roots, run, journal)
        guard()
        check_stable(roots, signatures)
        record["status"] = "installing"
        journal_write(journal, record)
        try:
            print(f"Applying restore: {run}", flush=True)
            if managed:
                managed.publish_pending(journal)
            def source(name, path, row):
                if (name, path) in sources:
                    return absolute(sources[name, path])
                return absolute(directory / relative(before["groups"][name]["files"][path]["source"]))
            activate(journal, desired, source, guard)
            if managed:
                record["vortex"]["phase"] = "files-applied"
                journal_write(journal, record)
                managed.edit()
                record["vortex"]["post_scope"] = managed.central_status(record)
                record["vortex"]["phase"] = "selected"
                managed.clear_pending()
            record["status"] = "applied"
            journal_write(journal, record)
        except BaseException:
            print(f"Reversing the incomplete restore. Recovery ID: {run}", file=sys.stderr)
            try:
                original = load_inventory(directory, record["inventory_sha256"])
                activate(journal, original, lambda n,p,row: absolute(directory / relative(row["source"])), guard)
                if managed:
                    managed.restore_central(record)
                    managed.clear_pending()
                record["status"] = "undone"
                journal_write(journal, record)
            except BaseException as error:
                raise ValueError(f'Recovery incomplete. Run --undo {run} --store "{args.store}" with the original path/Vortex overrides. {error}') from error
            raise
    print(f"Restored: {game}")
    print(f"Undo ID: {run}")
    print(f"Central recovery data: {directory}")
    if managed:
        print(f"Created and selected Vortex profile: {managed.plan['profile']['name']} ({managed.plan['profile']['id']}). Vortex remains closed.")


def undo(args, game, journal, record, guard):
    root = absolute(journal.parent)
    if record.get("schema") != SCHEMA or root.name != record.get("id") or journal.name != root.name + ".json":
        raise ValueError("Invalid central recovery journal identity.")
    private(root)
    before = load_inventory(root, record["inventory_sha256"])
    roots = root_check(args, game, record, before)
    if record["status"] not in ("applied", "installing", "undoing"):
        raise ValueError("This central restore is unavailable for undo.")
    with ExitStack() as locks:
        managed = None
        if "vortex" in record:
            from ncr_vortex.managed import Managed
            managed = locks.enter_context(Managed(args, game, guard, saved=record["vortex"]))
            managed.check_central(record, journal)
        for name in ORDER:
            if name not in roots:
                continue
            if not args.dry_run:
                locks.enter_context(lock(roots[name].with_name(f".{roots[name].name}.ncr.lock")))
            check_pending_target(roots[name], ignore=record["id"])
        check_pending_restore(args.store, game, ignore=record["id"])
        newest(journal, record, roots)
        guard()
        current, signatures = scan(roots)
        changes = differences(record["post"], current)
        metadata_changed = managed and managed.central_status(record) != record["vortex"]["post_scope"]
        print(f"Restore point before Apply at {record['created_at']}: {record['id']}")
        for name in ORDER:
            if name in roots:
                print(f"  Scope {name}: {roots[name]}")
        if managed:
            print("  Vortex metadata scope: Cyberpunk profiles, manager records, deployment state, recorded paths and profile selectors; other games/accounts are preserved.")
        print(f"Later changes: {len(changes)} file/directory entries; Vortex metadata changed: {bool(metadata_changed)}.")
        for group, change, path in changes if args.dry_run else changes[:50]:
            print(f"  {group}: {change}: {path}")
        target_changes = differences(plain(before), current)
        print(f"Undo will reconcile {len(target_changes)} entries with the pre-apply inventory.")
        if args.dry_run:
            return
        if record["status"] == "applied":
            print("Changes since Apply, including installed/removed mods, mod status and modified files in this scope, will be overwritten or removed.")
            print("To keep the current state, cancel and use --safe" + (" --sync-vortex" if managed else "") + " with the same path overrides before undo.")
            print("Current files and supported Vortex metadata will also be preserved in this restore point before overwriting.")
            if not getattr(args, "yes", False):
                if not sys.stdin.isatty():
                    raise ValueError("Later changes require confirmation. Inspect --undo ID --dry-run, then use --yes to explicitly confirm.")
                try:
                    answer = input(f"Really restore the state BEFORE Apply at {record['created_at']}? [y/N] ").strip().casefold()
                except EOFError:
                    raise ValueError("Later changes require confirmation; no answer supplied. Review --dry-run before using --yes.") from None
                if answer not in ("y", "yes"):
                    print("Undo cancelled; current state unchanged.")
                    return
        guard()
        check_stable(roots, signatures)
        attempt = root / ("undo-" + uuid4().hex)
        private(attempt)
        available = {(row["size"], row["sha256"]): root / relative(row["source"])
                     for group in before["groups"].values() for row in group["files"].values()}
        # Also reuse unchanged target-snapshot bytes when preserving C before undo.
        # Their absence/corruption cannot prevent recovery from the pinned A contents.
        try:
            snapshot = absolute(args.store / relative(record["state"]))
            for name in ("game", "staging", "settings"):
                for rel, row in record["post"]["groups"][name]["files"].items():
                    source = snapshot / "UserSettings.json" if name == "settings" else snapshot / name / relative(rel)
                    if exists(source):
                        available.setdefault((row["size"], row["sha256"]), source)
        except (OSError, ValueError):
            pass
        keep_originals(attempt, current, available, signatures)
        if managed:
            managed.save_current(attempt)
        guard()
        check_stable(roots, signatures)
        record.setdefault("undo_backup", attempt.name)
        record.setdefault("undo_attempts", []).append(attempt.name)
        record["status"] = "undoing"
        journal_write(journal, record)
        pointers(roots, record["id"], journal)
        if managed:
            managed.publish_pending(journal)
        # Once undoing is durable, retries always converge to the verified pre-apply state.
        activate(journal, before, lambda n, p, row: absolute(root / relative(row["source"])), guard)
        if managed:
            managed.restore_central(record)
            managed.clear_pending()
        record["status"] = "undone"
        journal_write(journal, record)
    print(f"Restored the complete recorded pre-apply scope of {record['id']}. Central recovery data retained: {root}")
