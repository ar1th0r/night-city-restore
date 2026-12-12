# Architecture

This describes the current implementation, verified from source. User workflows belong in the [README](../README.md); persisted contracts belong in [state-schema.md](state-schema.md).

## Continuation checkpoint: 2026-12-12

This is the repository's maintained context handover. Read it on a new chat, then only the references needed for the assigned task. It records decisions and evidence, not authorization to implement the backlog or mutate installations. Recheck Git/PR state before acting; dated checkpoints can become stale.

### Agent infrastructure and responsibilities

[AGENTS.md](../AGENTS.md) is the compact always-loaded router. Domain contracts below own technical detail; [roadmap](roadmap.md) owns proposed work, [testing](testing.md#git-and-remote-validation-checkpoint-2026-12-12) owns revision/test evidence, and [TESTS.md](../TESTS.md) owns manual qualification. Do not copy all of them into a new handover file.

| Role / workflow | Responsibility and communication |
| --- | --- |
| Maintainer | Sets product requirements, approves consequential scope/release choices, and reports specifically authorized manual trials. A reported trial is evidence for that case, not a general guarantee. |
| Primary Codex agent | Inspects code and current Git state, proposes bounded work, implements only authorized scope, validates and updates the owning documents. Reports progress and uncertainty in concise German. |
| [ncr-feature](../.agents/skills/ncr-feature/SKILL.md) | CLI/orchestration, Steam and packaging work; route recovery and Vortex portions to their domain workflows. |
| [ncr-state](../.agents/skills/ncr-state/SKILL.md) | Snapshot/marker/journal compatibility, central restore and undo contracts. |
| [ncr-vortex](../.agents/skills/ncr-vortex/SKILL.md) | Offline database/profile integration and explicit native deployment, including staging/link evidence. |
| [ncr-review](../.agents/skills/ncr-review/SKILL.md) | Requested reviews: evidence-based findings with practical impact and recommended fixes. Review alone does not authorize implementation. |

These skills are task workflows, not independently running agents or application services. There is no standing agent team or background NCR service. Do not infer delegation permission from the role table. The user communicates through the active chat; persistent decisions and validation belong in their owning repository documents. Global `breakdown` explains technical choices visually, and global `handover` maintains continuity; these user-installed skills are outside the repository and are not project runtime dependencies.

### Rules that matter when resuming

Follow root [AGENTS.md](../AGENTS.md) and [safety](safety.md). The user understands the product and prefers practical meaning first, short comparisons/diagrams, and implementation details only when needed. Use German in conversation; English in public documentation, code, identifiers and comments. Use explicit UTF-8 for text IO on Windows. Do not weaken existing guards to make tests pass.

The original handover preparation was limited to documentation and a global skill; its no-commit/push/merge restriction described that task. For subsequent work, follow the latest user request and the standing authorization in [AGENTS.md](../AGENTS.md#autonomy-and-authorization), rather than repeatedly requesting permission for routine Git completion. Merging into `main` is an explicit exception: report validation of the exact PR head and obtain the maintainer's merge approval afterward; never bypass branch protection. Current explicit task limits still apply. Roadmap ideas and the private backlog are not implementation instructions. Real-installation changes and releases require a specific request. Do not remove stale-looking locks, native pending records or recovery data to make a workflow continue.

### Architecture decisions and reasons

| Decision | Reason and boundary |
| --- | --- |
| Offline LevelDB-copy capture | Avoid Vortex/Electron startup, output-redirection failures and unintended startup effects. Read a protected copy under a native source lease; never treat copying a running DB as coherent capture. [Offline contract](vortex-offline.md). |
| Explicit deploy-only extension | Vortex's native engine owns conflict resolution/deployment. Offline flags and `needToDeploy` do not execute it. Normal visible startup is accepted; no custom deployment engine. [Deploy contract](vortex-deploy.md). |
| Separate `ncr-vortex` CLI/package | Exercise supported offline operations independently. Source directory/command uses a hyphen; installed Python import remains `ncr_vortex`. Preserve public entry points during refactoring. |
| New state-named profiles | Avoid editing existing profile objects. Use checked fresh IDs and numbered name suffixes. Existing packages are preserved; format 3 adds isolated reconstructed instances while formats 1/2 retain strict matching. [Managed apply](vortex-apply-plan.md). |
| Complete scoped originals, central storage | Undo must handle later supported installs/status/deploy/file edits. Keep durable data under `--store/restore-ID`; same-volume storage is recommended, not required. Small target-local pointers/incoming files remain necessary. [Restore contract](restore.md). |
| Protected identical-content reuse | SHA-256/size-verified saved bytes can serve the pre-apply inventory even across game versions. Pin immutable saved contents, copy unique originals, never share backup contents with mutable live files. Explorer's sum of hardlink names is not extra physical allocation. |
| Versioned readers and private dependencies | Preserve schema 1, saved metadata component versions 1/2/3, and legacy journals; no silent real-store migration. Per-user setup pins optional Node/classic-level without a global dependency installation. [Schema](state-schema.md), [setup](setup.md). |
| Public-file allowlist | Only reviewed source/docs/configuration are eligible for staging; private notes, actual payloads and experiments remain ignored. Review any new allowlist and source-distribution entries deliberately. |

### Implemented boundary and outstanding work

The operation map below describes implemented code. **Package reconstruction checkpoint, 2026-12-12:** PR #1 was merged as the profile-management/central-undo baseline. The separate reconstruction branch adds component format 3 registration and side-by-side restoration of fully captured installed packages after uninstall/update/edit. Existing metadata formats 1/2 remain readable with strict matching because their missing historical registration fields cannot be inferred. New package identities, profile flags, supported per-mod references/tags and game deployment-manifest sources are mapped together; central undo restores pre-apply package presence/absence. Collections, complete game load order, archives and arbitrary hooks remain unsupported. See [package reconstruction](vortex-apply-plan.md#package-reconstruction-2026-12-12).

New central undo supports confirmed return to the recorded pre-apply **scope**, not every file on the PC. `--yes` exists for confirmation; it is not a force bypass. Legacy restore points retain their older conflict limits. Combined core `--apply --sync-vortex --deploy` remains unavailable; standalone native deploy exists. Current/live mod reporting and arbitrary component selection are not implemented merely because undo already performs file comparison. Supported per-mod registration/rules are captured in format 3; full game load-order reconstruction is not implemented merely because scoped undo can restore supported prior database values.

Do not reimplement existing options: `--safe --sync-vortex --vortex-profile ID` already chooses the captured profile, and setup's optional `--vortex-extension` already installs the deploy extension. `needToDeploy` is game-keyed Vortex pending metadata; setting it is not execution or proof of deployment. [Offline](vortex-offline.md) and [setup](setup.md) own those details.

The [2026-12-12 manual checkpoint](../TESTS.md#format-3-reconstruction-live-checkpoint-2026-12-12) passed format 3 reconstruction, first-start/native deployment, 52-file/hash/hardlink checks before and after deployment, and central undo including final Vortex UI confirmation on one explicitly authorized installation. Open items and proposed order live in the [near-term priorities](roadmap.md#near-term-priorities-2026-12-12). Remaining uncertainties include broader installation/version compatibility, purge, game/save runtime behavior, real cross-volume hardware, arbitrary third-party hooks and power loss. The user reports slow save/apply/original-recording/undo, but there are no representative phase timings yet. Repeated hash/scan passes are visible in code; the dominant bottleneck and any C speedup remain unmeasured. Do not remove verification on that assumption.

Two concrete completion-review bugs were fixed: a file arriving during pre-undo preservation could escape backup, and elevated Windows runners created private roots with unsuitable owner/explicit ACL grants. Their regression evidence is in [testing](testing.md#integration-review-checkpoint-2026-12-11); do not report them as still-open defects. No other issue should be promoted from a limitation to a verified bug without evidence. Source layout, stale skill routing corrected by this handover, storage-display clarity and measured performance remain maintenance work.

### Retired approaches and private context

Do not revive Vortex `--get`/redirected output, startup-based metadata capture, hidden/background startup experiments or the old capture bridge. These caused Electron/cache/startup failures, incomplete OS isolation with `--user-data`, visible windows and ambiguous shutdown. The reviewed source is retained in the [archive](../archive/README.md), excluded from the runtime wheel. The active deploy-only extension is a different, explicit workflow; it is not the retired capture bridge. `nxm://` download links are not the NCR coordination protocol.

Ignored `personal-notes/2026-12-11-undo/` contains the maintainer's learning diagrams, local trial identifiers and storage investigation. Keep it private and ignored; public docs must stand alone. The read-only investigation found hardlinked reused contents rather than another full physical game copy, but did not measure exact net disk allocation. Do not clean up installed old plugins, sessions, backups or stores as part of source reorganization.

### Bootstrap for another chat

> Continue Night City Restore. Read AGENTS.md, then docs/architecture.md's continuation checkpoint and the referenced near-term roadmap priorities. Recheck the branch, working tree and current reconstruction PR with exact-head CI before relying on saved status; integration PR #1 is merged. Explain in concise German with practical visuals; public docs/code remain English. Format 3 supports qualified side-by-side package reconstruction after mod uninstall/update/edit; earlier component formats retain strict library matching. Central schema 3 undo and standalone native deploy already exist. Preserve legacy readers and all safety checks. First report the current gap and propose the next bounded task; do not infer implementation, commit/push, merge/release or live-installation permission from this handover.

## Entry points and module ownership

NCR uses Python standard-library modules without an NCR service, GUI or database. Optional offline Vortex access adds a Node/classic-level helper. The installed `ncr` and `ncr-vortex` commands call `ncr:main` and `ncr_vortex.cli:main` through [pyproject.toml](../pyproject.toml); their `python -m` entry points also work. The packaged [private installer](setup.md) prepares dependencies and launchers; [ncr_setup.py](../ncr_setup.py) supplies its user-PATH helper.

| Source | Responsibility and useful symbols |
| --- | --- |
| [ncr.py](../ncr.py) | Argument validation and orchestration: `main`, `save_locked`, `deployed_links`, `compare_tree`, `apply_live`, `undo_restore`, `safe_start`. |
| [ncr_files.py](../ncr_files.py) | Path validation, tree inventories, locks, capacity checks, checked copies, hashes, progress. |
| [ncr_snapshot.py](../ncr_snapshot.py) | `read_snapshot` validates once and returns optional metadata; `load_state` preserves the three-value restore/verify API. File verification and current/legacy apply markers. |
| [ncr_mods.py](../ncr_mods.py) | Versioned profile component, strict field validation, saved-inventory binding and snapshot-only mod reports/rendering. |
| [capture.py](../ncr-vortex/capture.py), [database.py](../ncr-vortex/database.py) | Capture, native read lease, checked copies, backups and bounded Node helper; the CLI lives in [cli.py](../ncr-vortex/cli.py). [Offline contract](vortex-offline.md) owns write/recovery semantics. |
| [ncr_processes.py](../ncr_processes.py) | Shared read-only Windows process guard, imported by the main CLI and offline provider. |
| [ncr-vortex](../ncr-vortex/README.md) | Separate offline package: CLI, capture, database, Windows ACLs and pinned runtime resources. Python imports use `ncr_vortex`; the optional [deploy coordinator/extension](vortex-deploy.md) is separate from offline capture. Archived capture startup code is excluded. |
| [reconstruct.py](../ncr-vortex/reconstruct.py) | Read-only format 3 package planning, isolated identity/path allocation, dependency-reference mapping, saved-manifest source mapping and reuse/collision checks. |
| [ncr_vortex_loader.py](../ncr_vortex_loader.py) | Source-checkout loader for the extracted Python package; installed wheels import it normally. |
| [ncr_install.py](../ncr_install.py), [setup](setup.md) | Private, verified Node/npm/classic-level and Python installation, synthetic probe and user launchers. |
| [ncr_recovery.py](../ncr_recovery.py) | Legacy `RestoreDelta` moves/undo, durable journal replacement and old/central cross-store pending discovery. |
| [ncr_restore.py](../ncr_restore.py) | Central schema 3 points, complete inventories, immutable content reuse, original/conflict preservation, verified activation, preview/confirmation and resumable exact undo. See [restore contract](restore.md). |
| [ncr_steam.py](../ncr_steam.py) | Installation discovery, ACF and binary metadata parsers, depot plans, branch resolution, executable version lookup. |
| [ncr_depots.py](../ncr_depots.py) | Manifest/content lookup and historical snapshot assembly, including chunk reuse. |
| [ncr_depot_login.py](../ncr_depot_login.py) | DepotDownloader subprocess, QR display, transient authentication retries, temporary account-store lifetime. |
| [ncr_version.py](../ncr_version.py) | Tool version shared by packaging and the CLI; separate from game and schema versions. |
| [test_ncr.py](../test_ncr.py) | Synthetic integration tests and mocked platform/subprocess checks. |
| [test_ncr_mods.py](../test_ncr_mods.py) | Schema 1/2 compatibility, metadata rejection, source drift and snapshot-only mod reports. |

## Operation boundaries

- **Plan:** resolve the installed or requested `VersionPlan` without creating a snapshot. Steam cache requirements are described in [steam.md](steam.md).
- **Save:** inventory the game and staging trees, identify deployed links, and select either the installed files or historical depot files plus a mod overlay. Copy into a private `.partial` tree, check source stability, write metadata, then rename to the final snapshot ID. Snapshots contain separate copies of deployed hardlink pairs.
- **Verify:** validate the snapshot structure, then hash every recorded payload. Does not require Steam discovery.
- **Inspect mods:** `--mods STATE` reads historical metadata and file evidence before installation discovery or locks. It hashes only the metadata component, labels legacy unknowns, and never opens current Vortex data. [CLI](cli.md#saved-mod-report) owns text/JSON semantics.
- **Profile capture:** opt-in installed save reads a checked copy of the closed native database, holding its source lease through publication and checking source/file stability. Schema 2 adds a checksummed component; ordinary capture remains schema 1. See [Vortex](vortex.md#profile-metadata-capture).
- **Native Vortex deploy:** explicit standalone `deploy`/`--deploy` uses a private request/commit handshake and Vortex's own whole-profile engine. It does not open LevelDB, select profiles or implement managed apply. See [deployment contract](vortex-deploy.md).
- **Live apply:** validate destinations and snapshot files, record complete original inventories, reuse/preserve immutable contents centrally and publish schema 3 recovery metadata. Prepare only changed incoming files/hardlinks beside targets, activate and verify. See [restore](restore.md) and [safety](safety.md).
- **Managed apply:** opt-in `--sync-vortex` delegates legacy matching or format 3 reconstruction, private DB coordination and scoped profile/selector inverse to [managed.py](../ncr-vortex/managed.py). Existing staging packages stay intact; format 3 may add reconstructed packages. NCR coordinates file activation and a guarded metadata batch through central journal schema 3. Managed undo additionally restores the recorded Cyberpunk metadata/library/profile-file scope after confirmed later edits. Vortex stays closed. See [managed apply](vortex-apply-plan.md).
- **Standalone apply:** prepare only the game tree and an apply marker, then rename into a new output directory. It does not activate staging or settings and produces no live-restore Undo ID.
- **Undo:** schema 3 validates protected originals, previews later changes, obtains confirmation, preserves the current scope and reconciles the complete pre-apply state. Schema 1/2 and legacy journals retain their differential readers. Recovery artifacts remain available on disk.
- **Safe start:** check locks/pending recovery/processes and launch the game executable directly. It is not a Steam update policy.

## Dependency direction

`ncr.py` coordinates the domain modules. Filesystem helpers are shared by snapshots, recovery, Steam parsing, and depot assembly. Snapshot metadata uses `VersionPlan`; historical assembly uses Steam file/chunk records and the login wrapper. Avoid moving CLI policy into low-level file helpers or importing the CLI from domain modules.

Build and CI ownership, including the source-distribution/wheel distinction, is documented in [testing.md](testing.md). Scope exclusions and unverified compatibility are in [compatibility.md](compatibility.md).
