# Filesystem safety and recovery

This is the canonical safety contract for development and review. It describes current defenses and their limits. Persisted structures are in [state-schema.md](state-schema.md); operational user instructions are in the [README](../README.md).

## Development boundary

Use synthetic temporary trees and fake Steam/Vortex metadata. Never point experiments, cleanup, downloads, PATH setup, launches, or restore/undo at a real installation without specific user authorization. Normal feature work does not authorize changing Steam attributes, removing user locks, or deleting recovery artifacts. Do not publish real paths, QR output, credentials, or account-bearing caches.

## Implemented defenses

| Invariant | Implementation / limitation |
| --- | --- |
| Safe paths | `relative`, `absolute`, `inspect`, `tree`, and `disjoint` in [files.py](../src/night_city_restore/core/files.py) reject traversal/aliases, reserved names, reparse points, case collisions, and overlapping selected roots. Validation cannot eliminate all races with unrelated software. |
| Exclusive NCR operations | Store and target `.ncr.lock` files use exclusive creation with PID text. Prior `.ncrb.lock` names are recognized. Locks are cooperative files, not OS-wide exclusion against Steam/Vortex. They are not automatically reclaimed after a crash. |
| Closed clients | `guard_processes` in [processes.py](../src/night_city_restore/core/processes.py), re-exported by [cli.py](../src/night_city_restore/cli.py), blocks Cyberpunk, REDlauncher, REDprelauncher, REDmod, Steam and Vortex. The standalone offline CLI uses the Vortex subset. Checks repeat at boundaries, not continuously. |
| Stable backup sources | Checked copies compare size/mtime/inode/device fingerprints, hash copied content, flush copied files, and recheck inventories, settings, appmanifest bytes, and link-pair records before publishing. This is not a filesystem-wide atomic snapshot. |
| Snapshot integrity | Structural validation precedes use; restored payloads are hashed before activation. SHA-256 covers saved files; SHA-1 additionally checks applicable Steam data. Metadata and hashes are not signed. Use trusted snapshots. |
| Snapshot isolation | Game/staging hardlinks become separate copied payloads. Moves from private downloads reject multiply linked files, preventing admission of a cache file still shared with a live tree. |
| Capacity | `capacity` aggregates requirements by destination device and reserves 1 GiB per device. Snapshots count both trees; live apply counts changed copied/generated payloads; standalone counts the game tree. Historical assembly also accounts for outstanding depot data. This is a preflight estimate, not protection against later disk consumption. |
| Interrupted restore detection | Store journals plus current sibling workspace pointers identify `installing`/`undoing` restores, including a different store. Legacy journal lookup uses the selected store. Missing referenced journals fail closed. |

## Opt-in profile capture

Opt-in capture reads only a checked copy of the closed Vortex database and holds a read lease on the original LOCK file through file capture; it never starts Vortex. The [offline adapter contract](vortex-offline.md) owns exact checks/limits and the separate write/backup/recovery workflow. Schema 2 metadata and its inventory binding are checked before restore; legacy states are not rewritten. Offline status edits are native database batches, not NCR file recovery or a coordinated game/profile transaction.

New private roots explicitly receive the current user as owner and an exact protected current-user-only inheritable DACL before private contents are copied. Replace the new root's DACL completely: removing inherited entries alone can leave explicit foreign grants. This also applies to newly created temporary copy/setup roots; elevated Windows tokens can otherwise give a new object the Administrators-group owner. Existing private roots are validated rather than silently taken over or repaired. See Microsoft's [default object owner](https://learn.microsoft.com/en-us/windows/win32/secauthz/owner-of-a-new-object) and [SetNamedSecurityInfoW](https://learn.microsoft.com/en-us/windows/win32/api/aclapi/nf-aclapi-setnamedsecurityinfow).

## Explicit native deployment

Only the standalone `deploy`/`--deploy` path may use/open Vortex. It delegates to the optional extension and native whole-profile engine after offline database handles are closed. It holds NCR target locks, checks current workspace journals, rejects running game/REDmod processes and unresolved offline writes, and requires a fresh committed private request. Timeouts after commit retain uncertainty; neither database rollback nor game-file undo is automatic. [Native deployment](vortex-deploy.md) owns exact checks, recovery and qualification limits. This is separate from implemented offline managed `--apply --sync-vortex`; combined managed deploy remains unavailable.

## Central live restore and undo

All new live applies use [central restore points](restore.md) and [journal schema 3](state-schema.md#central-recovery-journal-schema-3). Original group paths, complete file/directory/attribute/link inventories and required original contents are verified before activation. Identical snapshot contents are protected/pinned centrally; unique originals are independently copied, never shared with mutable live hardlinks. Saved pins may make corresponding snapshot files read-only. Missing/corrupt originals fail before undo effects.

Durable payloads live under `--store/restore-ID`. Same-volume placement is recommended; target-volume incoming preparation and verified copies allow another store volume. Small adjacent pointers retain cross-store interrupted/newest detection. Target-local preparation is incoming data only, not a distributed retained backup. Activation uses atomic same-volume file replacements, guarded deletes and empty-directory removal; checked inventories verify the result. No filesystem/DB-wide transaction or power-loss durability is promised.

Managed apply preserves existing library packages, profiles and the current known root deployment-manifest state. Formats 1/2 retain strict matching; format 3 can prepare isolated reconstructed packages from verified saved bytes and allowlisted registration, allocating checked alternatives for occupied identities and refusing ambiguous references or exhausted allocation limits. The saved scope includes the actual entire pre-apply staging/library and profile-file tree, including package absence, so later edits and reconstruction can be reversed. A private full DB before-image is saved centrally and its supported inverse qualified before file activation; new registration/profile writes keep the lease/digest/commit handshake. Recovery restores only the supported Cyberpunk profile/manager/deployment/path/selector scope, preserving other games/accounts.

Completed central undo shows the pre-apply timestamp, captured roots and later changes, always requests confirmation (default no), and suggests `--safe`/`--safe --sync-vortex` first if the current setup is wanted as a normal snapshot. `--yes` explicitly answers the question, not integrity/process/path/ownership checks. `--dry-run` previews without activation; legacy undo rejects it rather than silently mutating. Every recovery attempt preserves current scoped files/metadata centrally before overwriting, including retries. Retrying `undoing` resumes its already confirmed target. Required references remain checked; unknown metadata cannot be bypassed merely by confirmation.

A caught apply failure attempts the complete recorded pre-apply scope. Unresolved apply/undo retains blocking journal/pending coordination. Keep all recovery artifacts and inspect stale-lock ownership; do not blanket-delete locks, pointers, payloads or pending records. Savegames/downloads and arbitrary external hook output outside selected roots are not included. Ordinary file-only points have no Vortex DB scope.

## Earlier differential recovery

Existing schema 1/2 and schema-less journals keep their original target-volume `before/`/`prepared/` move workspaces and original override requirements. Their file/DB conflict restrictions remain; they are not retroactively made complete recovery points. Existing schema 2 metadata inverse precedes legacy file reversal and preserves unrelated DB edits. Do not manually relocate older workspaces or use whole-DB restore to bypass a pending compound operation.

Standalone `--output-game` still prepares an independent game tree and publishes it by rename; it creates no live undo point. Snapshot/source safety, reparse rejection, checksums, process guards and capacity checks remain in force.

## Guarantees not established

The tests do not establish durability under sudden power loss, safety against malicious concurrent filesystem manipulation, authenticity of imported snapshots, exhaustive external metadata validation, or Steam's future behavior. Snapshot verification does not prove that the game/mods/saves will run correctly. Relevant synthetic failure tests are listed in [testing.md](testing.md).
