"""Synthetic test package, discoverable on all supported Python versions."""

import sys
from pathlib import Path

# Keep checkout tests independent of editable/global installations.
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
