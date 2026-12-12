"""Compatibility adapter for night_city_restore.cli."""

import sys
from _ncr_source import load

_module = load("night_city_restore.cli")

if __name__ == "__main__":
    raise SystemExit(_module.main())

sys.modules[__name__] = _module
