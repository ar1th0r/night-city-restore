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

Download the source archive or wheel from the GitHub release. If you have the source archive, extract it and run these PowerShell commands from that directory.

```powershell
python -m pip install .
ncr --version
ncr --help
```

If you downloaded the wheel, pass its filename to `python -m pip install`. If Python's Scripts folder is missing from PATH, use `python -m ncr` after installing. From a source checkout, `.\ncr.cmd --help` also works. To add that launcher to your user PATH, run `python ncr_setup.py` and open a new PowerShell session.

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

Use the same store for backup, verify, apply, and undo. It holds `state-*` snapshots, cached downloads, restore journals, and temporary `.ncr-*.partial` folders. Live restores need write access to the destination and nearby recovery folders.

### Launch without Steam Running

Exit Steam, REDlauncher, and Vortex, then run `ncr --safe-start` to launch the game directly. Pass your custom `--store` and use `--game` for a test copy. A test copy can still use your regular saves and settings. Steam can update the game when reopened.

As an optional workaround, make `steamapps\appmanifest_1091500.acf` read-only with Steam closed. Clear the attribute before updating, verifying through Steam, or using `--sync-steam`. For offline launches through Steam, use **Offline Mode**. [Cyberpunk downgrade guide](https://wiki.redmodding.org/cyberpunk-2077-modding/for-mod-users/users-modding-cyberpunk-2077/users-downgrading-preventing-auto-updates) - [Steam Offline Mode](https://help.steampowered.com/en/faqs/view/0E18-319B-E34B-B2C8)

### Undo Restore

Close the game, Steam, and Vortex. Use the Undo ID printed by `--apply` and undo the newest restore first.

```powershell
ncr --undo restore-20261208T180000Z-a1b2c3d4 --store 'D:\NightCityRestore'
```

If a restore was interrupted, use the ID from its `restore-*.json` journal. Keep the journal, the store, and the `.*.ncr-restore-*` folders beside affected targets. Use the same path overrides as the original restore. If a stale `.ncr.lock` file blocks recovery, check its PID and remove that lock once NCR and the game clients have stopped. If undo reports a conflicting file or a nonempty directory, move the new contents to a separate safe location and retry. Keep completed recovery folders and journals for as long as you want the option to undo. When retiring a completed restore, remove its recovery folders before removing its journal.

## Limits and troubleshooting

- **Storage.** A snapshot needs room for the combined game and staging trees, including separate copies of deployed hardlink pairs. A live restore needs space for changed files, a standalone copy needs space for the whole game tree, and both use a 1 GiB reserve per destination volume. Historical downloads can need more space for depot content. Interrupted backups can leave a `.ncr-*.partial` folder. With NCR stopped, move that folder aside or remove it to reclaim space, then rerun the backup. Historical files already moved out of the private cache may need to download again.
- **Supported installations.** NCR targets the Windows Steam build. Restore paths must match the paths recorded by the snapshot. Use `--output-game` to inspect a snapshot elsewhere. Symbolic links, junctions, aliased Windows paths, and case collisions are rejected. Live Vortex hardlinks require the game and staging paths to share an NTFS volume.
- **Vortex and settings.** NCR captures files and recorded deployment hardlinks. Vortex's profiles, load order database, download archives, and Cyberpunk save files need separate backups. An absent `UserSettings.json` in the snapshot leaves the current settings alone.
- **Permissions.** Close the game, REDlauncher, Steam, and Vortex before taking a snapshot or restoring. NCR needs write access to the snapshot store, live restore targets, and parent directories where it puts locks and recovery folders. Check the named path and clear the Steam manifest's read-only attribute before using `--sync-steam`.
- **Steam sync and downloads.** Steam may still update or verify the game when reopened. Branch availability and entitlement are controlled by Steam. Use exact depot manifests if the local branch cache is incomplete. Keep DepotDownloader QR output, manifest details that identify your account, and any local logs private.
- **Snapshot integrity.** Verify snapshots you created or received from a trusted source. Checksums detect corruption. Keep an independent backup for disk failure and power loss. Undo is intended for use before making further changes or redeploying mods.

## Upgrading

The command is now `ncr`. Pass `--game-version` where a previous script selected a Cyberpunk build, and use `ncr --version` to check the tool release. Update automation to use these names.

The default store is `%LOCALAPPDATA%\NightCityRestore`. To keep using the previous default store, pass `--store (Join-Path $env:LOCALAPPDATA 'NightCityRollback')` to each command. Schema 1 snapshots, earlier apply markers, and prior undo journals remain readable. Preserve the earlier recovery folders beside live targets and use the original store to undo. Finish or recover a previous restore before switching versions.

## Contributing

Bug reports, documentation fixes, and pull requests are welcome. For installation or restore issues, include the NCR version, game patch, and steps to reproduce. Use synthetic files and remove account information and private paths from attachments.

## Development

NCR uses the Python standard library. The repository excludes local snapshots, downloaded game files, and mod payloads. Start with [development validation and packaging](docs/testing.md); use [architecture](docs/architecture.md) to locate the relevant implementation and technical references.

Agent sessions start with the compact [agent guide](AGENTS.md). Repository skills under `.agents/skills/` provide task-specific workflows without duplicating the technical contracts. Read [open questions](docs/roadmap.md) as proposed work, not implemented behavior.

See [releasing](RELEASING.md) and the [changelog](CHANGELOG.md). Released under the [MIT license](LICENSE).
