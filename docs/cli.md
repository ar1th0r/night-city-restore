# CLI contract

User examples and default path tables are maintained in the [README](../README.md). This reference describes argument semantics from `parser` and `main` in [cli.py](../src/night_city_restore/cli.py). Use `python -B -m ncr --help` from a checkout; option abbreviation is disabled.

## Actions

Exactly one action is required, apart from argparse's `--help` exit.

| Action | Contract |
| --- | --- |
| `--version` | Print NCR's release version and exit before installation discovery. |
| `--branches` | List public, non-password branches in the local Steam cache. |
| `--plan` | Report the installed/requested game plan and `download_depot` commands. Does not download content. |
| `--safe` | Save installed files, or assemble a historical snapshot when its depot list differs. |
| `--verify STATE` | Validate/hash a snapshot in the selected store without requiring Steam. |
| `--mods STATE` | Inspect only the snapshot's saved profile/mod metadata and file evidence. Requires a state name; no live-manager fallback. Accepts only `--store` and optional `--json`. |
| `--apply STATE` | Restore to recorded live paths or a new `--output-game` directory. |
| `--undo RESTORE` | Restore the pre-apply scope of a central point, with preview/confirmation; older journals use their original differential undo. |
| `--safe-start` | Launch `bin/x64/Cyberpunk2077.exe` directly after safety checks. |

## Selectors and modifiers

| Option | Accepted use / behavior |
| --- | --- |
| `--game-version PATCH\|BRANCH\|BUILD` | With `--safe` or `--plan`; mutually exclusive with `--depots`. Selection uses the installed plan or locally cached branches. |
| `--depots JSON` | With `--safe` or `--plan`; exact plan or snapshot `state.json`. See [state-schema.md](state-schema.md). |
| `--json` | Requires `--plan` or `--mods`; emits the plan or versioned snapshot-mod report. Diagnostics appear on stderr. |
| `--keep-file RELPATH` | Repeatable; requires historical `--safe`. Explicitly retain a current game file in the overlay. The target executable cannot be overridden. |
| `--downloader EXE` | Requires historical `--safe` and an existing `.exe`. NCR may discover `DepotDownloader.exe` on PATH for that workflow. See [steam.md](steam.md). |
| `--output-game DIR` | Requires `--apply`; destination must be new, disjoint, and below a volume root. Copies only game files and writes a marker. |
| `--dry-run` | With live `--apply` or schema 3 `--undo`; no target activation. Apply compares/verifies; undo checks originals and lists all later changes. Legacy undo rejects this modifier. It does not qualify preparation, available capacity or activation. |
| `--yes` | Requires `--undo`; explicitly confirms overwriting the recorded scope for central recovery. Running-client, integrity, path, pending and newest-first guards still apply. |
| `--sync-steam` | Requires live `--apply`; may accompany `--dry-run`. Validates the cached branch and exact depot content before planning an appmanifest replacement. |
| `--sync-vortex` | With installed `--safe`, captures a checksummed format 3 profile/registration component through a verified database copy. With live `--apply`, reconstructs fully captured packages when necessary, creates a state-named profile and selects it offline. Legacy metadata formats 1/2 retain strict library matching. Neither starts Vortex. Historical capture, standalone output and undo combinations are rejected. |
| `--vortex-exe EXE` | With sync or managed undo, reads installed Vortex.exe ProductVersion, never launches it. Default `%ProgramFiles%\Vortex\Vortex.exe`. |
| `--vortex-profile ID` | Requires `--safe --sync-vortex`; nonempty profile ID, at most 256 characters. Omit to use the active profile; the chosen profile must belong to Cyberpunk 2077. |
| `--vortex-data DIR` | With sync or managed undo; user-data root containing `state.v2`, default `%APPDATA%\Vortex`. |
| `--vortex-runtime DIR` | With sync or managed undo; trusted Node library directory with classic-level 3.0.0; otherwise explicit environment override, managed setup runtime, then legacy user runtime. |
| `--vortex-node EXE` | With sync or managed undo; selects node.exe, otherwise private runtime or PATH. |
| `--vortex-backups DIR` | Managed apply/undo only; shared offline/deploy coordination root (and legacy backup root), default `%LOCALAPPDATA%\NightCityRestore\vortex-backups`. New core DB backup payloads are inside `--store/restore-ID`. Reuse the original override for undo. |

These are enforced combinations. The parser does not reject every irrelevant option/action pairing; do not infer strict validation beyond `main`'s checks.

## Path overrides and discovery

`--steam`, `--game`, `--staging`, `--settings`, and `--store` override the paths in the README. Path options normally expand environment variables and `~` and pass through shared filesystem validation. `--content` chooses a Steam console content root containing `app_*/depot_*`; `--manifests` adds a binary manifest directory with priority over standard depot caches.

Absent `--game`, exactly one valid Steam game installation must be discovered. `--safe` and `--plan` still need a Steam root and appmanifest with an explicit game path. Apply, undo, or safe-start with explicit `--game` can avoid Steam root discovery unless sync is requested. Verify exits before game/path discovery; branches exits before game discovery.

Mutating save/apply/undo actions take the store lock. Dry-run bypasses it. Verify and plan do not provide a locked, transactionally stable view. The complete safety boundaries are in [safety.md](safety.md).

Profile capture and managed apply/undo require closed clients, Node and the pinned classic-level library. They have no Vortex launch/extension, native `--get`, stale-export or automatic-install fallback. See [offline contract](vortex-offline.md) for runtime limits and the separate `ncr-vortex` commands. That standalone CLI offers explicit [native deployment](vortex-deploy.md), independent of capture/apply. Snapshot `--mods STATE` needs none of those dependencies. [Managed apply](vortex-apply-plan.md) owns legacy matching, format 3 reconstruction, offline selection and compound recovery; `ncr --apply --sync-vortex --deploy` remains unavailable.

## Central undo confirmation

New live applies create [central restore points](restore.md). `--undo ID --dry-run` validates the pre-apply originals and lists later changes without confirmation or recovery activation. Completed-point undo always asks whether to restore the state before Apply at the recorded timestamp, warns that later modifications/mod installations/status changes in the named scope will be removed/overwritten, and recommends `--safe`/`--safe --sync-vortex` first when the current state should be retained. Default is no. `--yes` is the explicit noninteractive answer; a cancelled prompt leaves live state unchanged. Current conflicts/native DB are preserved centrally before every activation attempt. Old journals retain old undo behavior; `--dry-run` never silently executes legacy undo.

## Saved mod report

`--mods STATE` dispatches before installation discovery, process guards, store/target locks or writes. It reads schema 1 and schema 2 snapshots through the shared structural reader, verifies the required metadata component once, and never opens current Vortex data. It requires the complete recorded snapshot structure; missing/corrupt required metadata is an error, not legacy fallback. It does not hash game/staging payload contents; use `--verify` for that. Reading is not a transactionally locked view against concurrent snapshot edits.

Text groups are **Enabled**, **Explicitly disabled**, and **No profile entry (effectively disabled)**. They display the saved profile ID/name, selection/active status at capture, provenance, deployment hint, friendly mod names/versions and manager IDs. Source manager declarations remain distinct from captured files. Staging-file and recorded-hardlink counts use saved case-folded installation-path prefixes; empty recorded directories and uncaptured paths remain distinguishable. Profile-only references retain unknown file attribution. Unmatched staging files are counted as unattributed, not named as invented mods. Zero hardlinks do not prove absence of deployed loose copies or successful loading.

With `--json`, report format 1 contains:

| Fields | Meaning |
| --- | --- |
| `formatVersion`, `state`, `snapshotSchema`, `coverage` | Report version 1, saved identity/schema, and `captured-profile` or `legacy-files-only`. |
| `metadataFormat`, `profile`, `source`, `captureMethod`, `needToDeploy` | Validated historical metadata; null for legacy states. `profile.active` describes capture time. |
| `fileCounts`, `unattributedStagingFiles` | Structurally checked game/staging file counts and staging files not assigned to a captured manager instance. |
| `counts` | `enabled`, `disabled` (explicit false), `unspecified` (no raw entry), `managerRecords`, `profileOnlyReferences`. All are null for legacy coverage, rather than fabricated zeros. |
| `mods` | Deterministically ordered captured rows, retaining raw fields and adding `status` (`enabled`, `disabled`, `unspecified`), `effectiveEnabled`, `installed` (manager declaration, or null), `stagingFiles`, `recordedHardlinks`, and `stagingPayload` (`files`, `empty-directory`, `not-captured`, `unknown`). Profile-only file/link counts are null. |
| `notes` | Human-readable limits; consumers should use the typed coverage/raw fields for decisions. |

Schema 1 reports `mods: []` with unknown counts/profile and an explicit legacy note: this does not assert an empty modded setup. A captured empty profile instead has `captured-profile` coverage and zero status counts. Schemas/components are not migrated or rewritten. A valid legacy report exits 0; invalid required data exits 1, CLI misuse exits 2. Live/no-argument `--mods`, current comparison and alternate-profile selection within a state are not implemented.

## Exit behavior

- `0`: successful operation, help, or version.
- `1`: handled filesystem, metadata, validation, or subprocess error; diagnostics start with `ncr:` on stderr.
- `2`: argparse syntax or enforced option-combination error.
- `130`: caught keyboard cancellation.

Unexpected programming exceptions are not guaranteed to use these handled paths. Preserve existing spelling, action relationships, and compatibility when changing arguments. CLI smoke tests and packaging entry-point checks are in [testing.md](testing.md).
