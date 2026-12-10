# Persisted state and recovery contracts

Source of truth: `save_locked`, `installed_plan`, and `undo_restore` in [ncr.py](../ncr.py), [ncr_snapshot.py](../ncr_snapshot.py), `VersionPlan` in [ncr_steam.py](../ncr_steam.py), and [ncr_recovery.py](../ncr_recovery.py). This documents the implemented format, not a proposed migration.

## Snapshot layout and schema 1

Each `state-*` directory contains `state.json`, `game/`, `staging/`, and optionally `UserSettings.json`. Creation uses `.ncr-<state-id>.partial` before publication by rename. New IDs have a version/build/branch label, a UTC timestamp, and eight random hexadecimal characters; the reader accepts the broader `STATE_ID` pattern for existing snapshots.

| `state.json` field | Written meaning / reader constraints |
| --- | --- |
| `schema` | Integer `1`; other schemas are rejected. |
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

## Reader behavior

`load_state` checks the identity, plan, paths, inventories, and settings presence before returning indexed records. It rejects missing, additional, case-conflicting, or wrong-size files within the game/staging trees. Recorded directories must exist and be unique under case folding; additional directories are allowed. The game executable is required. Current and legacy apply markers are excluded from the saved game inventory.

This is not a closed JSON Schema: unknown top-level fields are not universally rejected, and not every written field has a dedicated type check. Do not describe the reader as validating arbitrary untrusted snapshots completely. Duplicate JSON object keys and unsafe relative paths are rejected by shared helpers.

`load_state` is not full content verification. `verify` hashes all recorded payloads; apply verifies the payloads it will restore (standalone apply restores only the game tree). Optional Steam sync also checks depot SHA-1 for Steam-owned game files. See [safety.md](safety.md) for trust and concurrency limits.

## Apply markers

The game-root `.ncr-applied.json` contains `state`, the `VersionPlan` fields, and `exe_sha256`. Live apply adds `restore`, the Undo ID. Standalone apply omits it. `.ncrb-applied.json` remains readable, with the current marker taking precedence when both exist.

`installed_plan` uses the recorded plan while the executable matches its marker hash. If it changed, NCR uses Steam's current plan only when an available current base-depot manifest confirms the executable; otherwise it refuses. The marker is not a complete integrity check of all live game files.

## Recovery journal and workspaces

The store holds `restore-<UTC timestamp>-<8 hex>.json`. A current journal contains `schema: 1`, `id`, `status`, and `groups`. Groups include `game` and `staging`, with optional `settings` and `steam`. Each has an absolute `root` and `remove`, `mkdir`, `new` path lists. `.` denotes a whole file target for settings/Steam or the directory root when creating a tree; `saved_paths` constrains which combinations are valid.

Each changed group has a sibling `.<target-name>.ncr-<restore-id>/` workspace with `prepared/`, `before/`, and `journal.json`. The latter points to the absolute store journal path. Whole-file payloads use the target filename inside the workspace. Do not move a store while its recovery pointers are needed.

Transitions are `prepared` → `installing` → `applied`; automatic reversal ends at `undone`. Explicit undo accepts `installing`, `applied`, or `undoing`, writes `undoing`, reverses changes, then writes `undone`. Pending checks block `installing`/`undoing`, not every journal status. For `applied`, the game marker must identify the most recent restore before undo is allowed.

Legacy journals without `schema` use `.ncrb-<restore-id>` workspaces. Legacy locks and apply markers are also recognized. Cross-store pending detection uses current workspace pointers; legacy journals are checked in the selected store. Preserve these distinctions when changing recovery. Tests and their limits are indexed in [testing.md](testing.md).
