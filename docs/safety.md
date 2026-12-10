# Filesystem safety and recovery

This is the canonical safety contract for development and review. It describes current defenses and their limits. Persisted structures are in [state-schema.md](state-schema.md); operational user instructions are in the [README](../README.md).

## Development boundary

Use synthetic temporary trees and fake Steam/Vortex metadata. Never point experiments, cleanup, downloads, PATH setup, launches, or restore/undo at a real installation without specific user authorization. Normal feature work does not authorize changing Steam attributes, removing user locks, or deleting recovery artifacts. Do not publish real paths, QR output, credentials, or account-bearing caches.

## Implemented defenses

| Invariant | Implementation / limitation |
| --- | --- |
| Safe paths | `relative`, `absolute`, `inspect`, `tree`, and `disjoint` in [ncr_files.py](../ncr_files.py) reject traversal/aliases, reserved names, reparse points, case collisions, and overlapping selected roots. Validation cannot eliminate all races with unrelated software. |
| Exclusive NCR operations | Store and target `.ncr.lock` files use exclusive creation with PID text. Prior `.ncrb.lock` names are recognized. Locks are cooperative files, not OS-wide exclusion against Steam/Vortex. They are not automatically reclaimed after a crash. |
| Closed clients | `guard_processes` in [ncr.py](../ncr.py) enumerates Windows processes and blocks Cyberpunk, REDlauncher, REDprelauncher, REDmod, Steam, and Vortex by executable name. Checks are repeated at important boundaries, not continuous monitoring. |
| Stable backup sources | Checked copies compare size/mtime/inode/device fingerprints, hash copied content, flush copied files, and recheck inventories, settings, appmanifest bytes, and link-pair records before publishing. This is not a filesystem-wide atomic snapshot. |
| Snapshot integrity | Structural validation precedes use; restored payloads are hashed before activation. SHA-256 covers saved files; SHA-1 additionally checks applicable Steam data. Metadata and hashes are not signed. Use trusted snapshots. |
| Snapshot isolation | Game/staging hardlinks become separate copied payloads. Moves from private downloads reject multiply linked files, preventing admission of a cache file still shared with a live tree. |
| Capacity | `capacity` aggregates requirements by destination device and reserves 1 GiB per device. Snapshots count both trees; live apply counts changed copied/generated payloads; standalone counts the game tree. Historical assembly also accounts for outstanding depot data. This is a preflight estimate, not protection against later disk consumption. |
| Interrupted restore detection | Store journals plus current sibling workspace pointers identify `installing`/`undoing` restores, including a different store. Legacy journal lookup uses the selected store. Missing referenced journals fail closed. |

## Live restore mutation order

`apply_live` in [ncr.py](../ncr.py) compares live data and verifies snapshot payloads, then prepares copies, generated metadata, and hardlinks in target-volume sibling workspaces. It rechecks live fingerprints and writes a journal plus workspace pointers before activation.

The journal enters `installing` before `apply_changes` moves old files/directories into `before/`, creates needed directories, and moves prepared files into place. Staging precedes optional settings, game, and optional Steam metadata. A caught failure attempts `reverse_changes` and records `undone`; if reversal fails, NCR reports the recovery ID for explicit undo. Journals are written through a flushed temporary file and replaced. Multiple groups are not one atomic filesystem transaction.

Standalone apply uses a scratch sibling and publishes by rename into a new directory. It has no live undo journal. Dry-run performs comparison and verification without activation, capacity preflight, or preparation; a successful preview cannot establish that the real operation will succeed.

## Undo and artifact retention

Explicit undo validates the ID, journal schema/groups, original target paths, workspace presence, locks, and pending operations. Applied restores must be undone newest first through the game marker. Reversal uses presence of prepared and backup files to recover partial moves; it refuses conflicting paths and nonempty directories rather than recursively deleting them.

Keep journals and sibling workspaces for as long as undo is needed. Undo is intended before subsequent mod deployment or unrelated edits; it can move newly changed files into recovery storage and is not a semantic merge. Do not treat it as protection against arbitrary later modifications.

For a real stale lock or recovery conflict, explain the named artifact and preserve user data. The user-facing recovery procedure is in the README. Never blanket-delete `.partial`, lock, download, or recovery directories to make checks pass.

## Guarantees not established

The tests do not establish durability under sudden power loss, safety against malicious concurrent filesystem manipulation, authenticity of imported snapshots, exhaustive external metadata validation, or Steam's future behavior. Snapshot verification does not prove that the game/mods/saves will run correctly. Relevant synthetic failure tests are listed in [testing.md](testing.md).
