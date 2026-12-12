"""Compatibility adapter for night_city_restore.steam.plans."""

import sys
from _ncr_source import load

_module = load("night_city_restore.steam.plans")

sys.modules[__name__] = _module
