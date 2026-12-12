# Private Windows setup

From an extracted source release or checkout, run:

```powershell
.\setup.cmd
```

Prerequisites: Windows x64, **64-bit Python 3.11–3.15** available as `python`, and network access to the official Node distribution and configured Python/npm registries. Setup checks Python but does not install it or change machine-wide settings. No administrator rights are needed. Setup is an explicitly invoked installer, not an automatic side effect of capture/reporting.

## What setup prepares

The default managed root is `%LOCALAPPDATA%\NightCityRestore\tools`, separate from `state-*` snapshots and database backups. It has a current-user-only ACL and an ownership marker. Existing unmarked target directories are refused rather than adopted or cleaned. Use `--target DIR` for another private location; avoid percent/exclamation/semicolon characters in that location.

1. Create a new unique release directory below `versions/`; previous releases remain intact.
2. Download the pinned **Node 24.24.0 LTS Windows-x64 ZIP**, verify its SHA-256 against the [reviewed runtime manifest](../src/ncr_vortex/resources/node-runtime.json), and validate all ZIP paths/types/size limits before extraction. No downloaded executable runs before verification. [Official checksums](https://nodejs.org/dist/v24.24.0/SHASUMS256.txt) were checked on 2026-12-11.
3. Use the private Node/npm to run `npm ci --ignore-scripts` against the pinned [package/lock files](../src/ncr_vortex/resources/package-lock.json), then load classic-level 3.0.0's included Windows-x64 native prebuild. No npm lifecycle scripts, compiler installation or global npm packages are used. A missing/incompatible native prebuild fails setup.
4. Test native put/get/close only in a newly generated synthetic probe database, then remove that exact probe.
5. Create a private Python virtual environment with pip and install the selected NCR source/wheel/sdist there. Build dependencies, if needed, remain isolated; no global Python package is changed. Check installed NCR version and ncr-vortex help without opening user databases.
6. Publish only a validated complete release, create `ncr.cmd`/`ncr-vortex.cmd` in the managed `bin/`, update `current.json`, and add only that bin directory to the Windows **user** PATH. Open a new PowerShell afterward.

```powershell
ncr --version
ncr-vortex --help
ncr-vortex --version
```

Wrappers select the validated private Python environment and runtime. Source checkout launchers (`.\ncr.cmd`, `.\ncr-vortex.cmd`) continue using checkout code and the available Python, with the managed runtime discovered automatically. Explicit runtime/node options remain available. No Vortex/Steam/game process is launched, no Vortex database is inspected, and Defender settings/automation/profile selection are not changed by setup. Optional `--vortex-extension` installs the packaged native-deploy extension into the selected account's default Vortex plugins while Vortex is closed; default setup leaves plugins unchanged.

## Options and updates

```powershell
.\setup.cmd --help
.\setup.cmd --target 'D:\NCR-Tools'
.\setup.cmd --no-path
.\setup.cmd --vortex-extension
.\setup.cmd --package 'D:\Downloads\night_city_restore-VERSION-py3-none-any.whl'
```

From the checkout, `setup.cmd` starts the installer under `src/ncr/setup/`, or use `python -B src/ncr/setup --help` directly. After a wheel install, use `ncr-setup --package PATH_TO_WHEEL` or `python -B -m ncr.setup --package PATH_TO_WHEEL`. An installed copy requires an explicitly selected downloaded package when no source tree is present. The old root `ncr_install.py` and PATH-only `ncr_setup.py` entry points are retired; full setup owns launcher/PATH preparation.

Re-running setup creates a new release. Failed downloads, integrity checks, dependency setup or probes leave the prior complete release/pointer and launchers intact; incomplete releases are not published and remain available for diagnosis. Later launcher/PATH publication is not one OS-wide atomic transaction. No automatic old-release deletion or source-tree cleanup is performed. A stale `.setup.lock` requires confirming that its owning process has exited before recovery. Never delete the managed tools root as a way to repair a missing snapshot/recovery journal.

The Node version/checksum and npm lockfile are explicit update contracts. Runtime operations never fetch dependencies automatically. The source distribution includes the installer and the [historical bridge ZIP](../archive/README.md); the runtime wheel excludes archived startup code. No standalone executable or bundled Python interpreter is claimed.

The optional extension can also be installed separately through `ncr-vortex install-extension`; see [native deployment](vortex-deploy.md). Existing differing extension files are preserved/refused. If the optional extension step fails, the validated private NCR release has already been published; close Vortex and retry the separate installer rather than deleting the tools root.
