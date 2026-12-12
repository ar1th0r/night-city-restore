"""Source-checkout adapter; installed imports use src/ncr_vortex directly."""

from pathlib import Path
from _ncr_source import load

load("night_city_restore")
__path__ = [str(Path(__file__).resolve().parents[1] / "src/ncr_vortex")]
from ._api import capture_profile, check_capture, main
