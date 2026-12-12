# Persisted state and recovery contracts

Source of truth: `save_locked`, `installed_plan`, and `undo_restore` in [cli.py](../src/night_city_restore/cli.py), [snapshot.py](../src/night_city_restore/core/snapshot.py), `VersionPlan` in [plans.py](../src/night_city_restore/steam/plans.py), and [recovery.py](../src/night_city_restore/core/recovery.py). This documents the implemented format, not a proposed migration.

## Snapshot layout and schema compatibility

Each `state-*` directory contains `state.json`, `game/`, `staging/`, and optionally `UserSettings.json`. Ordinary capture still writes schema 1. `--safe --sync-vortex` writes schema 2 with required `mods.json`; readers accept both without rewriting old states. NCR 1.0 readers reject schema 2. Creation uses `.ncr-<state-id>.partial` before publication by rename. New IDs have a version/build/branch label, a UTC timestamp, and eight random hexadecimal characters; the reader accepts the broader `STATE_ID` pattern for existing snapshots.

| `state.json` field | Written meaning / reader constraints |
| --- | --- |
| `schema` | Integer `1` or `2`; other schemas and Booleans are rejected. Schema 2 retains the schema 1 fields below. |
| `id`, `app` | Directory name and Steam app string `1091500`. |
| `version`, `build`, `branch` | Nullable game patch, Steam build ID, and branch. These are independent of the NCR release version. |
| `depots` | List of objects with `app`, `depot`, `manifest`, all positive decimal **strings** of at most 20 digits. No duplicate depot IDs; Windows base depot `1091501` owned by app `1091500` is required. |
| `source_build`, `language` | Original installed build and language reported by Steam at backup time. Written as provenance; `load_state` does not independently validate these fields. |
| `paths` | Exactly `game`, `staging`, `settings`, each an absolute path string. Live apply additionally requires equality with the selected destination paths. |
| `files` | `game` and `staging` mappings from relative file paths to `{size, sha256}` records. `size` must be a nonnegative integer (not a Boolean); `sha256` is 64 lowercase hexadecimal characters. |
| `folders` | `game` and `staging` lists of recorded relative directories. Ordinary snapshots preserve both lists, including empty directories. Historical snapshots record an empty `folders.game` list and create needed game-file parent directories while copying; `folders.staging` still preserves the recorded staging directories, including empty ones. |
| `settings` | A file record for the top-level `UserSettings.json`, or `null`. Null leaves live settings untouched. |
| `links` | Mapping of case-folded game path keys to case-folded staging path keys for observed deployment hardlinks. Both records must exist and match. |

`VersionPlan` limits patch/branch labels to 1–63 ASCII letters, digits, dots, underscores, and hyphens, beginning with a letter or digit. A non-null build is a positive decimal string of at most 20 digits. A plan passed through `--depots` needs `depots` but not snapshot-only fields; missing `version`, `build`, and `branch` become null.

## Schema 2 profile component

Source: [mods.py](../src/night_city_restore/core/mods.py). Schema 2 requires exactly `components.mods = {path: "mods.json", formatVersion, size, sha256}`. Supported component versions are 1 (earlier owned-session captures), 2 (narrow offline captures) and 3 (offline captures with package registration). New capture writes version 3; old states are not rewritten. The declared and actual versions must match. The regular component file is at most 1 MiB and is always hashed/validated by `load_state`, including before file-only apply. No external reference or optional fallback is accepted. Schema 1 cannot carry `components` or a top-level `mods.json`; absence in a legacy state means unknown profile facts.

| Component field | Contract shared by versions 1, 2 and 3 |
| --- | --- |
| `formatVersion` | Integer 1, 2 or 3. New offline capture writes 3. Earlier readers reject this new component version. |
| `source` | Exactly `vortexVersion`, `exporterVersion`, timezone-qualified `observedAt`. All versions accept Vortex `2.12.0`; exporters are respectively `0.3.0`, `0.4.0-offline` and `0.5.0-offline`. Offline Vortex version is observed from the selected executable's metadata without launching it. |
| `profile` | Source `id`, `name`, Boolean `active`, and `selection` (`active` or `explicit`). Active selection requires `active: true`. |
| `mods` | Up to 10,000 unique manager IDs. Each row has `id`, Boolean `managerRecord`, Boolean `entryPresent`, and `enabled`. A present entry requires an exact Boolean; an absent entry requires null. Profile-only references remain distinct from manager records. |
| Manager-row fields | Required `installationState` and safe staging-relative `installationPath`; optional declared `name`/`version`. Case-colliding/overlapping paths are rejected. Declarations do not prove files exist or load. |
| `needToDeploy` | Boolean or null; manager hint, separate from observed deployment links. |
| `fileBinding` | SHA-256 of canonical UTF-8 JSON containing the state's `files`, `folders`, `links`, and `settings`: sorted keys, compact separators, literal Unicode, trailing LF. It must match those saved inventories. |

`handoff` differs by component version:

- Version 1: exactly `method: "owned-session-v1"` and nonnegative safe-integer `generation`. The generation was process-local; this is retained only for old-state readability.
- Versions 2 and 3: exactly `method: "closed-db-copy-v1"` and lowercase SHA-256 `databaseSha256`. This digest covers the sorted mapping of non-LOCK database filenames to size/SHA-256 from the stable original copy, encoded with the same canonical JSON convention. It is provenance of that closed database observation, not an authenticated persistent revision. Raw database files, secrets and source-proof paths are not embedded in `mods.json`.

Version 3 additionally requires `registration` on each manager row, with exactly `id`, `state`, `type`, `installationPath`, `attributes`, `rules`, `fileOverrides` and `enabledINITweaks`. Identity/state/path must agree with the surrounding row. Attributes use the explicit `REGISTRATION_ATTRIBUTES` allowlist: installed-file identity, names/version/type-related flags, installer choices and file/patch selection, plus reference tags. Rules retain supported before/after/conflict/dependency references and selected installer fields; local `id`/`idHint` and tag references can be remapped. Legacy rule `extra.phase`/`extra.patches` normalize to their current top-level forms. Download IDs/URLs, unknown attributes and account data are not exported. Collection registration reconstruction is unsupported.

Nested registration JSON is bounded to depth 16 and 10,000 entries per container, with finite safe-range numbers, bounded strings, safe keys and no credential-named fields. Override/tweak paths are safe relative paths. Reconstructing an installed package requires its captured directory and all saved files; missing bytes or historical fields are not inferred. Versions 1/2 retain strict matching because they lack these registration facts. See [package reconstruction](vortex-apply-plan.md#package-reconstruction-2026-12-12).

Unknown component/source/profile/row fields, invalid types, control characters, unsafe paths and unsupported versions are rejected. Strings are bounded at 4,096 characters. The writer flushes/fsyncs component bytes before writing their size/hash reference and publishing the private snapshot directory. Hashes detect corruption and accidental transplantation; they are not signatures.

All three component versions can be inspected with `--mods STATE`; its report shape remains unchanged and omits the registration capsule. Ordinary apply/standalone and their undo remain file operations. New opt-in [managed apply](vortex-apply-plan.md) creates/selects a new profile and uses central journal schema 3 below; earlier schema 2 journals remain readable. The snapshot itself is unchanged during apply. Separate offline flag-edit commands have their own database backups/pending contract in [vortex-offline.md](vortex-offline.md#write-safety-backups-and-recovery).

## Reader behavior

`read_snapshot` checks identity, plan, paths, inventories and settings presence, returning indexed records and optional metadata. `load_state` delegates to it and preserves the existing three-value API for restore/verify callers. It rejects missing, additional, case-conflicting, or wrong-size files within the game/staging trees. Recorded directories must exist and be unique under case folding; additional directories are allowed. The game executable is required. Current and legacy apply markers are excluded from the saved game inventory.

This is not a closed JSON Schema: unknown top-level fields are not universally rejected, and not every written field has a dedicated type check. Do not describe the reader as validating arbitrary untrusted snapshots completely. Duplicate JSON object keys and unsafe relative paths are rejected by shared helpers.

`load_state` is not full game/staging content verification; it always verifies the required schema 2 metadata component. `verify` hashes all recorded payloads; apply verifies the payloads it will restore (standalone apply restores only the game tree). Optional Steam sync also checks depot SHA-1 for Steam-owned game files. See [safety.md](safety.md) for trust and concurrency limits.

## Apply markers

The game-root `.ncr-applied.json` contains `state`, the `VersionPlan` fields, and `exe_sha256`. Live apply adds `restore`, the Undo ID. Standalone apply omits it. `.ncrb-applied.json` remains readable, with the current marker taking precedence when both exist.

`installed_plan` uses the recorded plan while the executable matches its marker hash. If it changed, NCR uses Steam's current plan only when an available current base-depot manifest confirms the executable; otherwise it refuses. The marker is not a complete integrity check of all live game files.

## Recovery journal and workspaces

New live restores write central schema 3 below. The following describes existing differential journals, which remain readable without migration: the store holds `restore-<UTC timestamp>-<8 hex>.json`, with `schema: 1` for ordinary file restores or schema 2 for the earlier managed format, plus `id`, `status`, and `groups`. Groups include `game` and `staging`, with optional `settings` and `steam`. Each has an absolute `root` and `remove`, `mkdir`, `new` path lists. `.` denotes a whole file target for settings/Steam or the directory root when creating a tree; `saved_paths` constrains which combinations are valid.

Each changed group has a sibling `.<target-name>.ncr-<restore-id>/` workspace with `prepared/`, `before/`, and `journal.json`. The latter points to the absolute store journal path. Whole-file payloads use the target filename inside the workspace. Do not move a store while its recovery pointers are needed.

Transitions are `prepared` → `installing` → `applied`; automatic reversal ends at `undone`. Explicit undo accepts `installing`, `applied`, or `undoing`, writes `undoing`, reverses changes, then writes `undone`. Pending checks block `installing`/`undoing`, not every journal status. For `applied`, the game marker must identify the most recent restore before undo is allowed.

Legacy journals without `schema` use `.ncrb-<restore-id>` workspaces. Legacy locks and apply markers are also recognized. Cross-store pending detection uses current workspace pointers; legacy journals are checked in the selected store. Preserve these distinctions when changing recovery. Tests and their limits are indexed in [testing.md](testing.md).

## Managed recovery journal schema 2

This is the earlier managed format; new applies write schema 3. Source: [managed.py](../src/ncr_vortex/managed.py) and the legacy branch of `undo_restore`. Snapshot schema and recovery-journal schema are separate formats. Older NCR file-only undo rejects journal schema 2 instead of silently ignoring database effects. Existing schema 1/legacy journals remain readable.

Schema 2 retains `id`, `status` and file `groups`, adds `state` (the exact state ID), and requires `vortex`:

| Field | Written meaning / recovery checks |
| --- | --- |
| `schema` | Vortex section version `1`. |
| `data`, `backups`, `journal`, `backup` | Original absolute Vortex/backup/journal paths and private full DB backup ID. Undo requires matching overrides and verifies backup source, identity and checksums before changes. Runtime/Node/executable selectors are supplied again; they are not snapshotted. |
| `plan` | Version `1`, reserved new profile, four selector preimages with explicit presence/value, missing ancestor paths to prune on inverse, and initial full logical `beforeDigest`/`expectedDigest`. No raw account/manager DB dump is stored here. |
| `plan.profile` | Random ID, exact state name, Cyberpunk game ID, apply-time `lastActivated`, empty feature semantics and saved explicit Boolean mod entries with only the corresponding new transition timestamp. Empty feature/mod-state objects are normalized when absent in leaf storage. |
| `plan.before` | Ordered preimages for active ID, next ID, last-active Cyberpunk ID and Cyberpunk pending-deployment flag. Absence and null remain distinct. Creation and all four after-values commit in one native batch. |
| `phase` | `prepared`, `files-applied`, `selected`, or `reverted`; top-level states retain the existing pending-detection semantics. |
| `post`, `folders` | Expected game/settings/optional Steam size/SHA-256 records and game directories after apply. Completed managed undo rejects later file/directory changes before reversing metadata/files. |

Managed `staging` has empty mutation lists, but retains a workspace/pointer for pending detection. Full backup bytes are private in the backup root, outside the snapshot; normal undo does not restore the whole database. The scoped inverse verifies the reserved profile/owned selectors, removes only that unchanged profile and restores selector preimages, preserving unrelated current DB edits. Nonempty/unexpected profile-local folders block recovery; only an empty owned folder may be removed.

Before file activation, `backups/pending.json` contains exactly `{schema: 2, kind: "managed-apply", journal, profileId}`. There is deliberately no legacy `backup` shortcut: standalone flag writers and whole-DB `restore` reject this pending type. Use NCR `--undo` with original overrides. Publish before effects; retain pending/journal/workspaces when reversal is uncertain. Clearing coordination does not itself undo any effect.

There is no atomic DB/filesystem transaction or signed-journal guarantee. After a caught error, inverse metadata precedes reverse file moves; unresolved ownership stays blocked. Interrupted `installing`/`undoing` resumes existing presence-based file recovery, rather than promising a semantic merge of edits made after interruption. Newest-first and process/path/lock checks still apply. The full sequence and unsupported future deployment stage belong in [managed apply](vortex-apply-plan.md).


## Central recovery journal schema 3

Source: [restore.py](../src/night_city_restore/core/restore.py). All new live applies use `STORE/RESTORE_ID/RESTORE_ID.json`, not a flat store journal. Snapshot schema is independent and unchanged. Old formats remain at their original paths; ambiguous old/new journals for one ID fail. Older readers cannot use this format. Operation behavior, content pinning, scope and confirmation belong in [restore.md](restore.md).

| Field | Contract |
| --- | --- |
| `schema`, `id`, `state` | Journal version `3`, exact restore ID and applied state ID. The containing folder and journal filename must match the ID. |
| `created_at`, `created_ns` | UTC ISO timestamp before activation and creation ordering used with target pointers for newest-first recovery across stores. |
| `status` | `prepared`, `installing`, `applied`, `undoing`, `undone`. `installing`/`undoing` are blocking. Interrupted recovery converges to the pre-apply target. |
| `groups` | Original absolute roots for game/staging/settings, optional Steam appmanifest and managed Vortex profile-file tree. Original overrides and disjoint roots are checked. |
| `inventory_sha256` | SHA-256 of canonical UTF-8 JSON for `inventory.json`: sorted keys, compact separators, literal Unicode, trailing LF. Required contents are verified before undo effects. |
| `post` | Complete expected post-apply file inventory, including directory/root absence, file hashes/attributes and in-scope hardlinks. Compared with current data for preview; later changes can be explicitly confirmed. |
| `vortex` | Optional central Vortex section version `2`: original data/coordination/journal paths, reserved profile plan, phase, before/post scope digests. Plan version 1 retains strict profile-only edits; plan version 2 adds new `registrations` and diagnostic `packages` mappings (`sourceId`, new/reused `id`, `installationPath`). New IDs must be absent before registration. Native backup is `vortex/state.v2` plus `database.json` source/file checksums. Original supported Cyberpunk metadata is restored in a guarded scope batch, preserving other games/accounts. |
| `undo_backup`, `undo_attempts` | First preserved pre-undo attempt and ordered attempt folder names. Each attempt contains its inventory/protected contents and managed native backup. Retained after success; not normal snapshots. |

`inventory.json` has version `1` and `groups`. Each group records absolute `root`, Boolean `exists`, `kind` (`tree` or `file`), all relative directories and file records. File entries carry size/SHA-256, Boolean `readonly`, a bounded operation-relative `source` in `originals/` or `reused/`, and an optional `{group, path}` hardlink anchor. `.` is the only file-root key. Paths are safe and case-unique; all file parents are inventoried. Anchors must precede dependents in group/file order, with equal content/attributes; forward/cyclic links fail. Signatures protect live file/directory identity, timestamps/types/attributes during preparation; only actual in-scope identities establish links.

Central `vortex.plan.profile.name` may be the source `state` ID or its numbered display name; the actual reserved name and fresh UUIDv4 are stored in the existing plan fields. Recovery checks the state/name binding, including the 256-character label limit, rather than requiring exact name equality. The source `state` ID is never renamed. The [managed naming contract](vortex-apply-plan.md#new-profile-and-offline-selection) owns allocation rules. Earlier schema 2 journals retain their exact-name check; their reader is unchanged.

New point contents have private ACLs. Size/hash matches reuse protected saved bytes; shared pins survive removal of the source snapshot pathname, while corruption is rejected. Missing optional reuse candidates for preserving the current state can fall back to independent copies. No original reference may share mutable live data. The full scope remains dependent on intact recovery contents; hashes are not signatures.

Small target-local `.<target>.ncr-RESTORE_ID/journal.json` pointers still contain the central journal's absolute path. No durable `before/` payload is stored there in schema 3. Target-volume `prepared/` holds only incoming temporary activation files and is cleared after an attempt. Old/new pointers share pending discovery; a missing journal remains a blocking error.

Typed DB pending coordination retains `{schema: 2, kind: "managed-apply", journal, profileId}` so old standalone whole-DB restore cannot bypass the compound journal. Schema 3 reverses file scope before native metadata. There is no cross-filesystem/database atomicity, automatic migration or unconditional recovery after loss of required originals.
