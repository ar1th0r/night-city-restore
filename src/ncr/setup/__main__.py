"""Run private setup from its source directory or as an installed module."""

import sys

if not __package__:
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ncr.setup.install import main

raise SystemExit(main())
