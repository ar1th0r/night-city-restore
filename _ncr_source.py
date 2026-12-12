"""Bounded checkout bootstrap for documented source launchers."""

import importlib
import sys
from pathlib import Path


def load(module):
    root = Path(__file__).resolve().parent
    source = root / "src"
    if (root / "pyproject.toml").is_file() and (source / "night_city_restore/__init__.py").is_file():
        path = str(source)
        if path not in sys.path:
            sys.path.insert(0, path)
    return importlib.import_module(module)
