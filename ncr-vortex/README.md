# ncr-vortex

Standalone CLI for the offline Vortex 2.12 database adapter and explicit native deployment. It shares the capture provider with NCR but is a separate project package. Ordinary database commands never start Vortex or change game/staging files. Only `deploy` and the opt-in `--deploy` flag use/open Vortex to run its own whole-profile deployment. No command selects another profile or purges mods.

## Run

From a checkout, use `.\ncr-vortex.cmd`, or `python -B ncr-vortex`. After [private setup](../docs/setup.md), use `ncr-vortex` from a new PowerShell. Internally the installed Python package is `ncr_vortex`, since Python import identifiers cannot contain hyphens.

Vortex must be fully closed for database operations; explicit deployment uses a running host. Python 3.11–3.15, Windows x64, Vortex 2.12.0 and the prepared Node/classic-level runtime are required. Help/version do not open a database or require that runtime. `deploy`/`deploy-status`/`install-extension` do not require external Node/classic-level. All successful data output is JSON; diagnostics and backup IDs go to stderr. Profile/mod arguments are exact IDs from the list output, not display names. Quote IDs containing spaces.

## All commands

| Command | Effect |
| --- | --- |
| `--help` | Show the complete command/option list. `COMMAND --help` explains a subcommand. |
| `--version` | Print the NCR tool version. |
| `list-profiles` | Read saved Cyberpunk profile IDs/names and persisted active selection. |
| `list-mods PROFILE_ID` | Read the union of manager mod records and that profile's references, including missing-manager references. |
| `list-enabled PROFILE_ID` | Read entries whose saved `enabled` flag is exactly true. |
| `list-disabled PROFILE_ID` | Read effective disabled entries: explicit false plus absent entries. `entryPresent` and raw `enabled: null` retain the distinction. |
| `deploy PROFILE_ID` | Use/open Vortex and request native deployment of the entire active profile, then wait for the result. Requires the packaged extension. |
| `install-extension` | Install the packaged extension into the selected Vortex data root while Vortex is closed; refuse differing existing files. |
| `deploy-status` | Inspect the latest deploy response without opening Vortex/LevelDB. `--clear` explicitly clears expired coordination after Vortex is closed; it does not undo deployment. |
| `backup` | Write a complete private database backup, excluding the transient LOCK file. Does not change the original database contents. Returns a backup ID. |
| `enable PROFILE_ID MOD_ID [MOD_ID ...]` | Back up, then enable the selected installed instances in one batch; set enabledTime and the Cyberpunk deployment-needed hint. |
| `disable PROFILE_ID MOD_ID [MOD_ID ...]` | Back up, then disable selected installed instances in one batch; set disabledTime and the deployment-needed hint. |
| `set-mods PROFILE_ID CHANGES_JSON` | Back up and apply mixed true/false changes atomically from a JSON array. |
| `restore BACKUP_ID` | Back up the current database, then restore the **entire logical database** from the selected validated backup. Includes all profiles/games/account records, not just one profile. |

`enable`/`disable` preserve the opposite transition timestamp, other profile fields and active-profile selection. Unknown/uninstalled manager IDs, duplicate changes and invalid types fail before a batch. No-op effective changes do not introduce flags/timestamps or create a backup. Direct edits bypass Vortex dependency/conflict hooks. Full backups can contain credentials and must remain private.

Mixed-batch file:

```json
[
  {"id": "EXACT_MOD_ID_A", "enabled": false},
  {"id": "EXACT_MOD_ID_B", "enabled": true}
]
```

## Common options

Put these **before** the command:

| Option | Default / meaning |
| --- | --- |
| `--vortex-data DIR` | `%APPDATA%\Vortex`; user-data root containing `state.v2`, not the database directory itself. |
| `--vortex-runtime DIR` | Explicit override, then `NCR_VORTEX_RUNTIME`, then the completed private setup runtime; `%USERPROFILE%\VortexReader` remains a compatibility fallback when no managed setup exists. |
| `--vortex-node EXE` | Explicit node.exe; otherwise the selected runtime's private node.exe, then PATH. |
| `--vortex-exe EXE` | `%ProgramFiles%\Vortex\Vortex.exe`; inspect version metadata; execute it only for requested native deployment. |
| `--vortex-backups DIR` | `%LOCALAPPDATA%\NightCityRestore\vortex-backups`; private tool-managed backup directory. A manually copied Vortex folder is not a tool backup ID. |

Example for a synthetic test account/root:

```powershell
ncr-vortex --vortex-data 'D:\SyntheticVortex' --vortex-backups 'D:\NCR-TestBackups' list-profiles
```

## Test order

1. Keep Vortex closed. Run `--help`, `--version`, `list-profiles`, then the three mod-list commands with a returned profile ID. Check raw flags, installed declarations and stale profile references. These commands do not change the original database contents.
2. Run `backup` and retain its ID privately. Confirm a complete backup directory exists. A byte-preserving read is different from a working deployment or game launch.
3. Keep write/failure/restore trials on synthetic data until a separate working-installation trial is explicitly chosen. The complete validation matrix is in [TESTS.md](../TESTS.md).
4. Treat a subsequent Vortex start/profile selection as potentially **deploying immediately**, because autodeploy is common. It is not a passive UI check. Decide that trial separately with game/staging backups and expected deployment effects; ordinary database commands never start it or toggle automation settings; only explicit `deploy`/`--deploy` may open Vortex.

Exit codes: 0 success, 1 handled data/filesystem/helper error, 2 CLI misuse, 130 cancellation. Preserve pending records/backups after an interrupted write; [offline safety/recovery](../docs/vortex-offline.md#write-safety-backups-and-recovery) owns the exact recovery contract. NCR's file-only `--undo` is not database recovery.

The earlier automatic-start capture bridge is preserved in the [archive](../archive/README.md) and is absent from the runtime package. The new deploy-only extension is a separate, optional runtime component. Profile creation/selection is now available through core [offline managed apply](../docs/vortex-apply-plan.md), with strict matching and compound recovery. The standalone CLI does not create profiles. Combined managed deployment remains future work.

## Explicit native deployment

First close Vortex and install the new extension (not the archived bridge):

```powershell
.\ncr-vortex.cmd install-extension
```

Then use a profile that was last active in Vortex:

```powershell
.\ncr-vortex.cmd deploy PROFILE_ID
.\ncr-vortex.cmd enable PROFILE_ID 'EXACT_MOD_ID' --deploy
.\ncr-vortex.cmd disable PROFILE_ID 'EXACT_MOD_ID' --deploy
.\ncr-vortex.cmd set-mods PROFILE_ID '.\changes.json' --deploy
.\ncr-vortex.cmd deploy PROFILE_ID --deploy-timeout 300
.\ncr-vortex.cmd deploy-status
```

`enable`/`disable`/`set-mods` first perform their existing backed-up offline write with Vortex closed. They close the database before the optional deploy phase. There is no prompt; omitting `--deploy` preserves the offline workflow. `list-mods` stays read-only and has no deployment flag. Native deployment affects the entire selected profile, including removal of disabled mods; it is not restricted to the edited IDs. A different active profile fails rather than being selected implicitly. Vortex opens visibly if needed and remains open afterward; subsequent offline commands require closing it again.

The native callback and cleared pending flag qualify CLI completion, not actual game loading or an independent file hash/hardlink audit. A timeout may mean Vortex is waiting for input or still working; do not retry blindly. If flags were saved but deployment failed, output retains the database backup/result and reports that separate failure without automatic rollback. [Native deployment safety/recovery](../docs/vortex-deploy.md) owns the protocol, scopes and `deploy-status --clear` recovery limits. Basic standalone and Autoloot enable/disable live trials passed on the observed Vortex 2.12 installation; broader qualification remains open.
