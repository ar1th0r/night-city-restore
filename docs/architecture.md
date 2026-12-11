# Architecture

This describes the current implementation, verified from source. User workflows belong in the [README](../README.md); persisted contracts belong in [state-schema.md](state-schema.md).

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
- **Managed apply:** opt-in `--sync-vortex` delegates strict library checks, private DB coordination and scoped profile/selector inverse to [managed.py](../ncr-vortex/managed.py). Apply staging is validation-only; NCR coordinates file activation and a guarded metadata batch through central journal schema 3. Managed undo additionally restores the recorded Cyberpunk metadata/library/profile-file scope after confirmed later edits. Vortex stays closed. See [managed apply](vortex-apply-plan.md).
- **Standalone apply:** prepare only the game tree and an apply marker, then rename into a new output directory. It does not activate staging or settings and produces no live-restore Undo ID.
- **Undo:** schema 3 validates protected originals, previews later changes, obtains confirmation, preserves the current scope and reconciles the complete pre-apply state. Schema 1/2 and legacy journals retain their differential readers. Recovery artifacts remain available on disk.
- **Safe start:** check locks/pending recovery/processes and launch the game executable directly. It is not a Steam update policy.

## Dependency direction

`ncr.py` coordinates the domain modules. Filesystem helpers are shared by snapshots, recovery, Steam parsing, and depot assembly. Snapshot metadata uses `VersionPlan`; historical assembly uses Steam file/chunk records and the login wrapper. Avoid moving CLI policy into low-level file helpers or importing the CLI from domain modules.

Build and CI ownership, including the source-distribution/wheel distinction, is documented in [testing.md](testing.md). Scope exclusions and unverified compatibility are in [compatibility.md](compatibility.md).
