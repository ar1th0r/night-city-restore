"""NCR snapshot capture from the closed Vortex database."""

import getpass
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from night_city_restore.core.files import absolute, disjoint
from night_city_restore.core.mods import validate_capture


def source_roots(provider, view):
    substitutions = {"userdata": str(provider.data), "game": "cyberpunk2077", "username": getpass.getuser()}
    pattern = view["stagingPattern"] or "{USERDATA}/{GAME}/mods"
    def expand(match):
        if match[1].casefold() not in substitutions:
            raise ValueError("Unsupported Vortex staging-path template.")
        return substitutions[match[1].casefold()]
    expanded = Path(re.sub(r"\{([^{}]+)\}", expand, pattern))
    if "{" in str(expanded) or "}" in str(expanded):
        raise ValueError("Unsupported Vortex staging-path template.")
    staged = absolute(expanded if expanded.is_absolute() else provider.data / expanded)
    if not isinstance(view["gamePath"], str) or not Path(view["gamePath"]).is_absolute():
        raise ValueError("Persisted Vortex game path is not absolute.")
    return absolute(Path(view["gamePath"])), staged


def capture_profile(executable, profile, game, staging, store, *, resources, data=None, runtime=None, node=None):
    from .database import Offline, lease, inventory
    provider = Offline(data=data, runtime=runtime, node=node, executable=executable)
    disjoint(provider.database, game, staging, store)
    resources.enter_context(lease(provider.database))
    print("reading Vortex profile metadata from a verified database copy; Vortex remains closed.", file=sys.stderr, flush=True)
    with provider.copied() as (copied, records, source_digest):
        view = provider.run("capture", copied)
    if inventory(provider.database) != records:
        raise ValueError("Vortex database changed during capture.")
    selected = profile or view["activeProfileId"]
    matches = [p for p in view["profiles"] if p["id"] == selected]
    if len(matches) != 1:
        raise ValueError("Select an existing Cyberpunk profile with --vortex-profile ID; no active target profile was found.")
    active = view["activeProfileId"]
    if view["nextProfileId"] is not None and view["nextProfileId"] != active:
        raise ValueError("A persisted Vortex profile transition is pending.")
    selected = matches[0]
    if source_roots(provider, view) != (game, staging):
        raise ValueError("Persisted Vortex game/staging paths do not match the selected NCR paths.")
    if any(row.get("installationState") == "installing" for row in selected["mods"]):
        raise ValueError("Vortex has an incomplete mod installation.")
    mods = [{**row, **({"registration": view["registrations"][row["id"]]} if row["managerRecord"] else {})}
            for row in selected["mods"]]
    observation = {"formatVersion": 3, "selection": "explicit" if profile else "active",
                   "handoff": {"method": "closed-db-copy-v1", "databaseSha256": source_digest},
                   "sourceProof": {"database": provider.database, "records": records},
                   "view": {"vortexVersion": "2.12.0", "exporterVersion": "0.5.0-offline",
                            "observedAt": datetime.now(timezone.utc).isoformat(),
                            "payload": {"profile": {key: selected[key] for key in ("id", "name", "active")},
                                        "mods": mods, "needToDeploy": view["needToDeploy"]}}}
    validate_capture(observation)
    return observation


def check_capture(capture):
    """The original LOCK read lease is still held by save's ExitStack here."""
    proof = capture.get("sourceProof")
    if proof:
        from .database import closed, inventory
        closed()
        if inventory(proof["database"]) != proof["records"]:
            raise ValueError("Vortex metadata changed before snapshot publication.")
