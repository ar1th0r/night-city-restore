"""Versioned profile metadata, independent of Vortex transport and native storage."""

import hashlib
import json
import re
from bisect import bisect_left
from datetime import datetime

from night_city_restore.core.files import read_json, regular_file, relative

MAX_METADATA = 1024 * 1024
COMPONENT = "mods.json"
REGISTRATION_ATTRIBUTES = frozenset((
    "name", "modName", "version", "modVersion", "author", "source", "fileName", "fileSize", "fileMD5",
    "logicalFileName", "additionalLogicalFileNames", "customFileName", "downloadGame", "game", "fileType",
    "modId", "fileId", "category", "installTime", "installedAsDependency", "referenceTag", "referenceTags",
    "installerChoices", "patches", "fileList", "scriptExtender", "is4GBPatcher", "isPrimary", "modSize",
))
REFERENCE_FIELDS = frozenset(("id", "idHint", "md5Hint", "tag", "repo", "fileMD5", "fileExpression",
                              "logicalFileName", "versionMatch", "gameId"))


def native_id(value):
    text(value)
    if "###" in value or value in ("__proto__", "prototype", "constructor"):
        raise ValueError("Invalid native mod identity.")


def bounded_json(value, depth=0):
    """Validate captured installer data without allowing arbitrary executable values."""
    if depth > 16:
        raise ValueError("Registration metadata is too deeply nested.")
    if value is None or type(value) is bool:
        return
    if type(value) in (int, float):
        if not -2**53 < value < 2**53:
            raise ValueError("Invalid registration number.")
    elif isinstance(value, str):
        if len(value) > 4096 or any(ord(c) < 32 for c in value):
            raise ValueError("Invalid registration text.")
    elif isinstance(value, (dict, list)):
        if len(value) > 10000:
            raise ValueError("Registration metadata is too large.")
        if isinstance(value, dict):
            for key in value:
                native_id(key)
                if key.casefold() in ("secret", "token", "password", "apikey", "authorization"):
                    raise ValueError("Sensitive fields are not captured as registration metadata.")
        for item in value.values() if isinstance(value, dict) else value:
            bounded_json(item, depth + 1)
    else:
        raise ValueError("Invalid registration value.")


def validate_registration(value, row):
    exact(value, ("id", "state", "type", "installationPath", "attributes", "rules",
                  "fileOverrides", "enabledINITweaks"))
    native_id(value["id"])
    if (value["id"] != row["id"] or value["state"] != row["installationState"]
            or value["installationPath"] != row["installationPath"]):
        raise ValueError("Registration differs from its captured mod identity.")
    if not isinstance(value["type"], str) or len(value["type"]) > 256 or any(ord(c) < 32 for c in value["type"]):
        raise ValueError("Invalid captured mod type.")
    attrs = value["attributes"]
    if not isinstance(attrs, dict) or attrs.keys() - REGISTRATION_ATTRIBUTES:
        raise ValueError("Unsupported captured mod attributes.")
    if "referenceTag" in attrs:
        native_id(attrs["referenceTag"])
    if "referenceTags" in attrs:
        if not isinstance(attrs["referenceTags"], list):
            raise ValueError("Invalid captured reference tags.")
        for tag in attrs["referenceTags"]:
            native_id(tag)
    for key in ("name", "version"):
        declared = attrs.get(key)
        if key == "name" and declared is None:
            declared = attrs.get("modName")
        if key in row and declared != row[key]:
            raise ValueError("Registration declarations differ from the captured mod row.")
    for key in ("fileOverrides", "enabledINITweaks"):
        if not isinstance(value[key], list):
            raise ValueError("Invalid captured mod file list.")
        for path in value[key]:
            relative(path)
    if not isinstance(value["rules"], list):
        raise ValueError("Invalid captured mod rules.")
    for rule in value["rules"]:
        exact(rule, ("type", "reference"), ("ignored", "installerChoices", "fileList", "patches", "phase"))
        if rule["type"] not in ("before", "after", "conflicts", "requires", "recommends"):
            raise ValueError("Unsupported captured mod rule.")
        ref = rule["reference"]
        if not isinstance(ref, dict) or not ref or ref.keys() - REFERENCE_FIELDS:
            raise ValueError("Unsupported captured mod reference.")
        for key in ("id", "idHint", "tag"):
            if key in ref:
                native_id(ref[key])
        if "repo" in ref:
            exact(ref["repo"], ("repository",), ("campaign", "gameId", "modId", "fileId"))
            for item in ref["repo"].values():
                text(item)
        if "ignored" in rule and type(rule["ignored"]) is not bool:
            raise ValueError("Invalid ignored rule flag.")
    bounded_json(value)
    return value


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
    if type(value["formatVersion"]) is not int or value["formatVersion"] not in (1, 2, 3):
        raise ValueError("Unsupported profile metadata version.")
    source = value["source"]
    exact(source, ("vortexVersion", "exporterVersion", "observedAt"))
    for item in source.values():
        text(item)
    exporter = {1: "0.3.0", 2: "0.4.0-offline", 3: "0.5.0-offline"}[value["formatVersion"]]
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
              ("installationState", "installationPath", "name", "version")
              + (("registration",) if value["formatVersion"] == 3 else ()))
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
            if value["formatVersion"] == 3:
                validate_registration(row.get("registration"), row)
        elif set(row) != {"id", "managerRecord", "entryPresent", "enabled"}:
            raise ValueError("Profile-only reference has manager fields.")
    if len(encoded(value)) > MAX_METADATA:
        raise ValueError("Profile metadata exceeds its size limit.")
    return value


def _metadata(capture, file_binding):
    view = capture["view"]
    payload = view["payload"]
    return validate({
        "formatVersion": capture.get("formatVersion", 2 if "handoff" in capture else 1),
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
    from night_city_restore.core.snapshot import validate_record, verify_file

    exact(state.get("components"), ("mods",))
    record = state["components"]["mods"]
    exact(record, ("path", "formatVersion", "size", "sha256"))
    if record["path"] != COMPONENT or type(record["formatVersion"]) is not int or record["formatVersion"] not in (1, 2, 3):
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
    from night_city_restore.core.snapshot import read_snapshot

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
        report["mods"].append({**{k: v for k, v in row.items() if k != "registration"},
                               "status": status, "effectiveEnabled": row["enabled"] is True,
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
