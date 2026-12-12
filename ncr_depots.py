"""Compatibility adapter for night_city_restore.steam.depots."""

import sys
from _ncr_source import load

_module = load("night_city_restore.steam.depots")

sys.modules[__name__] = _module
