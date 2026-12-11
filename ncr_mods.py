"""Versioned profile metadata, independent of Vortex transport and native storage."""

import hashlib
import json
import re
from bisect import bisect_left
from datetime import datetime

from ncr_files import read_json, regular_file, relative

MAX_METADATA = 1024 * 1024
COMPONENT = "mods.json"


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                       allow_nan=False) + "\n").encode("utf-8")


def binding(state):
    """Bind historical intent to the saved inventories, not a live staging directory."""
    return hashlib.sha256(encoded({key: state[key] for key in ("files", "folders", "links", "settings")})).hexdigest()


def exact(value, required, optional=()):
    if not isinstance(value, dict) or not set(required) <= value.keys() <= set(required) | set(optional):
        raise ValueError("Invalid profile metadata fields.")


def text(value):
    if not isinstance(value, str) or not 0 < len(value) <= 4096 or any(ord(c) < 32 for c in value):
        raise ValueError("Invalid profile metadata text.")


def validate(value):
    exact(value, ("formatVersion", "source", "profile", "mods", "needToDeploy", "handoff", "fileBinding"))
    if type(value["formatVersion"]) is not int or value["formatVersion"] not in (1, 2):
        raise ValueError("Unsupported profile metadata version.")
    source = value["source"]
    exact(source, ("vortexVersion", "exporterVersion", "observedAt"))
    for item in source.values():
        text(item)
    exporter = "0.3.0" if value["formatVersion"] == 1 else "0.4.0-offline"
    if source["vortexVersion"] != "2.12.0" or source["exporterVersion"] != exporter:
        raise ValueError("Unsupported Vortex metadata adapter.")
    try:
        observed = datetime.fromisoformat(source["observedAt"].replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("Invalid profile observation time.") from None
    if observed.tzinfo is None:
        raise ValueError("Profile observation time needs a timezone.")
    profile = value["profile"]
    exact(profile, ("id", "name", "active", "selection"))
    text(profile["id"])
    text(profile["name"])
    if type(profile["active"]) is not bool or profile["selection"] not in ("active", "explicit"):
        raise ValueError("Invalid profile selection.")
    if profile["selection"] == "active" and not profile["active"]:
        raise ValueError("Active-profile selection is not active.")
    if value["needToDeploy"] is not None and type(value["needToDeploy"]) is not bool:
        raise ValueError("Invalid deployment hint.")
    handoff = value["handoff"]
    if value["formatVersion"] == 1:
        exact(handoff, ("method", "generation"))
        if (handoff["method"] != "owned-session-v1" or type(handoff["generation"]) is not int
                or not 0 <= handoff["generation"] <= 2**53 - 1):
            raise ValueError("Invalid capture handoff.")
    else:
        exact(handoff, ("method", "databaseSha256"))
        if (handoff["method"] != "closed-db-copy-v1" or not isinstance(handoff["databaseSha256"], str)
                or not re.fullmatch(r"[a-f0-9]{64}", handoff["databaseSha256"])):
            raise ValueError("Invalid offline capture provenance.")
    if not isinstance(value["fileBinding"], str) or not re.fullmatch(r"[a-f0-9]{64}", value["fileBinding"]):
        raise ValueError("Invalid metadata inventory binding.")
    rows = value["mods"]
    if not isinstance(rows, list) or len(rows) > 10000:
        raise ValueError("Invalid mod inventory.")
    ids, paths = set(), set()
    for row in rows:
        exact(row, ("id", "managerRecord", "entryPresent", "enabled"),
              ("installationState", "installationPath", "name", "version"))
        text(row["id"])
        if row["id"] in ids:
            raise ValueError("Duplicate manager mod ID.")
        ids.add(row["id"])
        if any(type(row[key]) is not bool for key in ("managerRecord", "entryPresent")):
            raise ValueError("Invalid mod presence flag.")
        if (row["entryPresent"] and type(row["enabled"]) is not bool
                or not row["entryPresent"] and row["enabled"] is not None
                or not row["managerRecord"] and not row["entryPresent"]):
            raise ValueError("Invalid activation flag.")
        if row["managerRecord"]:
            text(row.get("installationState"))
            text(row.get("installationPath"))
            path = relative(row["installationPath"]).as_posix().casefold()
            if path in paths or any(path.startswith(other + "/") or other.startswith(path + "/") for other in paths):
                raise ValueError("Ambiguous mod installation paths.")
            paths.add(path)
            for key in ("name", "version"):
                if key in row:
                    text(row[key])
        elif set(row) != {"id", "managerRecord", "entryPresent", "enabled"}:
            raise ValueError("Profile-only reference has manager fields.")
    if len(encoded(value)) > MAX_METADATA:
        raise ValueError("Profile metadata exceeds its size limit.")
    return value


def _metadata(capture, file_binding):
    view = capture["view"]
    payload = view["payload"]
    return validate({
        "formatVersion": 2 if "handoff" in capture else 1,
        "source": {key: view[key] for key in ("vortexVersion", "exporterVersion", "observedAt")},
        "profile": {**payload["profile"], "selection": capture["selection"]},
        "mods": payload["mods"], "needToDeploy": payload["needToDeploy"],
        "handoff": capture["handoff"] if "handoff" in capture else {"method": "owned-session-v1", "generation": capture["generation"]},
        "fileBinding": file_binding,
    })


def validate_capture(capture):
    """Reject an unusable observation before any expensive file copy."""
    _metadata(capture, "0" * 64)


def component(capture, state):
    return _metadata(capture, binding(state))


def load_component(path, state):
    """Required metadata is always hashed, including before file-only apply."""
    from ncr_snapshot import validate_record, verify_file

    exact(state.get("components"), ("mods",))
    record = state["components"]["mods"]
    exact(record, ("path", "formatVersion", "size", "sha256"))
    if record["path"] != COMPONENT or type(record["formatVersion"]) is not int or record["formatVersion"] not in (1, 2):
        raise ValueError("Unsupported mod component reference.")
    validate_record(record)
    if record["size"] > MAX_METADATA:
        raise ValueError("Profile metadata exceeds its size limit.")
    target = path / COMPONENT
    regular_file(target)
    verify_file(target, record)
    value = validate(read_json(target))
    if value["formatVersion"] != record["formatVersion"]:
        raise ValueError("Metadata component version differs from its reference.")
    if value["fileBinding"] != binding(state):
        raise ValueError("Profile metadata belongs to different snapshot inventories.")
    return value


def snapshot_report(store, name):
    """Describe saved intent and file evidence without consulting a live installation."""
    from ncr_snapshot import read_snapshot

    _, state, indexed, metadata = read_snapshot(store, name)
    report = {
        "formatVersion": 1, "state": state["id"], "snapshotSchema": state["schema"],
        "coverage": "captured-profile" if metadata is not None else "legacy-files-only",
        "metadataFormat": metadata["formatVersion"] if metadata else None,
        "profile": metadata["profile"] if metadata else None,
        "source": metadata["source"] if metadata else None,
        "captureMethod": metadata["handoff"]["method"] if metadata else None,
        "needToDeploy": metadata["needToDeploy"] if metadata else None,
        "fileCounts": {group: len(files) for group, files in indexed.items()},
        "unattributedStagingFiles": len(indexed["staging"]),
        "counts": {key: None for key in ("enabled", "disabled", "unspecified", "managerRecords", "profileOnlyReferences")},
        "mods": [],
        "notes": ["Profile flags describe captured intent, not successful deployment or runtime loading.",
                  "File evidence is structurally checked; use --verify for full payload checksums."],
    }
    if metadata is None:
        report["notes"].insert(0, "This legacy state has no captured profile metadata; activation and mod identities are unknown.")
        return report

    stage_keys = sorted(indexed["staging"])
    link_sources = sorted(state["links"].values())
    stage_folders = {relative(folder).as_posix().casefold() for folder in state["folders"]["staging"]}

    def below(keys, prefix):
        start = end = bisect_left(keys, prefix)
        while end < len(keys) and keys[end].startswith(prefix):
            end += 1
        return end - start

    counts = dict.fromkeys(report["counts"], 0)
    for row in sorted(metadata["mods"], key=lambda item: (item["id"].casefold(), item["id"])):
        status = "unspecified" if not row["entryPresent"] else "enabled" if row["enabled"] else "disabled"
        counts[status] += 1
        counts["managerRecords" if row["managerRecord"] else "profileOnlyReferences"] += 1
        evidence = {"stagingFiles": None, "recordedHardlinks": None, "stagingPayload": "unknown"}
        if row["managerRecord"]:
            key = relative(row["installationPath"]).as_posix().casefold()
            files = below(stage_keys, key + "/")
            evidence = {"stagingFiles": files, "recordedHardlinks": below(link_sources, key + "/"),
                        "stagingPayload": "files" if files else "empty-directory" if key in stage_folders else "not-captured"}
        report["mods"].append({**row, "status": status, "effectiveEnabled": row["enabled"] is True,
                               "installed": row["installationState"] == "installed" if row["managerRecord"] else None,
                               **evidence})
    report["counts"] = counts
    report["unattributedStagingFiles"] -= sum(row["stagingFiles"] or 0 for row in report["mods"])
    return report


def print_snapshot_report(report):
    print(f"Snapshot: {report['state']}")
    if report["profile"] is None:
        print("Profile: not captured (legacy state)")
        print("Mod identities and enabled/disabled status: unknown")
        print(f"Captured files: game {report['fileCounts']['game']}, staging {report['fileCounts']['staging']}")
    else:
        profile, source = report["profile"], report["source"]
        print(f"Profile: {profile['name']} (ID: {profile['id']})")
        print(f"Selection at capture: {profile['selection']}; active at capture: {'yes' if profile['active'] else 'no'}")
        print(f"Observed: {source['observedAt']} | Vortex: {source['vortexVersion']} | Metadata format: {report['metadataFormat']}")
        hint = "unknown" if report["needToDeploy"] is None else "yes" if report["needToDeploy"] else "no"
        print(f"Deployment pending at capture: {hint}")
        print(f"Mod records: {len(report['mods'])}; manager records: {report['counts']['managerRecords']}; "
              f"profile-only references: {report['counts']['profileOnlyReferences']}")
        print(f"Unattributed staging files: {report['unattributedStagingFiles']} (activation unknown)")
        for status, title in (("enabled", "Enabled"), ("disabled", "Explicitly disabled"),
                              ("unspecified", "No profile entry (effectively disabled)")):
            print(f"\n{title} ({report['counts'][status]})")
            for row in report["mods"]:
                if row["status"] != status:
                    continue
                label = row.get("name", row["id"])
                version = f" [{row['version']}]" if "version" in row else ""
                print(f"  {label}{version}")
                identity = f"ID: {row['id']} | " if label != row["id"] else ""
                if not row["managerRecord"]:
                    print(f"    {identity}Manager record missing; staging payload and hardlinks unknown")
                else:
                    print(f"    {identity}Installation: {row['installationState']} | staging: {row['stagingPayload']} "
                          f"({row['stagingFiles']} files) | recorded hardlinks: {row['recordedHardlinks']}")
    for note in report["notes"]:
        print(f"\nNote: {note}")
