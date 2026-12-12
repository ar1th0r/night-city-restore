"""Run the Vortex CLI from a checkout or with python -m ncr-vortex."""

import sys
from pathlib import Path

source = Path(__file__).resolve().parent / "src"
if (source / "ncr_vortex/__init__.py").is_file():
    sys.path.insert(0, str(source))

from ncr_vortex.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
