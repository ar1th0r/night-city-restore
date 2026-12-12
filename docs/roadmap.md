# Post-release roadmap

Goal: evolve NCR from file-based snapshots into reproducible, portable Cyberpunk 2077 state management, without weakening existing restore safety.

This planning backlog incorporates the maintainer's post-release draft, the source audit of NCR 1.0.0 on 2026-12-10, and the 2026-12-12 continuation decisions. **Verified baseline** describes current code; **proposed** describes future work; **research** marks capabilities or formats not established here. Recording an item does not authorize implementation, live-system experiments, or GitHub issue creation. Delivery order is proposed, with no release dates or compatibility promises.

Read current contracts in [architecture](architecture.md), [state schema](state-schema.md), [CLI](cli.md), [Vortex](vortex.md), [Steam](steam.md), [compatibility](compatibility.md), and [safety](safety.md). This roadmap owns future outcomes and decision gates, not copies of those contracts. Future CLI spellings are illustrative except the implemented capture, saved-state inspection and offline managed-apply commands explicitly identified below.

## Verified starting point

| Area | Implemented now | Gap relative to the draft |
| --- | --- | --- |
| Snapshot state | Ordinary schema 1 plus opt-in schema 2 profile component; both remain readable. | Complete semantic inventory, dependency graph, saves and health report remain open. See [state schema](state-schema.md). |
| Restore | Live apply records a complete scoped before-inventory and central original contents, reusing identical saved bytes. New schema 3 undo reconciles that scope after later file/mod/deployment edits with confirmation and current-data preservation. Standalone output copies only the game tree. | No general component-selection policy or portable live restore. Managed apply creates/selects a new profile with legacy matching or format 3 reconstruction; combined deploy remains future work. Existing journals retain older limits. See the [restore contract](restore.md). |
| Vortex | Deployment manifests identify actual hardlinks; opt-in capture reads selected-profile flags and registry records from a closed 2.12.0 database copy. | Capture never starts Vortex. Backed-up offline status edits and managed file/profile apply with format 3 reconstruction exist; one [live reconstruction/deploy/undo trial](../TESTS.md#format-3-reconstruction-live-checkpoint-2026-12-12) passed, including final UI checks. Broader startup/purge compatibility, combined deploy, complete load order and cross-version guarantees remain open. |
| Historical builds | Exact Steam content can be assembled with the current mod overlay, current staging library, and current settings. | No earlier mod-version selection or automatic compatibility resolution. See `historical_files` in [ncr_depots.py](../ncr_depots.py). |
| Integrity and diagnostics | `--verify` hashes recorded snapshot payloads; optional Steam sync checks depot content. | Integrity is not functional health, compatibility, successful loading, or entitlement validation for a different PC. |
| Portability and saves | Snapshots can be copied as directories and verified elsewhere; live apply requires recorded paths. | Standalone output is not complete migration. Saves and Cloud synchronization are outside current scope. |

### What happens after the installation changes?

For an ordinary file-only live apply to the same recorded roots, reconciliation behaves as follows. Opt-in managed apply instead preserves/validates shared staging and creates/selects a new profile; see the [managed contract](vortex-apply-plan.md). This is file-level evidence, not proof of Vortex's internal state.

| Change since capture | Current apply behavior | Remaining uncertainty or risk |
| --- | --- | --- |
| New staged or deployed files, including manual mods | Files absent from the snapshot leave the active trees after their originals are preserved centrally. | File-only apply is not a Vortex uninstall/disable operation; database entries are not reconciled. |
| Updated or removed captured mods | Captured bytes are restored where different or missing; recorded hardlinks are reconstructed as needed. | Vortex may retain metadata for another version or an uninstalled mod. |
| Different deployment or disabled mods | The captured game/staging trees and link relationships are restored. Staging-only files do not become newly deployed. | Enabled/disabled and expected-to-load status cannot be inferred reliably from presence alone. |
| Another Vortex profile selected | File restoration still targets the entire selected staging tree and game tree. | The active profile is not switched. Other profiles sharing that library are not isolated by NCR; next start/deploy/purge behavior needs investigation. |

Existing round-trip, independent-copy, historical-assembly, and recovery evidence is indexed in [testing.md](testing.md). The complete lifecycle matrix above still needs dedicated coverage, especially profile changes and later Vortex operations.

## Near-term priorities: 2026-12-12

The maintainer wants the existing profile-management/central-undo PR closed out, followed by separate structure and measured-performance PRs before the next release. PR #1 was merged as the integration baseline; the separate reconstruction branch implements qualified format 3 package restoration. Native lifecycle qualification remains open. Final PR scope and release version remain product decisions. Git completion follows the standing authorization and current task limits in [AGENTS.md](../AGENTS.md#autonomy-and-authorization). Merges into `main` always require the maintainer's explicit approval after validation of the exact PR head; routine commits, pushes and PR preparation do not require repeated approval. [Architecture's continuation checkpoint](architecture.md#continuation-checkpoint-2026-12-12) is the new-chat entry point; [testing](testing.md#git-and-remote-validation-checkpoint-2026-12-12) records the verified branch/CI state.

| Work / status | Next bounded outcome |
| --- | --- |
| Integration PR #1: merged after green CI | Merge commit ea029aa includes the reviewed documentation and source baseline. Keep its remaining native/manual limits explicit; no release was made. |
| V1 package reconstruction: implemented in separate feature branch | Format 3 restores fully captured installed packages with isolated identities, saved registration and mapped references; 152 synthetic tests pass including undo back to newer packages or absence. The [bounded live checkpoint](../TESTS.md#format-3-reconstruction-live-checkpoint-2026-12-12) passed native startup/deploy and central undo, including final UI checks. Review the feature PR; broader lifecycle/purge and release qualification remain open. Earlier formats retain strict matching; collections and arbitrary hooks remain unsupported. See [reconstruction contract](vortex-apply-plan.md#package-reconstruction-2026-12-12). |
| Performance baseline: proposed before structure changes | Measure save, dry-run/apply, complete original-inventory recording and undo separately: wall time, hashed/read/copied bytes, scan counts and native-helper work. Use representative unchanged, one-mod and larger-change synthetic workloads, documenting cache/device conditions. No current measurement establishes the bottleneck. |
| Source structure/refactor PR: requested direction, not implemented | Group core code, Vortex code and tests coherently; choose final paths in a plan. Preserve `ncr`/`ncr-vortex`, source checkout and installed imports, package resources, schemas and behavior. Update tests/docs/build declarations together. Moving user-store data is a separate migration, not part of this source-only cleanup. |
| Performance PR: proposed | Use the baseline to reduce redundant safe reads/hashes and repeated metadata/helper work. Existing copy helpers already hash during copying, and scans already deduplicate hardlink identities within one scan. Investigate reuse across unchanged phases and bounded concurrency without weakening stability/integrity boundaries. Consider native code only for a measured CPU bottleneck; no C rewrite or speed multiplier is approved. |
| Release: pending | Complete the chosen scope and qualification, document automation's `--yes` requirement, select a version, and request release authorization. No new version, merge, tag or release has been authorized by this handover. |

### Meaning of the remaining M1/S1/V1 work

- **M1:** saved-state reports exist. A general read-only snapshot-versus-live mod/profile report remains future work; undo's internal file comparison is reusable evidence, not that reporting feature.
- **S1:** the narrow metadata component exists. Component selection means an explicit policy such as settings-only restore while leaving game files intact, including dependency/root/recovery rules; it is not a generic implemented switch.
- **V1:** strict profile creation/offline selection, standalone native deploy and central scoped undo exist. Format 3 missing/changed package reconstruction and supported per-mod registration/rules exist. Complete game load-order capture/restoration, collections, arbitrary hooks and combined core deploy remain open. Research the actual Cyberpunk/Vortex ordering sources before promising full support. Version coexistence must protect other profiles.

Keep later health, saves, fresh-mode and portability work below as a backlog, rather than bundling it into the current PR or the behavior-preserving refactor.

Other storefronts and cross-platform support are distant research, not a current commitment; the supported target remains Windows Steam. The proposed fresh/vanilla mode's final command name and exclusions remain undecided.

## Proposed sequence and dependencies

```text
B0  Baseline corrections and safety evidence
 |
M1  Profile-aware inventory and qualified Vortex reader
 +----> H1/H2  Static diagnostics and existing-log analysis
 |
S1  Component, provenance, and schema design
 +----> G1 ----> G2   Fresh game and historical mod pairing
 +----> V1 ----> V2   Vortex adapter research and deployment options
 +----> P1           Standalone migration, then managed migration
 +----> S2           Optional save backup and state association

Managed migration also depends on V1; carrying saves depends on S2.
```

Arrows describe delivery prerequisites, not a ban on parallel research. M1 pulled profile-reading research and a narrow S1 contract forward: schema 2 capture is now implemented and synthetically tested. Broader components still require their own contracts. Separate status edits and the offline V1 file/profile slice are implemented, with one successful live reconstruction/deploy/undo trial; broader native qualification and combined deployment remain separate gates.

## B0 — Baseline maintenance and safety evidence

The initial architecture/schema audit and agent infrastructure already exist. Extend them for specific gaps rather than repeating the entire audit.

| Item / status | Outcome |
| --- | --- |
| Completed 2026-12-10: historical directory contract | [state-schema.md](state-schema.md) now distinguishes historical game and staging directory lists; application behavior is unchanged. |
| Completed 2026-12-10: duplicated regression index | [vortex.md](vortex.md) retains domain-specific validation criteria and routes concrete test names to [testing.md](testing.md). |
| Parser boundaries | Add synthetic malformed snapshot/deployment/ACF/appinfo/depot cases for identified gaps, with rejection before live mutation. |
| Recovery fault injection | Exercise additional preparation, journal, activation, and reversal boundaries; retain cross-store and legacy coverage. Define crash/durability limits before promising stronger transactions. |
| External-format fixtures | Add sanitized/generated fixtures for supported cache layouts and downloader output changes. No real account caches or authentication transcripts in the repository. |
| Release-guide maintenance | Decide whether the historical parent-repository bootstrap in [RELEASING.md](../RELEASING.md) should remain or be separated from current public releases. |
| Storage and CLI clarity | Distinguish reused logical contents, copied originals and metadata overhead; Explorer sums hardlink paths and is not an allocation measurement. Improve human-readable `ncr-vortex` list output while preserving machine JSON. Review confusing apply/restore/undo labels without silently renaming persisted artifacts. |
| Source versus store organization | Source layout belongs in the planned refactor. Grouping existing user states/restores/Vortex data under new directories would require a separately designed migration with legacy/pending-reference handling. No store migration or installed-plugin cleanup is authorized. |
| Dependency transparency | Keep supported/tested Windows, Python, Vortex, Node and native-library versions visible; distinguish pins from broader guarantees. Existing private setup supports optional deploy-extension installation and capture already supports explicit profile selection. |
| Disabled-mod leftovers: research | Logs/configuration/SQLite files remaining after undeployment do not prove scripts are deployed, or prove that leftovers cause a crash. Inspect native uninstall/ownership semantics before proposing any opt-in cleanup; do not delete user-generated files by inference. |

Acceptance: each maintenance change has a bounded diff and the relevant checks from [testing.md](testing.md). Items without a completed status remain open; the two completed documentation follow-ups do not change application behavior.

## M1 — Read-only mod inventory and lifecycle

**Partly implemented:** the [M1 checkpoint](m1-mod-inventory-plan.md#implementation-checkpoint-2026-12-11) records versioned metadata and `--safe --sync-vortex`, synthetically validated with legacy readability. Offline capture/status commands and snapshot-only `--mods STATE` inspection are implemented; one controlled UI/deploy/undo trial passed. Broader qualification and current/live comparison remain open. The plan owns the remaining status/reporting and managed-apply requirements; listing staging folders alone still does not satisfy M1.

**Decision on 2026-12-11:** the [current checkpoint](m1-mod-inventory-plan.md#implementation-checkpoint-2026-12-11) selects external LevelDB-copy capture instead of starting Vortex. Separate profile-list/status/batch/backup/restore commands are implemented. Explicit native `deploy` and `--deploy` via a deploy-only extension are now implemented with synthetic qualification; basic standalone and Autoloot transition trials passed; broader qualification remains open. See [deployment contract](vortex-deploy.md). The strict offline managed-apply slice now has staging preservation and coordinated recovery; extending it to native deployment remains separate work.

**Implemented:** `--mods STATE` with text/JSON reports and explicit legacy unknowns. **Proposed:** current-installation reporting and drift comparison. Separate captured payload, selected-profile activation and observed deployment; loaded status remains outside M1 without independent evidence. Existing schema 1 states cannot retrospectively supply uncaptured profile facts.

**Research:** the current adapter verifies Vortex 2.12.0 persistent profile/mod paths through the external LevelDB library. Adapter side effects, coherent capture and version support remain qualification gates. External dependency/Nexus metadata and complete compatibility coverage are separate research; they are not prerequisites for reporting proven profile flags.

**Acceptance:** use the plan's M1 criteria, including disabled-but-captured mods, missing enabled content, multiple profiles, stale data and legacy snapshots. Reporting is read-only. Vortex registry/profile restoration uses the same captured model later, but requires V1's scoped staging and coordinated recovery gates.

## S1 — Component and provenance model

**Narrow slice implemented on 2026-12-11:** schema 2 adds required, checksummed profile metadata while retaining schema 1 readers/writers for ordinary captures. Exact semantics and older-reader limits belong in [state-schema.md](state-schema.md#schema-2-profile-component). Broader component selection and portability remain proposed below. Strict offline profile restore is now implemented through its separate compound-journal contract.

**Proposed design:** separate the state description from the chosen restore targets and operations. Candidate components are game build/depots and files, mod library and versions, deployment, Vortex profile/rules, dependencies, settings, optional saves, compatibility evidence, and health reports.

Resolve these decisions before writing a new persisted format:

- Stable mod/component identities, evidence provenance, timestamps, and explicit unknown values; advisory compatibility claims must be distinguishable from measured results.
- Logical or remappable roots while retaining original paths as provenance; profile IDs, deployment paths, apply markers, journals, and recovery pointers need their own mapping rules.
- Distinct semantics for a component that is absent, captured empty, or intentionally excluded from restore. Empty staging must not silently mean delete the user's mod library.
- Schema 1 reading, unsupported-schema handling, optional-component defaults, migration/rollback, and outstanding legacy/current restores. Do not rewrite old states in place implicitly.
- Whether observations such as health reports belong inside an immutable snapshot, alongside it, or in a separately versioned report; keep hashes and provenance meaningful.

**Acceptance:** a reviewed schema/restore-policy proposal, compatibility examples for old states, and a synthetic failure/recovery test plan. Existing CLI behavior and safety defenses remain the baseline. Add a focused decision record only for an approved lasting tradeoff; do not create placeholder files.

## G1/G2 — Clean game content and historical mod pairing

### G1: Fresh mode

**Proposed:** `--fresh` for capture and apply, including historical capture. Build a clean game tree from the exact selected Steam depot inventory, restoring modified original files and excluding non-depot mod payloads and relevant generated caches. Define how game-required files and intentional settings/configuration are classified.

**Decision gate:** prefer a clean game payload with the mod library preserved; confirm whether staging is captured and whether apply leaves it untouched. The current live apply reconciles staging unconditionally. Merely putting an empty staging directory in a fresh snapshot would remove active library files into recovery storage, so this needs an explicit component policy, not an empty-folder workaround.

An existing modded snapshot may lack pristine bytes for overwritten Steam files. Fresh apply must validate the exact required originals from a trusted local source or an explicitly authorized download; it must not claim to reconstruct them from hashes alone. Preserve the selected build/language/DLC plan.

**Acceptance:** capture leaves the live installation unchanged. Apply has a scope-specific dry run and reversible changes, with no irreversible mod/save loss. Fixtures cover deployed/manual mods, modified originals, leftover files/caches, missing source content, and preserved staging. A game-tree hash match is not a claim that external Vortex state is clean.

### G2: Historical game and mod-version pairing

**Proposed:** `--mods-from STATE` or an equivalent explicit selection, initially reusing a known captured mod set. Later investigate local Vortex download archives and externally available historical metadata/content. All are new capabilities, not extensions already provided by `--game-version`.

Candidate evidence includes Nexus file IDs, declared game/framework requirements, required/optional dependencies, incompatibilities, and load-order requirements. Do not infer compatibility from publication dates or assume old downloads remain available. Distinguish user-selected, requirement-matched, tested, incompatible, and unknown pairings.

**Acceptance:** the plan identifies game and mod sources separately; captured game overlays and staging versions stay consistent. Missing/ambiguous requirements are surfaced before mutation. Fixtures include manual files, conflicting frameworks/dependencies, absent historical payloads, and target-executable protection. A fresh historical base plus an explicitly selected mod set should be possible without changing the existing default historical workflow silently.

## H1/H2 — Health and mod diagnostics

**Proposed:** `--check` for a current installation or snapshot, optionally with a machine-readable report. Keep `--verify` responsible for snapshot structure/content integrity; do not redefine a successful checksum as functional health.

| Stage | Candidate checks | Evidence and acceptance |
| --- | --- | --- |
| H1: static, read-only | Missing/corrupt files, broken link relationships, duplicate/orphan candidates, file collisions, Vortex/file drift, Steam-depot differences, declared dependency/version/rule conflicts. | Build on existing hashes and inventories, then M1/S1 metadata. A modded Steam-file difference is not automatically an error. Missing metadata produces UNKNOWN, not PASS or a guessed incompatibility. |
| H2: existing-log analysis | Load/init failures, compilation errors, missing dependencies and incompatible plugins from CET, RED4ext, REDscript, ArchiveXL, TweakXL, REDmod, crash reports, or other identified sources. | Research formats/version support first. Associate evidence with a run, game build, mod state, and timestamp. Old or unmatched logs cannot establish the current loaded state. Do not launch the game automatically for diagnosis. |

Reports use PASS, WARNING, ERROR, and UNKNOWN, with scope, rule/source, freshness, and practical impact. Redact private paths and account/session data in shareable output. Acceptance includes synthetic positive, negative, malformed, missing, and stale-evidence cases, deterministic output for the same inputs, and a read-only guarantee. H2 can proceed separately from H1 and must not imply complete log coverage or guaranteed playability.

## V1/V2 — Vortex management and deployment policy

### V1: Profile-aware integration research and adapter

Build further profile integration on the implemented Vortex 2.12 offline LevelDB adapter; archived startup/extension approaches are outside the active plan. The standalone CLI/native Autoloot transitions have basic live qualification. The [managed apply contract](vortex-apply-plan.md) now implements new state-named profiles, offline selection and compound recovery, with legacy strict matching and qualified format 3 reconstruction of removed/changed packages. Combined native deployment remains proposed; first-start/profile visibility still needs qualification. Autodeploy is a normal operating assumption, so manager startup/profile selection can itself mutate deployed files. Establish supported versions, data ownership, recovery boundaries, and privacy before choosing an adapter.

**Changed product requirement, 2026-12-12:** strict refusal was the initial implementation boundary, not the desired final behavior. Reconstruct missing/changed captured packages and their required Vortex records from a complete state, with protected version coexistence and recoverable writes. Format 3 now reconstructs qualified installed packages; older formats still refuse mismatches. Do not bypass preflight or assume the current narrow metadata projection contains every registration/rule field; the [reconstruction contract](vortex-apply-plan.md#package-reconstruction-2026-12-12) owns implemented scope and remaining qualification.

Desired state includes active profile ID/name, per-profile mod versions/enabled status, conflict/deployment rules, load order, and relevant settings. The maintainer chose new-profile creation/activation for initial managed restore, using the state name and captured flags; updating existing profiles is outside that scope. Identity mappings on another PC require separate design.

Implemented recovery slice: [centralized restore points and extended undo](vortex-apply-plan.md#centralized-restore-points-and-extended-undo). Group retained payloads under `--store/restore-ID`, recommend same-volume storage without requiring it, and reconstruct the complete pre-apply state using protected identical snapshot content plus additional originals. New schema 3 points implement confirmed recovery after later supported deployment/install/status changes. Older differential points retain old restrictions; live/cross-volume qualification remains separate.

**Acceptance gate:** controlled synthetic/isolated fixtures demonstrate restore followed by Vortex start, deploy, and purge, with clear limits on what is reproduced. Other games/profiles and shared library users remain protected. Metadata writes have backup/recovery and join the restore failure model. No claim of complete Vortex synchronization before this evidence exists.

### V2: Explicit deployment overrides

**Proposed:** `--apply-all` or an equivalent policy. It would intentionally change captured activation/deployment choices, so it must remain separate from default exact file restoration.

Depends on V1 and adequate dependency/conflict/variant evidence. Copying all staged files cannot resolve installers, mutually exclusive variants, ordering, or conflicts. Unresolved decisions must be shown and resolved before mutation, not silently guessed.

**Acceptance:** default apply does not enable additional staged-only mods; an override has a full deployment plan, explicit scope, validation, dry run, and undo for files plus affected metadata. Demonstrate that unrelated profiles are unchanged.

## P1 — Portable states and Windows PC migration

**Proposed:** remap user, drive, Steam library, game, staging, and settings roots without relaxing path validation. Recreate required hardlinks on suitable target volumes. Redesign embedded deployment references and recovery pointers; do not relocate an unfinished restore.

| Mode | Intended outcome | Prerequisites / limits |
| --- | --- | --- |
| Standalone migration | An independent game tree with the selected mod payloads and explicitly selected external components. | S1 mapping and target-environment checks. Current `--output-game` is only a starting point: settings/saves may still be shared, and embedded Vortex metadata is not relocated. Validate runtime prerequisites instead of promising universal playability. |
| Managed migration | Target Vortex library, profile/rules, deployment, settings, and optionally saves agree with the restored files. | S1 + V1; S2 if saves are included. Needs destination profile/identity mapping and the adapter's proven recovery model. |

Investigate whether the current self-contained state directory is sufficient before introducing an archive or candidate `--export`, `--import`, or `--portable` commands. A later manifest-only state needing re-downloads is a different product contract from a complete offline payload.

**Acceptance:** full integrity preflight, capacity/path/collision checks, mapped dry run and undo, credentials/session tokens excluded, and an explicit Steam/DLC access-check strategy whose availability is researched first. Unknown access must not be reported as verified. Synthetic multi-root/volume and interrupted-migration cases precede any specifically authorized isolated PC trial. Integrity checks do not authenticate the snapshot's origin.

## S2 — Optional saves and compatibility evidence

**Proposed:** explicit capture, listing, and restore options such as `--include-saves`, `--saves`, and `--restore-saves`. Discover the Windows Saved Games location and overrides rather than assuming a fixed username/path. Cover manual saves, autosaves, quicksaves, and unknown types.

Research available save metadata before promising fields: identity/name/type, timestamps, patch, playtime/character, DLC requirements, mod associations, owning NCR state, and checksum. Do not assume saves contain a complete mod list. If NCR records its own launch/state associations, identify them as observations or inferences with confidence and timestamps, including files changed outside NCR.

**Proposed acceptance:** no default save overwrite/delete; separately selected destinations, conflict handling, verified copies, dry run, and undo. Compatibility statuses may include matching state, likely compatible, missing mods/DLC, version mismatch, and unknown, but must expose their evidence. Matching hashes or state metadata do not guarantee loading; an authorized successful load only establishes the tested case.

Research Steam Cloud and cross-progression interactions before enabling restore in those environments. Define a user-controlled synchronization/conflict procedure and recovery tests; do not promise to prevent remote overwrite without a verified mechanism. Portability and compatibility assessment can build on S1/M1/H1, while initial safe save backup can be delivered separately.

## Turning this roadmap into bounded work

Follow the [near-term priorities](#near-term-priorities-2026-12-12) rather than treating combined native deployment as the immediate next feature. Qualify the implemented [offline managed apply](vortex-apply-plan.md), qualify format 3 reconstruction and establish performance evidence before optimizing. Address B0 safety gaps as concrete cases arise. The [M1 checkpoint](m1-mod-inventory-plan.md) records the existing capture/reporting baseline; saves, portability, complete rules and broader component schemas remain separate work.

For each later issue, record: workstream ID, verified baseline and source, requested outcome, exclusions, dependencies, open research decisions, data-loss/privacy risks, acceptance criteria, synthetic regression cases, affected docs, and validation environment. Split research/design from implementation where feasibility is unknown. Create GitHub issues only when requested; this update creates none.

Before a major implementation, present a technical plan with concrete component/CLI/schema choices and migration/recovery behavior. Preserve existing CLI functions, schema/legacy readability, guards, locks, integrity checks, and path restrictions unless an explicitly approved design changes the contract. Reuse [testing.md](testing.md) and [safety.md](safety.md) for executable procedures. Treat transactional restore, complete undo, and no data loss as design goals with stated failure limits, not guarantees already established by the code.
