"""Check distribution contents and an isolated wheel install outside the checkout."""

import json
import os
import subprocess
import sys
import tarfile
import tempfile
import venv
import zipfile
from pathlib import Path


def check(wheel, sdist):
    resources = {"resources/offline.cjs", "resources/package.json", "resources/package-lock.json",
                 "resources/node-runtime.json", "extension/index.js", "extension/core.js", "extension/info.json"}
    modules = {"ncr/cli.py", "ncr/__main__.py", "ncr/version.py",
               "ncr/core/restore.py", "ncr/setup/install.py",
               "ncr/steam/plans.py", "ncr_vortex/reconstruct.py"}
    with zipfile.ZipFile(wheel) as archive:
        names = set(archive.namelist())
        assert modules | {f"ncr_vortex/{name}" for name in resources} <= names
        assert {name for name in names if "/" not in name} == {"ncr-vortex.py"}
        assert not any(name.startswith(("tests/", "archive/", "docs/", "ncr_bridge")) or
                       name.endswith(("test-core.cjs", "README.md")) for name in names)
        payloads = {name: archive.read(f"ncr_vortex/{name}") for name in resources}
    with tarfile.open(sdist) as archive:
        members = {member.name.split("/", 1)[1]: member for member in archive.getmembers() if "/" in member.name}
        assert {name for name in members if "/" not in name and name.endswith(".py")} == {"ncr.py", "ncr-vortex.py"}
        expected = {"tests/__init__.py", "tests/test_ncr.py", "tests/test_layout.py", "tests/baseline.py",
                    "tests/vortex/test-core.cjs", "src/ncr/setup/__main__.py",
                    "ncr.cmd", "ncr-vortex.cmd", "setup.cmd", "AGENTS.md", "docs/architecture.md",
                    ".github/scripts/check_package.py", "archive/vortex-bridge-2026-12-11.zip"}
        assert expected | {f"src/{name}" for name in modules} <= members.keys()
        assert not any(name.startswith(("ncr-vortex/", "ncr_vortex/")) for name in members)
        for name, payload in payloads.items():
            assert archive.extractfile(members[f"src/ncr_vortex/{name}"]).read() == payload
    with tempfile.TemporaryDirectory(prefix="ncr-package-check-") as temporary:
        root = Path(temporary).resolve()
        environment = root / "venv"
        venv.create(environment, with_pip=True)
        python = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        subprocess.run([str(python), "-I", "-m", "pip", "install", "--no-index", "--no-deps", str(wheel)],
                       cwd=root, check=True)
        script = """
import importlib, importlib.metadata
from pathlib import Path
import ncr_vortex
from ncr import cli
from ncr.setup import install
from ncr.version import __version__
for name in ('ncr.core.files', 'ncr.core.snapshot',
             'ncr.core.mods', 'ncr.core.restore',
             'ncr.core.recovery', 'ncr.core.processes',
             'ncr.steam.plans', 'ncr.steam.depots',
             'ncr.steam.login', 'ncr.setup.path'):
    importlib.import_module(name)
assert callable(cli.main)
assert install.RESOURCES.is_dir()
assert Path(ncr_vortex.__file__).parent.joinpath('resources/offline.cjs').is_file()
entries = {entry.name: entry.value for entry in importlib.metadata.distribution('night-city-restore').entry_points}
assert entries == {'ncr': 'ncr.cli:main', 'ncr-vortex': 'ncr_vortex.cli:main',
                   'ncr-setup': 'ncr.setup.install:main'}
print(__version__)
"""
        version = subprocess.check_output([str(python), "-I", "-B", "-c", script], cwd=root, text=True).strip()
        for module in ("ncr", "ncr-vortex", "ncr.setup"):
            subprocess.run([str(python), "-I", "-B", "-m", module, "--help"], cwd=root,
                           stdout=subprocess.DEVNULL, check=True)
        for module, name in (("ncr", "ncr"), ("ncr-vortex", "ncr-vortex")):
            output = subprocess.check_output([str(python), "-I", "-B", "-m", module, "--version"], cwd=root, text=True)
            assert output.strip() == f"{name} {version}", output
            launcher = environment / (f"Scripts/{name}.exe" if os.name == "nt" else f"bin/{name}")
            subprocess.run([str(launcher), "--help"], cwd=root, stdout=subprocess.DEVNULL, check=True)
        setup = environment / ("Scripts/ncr-setup.exe" if os.name == "nt" else "bin/ncr-setup")
        subprocess.run([str(setup), "--help"], cwd=root, stdout=subprocess.DEVNULL, check=True)
        # A schema 1 inspection dispatch needs no Steam discovery or live paths.
        snapshot = root / "states/state-synthetic"
        executable = snapshot / "game/bin/x64/Cyberpunk2077.exe"
        executable.parent.mkdir(parents=True)
        executable.write_bytes(b"synthetic executable")
        (snapshot / "staging").mkdir()
        state = {"schema": 1, "id": snapshot.name, "app": "1091500", "version": None,
                 "build": "455", "branch": "public", "depots": [{"app": "1091500", "depot": "1091501", "manifest": "123"}],
                 "paths": {name: str(root / "unused" / name) for name in ("game", "staging", "settings")},
                 "files": {"game": {"bin/x64/Cyberpunk2077.exe": {"size": executable.stat().st_size, "sha256": "0" * 64}}, "staging": {}},
                 "folders": {"game": ["bin", "bin/x64"], "staging": []}, "settings": None, "links": {}}
        (snapshot / "state.json").write_text(json.dumps(state), encoding="utf-8")
        report = json.loads(subprocess.check_output([str(python), "-I", "-B", "-m", "ncr", "--store", str(snapshot.parent),
                                                   "--mods", snapshot.name, "--json"], cwd=root, text=True))
        assert report["coverage"] == "legacy-files-only"
        print("Wheel/sdist contents, resource parity, installed imports and CLI checks passed.")


if __name__ == "__main__":
    check(Path(sys.argv[1]).resolve(), Path(sys.argv[2]).resolve())
