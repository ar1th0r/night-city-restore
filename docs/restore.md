# Central restore points and extended undo

New live applies write central recovery-journal schema 3. This covers ordinary file apply and opt-in managed apply. Existing schema 1/2 and legacy journals keep their original undo readers and limitations; no real artifacts are migrated. Snapshot schemas 1/2 and metadata component versions 1/2/3 remain readable. Implementation: [restore.py](../src/night_city_restore/core/restore.py), [managed.py](../src/ncr_vortex/managed.py), [offline.cjs](../src/ncr_vortex/resources/offline.cjs). Persisted fields are owned by [state schema](state-schema.md#central-recovery-journal-schema-3).

## User workflow

```powershell
ncr --apply STATE --sync-vortex --dry-run
ncr --apply STATE --sync-vortex
ncr --undo RESTORE_ID --dry-run
ncr --undo RESTORE_ID
```

Reuse original store/game/staging/settings and Vortex overrides. `--sync-vortex` is not an undo flag; the journal decides whether metadata is included. `--yes` explicitly answers the undo confirmation for automation. It cannot bypass locks, running clients, newest-first order, missing originals or checksum/path failures. Legacy undo rejects `--dry-run` before executing any effects.

An applied central point always asks before overwrite, naming the timestamp immediately before that apply. It lists captured roots, later added/removed/changed files/directories and whether supported metadata changed. Normal output shows at most 50 later changes; `--dry-run` shows all entries. The overwrite warning explains that later mod installations/removals, flags and file edits in the scope will be reverted. It recommends cancelling and running `--safe`, or `--safe --sync-vortex`, with original overrides if the current setup should remain a normal reusable snapshot. Empty/negative answers leave live data and journal status unchanged. EOF/noninteractive input requires explicit `--yes`.

The current state is additionally preserved under an `undo-*` attempt before each recovery activation, including retries. This is diagnostic/recovery storage, not a normal `state-*` snapshot or an implemented undo-of-undo command. The first preserved attempt stays referenced; retries append attempts. Interrupted recovery resumes its previously confirmed target without a second prompt.

## Recorded scope

All new points record game, staging and the selected settings path, including settings absence and empty directories. Optional Steam sync adds its appmanifest. Managed points also record the entire selected Vortex `cyberpunk2077/profiles` tree and supported Cyberpunk metadata.

Managed metadata recovery restores all original Cyberpunk profile objects and manager mod records, the original active/next/last-active selection, recorded install/discovery roots, the game's deployment fields (including pending/purged/counters), and the supported game-keyed load-order subtree when present. New Cyberpunk profile/mod records are removed and old ones reconstructed from the point's database backup. Other games, account data and global downloads are preserved. This is a scoped logical batch, not a whole-database rollback. Unknown third-party/global data outside these paths are not promised recovery. Format 3 managed apply can add reconstructed package instances and saved per-mod registration/rules. Their original absence is in the pre-apply inventory/native scope, so undo removes them from the active scope and restores any newer existing package/profile state. Earlier metadata formats retain strict matching.

Ordinary file-only apply has no database before-image/metadata recovery. Savegames, download archives, other external configuration and unrelated directories outside captured roots are not included. Running clients must be closed. Recovery never starts Vortex or deploys; a later Vortex start may autodeploy and is a separate action.

## Storage and reuse

```text
STORE/
  state-.../
  restore-ID/
    restore-ID.json
    inventory.json
    reused/<sha256>
    originals/<group>/<path>
    generated/...
    vortex/state.v2/...          # managed points only
    vortex/database.json
    undo-<id>/...                # preserved pre-undo attempts
```

The operation directory has a current-user-only Windows ACL. Native backups may contain unrelated account-bearing data; keep this directory private. `--vortex-backups` remains the shared offline/deploy coordination root (and the old format's backup root); new core native backup payloads live inside the central point, regardless of that coordination override.

Every before-file is hashed. Identical `(size, SHA-256)` contents already in the target snapshot are pinned into `reused/` by hardlink on the store volume, avoiding another physical payload copy and surviving deletion of the original snapshot pathname. Saved content is marked read-only, which also makes the corresponding linked snapshot file read-only. This is not a security boundary against an owner deliberately clearing attributes; hashes are verified before recovery. Never link an original backup to mutable live data: detected live aliases or incompatible volumes use independent checked copies instead. Unique additional originals are copied once, with all matching inventory entries referencing those bytes. A changed large file needs its complete original, not binary deltas; low overlap can require storage approaching a full backup.

Pre-undo preservation can also reuse still-valid target-snapshot contents. Missing or corrupt optional reuse candidates fall back to copying the readable current file; required pinned originals must pass integrity checks. Hashes are corruption checks, not signatures or mathematical collision-free identity. There is no automatic garbage collection/removal of referenced content.

Recommend keeping `--store` on the installation volume, but another volume is supported by checked copies and target-volume incoming preparation. Large durable before-images and preserved conflicts remain in the store. Small `.<target>.ncr-RESTORE_ID/journal.json` pointers remain beside targets for cross-store pending/newest detection. Target-local `prepared/` contains only short-lived incoming activation files, never retained before-images, and is removed after an attempt. Do not remove pointers/journals merely to bypass recovery.

## Ordering and interruption

1. Keep the existing store, target, private DB coordination and closed-client guards. Strictly verify snapshot/managed library input before activation. Hash the complete original scope, preserve immutable originals and publish the inventory checksum.
2. Capture the private native DB before-image for managed apply. Publish central journal and target pointers, then record `installing` before file effects.
3. Prepare changed incoming files/hardlinks on target volumes. Recheck file/directory identity, timestamps/types/attributes and clients before effects. Reconcile files with atomic same-volume replacements and guarded deletes/empty-directory removal. Verify final hashes/structure/links.
4. Create/select the new profile with the existing guarded native batch; save a post-apply scope digest and finish `applied`. Caught failures attempt full pre-apply file recovery and scoped DB recovery. Uncertainty retains `installing` and typed pending coordination for explicit undo.
5. Undo verifies all required original references/native backup data, original paths and newest ownership before preview. After confirmation it preserves current files/native DB and rechecks clients plus file/directory stability before recording `undoing`. A change during preservation aborts before recovery activation; retain the attempt and inspect/retry. Otherwise reconcile the complete pre-apply inventory and restore the supported native metadata scope. Verify and mark `undone`; retain central artifacts.

This is resumable recovery, not an atomic transaction spanning filesystem and DB. Files are recovered before native metadata in schema 3. Corrupt/missing originals, unsupported paths/reparse points, inaccessible volumes and running clients fail closed. Cooperative stale locks need owner inspection; no tool can guarantee recovery after loss of required backup media or malicious simultaneous writes. Real cross-volume hardware and full Vortex lifecycle qualification remain separate from synthetic tests.
