"""Compatibility exports; package resolution uses normal Python imports."""

from _ncr_source import load


def load_vortex():
    return load("ncr_vortex")


_vortex = load_vortex()
capture_profile = _vortex.capture_profile
check_capture = _vortex.check_capture
main = _vortex.main
