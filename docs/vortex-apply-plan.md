# Managed apply: state-named Vortex profiles

Status: **offline implementation with package reconstruction**, 2026-12-12. `--apply STATE --sync-vortex` creates and selects a new profile while Vortex stays closed. Format 3 snapshots can reconstruct fully captured installed packages; older formats retain strict matching. Combined deployment remains **proposed**. Runtime behavior lives in [ncr.py](../ncr.py), [managed.py](../ncr-vortex/managed.py), [reconstruct.py](../ncr-vortex/reconstruct.py) and [offline.cjs](../ncr-vortex/resources/offline.cjs); new applies use [central restore points](restore.md); persisted fields belong in [state schema](state-schema.md#central-recovery-journal-schema-3).

The maintainer required restoration after captured mods are removed, updated or edited. [Package reconstruction](#package-reconstruction-2026-12-12) implements that requirement for supported format 3 registration data and complete saved package directories. Corrupt/incomplete snapshots and unsupported registration still fail; checks are not bypassed.

## Implemented CLI and scope

```powershell
ncr --apply STATE --sync-vortex --dry-run
ncr --apply STATE --sync-vortex
ncr --undo RESTORE_ID --dry-run
ncr --undo RESTORE_ID
```

Use the original `--store`, game/staging/settings and Vortex overrides again for undo. `--vortex-backups DIR` selects shared offline/deploy coordination (and the old format backup root). New core native backup payloads are grouped centrally under the restore ID. Optional existing `--sync-steam` remains supported. `--vortex-profile` is capture-only; managed apply always creates a new profile. `--output-game` and `--deploy` are rejected with this mode. Apply performs no extension installation or Vortex launch. Central undo previews the scope and asks before overwriting; explicit `--yes` supports automation.

Dry-run validates snapshot payloads, current manager records, shared staging and planned metadata. It creates neither a profile nor durable backup/workspace. Protected temporary DB copies/read leases are still necessary; a successful preview does not qualify capacity, preparation or activation. A real attempt can create a private backup-root directory before preflight completes, but rejected preflight creates no database backup or live file/profile changes.

Ordinary file-only apply keeps its whole-tree staging reconciliation. Snapshot schema 1 and component formats 1/2 remain readable; sync requires valid schema 2 profile metadata without fallback or migration. This mode is same-root restoration, without downloads, installer replay or portable root mapping.

## Strict preflight and shared library

Before activating files, all formats use checks 1, 2 and 6 below. Formats 1/2 additionally require strict matching in checks 3-5; format 3 uses the reconstruction policy below, while preserving the same unknown-root/manifest, path, integrity, process and pending-operation defenses:

1. Require closed Steam/Vortex/game/REDmod/launchers, the supported Vortex 2.12 executable and pinned offline runtime. Check pending file recovery, database writes and native deploy coordination. Reject foreign/dangling active profiles, an active/next transition or enabled current profile features requiring profile-local hooks.
2. Require the persisted Vortex game/staging roots to equal NCR's selected roots and an existing Cyberpunk profile. Initial game setup is outside this adapter. Validate safe paths, disjoint mutation/backup targets, a fresh reserved profile ID/folder and reader limits for the planned additional profile.
3. Join captured manager rows by **exact instance ID**. Every captured manager row, including disabled ones, must still be installed at the same safe installation path; known version declarations must not conflict. No missing registry reconstruction. Unknown optional versions are reported; file hashes remain the evidence for matching payloads.
4. Check the complete captured namespace of each instance: file paths, hashes and directory names must match live staging, including unexpected files. Reject enabled references without manager records or usable captured files, and ambiguous/overlapping live namespaces. Keep disabled orphan references as stale flags, without inventing installations.
5. Hash all captured staging files and require mod/unattributed payloads to match live bytes. The narrow exception is Vortex's root-level `vortex.deployment.[TYPE.]json`/`msgpack` backup naming (optional TYPE: ASCII letters/digits/underscore/hyphen): preserve the current file or absence, since deployment rewrites/removes it. Snapshot bytes still undergo integrity checking. Never exempt a manager-owned namespace, a recorded game-link source, nested same-name files, unknown root files or a directory masquerading as a manifest. **Do not write staging.** Additional current instances/files outside captured namespaces remain installed; omit their flags from the new profile. An empty captured profile is valid, subject to the same library checks.
6. Prepare verified game/settings/optional Steam changes and actual recorded hardlinks, then recheck process absence and live tree/database fingerprints before activation. Capacity failures precede activation; retain before-images and recovery pointers.

Game files change globally as part of file restore; existing profile objects and manager records remain intact. Format 3 can add isolated package registrations and their saved per-mod rules/type data. Complete game load order, collection semantics and arbitrary third-party profile hooks are not reconstructed.

## New profile and offline selection

| Item | Implemented treatment |
| --- | --- |
| ID and display name | Fresh UUIDv4 as 32 hexadecimal characters; check against every game's existing profile IDs and refuse a collision before activation. Never reuse the source profile ID. Use `state.id` if free among Cyberpunk names, otherwise the first free suffix `-0`, `-1`, etc., ignoring case and filling gaps. Only for a label exceeding 256 characters, shorten the base to fit the suffix; the snapshot ID stays unchanged. Preview, completion and the journal show the actual reserved name/ID. |
| Raw flags | Saved true/false remain explicit Booleans; format 3 maps reconstructed IDs consistently. Saved absence/null remains omitted, effectively disabled. Disabled profile-only references are retained; enabled orphans fail. |
| Timestamps | New `lastActivated` and only the corresponding enabled/disabled transition timestamp use apply time. Original transition times were not captured. |
| Features and folder | Empty feature semantics; no cloning of source saves/settings features. No profile folder is created by NCR. Vortex's inspected profile refresh creates it lazily. New central undo preserves later profile-local contents before restoring the complete recorded profile-file tree; older schema 2 undo still refuses unexpected/nonempty profile folders. |
| Atomic selector batch | Create profile and set active ID, next ID, last-active Cyberpunk ID and game-wide pending-deployment flag together. Existing profiles/games/manager records remain unchanged; format 3 can register new isolated packages in the same batch. |

New profile objects are persisted as primitive leaf records, matching Vortex's inspected state-diff serialization. Empty objects need no rows; verification normalizes absent empty `features`/`modState`. Existing supported parent blobs are edited in place, avoiding overlapping ancestor/descendant rows.

Each apply has its own ID even when applying the same state repeatedly. Central recovery binds the saved display name (including a canonical numbered suffix) to the unchanged source state ID. Undo follows the reserved ID and restores the pre-apply metadata scope; an older same-named/base-named profile remains present. Undo newest first. A dry-run does not reserve a name or ID, so a later apply may report a different result if the database changes.

**Selected offline** means durable metadata visible to Vortex on a later start. Native profile-switch hooks are not executed. Equal active/next IDs avoid deliberately queuing an incomplete transition. A later user-initiated Vortex startup, switch, deploy or purge is a separate operation and can change files under autodeploy. This implementation makes no promise that a later Vortex start is passive.

## Ordering, failure and undo

New operations use central recovery schema 3: capture the complete pre-apply file inventory, reuse protected identical saved contents and preserve additional originals; capture/qualify the managed native before-image; publish journal/pointers; activate/verify files; create/select the new profile and save its post-scope digest. Vortex stays closed. Formats 1/2 remain validation-only for staging; format 3 can add isolated reconstructed packages before the guarded registration/profile batch.

New central undo can reconcile later native deployments, installs/removals, profile/status changes and file edits within the recorded scope. It always displays the pre-apply timestamp, roots and later changes and asks `[y/N]`; `--dry-run` previews, `--yes` explicitly confirms. Current scoped contents/native data are preserved centrally before every recovery attempt. File reconciliation precedes the guarded supported Cyberpunk metadata restoration. Other games/accounts remain untouched. Existing legacy/schema 2 readers retain their earlier differential restrictions; no real artifacts are migrated.

[restore.md](restore.md) owns scope, content pinning, capacity, ordering, protection and confirmation. Unresolved apply/undo remains blocked by journals/pointers and the typed DB pending record. Missing/corrupt originals, running clients, foreign paths and newer restores cannot be overridden by confirmation. Recovery is resumable, not an atomic filesystem/database transaction.

## Evidence and remaining qualification

Synthetic Windows tests cover leaf/parent-blob storage, exact/absent flags, empty profiles, strict mismatches, unchanged staging, real test hardlinks, optional Steam sync, old states/components, dry-run, backup corruption, conflict refusal, interrupted file activation, lost DB acknowledgement/read leases, planned reader-limit refusal and blocked/resumable inverse. Owning commands and test prerequisites are in [testing](testing.md); manual cases are in [TESTS.md](../TESTS.md#managed-offline-apply-qualification).

Official [profile reducers](https://github.com/Nexus-Mods/Vortex/blob/master/src/renderer/src/extensions/profile_management/reducers/profiles.ts), [selection reducers](https://github.com/Nexus-Mods/Vortex/blob/master/src/renderer/src/extensions/profile_management/reducers/settings.ts), and [profile lifecycle](https://github.com/Nexus-Mods/Vortex/blob/master/src/renderer/src/extensions/profile_management/index.ts) were consulted. Installed 2.12 source maps were inspected read-only for selectors, `refreshProfile`/lazy folder creation and `computeStateDiff` leaf persistence. Upstream master is reference material, not a version guarantee. These checks do **not** substitute for a real first-start/profile-visibility trial. No actual Vortex data or application process was used by the automated tests.

Manifest classification was verified against installed 2.12 `activationStore.manifestPaths`/`saveActivation` and the official [activation store](https://github.com/Nexus-Mods/Vortex/blob/master/src/renderer/src/extensions/mod_management/util/activationStore.ts). The staging MessagePack file is a deployment-manifest backup containing deployment time/file records; native deployment can rewrite/remove it without changing package bytes. NCR preserves that current manager bookkeeping rather than comparing it as package identity or restoring an obsolete backup. This does not claim that current deployment metadata agrees with restored game files or that a later Vortex operation will preserve them.

## Centralized restore points and extended undo

Implemented following the maintainer's 2026-12-11 decision: all new live points group durable journal/inventory/retained originals under `--store/restore-ID`, with protected content reuse rather than a mandatory extra physical full copy. Same-volume placement is recommended; the cross-volume copy strategy is covered synthetically. Small target-local coordination pointers and temporary incoming activation files remain. The [restore contract](restore.md) owns exact layout, retained undo attempts and limitations. Real cross-volume hardware and the new recovery flow after actual Vortex interaction remain separate qualification; isolated tests do not establish unconditional recovery after lost backup media.

## Package reconstruction: 2026-12-12

New capture writes component format 3 with an allowlisted registration capsule. The offline source audit used Vortex commit `a1de492abd5e1a6a93c3ff53fe042023e1537167`: [IMod and rule types](https://github.com/Nexus-Mods/Vortex/blob/a1de492abd5e1a6a93c3ff53fe042023e1537167/src/renderer/src/extensions/mod_management/types/IMod.ts) define mod type, installation path, installed attributes, rules, file overrides and INI choices; [reference matching](https://github.com/Nexus-Mods/Vortex/blob/a1de492abd5e1a6a93c3ff53fe042023e1537167/src/renderer/src/extensions/mod_management/util/testModReference.ts) distinguishes local IDs, cached ID hints and reference tags. These are native storage contracts, not a public offline installation API or proof of native lifecycle compatibility.

The implemented plan is read-only until ordinary central apply activation:

1. Verify all saved package bytes. Reuse an original instance only when its saved registration, package files and directories match. Otherwise prepare a separate `ncr-<digest>` instance/path derived from the immutable metadata and source ID. Require an installed state and captured package directory, including empty directories. Never overwrite another version's package, registration or profile flags.
2. Clone dependent captured instances when their rules must point to a reconstructed instance. Map local rule IDs/ID hints, reference tags and new-profile flags together. Assign separate tags to clones so existing profiles retain their original tag targets. Ambiguous tag ownership fails. Existing objects are not edited to redirect another profile.
3. Reuse an already matching reconstructed instance on repeated apply. An occupied identity/path with different content is preserved; try the base name and up to 256 numbered alternatives, then fail before mutation if none is usable. Recompute dependent IDs/tags when an alternative is chosen. Unknown staging-root payloads and ownership files still require matching bytes; known root deployment backups retain their current state. Additional live packages remain installed and are omitted from the new profile's flags.
4. Prepare new staging files from independent snapshot contents; rebuild actual game hardlinks to mapped sources. Rewrite only captured game deployment-manifest `source` fields needed by that mapping, validating game/staging/target roots first. Snapshot bytes stay unchanged. Current root-level staging deployment backups are not replayed.
5. Central schema 3 records the full pre-apply files, package absence/presence and native scope before effects. New plan version 2 publishes files before one guarded registration/profile/selector batch. Failures reverse the complete recorded scope; uncertain inverse retains blocking journal/pending evidence. Undo restores the previous newer package or original absence and preserves the current scope before recovery. No Vortex startup or native deployment is performed.

The new tests in `PackageReconstructionTests` cover removed/updated/additional packages, disabled and empty packages, absent flags, safe side-by-side identities, remapped rules/tags/type/choices, no-mutation preview/corruption refusal, repeated reuse, lost commit acknowledgement, pending inverse recovery and occupied identities and updates to previously reconstructed dependencies. Existing strict tests explicitly retain format 2 fixtures, and format 1/legacy readers remain tested.

Limits: old formats 1/2 do not contain enough historical registration data and retain strict matching; no facts are invented or states migrated. Collection reconstruction, archive/download restoration, dependency installation, complete game load order and arbitrary extension-specific attributes/hooks are unsupported. Unknown account/download fields are not captured. Successful isolated tests qualify the file/DB contract, not actual first-start/deploy/purge behavior; native qualification remains a separate authorized trial.

## Proposed later: combined native deploy

`ncr --apply STATE --sync-vortex --deploy` remains unavailable. Reuse the existing [native whole-profile deployment](vortex-deploy.md), with an internal validated lock handoff and a request bound to the reserved profile/state/status digest. Do not add a custom engine or public ignore-lock bypass.

Native deployment can modify files outside the differential apply plan. Central restore points provide recorded originals and content reuse, but combined native execution still needs its own lock handoff and timeout/crash qualification; no new native launch is enabled here. Unknown native completion stays blocked without automatic replay/rollback claims. Qualify startup/hooks, enabled/disabled cases, captured-intent/file disagreement, dialogs/cancellation/crashes and independent file/hardlink evidence. Existing standalone deployment tests must remain green. Format 3 package coexistence is qualified synthetically; portable mapping, complete game load order and saves remain separate work.
