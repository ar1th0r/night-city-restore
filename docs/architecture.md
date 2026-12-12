# Architecture

This describes the current implementation, verified from source. User workflows belong in the [README](../README.md); persisted contracts belong in [state-schema.md](state-schema.md).

## Continuation checkpoint: 2026-12-12

This is the repository's maintained context handover. Read it on a new chat, then only the references needed for the assigned task. It records decisions and evidence, not authorization to implement the backlog or mutate installations. Recheck Git/PR state before acting; dated checkpoints can become stale.

**Source refactor follow-up:** implementation now lives under `src/night_city_restore/` (CLI, core, Steam and setup) and `src/ncr_vortex/`; all active Python/Node tests live under `tests/`. Tests and development scripts import implementation modules directly. At the maintainer's request, old internal `ncr_*` import adapters and `ncr_vortex_loader` have been removed. The root retains the documented `ncr.py`, `ncr_install.py` and `ncr_setup.py` launchers plus their shared `_ncr_source` bootstrap; these export entry functions without aliasing implementation modules. `_ncr_source` adds only this checkout's `src/` when its project files are present; the checkout `ncr_vortex` adapter supplies its explicit package path. Installed packages use ordinary package imports without that checkout adapter. Installed console scripts call implementation functions directly. Commands `ncr`, `ncr-vortex`, `ncr-setup`, their module entry points, `.cmd` files and direct source launchers remain available. No persisted store paths, formats, runtime locations or recovery policies change. See [refactor validation](testing.md#source-refactor-validation-2026-12-12). The source/store proposal and original next-chat notes below record the earlier handover; source work is now implemented on the feature branch, while store reorganization remains separate. Recheck the PR head/CI before merging; main still requires explicit approval.

### Agent infrastructure and responsibilities

[AGENTS.md](../AGENTS.md) is the compact always-loaded router. Domain contracts below own technical detail; [roadmap](roadmap.md) owns proposed work, [testing](testing.md#merged-main-and-reorganization-handover-2026-12-12) owns the latest revision/test evidence, and [TESTS.md](../TESTS.md) owns manual qualification. Do not copy all of them into a new handover file.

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

The operation map below describes implemented code. **Package reconstruction checkpoint, 2026-12-12:** PR #1 was merged as the profile-management/central-undo baseline; PR #2 is now merged into `main` as `a627086a353ceb8850300ff934dec894f0f5f4df`. It adds component format 3 registration and side-by-side restoration of fully captured installed packages after uninstall/update/edit. Existing metadata formats 1/2 remain readable with strict matching because their missing historical registration fields cannot be inferred. New package identities, profile flags, supported per-mod references/tags and game deployment-manifest sources are mapped together; central undo restores pre-apply package presence/absence. Collections, complete game load order, archives and arbitrary hooks remain unsupported. See [package reconstruction](vortex-apply-plan.md#package-reconstruction-2026-12-12).

New central undo supports confirmed return to the recorded pre-apply **scope**, not every file on the PC. `--yes` exists for confirmation; it is not a force bypass. Legacy restore points retain their older conflict limits. Combined core `--apply --sync-vortex --deploy` remains unavailable; standalone native deploy exists. Current/live mod reporting and arbitrary component selection are not implemented merely because undo already performs file comparison. Supported per-mod registration/rules are captured in format 3; full game load-order reconstruction is not implemented merely because scoped undo can restore supported prior database values.

Do not reimplement existing options: `--safe --sync-vortex --vortex-profile ID` already chooses the captured profile, and setup's optional `--vortex-extension` already installs the deploy extension. `needToDeploy` is game-keyed Vortex pending metadata; setting it is not execution or proof of deployment. [Offline](vortex-offline.md) and [setup](setup.md) own those details.

The [2026-12-12 manual checkpoint](../TESTS.md#format-3-reconstruction-live-checkpoint-2026-12-12) passed format 3 reconstruction, first-start/native deployment, 52-file/hash/hardlink checks before and after deployment, and central undo including final Vortex UI confirmation on one explicitly authorized installation. Open items and proposed order live in the [near-term priorities](roadmap.md#near-term-priorities-2026-12-12). Remaining uncertainties include broader installation/version compatibility, purge, game/save runtime behavior, real cross-volume hardware, arbitrary third-party hooks and power loss. The user reports slow save/apply/original-recording/undo, but there are no representative phase timings yet. Repeated hash/scan passes are visible in code; the dominant bottleneck and any C speedup remain unmeasured. Do not remove verification on that assumption.

Two concrete completion-review bugs were fixed: a file arriving during pre-undo preservation could escape backup, and elevated Windows runners created private roots with unsuitable owner/explicit ACL grants. Their regression evidence is in [testing](testing.md#integration-review-checkpoint-2026-12-11); do not report them as still-open defects. No other issue should be promoted from a limitation to a verified bug without evidence. Source layout, stale skill routing corrected by this handover, storage-display clarity and measured performance remain maintenance work.

### Next-chat focus: source and store organization

The latest maintainer request prioritizes a clean user-store layout (`states/`, `restore/`, `vortex/`, `tools/`) and modular source/test folders while retaining the `ncr` and `ncr-vortex` commands. Routine architecture choices are delegated to the implementing agent. This chat prepares the proposal and handover; it does not implement the reorganization. The [owning plan](roadmap.md#source-and-store-reorganization-proposal-2026-12-12) recommends a short synthetic baseline, a source-only refactor PR, then a separate version-compatible store-layout PR. This supersedes the earlier next-step instruction to finish/review PR #2, which is complete.

The recommendation is `src/night_city_restore/` for CLI/core/Steam/setup implementation, `src/ncr_vortex/` for the existing native adapter package, and `tests/` for all active Python/Node tests. A distinct implementation package avoids colliding with the existing `ncr.py` launcher. Keep minimal source/installed compatibility entry points and explicitly inventory imports before replacing the custom source loader. Do not introduce new runtime dependencies or weaken safety checks to make the move pass.

Store reorganization is a persisted-path change, not a source-file move. Centralize path resolution; retain flat legacy readers; do not silently relocate old recovery points or their absolute references. Shared offline/deploy coordination and per-user tools must remain discoverable across custom snapshot stores. Python and the deploy extension currently embed the same old channel location and require a coordinated transition. Runtime dependencies remain under `tools`; a restore's own Vortex before-image remains inside that restore point. Actual Vortex data and staging are outside the proposed NCR-owned `vortex/` folder.

The maintainer separately completed a manual retirement of old local test history; read-only follow-up confirmed only `tools` remains in that default store, with a completed private receipt. That is a local observation, not permission to move/delete other users' data or a substitute for legacy fixtures. The earlier failed cleanup attempts and their fixes are in ignored personal notes. Do not rerun that one-off script as part of the refactor. The user performs authorized live commands manually; repository development/validation uses synthetic trees.

First safe action in the next chat: recheck branch/HEAD, working-tree changes and exact-head CI, then inspect the plan's path/import touchpoints. Preserve these handover edits if still uncommitted. A subsequent implementation assignment may use the standing branch/validation/commit/push/draft-PR authorization in AGENTS; merging into `main` still requires fresh approval of the validated head. No release, live store migration, client launch, dependency installation or blanket cleanup is assigned by this handover.

### Retired approaches and private context

Do not revive Vortex `--get`/redirected output, startup-based metadata capture, hidden/background startup experiments or the old capture bridge. These caused Electron/cache/startup failures, incomplete OS isolation with `--user-data`, visible windows and ambiguous shutdown. The reviewed source is retained in the [archive](../archive/README.md), excluded from the runtime wheel. The active deploy-only extension is a different, explicit workflow; it is not the retired capture bridge. `nxm://` download links are not the NCR coordination protocol.

Ignored `personal-notes/` contains the earlier undo/storage explanation, the complete 2026-12-12 reconstruction trial with diagrams/commands/private evidence, and the separately authorized manual store-cleanup records. Keep it private and ignored; public docs must stand alone. Distinguish identity-based storage estimates from the cleanup receipt's observed free-space change. Do not clean up installed old plugins, sessions, backups or stores as part of source reorganization.

### Bootstrap for another chat

> Continue Night City Restore. Read AGENTS.md, docs/architecture.md's continuation checkpoint, docs/roadmap.md's source/store reorganization proposal, and the latest merged-main validation checkpoint in docs/testing.md. PRs #1 and #2 are merged; the source baseline is main at a627086a353ceb8850300ff934dec894f0f5f4df. Recheck Git/PR/CI and preserve any uncommitted handover edits. The next requested priority is modular source/tests followed by an organized store; ordinary commands remain ncr and ncr-vortex. First inspect the listed import/path/recovery touchpoints and establish a short synthetic baseline. Keep source refactoring separate from persisted-layout changes, preserve legacy readers and safety guards, and use concise German explanations. This handover records the plan; implement only the scope assigned in the new chat. Main merges require exact-head validation and explicit approval; live commands remain user-executed and no live migration, cleanup or release is implied.

## Entry points and module ownership

NCR uses Python standard-library modules without an NCR service, GUI or database. Optional offline Vortex access adds a Node/classic-level helper. The installed `ncr` and `ncr-vortex` commands call `night_city_restore.cli:main` and `ncr_vortex.cli:main` through [pyproject.toml](../pyproject.toml); their `python -m` entry points also work. The packaged [private installer](setup.md) prepares dependencies and launchers; [path.py](../src/night_city_restore/setup/path.py) supplies its user-PATH helper.

| Source | Responsibility and useful symbols |
| --- | --- |
| [cli.py](../src/night_city_restore/cli.py) | Argument validation and orchestration: `main`, `save_locked`, `deployed_links`, `compare_tree`, `apply_live`, `undo_restore`, `safe_start`. |
| [files.py](../src/night_city_restore/core/files.py) | Path validation, tree inventories, locks, capacity checks, checked copies, hashes, progress. |
| [snapshot.py](../src/night_city_restore/core/snapshot.py) | `read_snapshot` validates once and returns optional metadata; `load_state` preserves the three-value restore/verify API. File verification and current/legacy apply markers. |
| [mods.py](../src/night_city_restore/core/mods.py) | Versioned profile component, strict field validation, saved-inventory binding and snapshot-only mod reports/rendering. |
| [capture.py](../src/ncr_vortex/capture.py), [database.py](../src/ncr_vortex/database.py) | Capture, native read lease, checked copies, backups and bounded Node helper; the CLI lives in [cli.py](../src/ncr_vortex/cli.py). [Offline contract](vortex-offline.md) owns write/recovery semantics. |
| [processes.py](../src/night_city_restore/core/processes.py) | Shared read-only Windows process guard, imported by the main CLI and offline provider. |
| [ncr-vortex](vortex-cli.md) | Separate offline package: CLI, capture, database, Windows ACLs and pinned runtime resources. Python imports use `ncr_vortex`; the optional [deploy coordinator/extension](vortex-deploy.md) is separate from offline capture. Archived capture startup code is excluded. |
| [reconstruct.py](../src/ncr_vortex/reconstruct.py) | Read-only format 3 package planning, isolated identity/path allocation, dependency-reference mapping, saved-manifest source mapping and reuse/collision checks. |
| [install.py](../src/night_city_restore/setup/install.py), [setup](setup.md) | Private, verified Node/npm/classic-level and Python installation, synthetic probe and user launchers. |
| [recovery.py](../src/night_city_restore/core/recovery.py) | Legacy `RestoreDelta` moves/undo, durable journal replacement and old/central cross-store pending discovery. |
| [restore.py](../src/night_city_restore/core/restore.py) | Central schema 3 points, complete inventories, immutable content reuse, original/conflict preservation, verified activation, preview/confirmation and resumable exact undo. See [restore contract](restore.md). |
| [plans.py](../src/night_city_restore/steam/plans.py) | Installation discovery, ACF and binary metadata parsers, depot plans, branch resolution, executable version lookup. |
| [depots.py](../src/night_city_restore/steam/depots.py) | Manifest/content lookup and historical snapshot assembly, including chunk reuse. |
| [login.py](../src/night_city_restore/steam/login.py) | DepotDownloader subprocess, QR display, transient authentication retries, temporary account-store lifetime. |
| [version.py](../src/night_city_restore/version.py) | Tool version shared by packaging and the CLI; separate from game and schema versions. |
| [test_ncr.py](../tests/test_ncr.py) | Synthetic integration tests and mocked platform/subprocess checks. |
| [test_ncr_mods.py](../tests/test_ncr_mods.py) | Schema 1/2 compatibility, metadata rejection, source drift and snapshot-only mod reports. |

## Operation boundaries

- **Plan:** resolve the installed or requested `VersionPlan` without creating a snapshot. Steam cache requirements are described in [steam.md](steam.md).
- **Save:** inventory the game and staging trees, identify deployed links, and select either the installed files or historical depot files plus a mod overlay. Copy into a private `.partial` tree, check source stability, write metadata, then rename to the final snapshot ID. Snapshots contain separate copies of deployed hardlink pairs.
- **Verify:** validate the snapshot structure, then hash every recorded payload. Does not require Steam discovery.
- **Inspect mods:** `--mods STATE` reads historical metadata and file evidence before installation discovery or locks. It hashes only the metadata component, labels legacy unknowns, and never opens current Vortex data. [CLI](cli.md#saved-mod-report) owns text/JSON semantics.
- **Profile capture:** opt-in installed save reads a checked copy of the closed native database, holding its source lease through publication and checking source/file stability. Schema 2 adds a checksummed component; ordinary capture remains schema 1. See [Vortex](vortex.md#profile-metadata-capture).
- **Native Vortex deploy:** explicit standalone `deploy`/`--deploy` uses a private request/commit handshake and Vortex's own whole-profile engine. It does not open LevelDB, select profiles or implement managed apply. See [deployment contract](vortex-deploy.md).
- **Live apply:** validate destinations and snapshot files, record complete original inventories, reuse/preserve immutable contents centrally and publish schema 3 recovery metadata. Prepare only changed incoming files/hardlinks beside targets, activate and verify. See [restore](restore.md) and [safety](safety.md).
- **Managed apply:** opt-in `--sync-vortex` delegates legacy matching or format 3 reconstruction, private DB coordination and scoped profile/selector inverse to [managed.py](../src/ncr_vortex/managed.py). Existing staging packages stay intact; format 3 may add reconstructed packages. NCR coordinates file activation and a guarded metadata batch through central journal schema 3. Managed undo additionally restores the recorded Cyberpunk metadata/library/profile-file scope after confirmed later edits. Vortex stays closed. See [managed apply](vortex-apply-plan.md).
- **Standalone apply:** prepare only the game tree and an apply marker, then rename into a new output directory. It does not activate staging or settings and produces no live-restore Undo ID.
- **Undo:** schema 3 validates protected originals, previews later changes, obtains confirmation, preserves the current scope and reconciles the complete pre-apply state. Schema 1/2 and legacy journals retain their differential readers. Recovery artifacts remain available on disk.
- **Safe start:** check locks/pending recovery/processes and launch the game executable directly. It is not a Steam update policy.

## Dependency direction

`night_city_restore.cli` coordinates the domain modules. Filesystem helpers are shared by snapshots, recovery, Steam parsing, and depot assembly. Snapshot metadata uses `VersionPlan`; historical assembly uses Steam file/chunk records and the login wrapper. Avoid moving CLI policy into low-level file helpers or importing the CLI from domain modules.

Build and CI ownership, including the source-distribution/wheel distinction, is documented in [testing.md](testing.md). Scope exclusions and unverified compatibility are in [compatibility.md](compatibility.md).
