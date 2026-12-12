"""Compatibility adapter for night_city_restore.setup.install."""

import sys
from _ncr_source import load

_module = load("night_city_restore.setup.install")

if __name__ == "__main__":
    raise SystemExit(_module.main())

sys.modules[__name__] = _module
