# Night City Restore

Night City Restore (NCR) preserves and restores Cyberpunk 2077 game files, including mods in the game and Vortex staging folders, plus `UserSettings.json` when present. NCR automatically detects your Steam installation, game version, build ID, and installed depots. Savegames and Vortex's profile database need separate backups; see [compatibility and scope](docs/compatibility.md).

## Requirements

- Windows with Python 3.11 through 3.15 available as `python`.
- Cyberpunk 2077 installed through the Steam desktop client.
- A dedicated Vortex staging folder for Cyberpunk 2077. For a manually modded or vanilla game, create an empty folder and pass it with `--staging`.
- Enough free space for a full copy of the game and staging folders (roughly 100 GiB for a modded installation).

## Use cases

Steam lets you switch between available game branches. An NCR snapshot also preserves the files from a working modded setup.

With enough storage, you can maintain multiple independent setups and switch between them whenever needed.

| Snapshot | Purpose |
| --- | --- |
| Stable Edition | Your current playthrough with a known-good mod configuration. |
| Experimental Edition | Test new patches and mods without risking your stable setup. |
| Vanilla Edition | A clean installation for troubleshooting and comparison. |
| Legacy Edition | Preserve older game versions and their compatible mods. |

> [!TIP]
> A new game update doesn't have to end your current playthrough. Mod authors often need time to adapt their mods to new Cyberpunk 2077 patches. Keep a snapshot of your working installation and continue playing your existing setup until your mods are compatible with the new version.

Think of each snapshot as your own edition of Cyberpunk 2077. Switch between different game versions and mod configurations without having to rebuild your installation or resolve compatibility issues.

Every snapshot can be verified for file integrity and restored whenever needed. If a restore does not work as expected, you can return to your previous setup using the generated Undo ID.

## Installation

Download/extract the source release, then run in PowerShell:

```powershell
.\setup.cmd
```

Setup uses the available 64-bit Python 3.11–3.15 to prepare a private Python environment, checksum-verified Node LTS and pinned classic-level. It installs no global packages, requires no administrator rights, starts no user applications by default and prepares both commands. Optional `--vortex-extension` installs the deploy extension while Vortex is closed. Open a new PowerShell afterward:

```powershell
ncr --version
ncr-vortex --help
```

[Setup details and options](docs/setup.md) cover custom/private targets, offline-runtime trust and direct wheel installation. Python remains a prerequisite; setup does not install Python itself. First setup needs network access. From a checkout, the two commands run current source code without installing NCR first:

```powershell
.\ncr.cmd --help
.\ncr-vortex.cmd --help
python -m ncr --help
python -m ncr-vortex --help
```

The `.cmd` files are convenient Windows launchers; PowerShell requires the `.\` prefix for files in the current directory. They forward options and exit codes without changing the working directory. `setup.cmd` starts the full private installer directly from `src/ncr/setup/`; no extra setup Python files are needed in the root. Both CLIs can reuse the prepared runtime. The public Vortex CLI/module name is `ncr-vortex`; its internal Python import package is `ncr_vortex`.

## Create Snapshot

> [!IMPORTANT]
> **Create your first snapshot while the game and your mods are working properly.** It keeps a copy of that exact setup in one place, so you can restore it anytime if a Steam update or mod change breaks the game.

> [!NOTE]
> If a Steam update has already broken your modded setup, check whether Steam offers the last version that worked for you. You can also build a snapshot using an older game version.
> [Switch Game Versions in Steam](#switch-game-versions-in-steam) - [Create Snapshot of Older Builds](#create-snapshot-of-older-builds)

Close Cyberpunk 2077, REDlauncher, Steam, and Vortex before creating or restoring a snapshot.

```powershell
ncr --plan
ncr --safe --store 'D:\NightCityRestore'
```

- `--plan` shows the patch from the game executable, the Steam build ID, and the exact installed depot manifests.
- `--safe` copies the game and staging folders, including mods and configuration files, and saves `UserSettings.json` when present.

Verify your snapshot before using it. Replace the example state name with the one printed by `--safe`. Use the same `--store` path you used to create it.

```powershell
ncr --verify state-2.5-20261208T180000Z-a1b2c3d4 --store 'D:\NightCityRestore'
```

- `--verify` reads the saved game files, Vortex staging files, and `UserSettings.json` if present.

### Capture Vortex profile metadata

Optional `--safe --sync-vortex` saves a Cyberpunk profile, manager mod IDs and raw enabled/disabled flags from Vortex's **closed, persistent database**. NCR never starts Vortex for capture. No companion extension is required. Existing schema 1 states and earlier metadata remain readable; new offline metadata requires this updated reader.

The optional feature requires Windows, Vortex 2.12.0, Node.js and `classic-level@3.0.0`. Ordinary NCR operations do not require Node. [Private setup](docs/setup.md) prepares those dependencies. An existing `%USERPROFILE%\VortexReader` runtime remains a fallback when no managed setup is present; runtime operations never install dependencies automatically. Select another runtime with `--vortex-runtime DIR` or `NCR_VORTEX_RUNTIME`.

Close Steam, Vortex and the game, then run:

```powershell
python -B -m ncr --safe --sync-vortex
# Optional selectors; the executable is inspected for its version, never started.
python -B -m ncr --safe --sync-vortex --vortex-profile PROFILE_ID --vortex-runtime 'D:\NCR-Runtime'
```

The CLI reports `reading Vortex profile metadata from a verified database copy; Vortex remains closed.` It holds a read lease on the existing database LOCK file through capture, checks original bytes/fingerprints, reads only a protected copy, and rejects source drift. Default user data is `%APPDATA%\Vortex`; use `--vortex-data DIR` for a different root. `--vortex-node EXE` selects Node. The normal NCR process/recovery guards still apply.

`--verify` includes the required `mods.json`. Flags are historical intent, separate from deployment and successful loading. A missing raw entry stays distinguishable from explicit false. Historical `--game-version`/`--depots` combinations for profile capture remain unavailable.

### Restore with a new Vortex profile, without deployment

With Steam, Vortex and the game closed, a state captured with profile metadata can also create a **new profile named after the state** and select it offline. If that name already exists, NCR uses the first free suffix `-0`, `-1`, etc., ignoring case within Cyberpunk profiles. Existing profiles are preserved:

```powershell
ncr --apply STATE --sync-vortex --dry-run
ncr --apply STATE --sync-vortex
```

New format 3 captures can reconstruct fully captured installed packages after removal, update or local edits. NCR creates separate package instances from saved bytes when needed, keeping current versions and existing profiles intact. Additional current library instances remain installed without being enabled in the new profile. Saved true/false/absent flags keep their meaning, with reconstructed IDs mapped consistently. Older metadata formats 1/2 still require matching live packages because they lack historical registration data; old states remain readable. Ordinary file-only apply keeps its existing behavior. Collections, download archives and arbitrary extension hooks are outside reconstruction support.

The command records pre-apply files and a private native database backup, prepares reconstructed packages/game/settings, then registers needed instances and creates/selects the new profile in one checked database batch. Vortex stays closed; no deploy is requested. Keep the printed Undo ID and original path overrides. Confirmed central undo returns the recorded scope to the state immediately before apply, including the newer mod version or the original absence of a reconstructed package, and preserves later scoped changes first. `--vortex-backups DIR` selects shared Vortex coordination; repeat that override for undo. Native backup payloads for new points are inside their central restore folder.

A later Vortex start may deploy under its normal automation settings. Opening it is a separate action; first-start/profile visibility still needs manual qualification. Combined `ncr --apply --sync-vortex --deploy` is unavailable. See the [managed apply contract](docs/vortex-apply-plan.md) and [isolated test checklist](TESTS.md#managed-offline-apply-qualification).

### Inspect saved snapshot mods

Use the state name printed by capture, with the same store. Steam, Vortex, Node and the original installation are not needed for this read-only view:

```powershell
python -B -m ncr --mods state-2.5-20261208T180000Z-a1b2c3d4 --store 'D:\NightCityRestore'
python -B -m ncr --mods state-2.5-20261208T180000Z-a1b2c3d4 --store 'D:\NightCityRestore' --json
```

The view shows the saved profile and groups activated, explicitly deactivated and absent profile entries separately. It also shows names/versions, manager IDs, captured staging-file counts and recorded deployment hardlinks. Missing manager records and missing/empty staging payloads remain visible. These are captured facts, not a check that mods load successfully.

Older states remain readable. If no profile metadata was captured, the view explicitly reports unknown profile/activation information; it does not invent flags from staging folders or today's Vortex profile. `--mods` requires a state name and accepts only `--store` and `--json`. It verifies metadata integrity and snapshot structure; use `--verify` for full payload hashes. The [CLI contract](docs/cli.md#saved-mod-report) defines the JSON format and coverage labels.

### Standalone Vortex CLI

`ncr-vortex` is a separate offline database CLI for inspection and controlled tests. Start with `list-profiles` and the read-only mod lists. The [complete command reference and test order](docs/vortex-cli.md) describes all commands/options, atomic status changes, backups, full-database restore and optional native deployment. From a checkout use `.\ncr-vortex.cmd`.

Many users enable autodeploy: a later Vortex start/profile selection can immediately deploy files. Treat that as a separate deployment-capable action, not a passive UI check. Managed snapshot/profile integration currently supports the offline slice above. Explicit standalone deployment is available through the optional deploy extension; basic standalone/Autoloot live qualification and one [format 3 reconstruction/deploy/undo trial](TESTS.md#format-3-reconstruction-live-checkpoint-2026-12-12) have passed; broader qualification remains open. The abandoned startup implementation is preserved in the [archive](archive/README.md), outside active runtime.


To request Vortex's native whole-profile deployment without clicking its menu, first close Vortex and run `.\ncr-vortex.cmd install-extension`. Then use `ncr-vortex deploy PROFILE_ID` or add `--deploy` to an offline `enable`, `disable` or `set-mods` command. Vortex opens if needed and remains open; a different active profile fails rather than being switched implicitly. The [deployment contract](docs/vortex-deploy.md) describes completion checks and recovery; offline capture still never opens Vortex.

## Restore Snapshot

Close Cyberpunk 2077, REDlauncher, Steam, and Vortex. Use your actual snapshot name and store path.

```powershell
ncr --apply state-2.5-20261208T180000Z-a1b2c3d4 --store 'D:\NightCityRestore' --sync-steam --dry-run
ncr --apply state-2.5-20261208T180000Z-a1b2c3d4 --store 'D:\NightCityRestore' --sync-steam
```

- `--dry-run` previews the file changes, how much data NCR needs to copy, and which Steam branch and build it will record. It leaves the game, staging, settings, and Steam manifest untouched.
- `--apply` restores the saved game and settings. It copies only missing or changed files and reconnects Vortex mods as needed. Mods that were only in staging stay there. Leftover mod files that were in the game folder come back too. **Deploy Mods** in Vortex uses your current profile and can change the restored files.
- `--sync-steam` records the restored branch in Steam. It needs a writable Steam manifest, an idle Steam install, and a snapshot whose depot files match a branch in Steam's local cache. Pass `--manifests` if NCR cannot find the exact binary depot manifests. If the branch is unavailable or your mods replace Steam files, omit this flag.

> [!NOTE]
> If the game or your mods don't work as expected after a restore, use the **Undo ID** to go back to your previous setup. NCR keeps the files it replaces or removes, including the previous Steam record if you used `--sync-steam`. [Undo Restore](#undo-restore)

For a separate copy of the game files, use a new directory.

```powershell
ncr --apply state-2.5-20261208T180000Z-a1b2c3d4 --store 'D:\NightCityRestore' --output-game 'D:\NightCityRestore-TestGame'
```

Files in the standalone copy are independent of Vortex staging. A game launched from this copy can still use your regular saves and settings.

## Switch Game Versions in Steam

If Steam offers the version your mods worked with, a branch switch may be enough. In your Steam Library, right-click **Cyberpunk 2077**, open **Properties - Game Versions and Betas**, and select the older version. Let Steam finish installing that build. [Steam branch documentation](https://partner.steamgames.com/doc/store/application/branches)

Mods that add their own files usually stay in the game folder, and Vortex keeps its installed mods in a separate staging folder. Steam can replace files at paths it manages, including files a mod has replaced. After the switch, check that your mods support the selected patch and redeploy or reinstall any affected mods. [How Steam updates game files](https://partner.steamgames.com/doc/sdk/uploading)

After switching the branch and downloading the missing data, check if everything works properly. Use NCR to create a snapshot in order to apply it later if something breaks again. [Create Snapshot](#create-snapshot)

## Create Snapshot of Older Builds

You can also create a snapshot of a different game version. Use this workflow to save a specific build that Steam omits from the branch menu, or to prepare a rollback snapshot while keeping your current installation in place.

> [!IMPORTANT]
> **A historical snapshot pairs the older game build with your current mods, Vortex deployment, and settings.** Check that your mods support the target patch. To roll back to an older set of mod versions, use a snapshot that captured those versions.

```powershell
ncr --branches
ncr --plan --game-version 2.13
ncr --safe --game-version 2.13 --store 'D:\NightCityRestore' --downloader 'D:\Tools\DepotDownloader\DepotDownloader.exe'
```

`--game-version` accepts an installed patch, an available Steam branch name, a patch label from that branch, or a Steam build ID. For example, `2.13`, `2_13_old`, and `15646965` select the same branch when it is listed in your cache. NCR resolves the target manifests for the base game, installed languages, and installed DLC. A branch that predates an expansion can omit that expansion when Steam metadata establishes the release order. `--plan` shows any omitted depots. For a completed snapshot, NCR records the version reported by the assembled executable when available. [Steam branch metadata](https://steamdb.info/app/1091500/depots/)

For a manually edited file that Steam owns, add `--keep-file 'r6/config/example.ini'`. The historical build uses the target executable and omits the standard generated REDscript and REDmod caches so they can be regenerated.

### Download through DepotDownloader or Steam

- **DepotDownloader.** Install `DepotDownloader.exe` and add it to the PATH or pass `--downloader`. NCR reuses matching files and verifies matching chunks inside changed files, including chunks that moved within an archive. It stages those chunks in the download cache so DepotDownloader can fetch the missing chunks. NCR shows an estimated download size before fetching game data and checks the finished files against the target manifests. DepotDownloader can also fetch any missing manifests. [SteamPipe patching](https://partner.steamgames.com/doc/sdk/uploading) - [DepotDownloader releases](https://github.com/SteamRE/DepotDownloader/releases)
- **Steam console.** Run `--plan --game-version <patch-or-branch>`, open `steam://open/console`, and run the printed `download_depot` commands. Once Steam reports completion, close Steam and run `--safe` with the same version. NCR checks `steamapps\content\app_<APP>\depot_<DEPOT>` under the Steam client and game library. Use `--content` for a different content directory or `--manifests` for a folder containing the exact binary depot manifests.

Scan the QR code with the Steam Mobile App using an account that owns the required content. The code refreshes in place in an interactive Windows terminal. NCR waits for approval, retries temporary connection failures, and accepts `Ctrl+C` to cancel. NCR reuses the sign-in for remaining depots through DepotDownloader's account store. If Steam rejects the session, approve a new QR code.

Steam downloads the base game, languages, and DLC in separate depots. NCR shows which depot it is downloading. After the last download, it builds the snapshot and returns to PowerShell with a `Snapshot saved:` path.

## Advanced Usage

### Pin a Steam build

```powershell
ncr --plan --game-version 2.13 --json | Set-Content -Encoding utf8 .\depots-2.13.json
ncr --safe --depots .\depots-2.13.json --store 'D:\NightCityRestore'
```

The JSON saves exact depot and manifest IDs for later. For a build outside Steam's branch list, use a saved plan, a snapshot's `state.json`, or a plan made with IDs from SteamDB. Enter `app`, `depot`, and `manifest` as JSON strings in each entry under `depots`. Include the base game and any languages, REDmod, and DLC you need. Steam must still serve those manifests to your account. [SteamDB depot history](https://steamdb.info/depot/1091501/manifests/)

### Local paths and storage

| Data | Default | Override |
| --- | --- | --- |
| Steam client | Current user's Steam registry entry or the standard Steam path | `--steam` |
| Game | Detected from Steam libraries | `--game` |
| Vortex staging | `%APPDATA%\Vortex\cyberpunk2077\mods` | `--staging` |
| Game settings | `%LOCALAPPDATA%\CD Projekt Red\Cyberpunk 2077\UserSettings.json` | `--settings` |
| Snapshots | `%LOCALAPPDATA%\NightCityRestore` | `--store` |

Use the same store for backup, verify, apply, and undo. It holds `state-*` snapshots, cached downloads and central `restore-ID/` points. A new point groups its journal, complete pre-apply inventory, protected reused contents, additional originals and managed DB backup. Identical contents are retained without another full copy; additional originals are complete files. Same-volume storage is recommended; cross-volume storage uses verified copies. Live restore also needs access for small target-local pointers and temporary incoming activation files; no large durable before-images are retained there. See the [restore contract](docs/restore.md).

### Launch without Steam Running

Exit Steam, REDlauncher, and Vortex, then run `ncr --safe-start` to launch the game directly. Pass your custom `--store` and use `--game` for a test copy. A test copy can still use your regular saves and settings. Steam can update the game when reopened.

As an optional workaround, make `steamapps\appmanifest_1091500.acf` read-only with Steam closed. Clear the attribute before updating, verifying through Steam, or using `--sync-steam`. For offline launches through Steam, use **Offline Mode**. [Cyberpunk downgrade guide](https://wiki.redmodding.org/cyberpunk-2077-modding/for-mod-users/users-modding-cyberpunk-2077/users-downgrading-preventing-auto-updates) - [Steam Offline Mode](https://help.steampowered.com/en/faqs/view/0E18-319B-E34B-B2C8)

### Undo Restore

Close the game, Steam, and Vortex. Use the Undo ID printed by `--apply` and undo the newest restore first.

```powershell
ncr --undo restore-20261208T180000Z-a1b2c3d4 --store 'D:\NightCityRestore'
```

For new central points, first preview:

```powershell
ncr --undo RESTORE_ID --dry-run
ncr --undo RESTORE_ID
```

Undo names the pre-apply timestamp, captured roots and later changes, then asks `[y/N]`. Later installed mods, flags and edited files in that scope will be overwritten/removed. To keep the current setup as a reusable snapshot, cancel and use `--safe` (with `--sync-vortex` for profile metadata) first. `--yes` explicitly confirms for noninteractive use. Before each recovery attempt NCR also preserves current scoped data under the central point; this is recovery storage, not a normal snapshot. Savegames/downloads outside captured roots are not reverted. File-only applies have no Vortex DB recovery.

Keep `STORE/RESTORE_ID/` intact. The journal lives at `STORE/RESTORE_ID/RESTORE_ID.json`; small adjacent target pointers locate interrupted operations from other stores. An interrupted `installing`/`undoing` operation resumes with the same ID and original overrides. Running clients, missing/corrupt originals, invalid paths or newer restores remain blocking errors. No Vortex startup/deploy is part of undo.

Existing flat journals and their target-local `before/` workspaces retain the older undo behavior and are not upgraded retroactively. They do not gain recovery for arbitrary later edits. Never manually move those artifacts or use a whole-DB restore to bypass a pending compound operation. Inspect stale lock ownership before removing a stopped owner's lock. Retain recovery data while undo is needed; do not delete references or payloads to force checks to pass.

## Limits and troubleshooting

- **Storage.** A snapshot needs room for the combined game and staging trees, including separate copies of deployed hardlink pairs. A live restore needs space for protected originals in the store and changed incoming files on target volumes. Verified identical saved contents can be reused; low overlap can require storage approaching a full backup of the recorded scope. Undo also preserves current scoped data before overwriting. See [restore storage](docs/restore.md#storage-and-reuse). A standalone copy needs space for the whole game tree. Capacity checks reserve 1 GiB per destination volume. Historical downloads can need more space for depot content. Interrupted backups can leave a `.ncr-*.partial` folder. With NCR stopped, move that folder aside or remove it to reclaim space, then rerun the backup. Historical files already moved out of the private cache may need to download again.
- **Supported installations.** NCR targets the Windows Steam build. Restore paths must match the paths recorded by the snapshot. Use `--output-game` to inspect a snapshot elsewhere. Symbolic links, junctions, aliased Windows paths, and case collisions are rejected. Live Vortex hardlinks require the game and staging paths to share an NTFS volume.
- **Vortex and settings.** Optional sync now captures format 3 registration data. Managed apply can reconstruct fully captured installed mod packages after removal/update/edit, keeping current packages alongside restored instances and mapping saved profile flags and supported per-mod references. Earlier metadata formats 1/2 still require matching live packages; missing historical registration fields cannot be recovered from hashes. Collection reconstruction, complete game load order, archives, saves and arbitrary third-party hooks remain outside this contract. See [package reconstruction](docs/vortex-apply-plan.md#package-reconstruction-2026-12-12). An absent `UserSettings.json` in the snapshot leaves the current settings alone.
- **Permissions.** Close the game, REDlauncher, Steam, and Vortex before taking a snapshot or restoring. NCR needs write access to the snapshot store, live restore targets, and parent directories where it puts locks and recovery folders. Check the named path and clear the Steam manifest's read-only attribute before using `--sync-steam`.
- **Steam sync and downloads.** Steam may still update or verify the game when reopened. Branch availability and entitlement are controlled by Steam. Use exact depot manifests if the local branch cache is incomplete. Keep DepotDownloader QR output, manifest details that identify your account, and any local logs private.
- **Snapshot integrity.** Verify snapshots you created or received from a trusted source. Checksums detect corruption. Keep an independent backup for disk failure and power loss. New central restore points support confirmed undo after later changes within the recorded scope; older journals retain their original conflict limits. See [Undo Restore](#undo-restore).

## Upgrading

The command is now `ncr`. Pass `--game-version` where a previous script selected a Cyberpunk build, and use `ncr --version` to check the tool release. Update automation to use these names.

The default store is `%LOCALAPPDATA%\NightCityRestore`. To keep using the previous default store, pass `--store (Join-Path $env:LOCALAPPDATA 'NightCityRollback')` to each command. Schema 1 snapshots, earlier apply markers, and prior undo journals remain readable. Preserve the earlier recovery folders beside live targets and use the original store to undo. Finish or recover a previous restore before switching versions.

## Contributing

Bug reports, documentation fixes, and pull requests are welcome. For installation or restore issues, include the NCR version, game patch, and steps to reproduce. Use synthetic files and remove account information and private paths from attachments.

## Development

NCR uses the Python standard library. The repository excludes local snapshots, downloaded game files, and mod payloads. Start with [development validation and packaging](docs/testing.md); use [architecture](docs/architecture.md) to locate the relevant implementation and technical references.

Agent sessions start with the compact [agent guide](AGENTS.md). Repository skills under `.agents/skills/` provide task-specific workflows without duplicating the technical contracts. Read [open questions](docs/roadmap.md) as proposed work, not implemented behavior.

See [releasing](RELEASING.md) and the [changelog](CHANGELOG.md). Released under the [MIT license](LICENSE).
