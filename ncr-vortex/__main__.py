"""Compatibility launcher for python ncr-vortex."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from ncr_vortex import main

raise SystemExit(main())
