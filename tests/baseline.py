"""Small synthetic refactor baseline; run from the repository root, no clients."""

import io
import json
import sys
import time
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
try:
    from tests import test_ncr as fixtures
except ImportError:
    # Allow replaying this harness against the original flat-layout revision.
    import test_ncr as fixtures
import ncr
import ncr_files
import ncr_restore
import ncr_snapshot


def workload(changed):
    fixture = fixtures.NightCityRestoreTests()
    rows = []
    try:
        fixture.setUp()
        for index in range(32):
            fixture.write(fixture.game / f"synthetic/{index:02}.bin", bytes([index]) * 262144)
        options = ["--game", str(fixture.game), "--steam", str(fixture.steam),
                   "--staging", str(fixture.stage), "--settings", str(fixture.settings),
                   "--store", str(fixture.store)]

        def measure(phase, action):
            counts = {"digest_bytes": 0, "copy_bytes": 0, "tree_calls": 0, "scan_calls": 0}

            def counted(name, function):
                def call(*args, **kwargs):
                    if name == "digest":
                        counts["digest_bytes"] += Path(args[0]).stat().st_size
                    elif name == "copy_checked":
                        counts["copy_bytes"] += args[2]
                    else:
                        counts[name + "_calls"] += 1
                    return function(*args, **kwargs)
                return call

            with ExitStack() as stack:
                for module in (ncr, ncr_files, ncr_restore, ncr_snapshot):
                    for name in ("digest", "copy_checked", "tree", "scan"):
                        if hasattr(module, name):
                            stack.enter_context(patch.object(module, name, counted(name, getattr(module, name))))
                start = time.perf_counter()
                action()
                rows.append({"phase": phase, "seconds": round(time.perf_counter() - start, 4), **counts})

        def command(*args):
            output = io.StringIO()
            with redirect_stdout(output), redirect_stderr(output):
                result = ncr.main([*options, *args])
            if result:
                raise RuntimeError(output.getvalue())

        measure("save", lambda: command("--safe"))
        state = fixture.snapshot().name
        for index in range(changed):
            fixture.write(fixture.game / f"synthetic/{index:02}.bin", b"x" * 262144)
        measure("preview", lambda: command("--apply", state, "--dry-run"))
        # Original recording is timed inside apply, with no second execution.
        original_scan = ncr_restore.scan
        original_check = ncr_restore.check_stable
        recording_start = None
        recorded = False
        def scan(*args, **kwargs):
            nonlocal recording_start
            if recording_start is None:
                recording_start = time.perf_counter()
            return original_scan(*args, **kwargs)
        def check(*args, **kwargs):
            nonlocal recorded
            result = original_check(*args, **kwargs)
            if not recorded:
                rows.append({"phase": "original-recording", "seconds": round(time.perf_counter() - recording_start, 4)})
                recorded = True
            return result
        with patch.object(ncr_restore, "scan", scan), patch.object(ncr_restore, "check_stable", check):
            measure("apply", lambda: command("--apply", state))
        restore = next(fixture.store.glob("restore-*"))
        measure("undo", lambda: command("--undo", restore.name, "--yes"))
        return {"changed_files": changed, "payload_bytes": 8388608, "phases": rows}
    finally:
        fixture.doCleanups()


if __name__ == "__main__":
    print(json.dumps([workload(changed) for changed in (0, 1, 24)], indent=2))
