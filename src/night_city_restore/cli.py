"""Night City Restore: local Steam and Vortex snapshots for Cyberpunk 2077."""

import argparse
import errno
import json
import os
import shutil
import stat
import subprocess
import sys
from contextlib import ExitStack
from dataclasses import asdict, replace
from pathlib import Path

from night_city_restore.steam.login import DepotLogin
from night_city_restore.steam.depots import DepotSources, historical_files
from night_city_restore.core.files import (
    BackupProgress, absolute, capacity, copy_checked, digest, discard_tree, disjoint, exists,
    fingerprint, identifier, inspect, lock, option_path, path_key, read_json, regular_file, relative, tree, write_json,
)
from night_city_restore.core.recovery import (
    FILE_GROUPS, RESTORE_ID, RestoreDelta, check_pending_restore, check_pending_target,
    journal_write, reverse_changes, saved_paths, restore_journal,
)
from night_city_restore.core.snapshot import LEGACY_MARKER, MARKER, load_state, read_snapshot, snapshot_marker, verify, verify_file
from night_city_restore.core.mods import COMPONENT, component, encoded, print_snapshot_report, snapshot_report
from ncr_vortex import capture_profile, check_capture
from night_city_restore.core.processes import BLOCKING, guard_processes
from night_city_restore.version import __version__
from night_city_restore.steam.plans import (
    APP, EXE, MAIN, VersionPlan, app_metadata, depot_files, game_paths, installed, installed_branch, product_version,
    public_branches, resolve_branch, steam_install_record, steam_root,
)

LOCK_FILENAME = ".ncr.lock"


def installed_plan(steam, game, app_bytes):
    text = app_bytes.decode("utf-8-sig")
    build, language, reported = installed(text)
    version = product_version(absolute(game / EXE))
    steam_plan = VersionPlan(version, build, reported, installed_branch(text))
    marker = game / (MARKER if exists(game / MARKER) else LEGACY_MARKER)
    if not exists(marker):
        return steam_plan, language
    saved = read_json(absolute(marker))
    if digest(absolute(game / EXE)) != saved["exe_sha256"]:
        main = next(depot for depot in reported if depot.depot == MAIN)
        caches = (steam / "depotcache", game.parent.parent / "depotcache")
        manifest = next((cache / main.filename for cache in caches if (cache / main.filename).is_file()), None)
        expected = (next((item for item in depot_files(absolute(manifest), main)
                          if path_key(item.path) == path_key(EXE)), None) if manifest else None)
        if expected and DepotSources.matches(game / EXE, expected):
            print("The executable now matches Steam's current depot. Using Steam's installed plan.", file=sys.stderr)
            return steam_plan, language
        raise ValueError(f"The executable changed after apply. Verify the installation in Steam "
                         f"before removing {marker.name}.")
    print("Using the depot plan recorded by the last restore.", file=sys.stderr)
    return VersionPlan.from_json({**saved, "version": version or saved.get("version")}), language


def select_plan(args, current):
    if args.depots:
        return VersionPlan.from_json(read_json(args.depots))
    if not args.version or args.version in (current.version, current.build):
        return current
    apps = app_metadata(args.steam, {APP, *(depot.app for depot in current.depots)})
    branch = resolve_branch(args.version, public_branches(apps))
    target = branch.plan(apps, current.depots)
    if target.version is None and target.depots == current.depots:
        return replace(target, version=current.version)
    return target


def snapshot_id(plan):
    label = plan.version or (f"build-{plan.build}" if plan.build else plan.branch or "unknown")
    return identifier(label)


def deployed_links(game, stage, game_files, stage_files):
    links, loose = {}, set()
    for _, (manifest, _) in game_files.items():
        if manifest.name.casefold() != "vortex.deployment.json":
            continue
        data = read_json(game / manifest)
        if (not isinstance(data, dict) or data.get("gameId") != "cyberpunk2077"
                or absolute(Path(data["stagingPath"])) != stage
                or absolute(Path(data["targetPath"])) != game / manifest.parent):
            raise ValueError(f"Vortex paths in {manifest} do not match the game and --staging directories.")
        if not isinstance(data.get("files"), list):
            raise ValueError(f"Invalid Vortex file inventory: {manifest}")
        for row in data["files"]:
            rel = relative(row["relPath"])
            within_target = relative(row["target"]) / rel if row.get("target") else rel
            target_key = path_key(manifest.parent / within_target)
            source_key = path_key(relative(row["source"]) / rel)
            if target_key in links or target_key in loose:
                raise ValueError(f"Multiple Vortex deployment records for {target_key}")
            if (target_key in game_files and source_key in stage_files
                    and os.path.samefile(game / game_files[target_key][0], stage / stage_files[source_key][0])):
                links[target_key] = source_key
            else:
                loose.add(target_key)
    if loose:
        print(f"Vortex reports {len(loose)} deployment entries without matching hardlinks. "
              "Existing game copies will be saved as loose files.", file=sys.stderr)
    return links, loose


def target_lock(target: Path) -> Path:
    return target.with_name(f".{target.name}{LOCK_FILENAME}")


def save(args, game, acf):
    with ExitStack() as locks:
        for target in (args.staging, args.settings, game, acf):
            locks.enter_context(lock(target_lock(target)))
            check_pending_target(target)
        check_pending_restore(args.store, game)
        save_locked(args, game, acf, locks)


def save_locked(args, game, acf, resources):
    guard_processes()
    staged = args.staging
    regular_file(acf)
    app_bytes = acf.read_bytes()
    current, language = installed_plan(args.steam, game, app_bytes)
    wanted = select_plan(args, current)
    roots = {"game": game, "staging": staged}
    before = {name: {} for name in roots}
    game_files, game_folders = tree(game, before["game"])
    staged_files, staged_folders = tree(staged, before["staging"])
    if path_key(EXE) not in game_files:
        raise ValueError(f"Cyberpunk2077.exe is missing from {game}")
    links, loose = deployed_links(game, staged, game_files, staged_files)
    settings_before = fingerprint(regular_file(args.settings)) if exists(args.settings) else None
    settings_size = settings_before[0] if settings_before is not None else None
    capture = None
    if getattr(args, "sync_vortex", False):
        capture = capture_profile(args.vortex_exe, args.vortex_profile, game, staged, args.store,
                                  resources=resources, data=args.vortex_data, runtime=args.vortex_runtime, node=args.vortex_node)
        guard_processes()
        if acf.read_bytes() != app_bytes:
            raise ValueError("The Steam app manifest changed during Vortex metadata capture.")
        for name, root in roots.items():
            after = {}
            tree(root, after)
            if before[name] != after:
                raise ValueError("Source files changed during Vortex metadata capture; retry with idle clients.")
        if settings_before != (fingerprint(inspect(args.settings)) if exists(args.settings) else None):
            raise ValueError("UserSettings.json changed during Vortex metadata capture.")
    base_size = (settings_size or 0) + sum(size for _, size in staged_files.values())
    cached = set()
    if wanted.depots != current.depots:
        with ExitStack() as resources:
            selected, cached = historical_files(args, game, game_files, links, loose, current, wanted,
                                                base_size, DepotLogin(resources))
        print("All required Steam files are available. Building the snapshot.", flush=True)
        game_folders = []
    else:
        selected = {key: (path, game / path, size, None) for key, (path, size) in game_files.items()}
    for marker in (MARKER, LEGACY_MARKER):
        selected.pop(marker, None)
    state_id = snapshot_id(wanted)
    path = args.store / f".ncr-{state_id}.partial"
    capacity([(args.store, base_size + sum(item[2] for item in selected.values() if item[1] not in cached))])
    path.mkdir()
    moved = []
    try:
        groups = {
            "game": (selected.values(), game_folders),
            "staging": ([(rel, staged / rel, size, None) for rel, size in staged_files.values()], staged_folders),
        }
        inventory = {}
        saved_folders = {}
        for group, (entries, folders) in groups.items():
            root = path / group
            root.mkdir()
            saved_folders[group] = [folder.as_posix() for folder in folders]
            for folder in folders:
                (root / folder).mkdir(parents=True, exist_ok=True)
            records = {}
            byte_count = sum(size for _, _, size, _ in entries)
            with BackupProgress(group, len(entries), byte_count) as progress:
                for rel, source, size, sha1 in entries:
                    dest = root / rel
                    move = source in cached
                    if move:
                        moved.append((source, dest))
                    records[rel.as_posix()] = copy_checked(absolute(source), dest, size, sha1=sha1,
                                                          move=move, on_bytes=progress.add_bytes)
                    progress.finish_file()
            inventory[group] = records
        saved_settings = None
        if settings_size is not None:
            saved_settings = copy_checked(args.settings, path / "UserSettings.json", settings_size)
        guard_processes()
        if acf.read_bytes() != app_bytes:
            raise ValueError("The Steam app manifest changed during backup.")
        for name, root in roots.items():
            after = {}
            tree(root, after)
            if before[name] != after:
                raise ValueError(f"Source files changed during backup: {root}")
        settings_after = fingerprint(inspect(args.settings)) if exists(args.settings) else None
        if settings_before != settings_after:
            raise ValueError("UserSettings.json changed during backup.")
        game_records = {name.casefold(): meta for name, meta in inventory["game"].items()}
        stage_records = {name.casefold(): meta for name, meta in inventory["staging"].items()}
        if any(game_records[dest] != stage_records[src] for dest, src in links.items()):
            raise ValueError("Vortex files changed during backup.")
        observed_patch = product_version(path / "game" / EXE)
        if observed_patch and observed_patch != wanted.version:
            print(f"The target executable reports patch {observed_patch}. Recording that patch in the snapshot.")
            wanted = replace(wanted, version=observed_patch)
            state_id = snapshot_id(wanted)
        final = args.store / state_id
        state = {
            "schema": 2 if capture is not None else 1, "id": state_id, "app": APP, **asdict(wanted),
            "source_build": current.build, "language": language,
            "paths": {"game": str(game), "staging": str(staged), "settings": str(args.settings)},
            "files": inventory, "folders": saved_folders, "settings": saved_settings, "links": links,
        }
        if capture is not None:
            check_capture(capture)
            metadata = component(capture, state)
            data = encoded(metadata)
            with (path / COMPONENT).open("xb") as stream:
                stream.write(data)
                stream.flush()
                os.fsync(stream.fileno())
            state["components"] = {"mods": {"path": COMPONENT, "formatVersion": metadata["formatVersion"],
                                          "size": len(data), "sha256": digest(path / COMPONENT)}}
        write_json(path / "state.json", state)
        path.rename(final)
    except BaseException:
        for source, dest in reversed(moved):
            if dest.is_file() and not exists(source):
                dest.rename(source)
        discard_tree(path)
        raise
    print(f"Snapshot saved: {final}")


def preview(args, snapshot, state, index):
    target = args.output_game
    if exists(target):
        raise ValueError("--output-game requires a new directory.")
    capacity([(target.parent, sum(meta["size"] for _, meta in index.values()))])
    with lock(target_lock(target)):
        token = identifier("apply").removeprefix("state-")
        scratch = target.with_name(f".{target.name}.ncr-{token}-new")
        scratch.mkdir()
        try:
            print(f"Preparing {len(index)} files for the standalone copy.", flush=True)
            for name in state["folders"]["game"]:
                (scratch / relative(name)).mkdir(parents=True, exist_ok=True)
            for rel, record in index.values():
                copy_checked(snapshot / "game" / rel, scratch / rel, record["size"], sha256=record["sha256"])
            write_json(scratch / MARKER, snapshot_marker(state, index))
            guard_processes()
            if exists(target):
                raise ValueError(f"The output directory appeared during preparation: {target}")
            scratch.rename(target)
        finally:
            discard_tree(scratch)
    print(f"Restored: {target}")


def inspection(root, is_directory):
    if not exists(root):
        return {}, {}, {}
    if not is_directory:
        info = inspect(root)
        if not stat.S_ISREG(info.st_mode):
            raise ValueError(f"Expected a regular file: {root}")
        return {".": (Path(), info.st_size)}, {}, {".": fingerprint(info)}
    signatures = {}
    files, dirs = tree(root, signatures)
    return files, {path_key(folder): folder for folder in dirs}, signatures


def compare_tree(name, root, snapshot, index, folders, baseline, links=None, stage=None, stage_index=None,
                 steam_hashes=None):
    print(f"Comparing {name} with the snapshot using SHA-256.", flush=True)
    live, live_dirs, _ = baseline
    delta = RestoreDelta(name, root)
    wanted_dirs = {path_key(folder): folder for folder in map(relative, folders)}
    for path, _ in index.values():
        for parent in path.parents:
            if parent != Path():
                wanted_dirs.setdefault(path_key(parent), parent)
    removed_dirs = {key: path for key, path in live_dirs.items() if key not in wanted_dirs}
    delta.remove.extend(path for path in removed_dirs.values()
                        if not any(path_key(parent) in removed_dirs for parent in path.parents))
    for key, (path, _) in live.items():
        if key in index:
            continue
        if not any(path_key(parent) in removed_dirs for parent in path.parents):
            delta.remove.append(path)
        # The internal marker is replaced on every successful activation.
        if name != "game" or key not in (MARKER, LEGACY_MARKER):
            delta.report.append(("remove", path))
    delta.mkdir = sorted((path for key, path in wanted_dirs.items() if key not in live_dirs),
                         key=lambda path: len(path.parts))
    if name != "settings" and not exists(root):
        delta.mkdir.insert(0, Path())

    for key, (path, record) in index.items():
        source = snapshot / path if name != "settings" else snapshot
        verify_file(source, record, steam_hashes.get(key) if steam_hashes else None)
        current = live.get(key)
        link_key = links.get(key) if links else None
        if link_key is not None:
            stage_path = stage_index[link_key][0]
            if (current and stage_path not in stage.files
                    and os.path.samefile(root / current[0], stage.root / stage_path)):
                delta.unchanged += 1
                continue
            delta.links[path] = stage_path
            operation = "relink"
        else:
            if current and current[1] == record["size"]:
                live_path = root / current[0]
                # A loose game file must not retain an obsolete Vortex hardlink.
                if (name != "game" or inspect(live_path).st_nlink == 1) and digest(live_path) == record["sha256"]:
                    delta.unchanged += 1
                    continue
            delta.files[path] = (source, record)
            operation = "replace" if current else "add"
        if current:
            delta.remove.append(current[0])
        delta.report.append((operation, path if path != Path() else root.name))
    return delta


def steam_manifest_path(game):
    return absolute(game.parent.parent / f"appmanifest_{APP}.acf")


def plan_steam_sync(args, game, acf, state, game_index):
    if getattr(regular_file(acf), "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_READONLY:
        raise ValueError(f"Clear the read-only attribute before using --sync-steam: {acf}")
    original = acf.read_bytes()
    wanted = VersionPlan.from_json(state)
    if not wanted.branch or not wanted.build:
        raise ValueError("--sync-steam requires a snapshot with a Steam branch and a build ID.")
    _, _, installed_depots = installed(original.decode("utf-8-sig"))
    candidates = {depot.depot: depot for depot in [*installed_depots, *wanted.depots]}
    apps = app_metadata(args.steam, {APP, *(depot.app for depot in candidates.values())})
    branch = resolve_branch(wanted.branch, public_branches(apps))
    expected = branch.plan(apps, candidates.values())
    if (branch.name.casefold() != wanted.branch.casefold() or expected.build != wanted.build
            or set(expected.depots) != set(wanted.depots)):
        raise ValueError("The snapshot does not match the branch build and depots in Steam's cache.")

    sources = DepotSources(args, game)
    hashes, sizes = {}, {}
    for depot in wanted.depots:
        records = list(depot_files(sources.manifest(depot), depot))
        if not records:
            raise ValueError(f"Empty depot manifest: {depot.filename}")
        sizes[depot.depot] = sum(record.size for record in records)
        for item in records:
            key = path_key(item.path)
            if key not in game_index or game_index[key][1]["size"] != item.size:
                raise ValueError(f"Snapshot lacks the complete Steam depot file: {item.path}")
            hashes[key] = item.sha1
    expected = replace(wanted, branch=branch.name)
    contents = steam_install_record(original, game, expected, sizes)
    delta = RestoreDelta("steam", acf)
    if contents != original:
        delta.generated[Path()] = contents
        delta.remove.append(Path())
        delta.report.append(("replace", acf.name))
    print(f"Steam install record target: {branch.name}, build {wanted.build}.", flush=True)
    return delta, hashes


def undo_restore(args, game):
    guard_processes()
    run = args.undo
    if not RESTORE_ID.fullmatch(run):
        raise ValueError("Pass the restore-* ID printed by --apply.")
    path = restore_journal(args.store, run)
    record = read_json(path)
    if record.get("schema") == 3:
        from night_city_restore.core.restore import undo
        undo(args, game, path, record, guard_processes)
        return
    if args.dry_run:
        raise ValueError("--undo --dry-run requires a central schema 3 restore point; legacy undo was not executed.")
    if not isinstance(record, dict) or record.get("id") != run or record["status"] not in ("applied", "installing", "undoing"):
        raise ValueError(f"This restore is unavailable for undo: {path}")
    roots = {"staging": args.staging, "settings": args.settings, "game": game}
    groups = record["groups"]
    if (not isinstance(groups, dict) or not {"game", "staging"} <= groups.keys()
            or groups.keys() - (roots.keys() | {"steam"}) or record.get("schema") not in (None, 1, 2)):
        raise ValueError(f"Invalid recovery groups or schema in {path}")
    if "steam" in groups:
        roots["steam"] = steam_manifest_path(game)
    disjoint(args.store, *roots.values())
    plan = []
    with ExitStack() as locks:
        managed = None
        if record.get("schema") == 2:
            from ncr_vortex.managed import Managed
            managed = locks.enter_context(Managed(args, game, guard_processes, saved=record["vortex"]))
        for name in ("staging", "settings", "game", "steam"):
            if name not in groups:
                continue
            group = groups[name]
            root = roots[name]
            saved_root = Path(group["root"])
            if not saved_root.is_absolute() or absolute(saved_root) != root:
                raise ValueError(f"Recovery target does not match the saved {name} path.")
            delta = RestoreDelta(name, root, legacy="schema" not in record)
            if not absolute(delta.workspace(run)).is_dir():
                raise ValueError(f"Recovery files are missing: {delta.workspace(run)}")
            locks.enter_context(lock(target_lock(root)))
            check_pending_target(root, ignore=run)
            plan.append((delta, saved_paths(name, group)))
        check_pending_restore(args.store, game, ignore=run)
        guard_processes()
        if record["status"] == "applied":
            marker = game / (MARKER if exists(game / MARKER) else LEGACY_MARKER)
            if not exists(marker) or read_json(absolute(marker)).get("restore") != run:
                raise ValueError("Undo the most recently applied restore first.")
        if managed:
            managed.check_recovery(record, path)
        record["status"] = "undoing"
        journal_write(path, record)
        if managed:
            managed.publish_pending(path)
            managed.rollback_metadata()
            record["vortex"]["phase"] = "reverted"
            journal_write(path, record)
        reverse_changes(run, plan)
        if managed:
            managed.clear_pending()
        record["status"] = "undone"
        journal_write(path, record)
    print(f"Restored the files replaced or removed by {run}.")


def apply_live(args, game, snapshot, state, indexed, metadata=None):
    targets = {"staging": args.staging, "game": game, "settings": args.settings}
    if not game.is_dir():
        raise ValueError("The active game installation was not found.")
    for name, target in {**targets, "settings": args.settings}.items():
        if target != absolute(Path(state["paths"][name])):
            raise ValueError(f"The saved {name} path does not match. Use --output-game to inspect a separate copy.")
    if state["settings"] is not None:
        targets["settings"] = args.settings
    if args.sync_steam:
        acf = steam_manifest_path(game)
        disjoint(game, args.staging, args.settings, args.store, acf)
        targets["steam"] = acf

    with ExitStack() as locks:
        managed = None
        if getattr(args, "sync_vortex", False):
            if metadata is None:
                raise ValueError("--apply --sync-vortex requires a state with captured profile metadata.")
            from ncr_vortex.managed import Managed
            managed = locks.enter_context(Managed(args, game, guard_processes))
        if not args.dry_run:
            for target in targets.values():
                locks.enter_context(lock(target_lock(target)))
        for target in targets.values():
            check_pending_target(target)
        check_pending_restore(args.store, game)
        guard_processes()
        baseline = {name: inspection(path, name not in FILE_GROUPS) for name, path in targets.items()}
        steam_delta, steam_hashes = (plan_steam_sync(args, game, acf, state, indexed["game"])
                                     if args.sync_steam else (None, None))
        if managed:
            managed.validate_stage(snapshot, state, indexed, metadata, baseline["staging"])
            stage = RestoreDelta("staging", args.staging)
            stage.unchanged = len(baseline["staging"][0])
            if managed.packages:
                for rel, source, record in managed.packages.files.values():
                    stage.files[rel] = (source, record)
                    stage.report.append(("add", rel))
                stage.mkdir = sorted(managed.packages.folders, key=lambda p: len(p.parts))
        else:
            stage = compare_tree("staging", args.staging, snapshot / "staging", indexed["staging"],
                                 state["folders"]["staging"], baseline["staging"])
        deltas = [stage]
        if state["settings"] is not None:
            settings = compare_tree("settings", args.settings, snapshot / "UserSettings.json",
                                    {".": (Path(), state["settings"])}, [], baseline["settings"])
            deltas.append(settings)
        stage_index = managed.packages.mapped_index() if managed and managed.packages else indexed["staging"]
        links = ({key: path_key(managed.packages.stage_path(indexed["staging"][src][0]))
                  for key, src in state["links"].items()} if managed and managed.packages else state["links"])
        game_delta = compare_tree("game", game, snapshot / "game", indexed["game"], state["folders"]["game"],
                                  baseline["game"], links, stage, stage_index,
                                  steam_hashes=steam_hashes)
        if managed and managed.packages:
            for key, data in managed.packages.manifests.items():
                rel = indexed["game"][key][0]
                game_delta.files.pop(rel, None)
                game_delta.generated[rel] = data
        deltas.append(game_delta)
        if steam_delta and steam_delta.generated:
            deltas.append(steam_delta)
        if game_delta.links:
            stage_volume = args.staging if args.staging.is_dir() else args.staging.parent
            while not stage_volume.is_dir():
                stage_volume = stage_volume.parent
            if game.stat().st_dev != stage_volume.stat().st_dev:
                raise ValueError("Restoring Vortex hardlinks requires the game and staging on the same volume.")
        total_bytes = sum(delta.copy_bytes for delta in deltas)
        for delta in deltas:
            print(f"{delta.name}: {delta.unchanged:,} unchanged, {len(delta.files):,} to copy, "
                  f"{len(delta.links):,} to relink, {len(delta.generated):,} metadata files to write, "
                  f"{sum(action == 'remove' for action, _ in delta.report):,} to remove.")
            if args.dry_run:
                for action, path in delta.report:
                    print(f"  {action}: {path}")
        print(f"Snapshot data to copy: {total_bytes:,} bytes.", flush=True)
        if args.dry_run:
            return

        from night_city_restore.core.restore import apply as apply_central
        marker = snapshot_marker(state, indexed["game"])
        apply_central(args, game, snapshot, state, indexed, deltas, managed, marker, guard_processes)



def apply(args, game):
    guard_processes()
    path, state, indexed, metadata = read_snapshot(args.store, args.apply)
    if args.output_game:
        preview(args, path, state, indexed["game"])
    else:
        apply_live(args, game, path, state, indexed, metadata)

def safe_start(game, store):
    executable = absolute(game / EXE)
    if not executable.is_file():
        raise ValueError(f"Cyberpunk2077.exe is missing from {game}")
    recovery_lock = target_lock(game)
    if exists(recovery_lock):
        raise ValueError(f"A restore lock is present at {recovery_lock}. Finish the restore or recover it before launching.")
    with lock(recovery_lock):
        check_pending_target(game)
        check_pending_restore(store, game)
        guard_processes()
        process = subprocess.Popen([str(executable)], cwd=executable.parent)
    print(f"Started Cyberpunk 2077 directly (PID {process.pid}): {executable}")


def parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(
        prog="ncr", allow_abbrev=False, description="Night City Restore backs up and restores Cyberpunk 2077 and Vortex on Windows."
    )
    action = cli.add_mutually_exclusive_group(required=True)
    action.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    action.add_argument("--safe", action="store_true", help="Create a snapshot")
    action.add_argument("--plan", action="store_true", help="Show the installed version or resolve a target depot plan")
    action.add_argument("--branches", action="store_true", help="List public branches from Steam's local cache")
    action.add_argument("--apply", metavar="STATE", help="Restore a snapshot")
    action.add_argument("--undo", metavar="RESTORE", help="Undo the latest live restore using its recovery ID")
    action.add_argument("--verify", metavar="STATE", help="Verify snapshot files against SHA-256 checksums")
    action.add_argument("--mods", metavar="STATE", help="Inspect a snapshot's saved profile and mod status")
    action.add_argument("--safe-start", action="store_true", help="Start Cyberpunk2077.exe directly with Steam closed")
    version = cli.add_mutually_exclusive_group()
    version.add_argument("--game-version", dest="version", metavar="PATCH|BRANCH|BUILD", help="Select a patch, branch name, or Steam build ID")
    version.add_argument("--depots", type=Path, metavar="JSON", help="Use an exact depot plan or a snapshot's state.json")
    cli.add_argument("--json", action="store_true", help="Print reusable JSON with --plan or --mods")
    cli.add_argument("--keep-file", action="append", default=[], metavar="RELPATH",
                     help="Keep a particular current game file when assembling a historical version (repeatable)")
    cli.add_argument("--store", type=Path, help="Directory for snapshots, central restore points and downloaded depot files")
    cli.add_argument("--steam", type=Path, help="Steam installation directory")
    cli.add_argument("--game", type=Path, help="Cyberpunk installation directory")
    cli.add_argument("--staging", type=Path, help="Vortex staging directory")
    cli.add_argument("--settings", type=Path, help="Path to UserSettings.json")
    cli.add_argument("--content", type=Path, help="Steam content directory containing app_*/depot_*")
    cli.add_argument("--manifests", type=Path, help="Additional directory containing binary Steam depot manifests")
    cli.add_argument("--downloader", type=Path, metavar="EXE", help="Download missing content via DepotDownloader and Steam QR login")
    cli.add_argument("--output-game", type=Path, metavar="DIR", help="Restore the game files into a new directory for inspection")
    cli.add_argument("--dry-run", action="store_true", help="Preview a live apply or central undo without activation")
    cli.add_argument("--yes", action="store_true", help="Explicitly confirm discarding later changes during central --undo")
    cli.add_argument("--sync-steam", action="store_true", help="Record a verified branch restore in Steam's install manifest")
    cli.add_argument("--sync-vortex", action="store_true", help="Capture profile metadata with --safe or create/select a state-named profile with live --apply")
    cli.add_argument("--vortex-exe", type=Path, metavar="EXE", help="Read Vortex.exe version metadata; never launch it")
    cli.add_argument("--vortex-data", type=Path, metavar="DIR", help="Vortex user data directory containing state.v2")
    cli.add_argument("--vortex-runtime", type=Path, metavar="DIR", help="Directory with node_modules/classic-level@3.0.0")
    cli.add_argument("--vortex-node", type=Path, metavar="EXE", help="Node.js executable for the offline database helper")
    cli.add_argument("--vortex-profile", metavar="ID", help="Select a Vortex profile ID; defaults to the active profile")
    cli.add_argument("--vortex-backups", type=Path, metavar="DIR", help="Vortex coordination/standalone backup root; new restore payloads use --store")
    return cli


def main(argv: list[str] | None = None) -> int:
    cli = parser()
    args = cli.parse_args(argv)
    if args.mods is not None and any(value for name, value in vars(args).items() if name not in {"mods", "store", "json"}):
        cli.error("--mods accepts only --store and --json; it reads saved snapshot data only")
    historical = args.version or args.depots
    if args.sync_vortex and (not (args.safe or args.apply) or historical or args.output_game):
        cli.error("--sync-vortex requires installed --safe or live --apply")
    if any(getattr(args, name) is not None for name in ("vortex_exe", "vortex_data", "vortex_runtime", "vortex_node", "vortex_backups")) and not (args.sync_vortex or args.undo):
        cli.error("Vortex selectors require --sync-vortex or --undo")
    if args.vortex_profile is not None and not (args.safe and args.sync_vortex):
        cli.error("--vortex-profile requires --safe --sync-vortex; managed apply always creates a new profile")
    if args.vortex_backups is not None and not (args.apply or args.undo):
        cli.error("--vortex-backups requires managed --apply or --undo")
    if args.vortex_profile is not None and (not args.vortex_profile or len(args.vortex_profile) > 256
                                          or any(ord(c) < 32 for c in args.vortex_profile)):
        cli.error("--vortex-profile requires a nonempty profile ID of at most 256 characters")
    if args.output_game and not args.apply:
        cli.error("--output-game requires --apply")
    if args.dry_run and (not (args.apply or args.undo) or args.output_game):
        cli.error("--dry-run requires live --apply or central --undo")
    if args.yes and not args.undo:
        cli.error("--yes requires --undo")
    if args.sync_steam and (not args.apply or args.output_game):
        cli.error("--sync-steam requires --apply to the live installation")
    if args.json and not (args.plan or args.mods is not None):
        cli.error("--json requires --plan or --mods")
    if historical and not (args.safe or args.plan):
        cli.error("--game-version and --depots require --safe or --plan")
    if args.downloader and not (args.safe and historical):
        cli.error("--downloader requires --safe with --game-version or --depots")
    if args.keep_file and not (args.safe and historical):
        cli.error("--keep-file requires --safe with --game-version or --depots")
    try:
        local = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData/Local")
        args.store = option_path(args.store or local / "NightCityRestore")
        if args.mods is not None:
            report = snapshot_report(args.store, args.mods)
            if args.json:
                print(json.dumps(report, ensure_ascii=False, indent=2))
            else:
                print_snapshot_report(report)
            return 0
        if args.verify:
            verify(args.store, args.verify)
            return 0
        needs_steam = not args.game or args.branches or args.safe or args.plan or args.sync_steam
        if args.steam:
            args.steam = option_path(args.steam)
        elif needs_steam:
            args.steam = absolute(steam_root())
        if args.branches:
            for branch in public_branches(app_metadata(args.steam, {APP})):
                print(f"{branch.name:<24} {branch.build:<12} {branch.description}".rstrip())
            return 0
        options = [absolute(game) for game in game_paths(args.steam)] if not args.game else []
        if not args.game and len(options) != 1:
            raise ValueError("Could not identify a unique Steam game installation. Specify --game.")
        game = option_path(args.game) if args.game else options[0]
        if args.safe_start:
            safe_start(game, args.store)
            return 0
        if args.plan:
            if args.depots:
                args.depots = option_path(args.depots)
            acf = steam_manifest_path(game)
            current, language = installed_plan(args.steam, game, acf.read_bytes())
            wanted = select_plan(args, current)
            if args.json:
                print(json.dumps(asdict(wanted), indent=2))
                return 0
            print(f"{game}\nInstalled patch: {current.version or 'unknown'} | "
                  f"Steam build: {current.build or 'unknown'} | Language: {language or 'unknown'}")
            if historical:
                print(f"Target patch: {wanted.version or 'unknown'} | "
                      f"Steam build: {wanted.build or 'unknown'} | Branch: {wanted.branch or 'unspecified'}")
                omitted = {depot.depot for depot in current.depots} - {depot.depot for depot in wanted.depots}
                if omitted:
                    print("Depots omitted from target: " + ", ".join(sorted(omitted)))
            for depot in wanted.depots:
                print(depot.console)
            return 0

        roaming = Path(os.environ.get("APPDATA", str(local.parent / "Roaming")))
        args.staging = option_path(args.staging or roaming / "Vortex/cyberpunk2077/mods")
        args.settings = option_path(args.settings or local / "CD Projekt Red/Cyberpunk 2077/UserSettings.json")
        if args.safe and historical and args.downloader is None:
            found = shutil.which("DepotDownloader.exe")
            if found:
                args.downloader = Path(found)
        for option in ("depots", "content", "manifests", "downloader", "output_game", "vortex_exe", "vortex_data", "vortex_runtime", "vortex_node", "vortex_backups"):
            value = getattr(args, option)
            if value is not None:
                setattr(args, option, option_path(value))
        if any(path == path.parent for path in (game, args.staging, args.settings, args.store)
               if path is not None):
            raise ValueError("Use a folder or file under a volume root for each path override.")
        disjoint(game, args.staging, args.settings, args.store)
        if args.output_game:
            if args.output_game == args.output_game.parent:
                raise ValueError("--output-game requires a new directory below a volume root.")
            disjoint(game, args.staging, args.settings, args.store, args.output_game)
        if args.downloader and (args.downloader.suffix.lower() != ".exe" or not args.downloader.is_file()):
            raise ValueError("--downloader requires the path to DepotDownloader.exe.")
        if args.dry_run:
            if args.undo:
                undo_restore(args, game)
            else:
                apply(args, game)
            return 0
        with lock(args.store / LOCK_FILENAME):
            if args.apply:
                apply(args, game)
            elif args.undo:
                undo_restore(args, game)
            else:
                acf = steam_manifest_path(game)
                disjoint(game, args.staging, args.settings, args.store, acf)
                save(args, game, acf)
        return 0
    except PermissionError as error:
        print(f"ncr: {error}. Close Steam, Vortex, and Cyberpunk. Check write permissions on "
              "the destination and its parent. Clear a read-only Steam manifest before syncing.", file=sys.stderr)
        return 1
    except FileNotFoundError as error:
        print(f"ncr: {error}. Check the path overrides and make sure the required files still exist.", file=sys.stderr)
        return 1
    except OSError as error:
        hint = " Free space on the affected volume and retry." if (
            error.errno == errno.ENOSPC or getattr(error, "winerror", None) in (39, 112)) else ""
        print(f"ncr: {error}.{hint}", file=sys.stderr)
        return 1
    except (KeyError, TypeError, AttributeError) as error:
        print(f"ncr: Invalid metadata or path value ({error}). Verify the snapshot, Steam cache, "
              "or Vortex deployment data used by this command.", file=sys.stderr)
        return 1
    except (ValueError, subprocess.SubprocessError) as error:
        print(f"ncr: {error}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("ncr: cancelled.", file=sys.stderr)
        return 130


if __name__ == "__main__":
    sys.exit(main())
