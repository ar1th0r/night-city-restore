# Post-release roadmap

Goal: evolve NCR from file-based snapshots into reproducible, portable Cyberpunk 2077 state management, without weakening existing restore safety.

This planning backlog incorporates the maintainer's post-release draft and the source audit of NCR 1.0.0 on 2026-12-10. **Verified baseline** describes current code; **proposed** describes future work; **research** marks capabilities or formats not established here. Recording an item does not authorize implementation, live-system experiments, or GitHub issue creation. Delivery order is proposed, with no release dates or compatibility promises.

Read current contracts in [architecture](architecture.md), [state schema](state-schema.md), [CLI](cli.md), [Vortex](vortex.md), [Steam](steam.md), [compatibility](compatibility.md), and [safety](safety.md). This roadmap owns future outcomes and decision gates, not copies of those contracts. Every new CLI spelling below is illustrative and **not implemented**.

## Verified starting point

| Area | Implemented now | Gap relative to the draft |
| --- | --- | --- |
| Snapshot state | Schema 1 stores game/staging files, directories, hashes, observed deployment links, depot plans, original absolute paths, and optional UserSettings. | No semantic mod inventory, profile state, dependency graph, saves, or health report. See `save_locked` in [ncr.py](../ncr.py) and [ncr_snapshot.py](../ncr_snapshot.py). |
| Restore | Differential live apply reconciles both game and selected staging trees, prepares changes, and retains replaced/removed files for undo. Standalone output copies only the game tree. | No component-selection policy, portable live restore, or Vortex database synchronization. See `compare_tree`, `apply_live`, and `preview` in [ncr.py](../ncr.py). |
| Vortex | The selected staging path defaults to the conventional location or an override; deployment manifests validate the chosen paths and identify actual hardlinks. | No profile discovery, enabled-state capture, load-order/conflict-rule management, or supported adapter established. |
| Historical builds | Exact Steam content can be assembled with the current mod overlay, current staging library, and current settings. | No earlier mod-version selection or automatic compatibility resolution. See `historical_files` in [ncr_depots.py](../ncr_depots.py). |
| Integrity and diagnostics | `--verify` hashes recorded snapshot payloads; optional Steam sync checks depot content. | Integrity is not functional health, compatibility, successful loading, or entitlement validation for a different PC. |
| Portability and saves | Snapshots can be copied as directories and verified elsewhere; live apply requires recorded paths. | Standalone output is not complete migration. Saves and Cloud synchronization are outside current scope. |

### What happens after the installation changes?

For a live apply to the same recorded roots, the current file reconciliation behaves as follows. This is file-level evidence, not proof of Vortex's internal state.

| Change since capture | Current apply behavior | Remaining uncertainty or risk |
| --- | --- | --- |
| New staged or deployed files, including manual mods | Files absent from the snapshot leave the active trees and are moved into recovery storage. | This is not a Vortex uninstall/disable operation; database entries are not reconciled. |
| Updated or removed captured mods | Captured bytes are restored where different or missing; recorded hardlinks are reconstructed as needed. | Vortex may retain metadata for another version or an uninstalled mod. |
| Different deployment or disabled mods | The captured game/staging trees and link relationships are restored. Staging-only files do not become newly deployed. | Enabled/disabled and expected-to-load status cannot be inferred reliably from presence alone. |
| Another Vortex profile selected | File restoration still targets the entire selected staging tree and game tree. | The active profile is not switched. Other profiles sharing that library are not isolated by NCR; next start/deploy/purge behavior needs investigation. |

Existing round-trip, independent-copy, historical-assembly, and recovery evidence is indexed in [testing.md](testing.md). The complete lifecycle matrix above still needs dedicated coverage, especially profile changes and later Vortex operations.

## Proposed sequence and dependencies

```text
B0  Baseline corrections and safety evidence
 |
M1  Read-only mod inventory and lifecycle model
 +----> H1/H2  Static diagnostics and existing-log analysis
 |
S1  Component, provenance, and schema design
 +----> G1 ----> G2   Fresh game and historical mod pairing
 +----> V1 ----> V2   Vortex adapter research and deployment options
 +----> P1           Standalone migration, then managed migration
 +----> S2           Optional save backup and state association

Managed migration also depends on V1; carrying saves depends on S2.
```

Arrows describe delivery prerequisites, not a ban on parallel research. M1 can begin with read-only reports without changing persisted snapshots. Do not select a new schema version or start broad restore changes before S1's contract is reviewed.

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

Acceptance: each maintenance change has a bounded diff and the relevant checks from [testing.md](testing.md). Items without a completed status remain open; the two completed documentation follow-ups do not change application behavior.

## M1 — Read-only mod inventory and lifecycle

**Proposed:** `--mods` for the current installation or a saved state, with an optional drift comparison. Report separate dimensions for staged/installed, enabled/disabled, deployed, expected to load, and observed loaded status. A staged file or hardlink is not evidence that a plugin loaded successfully.

Candidate metadata: mod name and identity, version, Nexus mod/file IDs, manual versus Vortex provenance, profile association, dependencies, and known game-version requirements. Store the source and observation time for each claim; unavailable identity/version/status must remain unknown. Folder names alone are not authoritative mod IDs. Old schema 1 snapshots cannot retrospectively supply profile or dependency facts they never captured.

**Research:** determine what can be obtained safely from deployment files, local metadata, documented Vortex facilities, and optional external services. No Vortex/Nexus API capability or complete metadata coverage is established by this roadmap.

**Acceptance:** reports do not mutate targets or start the game. Synthetic scenarios cover newly installed, updated, redeployed, disabled, uninstalled, manually installed mods and a profile switch. Output distinguishes observed file drift from inferred mod status and shows uncertainty instead of inventing facts.

## S1 — Component and provenance model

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

Investigate documented interfaces, an extension approach, or a narrowly scoped metadata restore. Direct edits to an internal database are not an assumed or approved implementation strategy. Establish supported versions, data ownership, recovery boundaries, and privacy before choosing an adapter.

Desired state includes active profile ID/name, per-profile mod versions/enabled status, conflict/deployment rules, load order, and relevant settings. Decide whether restore updates an existing profile, creates a new one, or offers both. Identity mappings on another PC require separate design.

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

Recommended next planning slice: the M1 lifecycle/report specification, targeted V1 metadata-source research, and B0's remaining safety work. The current architecture and schema documentation already satisfy the draft's initial documentation tasks; broader profile/API/save-format research and an extended-schema proposal remain outstanding.

For each later issue, record: workstream ID, verified baseline and source, requested outcome, exclusions, dependencies, open research decisions, data-loss/privacy risks, acceptance criteria, synthetic regression cases, affected docs, and validation environment. Split research/design from implementation where feasibility is unknown. Create GitHub issues only when requested; this update creates none.

Before a major implementation, present a technical plan with concrete component/CLI/schema choices and migration/recovery behavior. Preserve existing CLI functions, schema/legacy readability, guards, locks, integrity checks, and path restrictions unless an explicitly approved design changes the contract. Reuse [testing.md](testing.md) and [safety.md](safety.md) for executable procedures. Treat transactional restore, complete undo, and no data loss as design goals with stated failure limits, not guarantees already established by the code.
