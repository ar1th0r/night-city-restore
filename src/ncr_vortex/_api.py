"""Offline Vortex integration and development CLI."""

from .capture import capture_profile, check_capture


def main(argv=None):
    from .cli import main as run
    return run(argv)
