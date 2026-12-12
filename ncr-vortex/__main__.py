"""Support installed module execution and the source ncr-vortex launcher."""

import sys
from pathlib import Path

if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from ncr_vortex_loader import main
else:
    from .cli import main

raise SystemExit(main())
