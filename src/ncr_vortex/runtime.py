"""Locate a private setup runtime, with explicit overrides and legacy runtime fallback."""

import os
import re
from pathlib import Path

from night_city_restore.core.files import absolute, read_json


def install_root():
    local = Path(os.environ.get("LOCALAPPDATA", str(Path.home() / "AppData/Local")))
    return absolute(local / "NightCityRestore/tools")


def default_runtime():
    if os.environ.get("NCR_VORTEX_RUNTIME"):
        return Path(os.environ["NCR_VORTEX_RUNTIME"])
    root = install_root()
    current = root / "current.json"
    if current.is_file():
        record = read_json(current)
        if record.get("schema") != 1 or not re.fullmatch(r"[a-f0-9]{32}", str(record.get("release"))):
            raise ValueError("Invalid managed NCR installation pointer; rerun setup.")
        release = absolute(root / "versions" / record["release"])
        if not (release / "complete.json").is_file():
            raise ValueError("Incomplete managed NCR runtime; rerun setup.")
        return release / "runtime"
    return Path.home() / "VortexReader"


def default_node(runtime):
    managed = runtime / "node/node.exe"
    return managed if managed.is_file() else None
