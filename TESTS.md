# NCR and ncr-vortex validation

Current command reference: [ncr-vortex](ncr-vortex/README.md). Technical write/recovery contract: [offline adapter](docs/vortex-offline.md). Complete private dependency preparation: [setup](docs/setup.md).

## Automated checks

```powershell
python -B -m unittest -v
python -B -m unittest -v test_ncr_vortex_db
python -B -m unittest -v test_ncr_vortex_apply
python -B -m unittest -v test_ncr_mods.SnapshotModsTests
python -B -m unittest -v test_ncr_install
.\ncr-vortex.cmd --help
```

Tests create synthetic game/staging trees and LevelDB databases. Native DB tests require Windows/Node and existing classic-level 3.0.0 in `NCR_VORTEX_RUNTIME` or the test runtime fallback. They explicitly skip if dependencies are missing; a skip is not qualification. CI prepares the pinned library in its temporary runtime first. No automated test starts Vortex or copies actual account data. Setup unit tests mock downloads/package installation and user-PATH changes; a separate disposable setup smoke check must use an explicit temporary target and `--no-path`.

## Manual test order

Use a dedicated account/VM and synthetic roots for writes, faults and full restore. An explicitly authorized normal-account read/capture trial needs a separate Vortex backup, correct roots and enough snapshot space. Keep the manager closed; do not make real write experiments merely to test plumbing.

| ID | Test | Expected result |
| --- | --- | --- |
| V1 | `--help`, `--version`, then `list-profiles` | Commands work through checkout and installed launchers; help/version need no runtime/database. Saved target-game profile IDs match expectations. No Vortex startup. |
| V2 | Three mod lists for the same profile | Exact true, explicit false and absent entries remain distinct; all manager records and stale profile-only references are visible. Original database hashes/fingerprints unchanged. |
| V3 | `backup` | New private complete backup ID; source unchanged. This backup may contain credentials, so do not publish it. |
| V4 | Hold a synthetic DB lock / simulate a running Vortex | Read/write refuses before original mutation. A rejected native opener can still touch diagnostic files; capture must reject source drift. |
| V5 | Enable/disable multiple synthetic IDs or mixed `set-mods` | Backup before writes; one batch; only selected-profile flags/transition timestamps and the game-wide pending-deployment hint change. Active selection, other profiles/games and opposite timestamps remain intact. |
| V6 | Unknown, duplicate, delimiter-bearing IDs; malformed booleans/JSON; no-op requests | Invalid changes fail before writes; no-op requests introduce no entries/timestamps or backup. |
| V7 | Full `restore BACKUP_ID` on synthetic data | Pre-restore backup exists; complete logical DB matches the selected backup, including unrelated test records. It intentionally affects every profile/game in that backup. |
| V8 | Failure/cancellation before and after commit | Pending record/backups survive; further writes are blocked. Restore the exact recorded backup; never delete active locks/pending files to unblock writes. |
| V9 | Snapshot capture/verify and `--mods STATE` | Metadata format 3, no Vortex start, correct historical flags/payload evidence. Schema 1 shows unknown profile facts; earlier format 1 remains readable. No live hydration or report writes. Corrupt required metadata fails. |
| V11 | Explicit native deployment extension | Test the private handshake, expected flags, wrong-profile rejection, busy wait, callback failure, target lock/missing journal rejection, cancellation and uncertain timeout/no replay with synthetic data. Manual real-Vortex qualification follows below. |
| V10 | Private setup in an explicit disposable target with `--no-path` | Pinned Node/hash/native addon verified, private Python/CLI works, no global package/PATH changes. Failed setup does not publish an incomplete release or delete prior complete releases. |

## Autodeploy boundary

Do not append “open Vortex and inspect” as a harmless final step. Autodeploy is expected to be enabled for many users; opening Vortex/selecting a profile may immediately change game/staging deployment. The maintainer selected explicit native deployment through the optional extension; its manual qualification is below. Managed offline apply has its own checklist below. Any UI/deploy trial needs an explicitly selected environment, backups and expected file effects, without silently changing automation settings.

## Snapshot inspection only

`ncr --mods STATE --store STORE [--json]` needs no Vortex, Steam or Node and permits current clients to remain open. Check all three captured metadata versions, a legacy state, a captured empty profile, missing manager references, missing/empty staging payloads and unattributed files. Invalid modifiers fail before discovery/locks. Missing/corrupt required components fail without partial output or legacy fallback. Inspection preserves bytes/mtimes and hashes metadata only; `--verify` owns full payload hashing.

## Historical archive

The [bridge ZIP](archive/README.md) contains the abandoned startup tools and complete old research/test instructions. They are not active setup/capture tests. Existing external user-installed extensions, private sessions and prior recovery artifacts were not deleted by the repository cleanup.

## Explicit native deploy: manual qualification

The new [deploy extension](docs/vortex-deploy.md) is not the archived capture bridge. Full native qualification is pending; automated tests use fake Vortex APIs and synthetic files only.

1. Keep game/REDmod closed and preserve separate database plus game/staging backups. With Vortex closed run `.\ncr-vortex.cmd install-extension`; confirm that Vortex permits/loads `NCR Explicit Deployment` on the next normal start. Do not copy the archived extension over it.
2. With the intended Cyberpunk profile last active, run `.\ncr-vortex.cmd deploy PROFILE_ID`. Expect normal visible startup if closed, progress on stderr, a successful native callback/cleared pending flag and Vortex remaining open. If the extension needs enabling/restart, finish that once and retry only after checking `deploy-status`.
3. Close Vortex, enable the exact Autoloot ID with `--deploy`. Expect the backed-up database change followed by native deployment. Independently check all 32 known staged package files at their game-relative paths and actual `samefile`/native hardlink identity. The CLI's completion flag alone is not that independent audit.
4. Close Vortex, disable the same ID with `--deploy`; check the 32 package links are gone, staging files remain and runtime-created logs/config/database files are preserved. No game launch, rollback or snapshot apply is needed.
5. Omit `--deploy`: profile flags/UI must change without an implicit Vortex start. The earlier real test confirmed startup alone did not apply those offline edits; manual deployment did. Leave list commands read-only.
6. For standalone `deploy` while Vortex already runs, expect no offline DB opener or extra managed instance. A different active profile or pending switch must fail without selecting another profile. A busy host waits; do not inject faults or conflicting operations into real data to test failure handling.
7. On user-dialog/timeout/native error inspect `deploy-status` and Vortex first. Flags may already be saved; there is no automatic file/database rollback. Run `deploy-status --clear` only after closing Vortex and request expiry when you explicitly choose to clear coordination, retaining diagnostic records. It does not undo deployment.

Startup regression: with the default data root, the launcher must invoke Vortex without `--user-data`. The first live trial showed that explicitly repeating the default root caused Vortex 2.12 to attach its own database twice and fail on LOCK. Distinct custom data roots are not complete isolation; repeat the normal-account native trial after the argument fix, preserving pending operation evidence.

Live checkpoint (2026-12-11): after the default-root startup fix, the maintainer's standalone `deploy` reached `succeeded`. Read-only follow-up confirmed 32 Autoloot game files, 32 actual hardlink pairs and 32 deployment-manifest entries. This completes the basic default-root startup/extension/native-callback trial; it does not establish a fresh disabled-to-enabled transition. The subsequent combined Autoloot trials in steps 3-4 passed; see the transition checkpoint below. No game was launched and no snapshot was applied.

Combined transition checkpoint (2026-12-11): steps 3-4 passed for Autoloot on the observed installation. Both operation results were independently read as `succeeded` with the expected false/true flags. Maintainer screenshots confirm `init.lua` removal/restoration and correct Vortex Disabled/Enabled status; final agent inspection confirms all 32 package files and hardlink pairs restored. The running-manager guard also refused the first enable attempt. Broader multi-mod/failure/installation qualification remains open; no actual game was launched. Implementation and automated test files were unchanged for this checkpoint.


## Managed offline apply qualification

Run `python -B -m unittest -v test_ncr_vortex_apply` first with the existing pinned test runtime. All fixtures, DB writes, hardlinks and fault injection are temporary. Tests replace process/version checks only for synthetic fixtures, never to permit access to an actual installation. Reuse **all** selected store/game/staging/settings/DB/runtime/Node/executable/backup overrides for apply and undo.

For repeated applies, take the newly created profile ID from the apply output or `vortex.plan.profile.id` in its new central journal. Do not select by the original state name alone: an older base-named profile can coexist with newer numbered profiles. Deploy/enable must target the new ID; after undo, the older pre-apply profile should remain and regain its recorded selection/status.

| Step | Isolated check and expected result |
| --- | --- |
| A1 | Capture `--safe --sync-vortex` with true, false, absent and disabled-orphan entries. Record original DB/game/settings inventories and actual link identities. Never derive flags just from staging contents. |
| A2 | Add a separate current-only manager instance/payload. Preview `--apply STATE --sync-vortex --dry-run`: actual reserved profile name/new ID and preserved library extras are reported. No durable DB backup, journal, workspace or profile is created. |
| A3 | Run real managed apply on those synthetic roots. Profile ID is fresh; name is the state ID or the first free numbered label. Raw flags match; active/next/last-active IDs agree and pending-deployment is true. Existing profiles, other games, registry and staging bytes stay intact. Game/settings restore; recorded hardlinks are actual links. Vortex does not start. |
| A4 | Undo immediately with the printed restore ID and original overrides. Central points require confirmation; original selection/pending values and pre-apply files return, and the new profile disappears. Other games/accounts remain current. Earlier file-only journals and metadata format 1 remain readable. |
| A5 | For legacy metadata formats 1/2, changed/missing captured packages still refuse. For format 3, exercise reconstruction in A10 instead. Enabled saved orphans, foreign active games, pending switches, unsupported profile features, corrupt snapshots and unsafe/occupied reconstruction namespaces must refuse before live changes. Do not construct these failures in real data. |
| A6 | Inject file activation and DB acknowledgement/inverse failures. Known effects reverse; uncertain effects retain the journal/pointers and typed pending. Standalone whole-DB restore must refuse that managed pending record. NCR undo resumes without duplicate profiles. Exercise both central schema 3 and earlier schema 2 readers. |
| A7 | Change owned selectors/profile, add profile-local data, edit game/settings/Steam data or add game directories after a completed apply. Central undo previews the changes, refuses unconfirmed overwrite and restores the original scope after confirmation while preserving current data. Earlier schema 2 undo retains its conflict refusal. Corrupt required backups/foreign paths still refuse. |
| A8 | Change/remove known root-level staging deployment manifests after synthetic capture. Managed dry-run/apply preserve their current state while checking saved hashes; central undo restores their actual pre-apply state. Changed same-name mod files, manager-owned paths, recorded game-link sources, unknown root/ownership files, corrupt saved manifests and directory impostors must still fail preflight. |
| A9 | Seed case-insensitive base-name and numbered-name collisions: choose `-0` first, then the first unused number. Repeated apply uses distinct IDs; newest-first undo preserves earlier profiles/selection. Test the 256-character label limit and foreign-game names separately. A forced UUID collision, including another game's ID, must refuse before live changes. |

A10: with generated native databases and synthetic roots, capture format 3, then remove/update/edit installed packages and add a separate package. Preview must not mutate live data. Apply must retain current library instances, register independent saved versions, map raw flags/rules/tags and deployment-manifest sources, and create actual game hardlinks. Confirmed undo must restore the complete pre-apply scope, including package absence. Exercise repeated reuse, occupied identities, lost acknowledgement and retained pending inverse recovery; legacy fixtures remain strict. Collections and arbitrary hooks are not qualified by these tests.

**Separate manual first-start gate, not performed by automated tests:** prefer an explicitly selected disposable Windows account/VM with its own Vortex configuration and synthetic game/staging roots. Any trial on an actual installation requires specific authorization and separate backups. After A3, verify selection and profile visibility on the first normal Vortex start, lazy profile-folder creation, no incomplete transition, and unchanged old profile-local data. Assume autodeploy may run; inventory file effects rather than describing startup as read-only. Keep automation settings unchanged. Close Vortex before recovery inspection. For new central points, follow the preview/confirmation checks below; earlier journals can intentionally refuse later conflicts. Never delete conflicts or journal evidence to bypass recovery guards. The bounded authorized trial below qualifies one observed workflow; broader manual cases and combined managed deployment remain separate work.

### Format 3 reconstruction: live checkpoint 2026-12-12

The maintainer explicitly selected a backed-up normal-account Windows Steam installation with expendable mods and performed the successful live commands manually. The trial used Cyberpunk 2077 2.51, Vortex 2.12.0 and reconstruction runtime revision `2c2c8a52b3e97a1a9b548417cc53bc5bc7b2f033`. Automated tests remained synthetic; this separately authorized trial is not general permission to use actual installations for validation. Personal paths, profile/package IDs, database backups and screenshots are excluded from this public checkpoint.

| Phase | Observed result |
| --- | --- |
| Capture | New `--safe --sync-vortex` state reported snapshot schema 2 and mod-metadata format 3. Full saved-payload SHA-256 verification passed. |
| Change live setup | Package A changed to another version and its saved version was uninstalled; B was uninstalled; new package C was installed/enabled. A's live version change was a downgrade, not a separately tested upgrade. Offline lists confirmed the declarations/flags, then standalone native deployment succeeded. |
| Preview and apply | Managed dry-run planned two reconstructed registrations and 52 staging files, retaining existing library packages. Real apply created/selected a new state-named profile and a central schema 3 restore point. A's saved version and B were installed/enabled as isolated instances; A's other live version and C remained installed/inactive in the new profile. |
| Files before Vortex startup | A maintainer-run read-only check matched all 52 reconstructed files against snapshot sizes/SHA-256, confirmed 52 actual game/staging `samefile` hardlink pairs, and confirmed those live files did not share file identity with snapshot payloads. Apply removed 24 deployed C files from the game tree while retaining C's staging package. |
| First start and native deploy | Separate `ncr-vortex deploy PROFILE_ID` opened Vortex for the new active profile. Status reported `succeeded` and `started: true`; UI screenshots showed A/B enabled and C disabled. With Vortex closed again, the same 52-file/hash/hardlink check passed unchanged. |
| Undo | Preview reported two changed deployment manifests, a profile-tree directory entry and changed native metadata; 134 entries required reconciliation with the pre-apply inventory. Confirmed undo completed after preserving current scoped data. |
| Final checks | Offline lists showed the original profile active, the new profile absent, A's other live version active, B uninstalled and C active. Both reconstructed staging directories were absent. The maintainer then reopened Vortex and confirmed the expected state; a later read-only journal check confirmed `undone`. |

The trial also exposed an installed deploy-extension mismatch. The deploy guard refused before starting that operation. With Vortex closed, only the old NCR deploy-extension directory was moved aside for retention and the checkout's extension was installed; the subsequent native deployments succeeded. A historical package ID retained an older version string, so the saved metadata `version` field and file hashes, rather than the display name alone, established the captured version.

This qualifies capture, version coexistence, reconstruction after uninstall/version change, additional-package retention, first-start/native deployment and confirmed undo for this observed setup. No game launch, save loading, native purge, arbitrary hooks, crash/power-loss trial or physical cross-volume trial was performed. After undo, status/absence and UI checks passed; no additional independent full live-tree hash audit was performed. Broader compatibility, reference/collision variants and failure recovery retain their separate synthetic/manual qualification requirements.


## Central schema 3 undo qualification

Run `python -B -m unittest -v test_ncr_restore` with the isolated runtime, plus the full suite. Core/legacy fixtures remain synthetic. New central tests cover original preservation/reuse, snapshot pathname removal, live hardlink edits, corrupt references, later install/uninstall/enable/deployment edits, absent settings, profile-local files, other-game/account preservation, cross-store newest ownership without the marker, interrupted apply/undo, interactive decline and explicit confirmation. Cross-volume rename refusal is simulated; a real second-volume trial remains manual.

For an explicitly selected disposable environment:

1. Capture a state and record the actual current game/staging/settings/managed profile files and metadata. Include files differing from and additional to the snapshot. Apply with original path/runtime overrides. Expect `STORE/RESTORE_ID/` with a journal, complete inventory, reused contents, additional originals and managed native backup; target-local folders retain only small pointers after completion.
2. Install/remove/update synthetic packages, change profile flags and deployment state, edit/remove/add game/settings/profile-local files. Keep third-party writes outside the agreed roots out of the claim. Close all clients before undo.
3. Run `--undo ID --dry-run`. Confirm timestamp, roots and all later changes are reported without live writes. Run normal undo and answer no/empty: expect no live or status changes. If this setup should be reusable later, use `--safe`/`--safe --sync-vortex` with matching overrides before confirming.
4. Confirm with `y`, or explicit `--yes` for automation. Expect supported current scope preserved under `undo-*`, pre-apply file contents/absence/directories/hardlink identities restored and managed Cyberpunk profiles/manager/deployment/selection metadata restored. Other games/accounts remain current. A normal completed point always asks, even without later edits; interrupted `undoing` resumes its earlier confirmed target.
5. Inspect retained current files/native backup and verify original data. Check old schema 1/2/no-schema journals still use their original paths and refuse unsupported preview. Do not copy/migrate actual historical artifacts to construct tests. Keep all required points/private backups.

No real installation/Vortex process/DB was used for implementation tests. A completed synthetic run is not permission to run against the maintainer's original data.
