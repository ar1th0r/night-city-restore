# M1: offline capture and snapshot mod inspection

## Implementation checkpoint: 2026-12-11

Implemented: closed-LevelDB-copy capture with `--safe --sync-vortex`, saved-state `--mods STATE` text/JSON reports, and the separate [ncr-vortex](../ncr-vortex/README.md) database CLI. The visible tool directory/command is `ncr-vortex`; `ncr_vortex` is its internal Python package. Schema 1 and both saved metadata component versions remain readable without migration.

The [offline contract](vortex-offline.md) owns the source-verified Vortex 2.12 schema, source leases, narrow projection, atomic flag batches, backups and recovery. [CLI](cli.md#saved-mod-report) owns the report contract. [Setup](setup.md) owns the per-user Python/Node/classic-level installation. Offline capture never starts Vortex. Explicit native deployment is now implemented separately in the [deployment contract](vortex-deploy.md); basic standalone and Autoloot enable/disable live trials passed; broader qualification remains open.

## Current qualification

- Synthetic LevelDB tests cover stable read copies, raw absent/false distinctions, manager-reference union, invalid IDs/types, parent blobs, timestamp preservation, scoped batches, full backups/restore and failures before/after commit.
- Snapshot tests cover schemas/components, legacy unknown coverage, metadata integrity, captured file/link evidence and installation-independent reports.
- Setup has private-directory, pinned-download, extraction-boundary and publish-after-probe checks. Runtime dependencies are isolated from the user's global installations; original Vortex data and Defender policy are outside setup.
- User data/UI qualification is still separate: first list profiles/mods, inspect results, then decide any write/restore trial. Keep fault injection and native restore tests synthetic. Do not repair a missing NCR journal by deleting workspaces or inventing metadata.

## Acceptance boundaries

- Capture a selected Cyberpunk profile and the union of manager records/profile references from a stable closed database. Preserve raw true/false/absent flags; reject unsupported types, versions, root mismatches and source drift before publishing a state.
- Inspect saved flags separately from captured staging/deployment evidence, including disabled-but-captured mods, missing enabled content and stale manager references. Reports use only the selected snapshot, keep legacy facts unknown, and handle multiple profiles through the captured selection. Current/live drift comparison remains future work.
- Preserve old readers' contracts within the current implementation: schema 1 and both metadata component versions remain readable; malformed required metadata fails instead of degrading to a legacy report.
- Qualify standalone writes/backups/full restore against the [offline safety contract](vortex-offline.md#write-safety-backups-and-recovery) with the synthetic/manual matrix in [TESTS.md](../TESTS.md). This does not qualify coordinated file/profile apply or automatic deployment.

## Next decisions after CLI testing

The [managed apply contract](vortex-apply-plan.md) now implements new state-named profiles, durable offline selection and compound recovery. The current managed implementation refuses missing records or changed shared payloads before activation. Synthetic qualification does not authorize applying a real state. Broader first-start/profile visibility and combined native deployment remain separate gates.

On 2026-12-12 the maintainer required restoration after captured mods are removed or updated. Strict refusal is therefore an interim implementation limit, not the final product contract. The [reconstruction requirement](vortex-apply-plan.md#proposed-package-reconstruction-requirement-2026-12-12) owns metadata-sufficiency, coexistence and recovery questions; implementation is still outstanding. Follow the [near-term roadmap](roadmap.md#near-term-priorities-2026-12-12) for the PR/refactor/performance sequence.

Assume autodeploy is common. A later Vortex start/profile selection can immediately mutate deployed game files; it is an explicit deployment-capable action, not a passive UI check. Ordinary capture/status edits never start Vortex. Only explicit `deploy`/`--deploy` may open it; do not change automation settings to simplify a test. Define and back up the expected game/staging effects before that future trial.

## Archived research

The abandoned startup/extension/IPC designs and their complete reviewed code, prior tests and research notes are preserved in the [verified archive](../archive/README.md). They are excluded from the runtime wheel and active workflow. Legacy metadata parsing remains solely for compatibility; it does not reactivate an archived transport.
