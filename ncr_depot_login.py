"""Compatibility adapter for night_city_restore.steam.login."""

import sys
from _ncr_source import load

_module = load("night_city_restore.steam.login")

sys.modules[__name__] = _module
