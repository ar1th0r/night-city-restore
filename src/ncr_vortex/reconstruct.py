"""Plan isolated package reconstruction from saved files; never write live data."""

import copy
import hashlib
import json
from pathlib import Path

from night_city_restore.core.files import absolute, path_key, read_json, relative
from night_city_restore.core.mods import encoded
from night_city_restore.core.snapshot import verify_file


def inside(key, prefix):
    return key == prefix or key.startswith(prefix + "/")


class Packages:
    def __init__(self, snapshot, state, indexed, metadata, view, baseline, game, staging):
        self.snapshot, self.state, self.indexed = snapshot, state, indexed
        self.game, self.staging = game, staging
        self.live, self.live_dirs, _ = baseline
        self.saved_dirs = {path_key(relative(p)): relative(p) for p in state["folders"]["staging"]}
        self.rows = {row["id"]: row for row in metadata["mods"] if row["managerRecord"]}
        self.current = view["registrations"]
        self.mapping, self.registrations, self.files, self.folders = {}, [], {}, set()
        self.manifests = {}
        self.prefixes = {key: path_key(relative(row["installationPath"])) for key, row in self.rows.items()}
        # Verify every saved byte even when current content can be reused.
        for rel, record in indexed["staging"].values():
            verify_file(snapshot / "staging" / rel, record)
        changed = {key for key, row in self.rows.items()
                   if self.current.get(key) != row["registration"] or not self.matches(key, row["installationPath"])}
        tags = {}
        for key, row in self.rows.items():
            attrs = row["registration"]["attributes"]
            for tag in [attrs.get("referenceTag"), *attrs.get("referenceTags", [])]:
                if tag is not None:
                    tags.setdefault(tag, set()).add(key)
        # A reused instance must not acquire rules that redirect another profile.
        while True:
            extra = set()
            for key, row in self.rows.items():
                for rule in row["registration"]["rules"]:
                    ref = rule["reference"]
                    if any(ref.get(field) in changed for field in ("id", "idHint")) or tags.get(ref.get("tag"), set()) & changed:
                        extra.add(key)
            if extra <= changed:
                break
            changed |= extra
        seed = hashlib.sha256(encoded(metadata)).hexdigest()
        for key, row in self.rows.items():
            if key in changed:
                if row["installationState"] != "installed" or self.prefixes[key] not in self.saved_dirs:
                    raise ValueError(f"Snapshot lacks a complete installed package directory for {key}; reconstruction is unavailable.")
                if row["registration"]["type"] == "collection":
                    raise ValueError("Collection registration reconstruction is unsupported; no package changes were authorized.")
                target = "ncr-" + hashlib.sha256((seed + "\0" + key).encode()).hexdigest()[:32]
                self.mapping[key] = (target, Path(target))
            else:
                self.mapping[key] = (key, relative(row["installationPath"]))
        live_ids = {row["id"] for profile in view["profiles"] for row in profile["mods"]}
        occupied = [*self.live, *self.live_dirs,
                    *(path_key(relative(mod["installationPath"])) for mod in self.current.values())]
        bases = {key: self.mapping[key][0] for key in changed}
        numbers = dict.fromkeys(changed, -1)
        # A previous reconstructed instance may itself have been updated later.
        # Allocate another checked name; never replace it or redirect its profiles.
        while True:
            tag_map = {}
            for tag, owners in tags.items():
                if owners & changed:
                    if len(owners) != 1:
                        raise ValueError("Ambiguous captured reference tag; no package registration was authorized.")
                    owner = next(iter(owners))
                    tag_map[tag] = "ncr-" + hashlib.sha256((self.mapping[owner][0] + "\0" + tag).encode()).hexdigest()[:32]
            records = {key: self.registration(key, tag_map) for key in changed}
            advanced = False
            for key in sorted(changed):
                target_id, target_path = self.mapping[key]
                existing = self.current.get(target_id)
                if existing is not None:
                    available = existing == records[key] and self.matches(key, target_path)
                else:
                    prefix = path_key(target_path)
                    available = target_id not in live_ids and not any(
                        inside(p, prefix) or inside(prefix, p) for p in occupied)
                if not available:
                    numbers[key] += 1
                    if numbers[key] >= 256:
                        raise ValueError("No free reconstruction identity within the supported allocation limit; existing data is preserved.")
                    target = bases[key] + f"-{numbers[key]}"
                    self.mapping[key] = (target, Path(target))
                    advanced = True
            if not advanced:
                break
        for key in sorted(changed):
            row = self.rows[key]
            target_id, target_path = self.mapping[key]
            record = records[key]
            existing = self.current.get(target_id)
            print(f"Package {key} -> {target_id} ({target_path}); {'reuse' if existing is not None else 'reconstruct'}.")
            if existing is not None:
                continue
            self.registrations.append(record)
            source_prefix = self.prefixes[key]
            count = len(relative(row["installationPath"]).parts)
            for source, file_record in indexed["staging"].values():
                if inside(path_key(source), source_prefix):
                    target = target_path.joinpath(*source.parts[count:])
                    self.files[path_key(target)] = (target, snapshot / "staging" / source, file_record)
            for folder_key, folder in self.saved_dirs.items():
                if inside(folder_key, source_prefix):
                    self.folders.add(target_path.joinpath(*folder.parts[count:]))
        self.mods = copy.deepcopy(metadata["mods"])
        for row in self.mods:
            if row["managerRecord"]:
                target_id, target_path = self.mapping[row["id"]]
                row.update(id=target_id, installationPath=target_path.as_posix())
        self.prepare_manifests()
        print(f"Package reconstruction: {len(self.registrations)} registrations, {len(self.files)} files; existing library packages are retained.")

    def registration(self, key, tag_map):
        record = copy.deepcopy(self.rows[key]["registration"])
        target_id, target_path = self.mapping[key]
        record.update(id=target_id, installationPath=target_path.as_posix())
        attrs = record["attributes"]
        if "referenceTag" in attrs:
            attrs["referenceTag"] = tag_map[attrs["referenceTag"]]
        if "referenceTags" in attrs:
            attrs["referenceTags"] = [tag_map[tag] for tag in attrs["referenceTags"]]
        for rule in record["rules"]:
            ref = rule["reference"]
            for field in ("id", "idHint"):
                if ref.get(field) in self.mapping:
                    ref[field] = self.mapping[ref[field]][0]
            if ref.get("tag") in tag_map:
                ref["tag"] = tag_map[ref["tag"]]
        return record

    def matches(self, key, target):
        prefix = self.prefixes[key]
        target_prefix = path_key(relative(str(target)))
        source_count = len(relative(self.rows[key]["installationPath"]).parts)
        target_count = len(relative(str(target)).parts)
        wanted = {path_key(Path(*p.parts[source_count:])): (p, record)
                  for p, record in self.indexed["staging"].values() if inside(path_key(p), prefix)}
        live = {path_key(Path(*p.parts[target_count:])): p
                for p, _ in self.live.values() if inside(path_key(p), target_prefix)}
        saved_dirs = {path_key(Path(*p.parts[source_count:])) for k, p in self.saved_dirs.items() if inside(k, prefix)}
        live_dirs = {path_key(Path(*p.parts[target_count:])) for k, p in self.live_dirs.items() if inside(k, target_prefix)}
        if wanted.keys() != live.keys() or saved_dirs != live_dirs:
            return False
        try:
            for rel, (_, record) in wanted.items():
                verify_file(self.staging / live[rel], record)
        except ValueError:
            return False
        return True

    def stage_path(self, path):
        rel = relative(str(path))
        for key, prefix in self.prefixes.items():
            if inside(path_key(rel), prefix):
                count = len(relative(self.rows[key]["installationPath"]).parts)
                return self.mapping[key][1].joinpath(*rel.parts[count:])
        return rel

    def mapped_index(self):
        return {path_key(self.stage_path(rel)): (self.stage_path(rel), record)
                for rel, record in self.indexed["staging"].values()}

    def prepare_manifests(self):
        if all(target == key for key, (target, _) in self.mapping.items()):
            return
        for key, (rel, record) in self.indexed["game"].items():
            if rel.name.casefold() != "vortex.deployment.json":
                continue
            path = self.snapshot / "game" / rel
            verify_file(path, record)
            data = read_json(path)
            if (not isinstance(data, dict) or data.get("gameId") != "cyberpunk2077" or absolute(Path(data["stagingPath"])) != self.staging
                    or absolute(Path(data["targetPath"])) != self.game / rel.parent or not isinstance(data.get("files"), list)):
                raise ValueError("Captured deployment manifest paths differ from the reconstruction scope.")
            changed = False
            for row in data["files"]:
                if not isinstance(row, dict) or not isinstance(row.get("source"), str):
                    raise ValueError("Invalid captured deployment manifest entry.")
                source = relative(row["source"])
                mapped = self.stage_path(source)
                if mapped != source:
                    row["source"] = mapped.as_posix()
                    changed = True
            if changed:
                if key in self.state["links"]:
                    raise ValueError("A deployed package manifest cannot also be rewritten as manager bookkeeping.")
                self.manifests[key] = (json.dumps(data, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
