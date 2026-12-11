"""Install NCR and its pinned offline runtime privately, without starting user applications."""

import argparse
import hashlib
import json
import os
import platform
import shutil
import stat
import struct
import subprocess
import sys
import urllib.request
import venv
import zipfile
from pathlib import Path
from uuid import uuid4

from ncr_files import absolute, discard_tree, lock, read_json, relative, regular_file
from ncr_setup import add_user_path, notify_windows
from ncr_vortex_loader import _vortex

RESOURCES = Path(_vortex.__file__).parent / "resources"


def atomic_json(path, value):
    temporary = path.with_name(path.name + "." + uuid4().hex + ".tmp")
    try:
        with temporary.open("x", encoding="utf-8") as stream:
            json.dump(value, stream, indent=2); stream.write("\n")
            stream.flush(); os.fsync(stream.fileno())
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def prepare_root(root):
    from ncr_vortex.windows import private_directory, user_sid
    marker = root / "ncr-install-root.json"
    if root.exists():
        if not marker.is_file() or read_json(marker) != {"schema": 1, "kind": "ncr-managed-tools"}:
            raise ValueError("Setup target already exists without an NCR ownership marker; choose an empty target.")
        private_directory(root)
        return
    root.mkdir(parents=True)
    subprocess.run(["icacls", str(root), "/inheritance:r", "/grant:r", f"*{user_sid()}:(OI)(CI)F"],
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    private_directory(root)
    atomic_json(marker, {"schema": 1, "kind": "ncr-managed-tools"})


def download_node(manifest, destination):
    expected_url = f"https://nodejs.org/dist/{manifest['version']}/node-{manifest['version']}-win-x64.zip"
    if manifest.get("schema") != 1 or manifest.get("platform") != "win-x64" or manifest["url"] != expected_url:
        raise ValueError("Invalid pinned Node runtime manifest.")
    checksum = hashlib.sha256(); size = 0
    with urllib.request.urlopen(expected_url, timeout=30) as response, destination.open("xb") as stream:
        if not response.url.startswith(("https://nodejs.org/", "https://r2.nodejs.org/")):
            raise ValueError("Unexpected Node download redirect.")
        while block := response.read(1024 * 1024):
            size += len(block)
            if size > 100 * 1024 * 1024:
                raise ValueError("Node download exceeds its size limit.")
            checksum.update(block); stream.write(block)
    if checksum.hexdigest() != manifest["sha256"]:
        raise ValueError("Node archive checksum mismatch; nothing from it was executed.")


def extract_node(archive, destination, version):
    prefix = f"node-{version}-win-x64/"
    with zipfile.ZipFile(archive) as source:
        members = source.infolist()
        if len(members) > 20000 or sum(item.file_size for item in members) > 512 * 1024 * 1024:
            raise ValueError("Node archive exceeds extraction limits.")
        paths = []
        for item in members:
            if not item.filename.startswith(prefix) or stat.S_ISLNK(item.external_attr >> 16):
                raise ValueError("Unexpected Node archive member.")
            name = item.filename[len(prefix):].rstrip("/")
            if not name:
                continue
            target = absolute(destination / relative(name))
            if not target.is_relative_to(destination):
                raise ValueError("Node archive path escaped the selected runtime.")
            paths.append((item, target))
        for item, target in paths:
            if item.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with source.open(item) as incoming, target.open("xb") as outgoing:
                    shutil.copyfileobj(incoming, outgoing)


def run(command, *, environment=None, timeout=300, capture=False, cwd=None):
    return subprocess.run([str(part) for part in command], check=True, env=environment, cwd=cwd,
                          timeout=timeout, creationflags=subprocess.CREATE_NO_WINDOW,
                          stdout=subprocess.PIPE if capture else None,
                          stderr=subprocess.PIPE if capture else None, text=True)


def probe_runtime(node, runtime, release, environment):
    probe = absolute(release / ("probe-" + uuid4().hex))
    if not probe.is_relative_to(release):
        raise ValueError("Probe escaped its new installation release.")
    script = """
const path=require('node:path');
const req=require('node:module').createRequire(path.join(process.argv[2],'package.json'));
if(req('classic-level/package.json').version!=='3.0.0') throw new Error('Unsupported runtime');
const {ClassicLevel}=req('classic-level'); const db=new ClassicLevel(process.argv[1]);
(async()=>{try{await db.put('ncr-setup-probe','synthetic'); if(await db.get('ncr-setup-probe')!=='synthetic') throw new Error('Probe failed');}
finally{await db.close();}})().catch(()=>process.exitCode=1);
"""
    try:
        run([node, "-e", script, probe, runtime], environment=environment, timeout=30)
    finally:
        # This is the one newly generated synthetic probe, never user Vortex data.
        if absolute(probe).is_relative_to(absolute(release)):
            discard_tree(probe)


def install(package, root, *, register_path=True):
    root = absolute(root)
    if any(char in str(root) for char in '%!;\r\n'):
        raise ValueError("Choose a setup target without percent/exclamation/semicolon characters.")
    package = absolute(package)
    if not (package.is_dir() and (package / "pyproject.toml").is_file()
            or package.is_file() and (package.suffix == ".whl" or package.name.endswith(".tar.gz"))):
        raise ValueError("--package must select the NCR source directory, wheel or source archive.")
    prepare_root(root)
    with lock(root / ".setup.lock"):
        identifier = uuid4().hex
        release = absolute(root / "versions" / identifier)
        release.mkdir(parents=True)
        runtime = release / "runtime"; runtime.mkdir()
        manifest = read_json(RESOURCES / "node-runtime.json")
        archive = release / "node.zip"
        print(f"Preparing private NCR installation and Node {manifest['version']}...", flush=True)
        download_node(manifest, archive)
        extract_node(archive, runtime / "node", manifest["version"])
        archive.unlink()
        node = runtime / "node/node.exe"
        regular_file(node)
        environment = {key: value for key, value in os.environ.items()
                       if not key.startswith(("NODE_", "ELECTRON_", "NCR_BRIDGE_", "VORTEX_E2E"))
                       and key not in ("PYTHONPATH", "PYTHONHOME", "PIP_TARGET", "PIP_PREFIX", "PIP_USER")}
        environment["PIP_CONFIG_FILE"] = os.devnull
        environment["PATH"] = str(node.parent) + os.pathsep + environment.get("PATH", "")
        environment["NCR_VORTEX_RUNTIME"] = str(runtime)
        if run([node, "--version"], environment=environment, capture=True, timeout=20).stdout.strip() != manifest["version"]:
            raise ValueError("Downloaded Node does not match the pinned version.")
        for name in ("package.json", "package-lock.json"):
            shutil.copyfile(RESOURCES / name, runtime / name)
        # classic-level includes Windows x64 prebuilds. No dependency lifecycle scripts or compiler installation.
        npm = node.parent / "node_modules/npm/bin/npm-cli.js"
        regular_file(npm)
        run([node, npm, "ci", "--prefix", runtime, "--ignore-scripts", "--no-audit", "--no-fund"], environment=environment)
        probe_runtime(node, runtime, release, environment)
        venv.EnvBuilder(with_pip=True, symlinks=False).create(release / "venv")
        python = release / "venv/Scripts/python.exe"
        run([python, "-B", "-m", "pip", "install", "--disable-pip-version-check", "--no-input", package], environment=environment)
        for module, option in (("ncr", "--version"), ("ncr_vortex", "--help")):
            run([python, "-B", "-m", module, option], environment=environment, capture=True, timeout=30, cwd=release)
        atomic_json(release / "complete.json", {"schema": 1, "nodeVersion": manifest["version"], "nodeSha256": manifest["sha256"]})
        bin_path = root / "bin"; bin_path.mkdir(exist_ok=True)
        for name, module in (("ncr", "ncr"), ("ncr-vortex", "ncr_vortex")):
            temporary = bin_path / (name + "." + identifier + ".tmp")
            relative_release = '%~dp0..\\versions\\' + identifier
            temporary.write_text('@echo off\nsetlocal DisableDelayedExpansion\nif not defined NCR_VORTEX_RUNTIME set "NCR_VORTEX_RUNTIME=' + relative_release
                                 + '\\runtime"\n"' + relative_release + '\\venv\\Scripts\\python.exe" -B -m ' + module
                                 + ' %*\nexit /b %errorlevel%\n', encoding="ascii", newline="\r\n")
            temporary.replace(bin_path / (name + ".cmd"))
        atomic_json(root / "current.json", {"schema": 1, "release": identifier})
        if register_path and add_user_path(bin_path):
            notify_windows()
        print(f"Installed NCR and ncr-vortex in: {release}")
        print(f"Launchers: {bin_path}. Open a new PowerShell and run ncr-vortex --help.")
        return release


def main(argv=None):
    from ncr_vortex.runtime import install_root
    cli = argparse.ArgumentParser(description=__doc__)
    default_package = Path(__file__).parent if (Path(__file__).parent / "pyproject.toml").is_file() else None
    cli.add_argument("--package", type=Path, default=default_package, help="NCR source directory or downloaded wheel/sdist")
    cli.add_argument("--target", type=Path, default=install_root(), help="Private managed tools root")
    cli.add_argument("--no-path", action="store_true", help="Do not register launchers in the Windows user PATH")
    cli.add_argument("--vortex-extension", action="store_true", help="Also install the optional native-deploy extension; Vortex must be closed")
    args = cli.parse_args(argv)
    try:
        if os.name != "nt" or struct.calcsize("P") != 8 or platform.machine().lower() not in ("amd64", "x86_64"):
            raise ValueError("Setup requires Windows x64 with 64-bit Python 3.11-3.15.")
        if not (3, 11) <= sys.version_info[:2] <= (3, 15):
            raise ValueError("Use Python 3.11 through 3.15 for setup.")
        if args.package is None:
            raise ValueError("Pass --package with the downloaded NCR wheel/sdist, or run setup.cmd from the source archive.")
        release = install(args.package, args.target, register_path=not args.no_path)
        if args.vortex_extension:
            run([release / "venv/Scripts/python.exe", "-I", "-B", "-m", "ncr_vortex", "install-extension"], cwd=release)
        return 0
    except KeyboardInterrupt:
        print("NCR setup cancelled; incomplete releases remain unpublished.", file=sys.stderr); return 130
    except (OSError, ValueError, subprocess.SubprocessError, zipfile.BadZipFile) as error:
        print(f"NCR setup failed: {error}. Preserve existing complete releases; setup can be retried.", file=sys.stderr); return 1


if __name__ == "__main__":
    sys.exit(main())
