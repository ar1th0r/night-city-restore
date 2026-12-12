"""Compatibility adapter for night_city_restore.core.processes."""

import sys
from _ncr_source import load

_module = load("night_city_restore.core.processes")

sys.modules[__name__] = _module
