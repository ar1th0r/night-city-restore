"""Strict offline profile selection joined to NCR file recovery; never starts Vortex."""

import re
import time
from contextlib import ExitStack
from pathlib import Path
from uuid import uuid4

from night_city_restore.core.files import absolute, disjoint, exists, lock, path_key, read_json, relative, tree
from night_city_restore.core.snapshot import STATE_ID, validate_record, verify_file
from .capture import source_roots
from .database import Offline, inventory, lease, private, publish, copy_database, content_records


def profile_name_matches(state, name):
    """Bind a reserved display label to its source state, including numbered names."""
    if not isinstance(state, str) or not isinstance(name, str) or len(name) > 256:
        return False
    if not STATE_ID.fullmatch(state) or not STATE_ID.fullmatch(name):
        return False
    if name == state:
        return True
    suffix = re.search(r"-(0|[1-9][0-9]*)$", name)
    return bool(suffix and name == state[:256 - len(suffix[0])] + suffix[0])


class Managed:
    def __init__(self, args, game, guard, *, saved=None):
        self.args, self.game, self.guard = args, game, guard
        self.provider = Offline(data=args.vortex_data, runtime=args.vortex_runtime, node=args.vortex_node,
                                executable=args.vortex_exe, backups=args.vortex_backups)
        if saved and (saved.get("data") != str(self.provider.data) or saved.get("backups") != str(self.provider.backups)):
            raise ValueError("Use the original Vortex data and backup coordination overrides for recovery.")
        self.resources = ExitStack()
        self.reader = ExitStack()
        self.reading = False
        self.saved = saved
        self.plan = saved["plan"] if saved else None
        self.pending = self.provider.backups / "pending.json"
        self.owns_pending = False
        self.pending_expected = None
        self.packages = None

    def __enter__(self):
        try:
            self.guard()
            if not self.args.dry_run:
                private(self.provider.backups)
                self.resources.enter_context(lock(self.provider.backups / ".ncr.lock"))
            if self.pending.exists():
                value = read_json(self.pending)
                if not self.saved or value != self.pending_record(self.saved["journal"]):
                    raise ValueError("An offline Vortex operation is unresolved; recover its original journal first.")
                self.owns_pending = True
                self.pending_expected = value
            from .deploy import channel_root, current, response, TERMINAL
            channel = channel_root()
            if channel.exists():
                private(channel)
                if (channel / ".ncr.lock").exists():
                    raise ValueError("A Vortex deployment coordinator is active or has a stale lock.")
                active = current(channel)
                if active and response(*active).get("state") not in TERMINAL:
                    raise ValueError("Resolve the previous native deployment before managed apply or undo.")
            self.acquire()
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *exc):
        try:
            self.reading = False
            self.reader.close()
        finally:
            self.resources.close()

    def acquire(self):
        self.reader.enter_context(lease(self.provider.database))
        self.reading = True

    def observe(self, mode, request=None):
        if not self.reading:
            raise ValueError("The original database lease was lost; preserve the managed journal for recovery.")
        with self.provider.copied() as (copied, records, _):
            result = self.provider.run(mode, copied, request)
        if inventory(self.provider.database) != records:
            raise ValueError("Vortex database changed during managed observation.")
        return result

    def validate_stage(self, snapshot, state, indexed, metadata, baseline):
        if metadata is None:
            raise ValueError("--apply --sync-vortex requires captured profile metadata; use ordinary --apply for legacy states.")
        if metadata["formatVersion"] == 3:
            return self.validate_reconstruction(snapshot, state, indexed, metadata, baseline)
        self.view = self.observe("dump")
        if source_roots(self.provider, self.view) != (self.game, self.args.staging):
            raise ValueError("Persisted Vortex game/staging roots differ from the selected restore roots.")
        if not self.view["profiles"]:
            raise ValueError("Vortex must already manage a Cyberpunk profile; initial game setup is not supported.")
        profile_id = uuid4().hex
        self.plan = self.observe("managed-plan", {"id": profile_id, "name": state["id"],
                                "mods": metadata["mods"], "now": int(time.time() * 1000)})
        if "rejected" in self.plan:
            raise ValueError("Managed Vortex preflight rejected: " + self.plan["rejected"])
        folder = self.profile_folder()
        if exists(folder):
            raise ValueError("New Vortex profile folder already exists; no profile was created.")
        disjoint(self.provider.database, self.provider.backups, folder, self.game,
                 self.args.staging, self.args.settings, snapshot)
        live, live_dirs, _ = baseline
        wanted = indexed["staging"]
        snapshot_dirs = {path_key(relative(p)) for p in state["folders"]["staging"]}
        current_mods = {m["id"]: m for m in self.view["profiles"][0]["mods"]}
        captured_paths = []
        for row in metadata["mods"]:
            if not row["managerRecord"]:
                continue
            prefix = path_key(relative(row["installationPath"]))
            captured_paths.append((prefix, row["id"]))
            inside = lambda key: key == prefix or key.startswith(prefix + "/")
            if {k for k in live if inside(k)} != {k for k in wanted if inside(k)}:
                raise ValueError(f"Shared staging payload differs for {row['id']}; strict managed apply does not replace mod instances.")
            if {k for k in live_dirs if inside(k)} != {k for k in snapshot_dirs if inside(k)}:
                raise ValueError(f"Shared staging directories differ for {row['id']}.")
            if row["enabled"] is True and not any(inside(k) for k in wanted):
                raise ValueError(f"Enabled mod has no captured payload: {row['id']}")
            if "version" not in row or "version" not in current_mods[row["id"]]:
                print(f"Vortex version declaration unknown for {row['id']}; payload bytes are checked.")
        # All manager rows are in each profile projection, including absent entries.
        for row in self.view["profiles"][0]["mods"]:
            if not row["managerRecord"]:
                continue
            prefix = path_key(relative(row["installationPath"]))
            if any(row["id"] != saved_id and (prefix == saved_path or prefix.startswith(saved_path + "/")
                    or saved_path.startswith(prefix + "/")) for saved_path, saved_id in captured_paths):
                raise ValueError("Current manager instances overlap a captured staging namespace.")
        # activationStore.saveActivation rewrites/removes these root-level
        # manifest backups on deployment. They are manager state, not packages.
        # Never exempt an owned mod namespace or a recorded game-link source.
        manager_paths = [path_key(relative(m["installationPath"]))
                         for m in current_mods.values() if m["managerRecord"]]
        manager_paths.extend(prefix for prefix, _ in captured_paths)
        link_sources = set(state["links"].values())
        controls = re.compile(r"vortex\.deployment\.(?:[a-z0-9_-]+\.)?(?:json|msgpack)")
        for key, (rel, record) in wanted.items():
            verify_file(snapshot / "staging" / rel, record)
            if (rel.parent == Path() and controls.fullmatch(key) and key not in link_sources
                    and not any(key == p or key.startswith(p + "/") for p in manager_paths)):
                if key in live_dirs:
                    raise ValueError(f"Expected a Vortex staging manifest file, not a directory: {rel}")
                print(f"Keeping current Vortex staging manifest state: {rel}; not mod package content.")
                continue
            if key not in live:
                raise ValueError(f"Captured staging payload is missing: {rel}")
            verify_file(self.args.staging / live[key][0], record)
        self.records = inventory(self.provider.database)
        print(f"Vortex profile: create {self.plan['profile']['name']} ({profile_id}); select offline; deployment not requested.")
        print(f"Shared staging is preserved; {len(live.keys() - wanted.keys())} additional files retained.")

    def validate_reconstruction(self, snapshot, state, indexed, metadata, baseline):
        from .reconstruct import Packages, inside
        self.view = self.observe("capture")
        if source_roots(self.provider, self.view) != (self.game, self.args.staging):
            raise ValueError("Persisted Vortex game/staging roots differ from the selected restore roots.")
        if not self.view["profiles"]:
            raise ValueError("Vortex must already manage a Cyberpunk profile; initial game setup is not supported.")
        for row in metadata["mods"]:
            if row["managerRecord"] and row["enabled"] is True and not any(
                    inside(key, path_key(relative(row["installationPath"]))) for key in indexed["staging"]):
                raise ValueError(f"Enabled mod has no captured payload: {row['id']}")
        self.packages = Packages(snapshot, state, indexed, metadata, self.view, baseline, self.game, self.args.staging)
        live, live_dirs, _ = baseline
        controls = re.compile(r"vortex\.deployment\.(?:[a-z0-9_-]+\.)?(?:json|msgpack)")
        current_paths = [path_key(relative(mod["installationPath"])) for mod in self.view["registrations"].values()]
        for key, (rel, record) in indexed["staging"].items():
            if any(inside(key, prefix) for prefix in self.packages.prefixes.values()):
                continue
            if (rel.parent == Path() and controls.fullmatch(key) and key not in state["links"].values()
                    and not any(inside(key, prefix) for prefix in current_paths)):
                if key in live_dirs:
                    raise ValueError(f"Expected a Vortex staging manifest file, not a directory: {rel}")
                print(f"Keeping current Vortex staging manifest state: {rel}; not mod package content.")
                continue
            if key not in live:
                raise ValueError(f"Captured staging payload is missing: {rel}")
            verify_file(self.args.staging / live[key][0], record)
        profile_id = uuid4().hex
        self.plan = self.observe("managed-plan", {"id": profile_id, "name": state["id"],
            "mods": [{k: v for k, v in row.items() if k != "registration"} for row in self.packages.mods],
            "registrations": self.packages.registrations, "now": int(time.time() * 1000)})
        if "rejected" in self.plan:
            raise ValueError("Managed Vortex preflight rejected: " + self.plan["rejected"])
        self.plan["packages"] = [{"sourceId": key, "id": target, "installationPath": path.as_posix()}
                                 for key, (target, path) in self.packages.mapping.items() if key != target]
        folder = self.profile_folder()
        if exists(folder):
            raise ValueError("New Vortex profile folder already exists; no profile was created.")
        disjoint(self.provider.database, self.provider.backups, folder, self.game,
                 self.args.staging, self.args.settings, snapshot)
        self.records = inventory(self.provider.database)
        print(f"Vortex profile: create {self.plan['profile']['name']} ({profile_id}); select offline; deployment not requested.")

    def profile_folder(self):
        return absolute(self.provider.data / "cyberpunk2077/profiles" / self.plan["profile"]["id"])

    def pending_record(self, journal):
        return {"schema": 2, "kind": "managed-apply", "journal": str(absolute(Path(journal))),
                "profileId": self.plan["profile"]["id"]}

    def prepare(self, journal, post):
        self.guard()
        if inventory(self.provider.database) != self.records:
            raise ValueError("Vortex changed during file preparation.")
        backup = self.provider.backup_locked()
        print(f"Managed Vortex database backup: {backup}")
        return {"schema": 1, "data": str(self.provider.data), "backups": str(self.provider.backups),
                "journal": str(journal), "backup": backup, "plan": self.plan, "phase": "prepared", "post": post}

    def publish_pending(self, journal):
        if self.pending.exists() and read_json(self.pending) != self.pending_record(journal):
            raise ValueError("Another Vortex recovery record appeared before managed activation.")
        publish(self.pending, self.pending_record(journal))
        self.owns_pending = True
        self.pending_expected = self.pending_record(journal)

    def clear_pending(self):
        if self.pending.exists():
            if not self.owns_pending or read_json(self.pending) != self.pending_expected:
                raise ValueError("Refusing to clear an unowned Vortex recovery record.")
            self.pending.unlink()
            self.owns_pending = False

    def metadata_state(self):
        return self.observe("managed-status", {"plan": self.plan})["state"]

    def edit(self, inverse=False):
        self.guard()
        if inverse:
            prepared = self.observe("managed-inverse-plan", {"plan": self.plan})
            if prepared["changed"] == 0:
                return
        else:
            if self.metadata_state() != "before":
                raise ValueError("Managed metadata changed before profile creation.")
            prepared = self.plan
        request = {"plan": self.plan, "beforeDigest": prepared["beforeDigest"],
                   "expectedDigest": prepared["expectedDigest"]}
        self.reading = False
        self.reader.close()
        try:
            self.guard()
            self.provider.run("managed-inverse" if inverse else "managed-write",
                              self.provider.database, request, commit=True)
        finally:
            self.acquire()
        if self.metadata_state() != ("before" if inverse else "after"):
            raise ValueError("Managed profile verification failed; recover the compound journal.")

    def check_recovery(self, record, journal):
        value = record["vortex"]
        if (record.get("schema") != 2 or value.get("schema") != 1 or value.get("journal") != str(journal)
                or value.get("data") != str(self.provider.data) or value.get("backups") != str(self.provider.backups)
                or value.get("phase") not in ("prepared", "files-applied", "selected", "reverted")
                or not re.fullmatch(r"[a-f0-9]{32}", str(self.plan.get("profile", {}).get("id")))
                or self.plan["profile"].get("name") != record.get("state")):
            raise ValueError("Managed recovery identity/paths differ; use the original Vortex overrides.")
        if any(record["groups"]["staging"][key] for key in ("new", "remove", "mkdir")):
            raise ValueError("Managed recovery must not mutate shared staging.")
        self.provider.saved(value["backup"])
        folder = self.profile_folder()
        if exists(folder) and (not folder.is_dir() or any(folder.iterdir())):
            raise ValueError("The new profile folder contains unexpected data; preserve it before managed undo.")
        if self.metadata_state() not in ("before", "after"):
            raise ValueError("Owned Vortex profile or selection changed; managed undo will not overwrite it.")
        if record["status"] == "applied":
            self.check_files(record)

    def check_files(self, record):
        value = record["vortex"]
        post = value.get("post")
        if not isinstance(post, dict) or set(post) != set(record["groups"]) - {"staging"}:
            raise ValueError("Invalid managed file postconditions.")
        for group, records in post.items():
            root = absolute(Path(record["groups"][group]["root"]))
            if group == "game":
                files, folders = tree(root)
                keys = {path_key(relative(key)) for key in records}
                if (set(files) != keys or len(keys) != len(records)
                        or {path_key(p) for p in folders} != {path_key(relative(p)) for p in value["folders"]}):
                    raise ValueError("Game files/directories changed after managed apply; preserve new data before undo.")
            elif set(records) != {"."}:
                raise ValueError("Invalid managed single-file postcondition.")
            for key, entry in records.items():
                validate_record(entry)
                path = absolute(root / relative(key)) if group == "game" else root
                verify_file(path, entry)

    def rollback_metadata(self):
        if self.metadata_state() == "conflict":
            raise ValueError("Owned Vortex profile/selection changed; recovery needs inspection.")
        self.edit(inverse=True)
        folder = self.profile_folder()
        if exists(folder):
            folder.rmdir()  # Never recursively remove profile-owned or unexpected files.

    def save_current(self, directory):
        """Private complete database before-image, never opened in place by LevelDB."""
        self.guard()
        root = directory / "vortex"
        private(root)
        records = inventory(self.provider.database)
        from night_city_restore.core.files import capacity
        capacity([(root, sum(row["size"] for row in records.values()))])
        copy_database(self.provider.database, root / "state.v2", records)
        publish(root / "database.json", {"schema": 1, "source": str(self.provider.database),
                                         "files": content_records(records)})
        return root

    def prepare_central(self, journal):
        self.guard()
        if inventory(self.provider.database) != self.records:
            raise ValueError("Vortex changed during central restore preparation.")
        self.save_current(journal.parent)
        # Qualify the exact saved scope's inverse before any live file activation.
        with self.provider.copied(journal.parent / "vortex/state.v2") as (backup, _, _):
            self.observe("scope-plan", {"backupCopy": str(backup), "ownedProfile": self.plan["profile"]["id"]})
        return {"schema": 2, "data": str(self.provider.data), "backups": str(self.provider.backups),
                "journal": str(journal), "plan": self.plan, "phase": "prepared",
                "before_scope": self.observe("scope-status")["scopeDigest"], "post_scope": None}

    def original_database(self, record):
        root = absolute(Path(record["vortex"]["journal"]).parent / "vortex")
        value = read_json(root / "database.json")
        source = root / "state.v2"
        if (value.get("schema") != 1 or value.get("source") != str(self.provider.database)
                or content_records(inventory(source)) != value.get("files")):
            raise ValueError("Central original database identity/checksums failed.")
        return source

    def check_central(self, record, journal):
        value = record["vortex"]
        if (value.get("schema") != 2 or value.get("journal") != str(journal)
                or value.get("data") != str(self.provider.data) or value.get("backups") != str(self.provider.backups)
                or not profile_name_matches(record.get("state"), self.plan["profile"].get("name"))):
            raise ValueError("Central Vortex recovery paths differ; use the original overrides.")
        self.original_database(record)

    def central_status(self, record):
        return self.observe("scope-status")["scopeDigest"]

    def restore_central(self, record):
        self.guard()
        original = self.original_database(record)
        with self.provider.copied(original) as (backup, _, _):
            request = {"backupCopy": str(backup), "ownedProfile": self.plan["profile"]["id"]}
            plan = self.observe("scope-plan", request)
            if plan["scopeDigest"] != record["vortex"]["before_scope"]:
                raise ValueError("Original Cyberpunk metadata scope differs from the central journal.")
            if plan["changed"]:
                request.update(beforeDigest=plan["beforeDigest"], expectedDigest=plan["expectedDigest"])
                self.reading = False
                self.reader.close()
                try:
                    self.guard()
                    self.provider.run("scope-write", self.provider.database, request, commit=True)
                finally:
                    self.acquire()
            if self.central_status(record) != record["vortex"]["before_scope"]:
                raise ValueError("Original Cyberpunk metadata verification failed; recover the central journal.")
