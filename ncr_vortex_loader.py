"""Load the local ncr-vortex source package or its installed Python package."""

import importlib
import importlib.util
import sys
from pathlib import Path


def load_vortex():
    source = Path(__file__).parent / "ncr-vortex/__init__.py"
    if source.is_file():
        spec = importlib.util.spec_from_file_location("ncr_vortex", source,
                                                     submodule_search_locations=[str(source.parent)])
        package = importlib.util.module_from_spec(spec)
        sys.modules["ncr_vortex"] = package
        spec.loader.exec_module(package)
        return package
    return importlib.import_module("ncr_vortex")


_vortex = load_vortex()
capture_profile = _vortex.capture_profile
check_capture = _vortex.check_capture
main = _vortex.main
