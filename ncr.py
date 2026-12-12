"""Run NCR from a checkout or with python -m ncr."""

import sys
from pathlib import Path

source = Path(__file__).resolve().parent / "src"
if (source / "ncr/__init__.py").is_file():
    sys.path.insert(0, str(source))
    # Expose the source package if this checkout launcher is imported as ncr.
    if __name__ == "ncr":
        __path__ = [str(source / "ncr")]
        __package__ = "ncr"
        if __spec__ is not None:
            __spec__.submodule_search_locations = __path__

if __name__ == "__main__":
    from ncr.cli import main
    raise SystemExit(main())
