"""Compatibility adapter for night_city_restore.version."""

import sys
from _ncr_source import load

_module = load("night_city_restore.version")

sys.modules[__name__] = _module
