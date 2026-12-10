# Architecture

This describes the current implementation, verified from source. User workflows belong in the [README](../README.md); persisted contracts belong in [state-schema.md](state-schema.md).

## Entry points and module ownership

NCR is a flat collection of Python modules, without a service, GUI, database, or runtime package dependencies. The installed `ncr` command calls `ncr:main` through [pyproject.toml](../pyproject.toml). `python -m ncr` and [ncr.cmd](../ncr.cmd) reach the same CLI. The optional [ncr_setup.py](../ncr_setup.py) changes the Windows user PATH; it is not part of normal snapshot operations or the wheel's module list.

| Source | Responsibility and useful symbols |
| --- | --- |
| [ncr.py](../ncr.py) | Argument validation and orchestration: `main`, `save_locked`, `deployed_links`, `compare_tree`, `apply_live`, `undo_restore`, `safe_start`. |
| [ncr_files.py](../ncr_files.py) | Path validation, tree inventories, locks, capacity checks, checked copies, hashes, progress. |
| [ncr_snapshot.py](../ncr_snapshot.py) | `load_state`, file verification, current/legacy apply markers. |
| [ncr_recovery.py](../ncr_recovery.py) | `RestoreDelta`, durable journal replacement, pending-restore discovery, forward/reverse file moves. |
| [ncr_steam.py](../ncr_steam.py) | Installation discovery, ACF and binary metadata parsers, depot plans, branch resolution, executable version lookup. |
| [ncr_depots.py](../ncr_depots.py) | Manifest/content lookup and historical snapshot assembly, including chunk reuse. |
| [ncr_depot_login.py](../ncr_depot_login.py) | DepotDownloader subprocess, QR display, transient authentication retries, temporary account-store lifetime. |
| [ncr_version.py](../ncr_version.py) | Tool version shared by packaging and the CLI; separate from game and schema versions. |
| [test_ncr.py](../test_ncr.py) | Synthetic integration tests and mocked platform/subprocess checks. |

## Operation boundaries

- **Plan:** resolve the installed or requested `VersionPlan` without creating a snapshot. Steam cache requirements are described in [steam.md](steam.md).
- **Save:** inventory the game and staging trees, identify deployed links, and select either the installed files or historical depot files plus a mod overlay. Copy into a private `.partial` tree, check source stability, write metadata, then rename to the final snapshot ID. Snapshots contain separate copies of deployed hardlink pairs.
- **Verify:** validate the snapshot structure, then hash every recorded payload. Does not require Steam discovery.
- **Live apply:** validate destinations and snapshot files, compare with live content, prepare changed files and hardlinks in sibling workspaces, write recovery metadata, then perform file moves. The detailed mutation and recovery guarantees are in [safety.md](safety.md).
- **Standalone apply:** prepare only the game tree and an apply marker, then rename into a new output directory. It does not activate staging or settings and produces no live-restore Undo ID.
- **Undo:** reconstruct the recorded move plan, validate original target paths, and reverse groups in reverse order. Recovery artifacts remain available on disk.
- **Safe start:** check locks/pending recovery/processes and launch the game executable directly. It is not a Steam update policy.

## Dependency direction

`ncr.py` coordinates the domain modules. Filesystem helpers are shared by snapshots, recovery, Steam parsing, and depot assembly. Snapshot metadata uses `VersionPlan`; historical assembly uses Steam file/chunk records and the login wrapper. Avoid moving CLI policy into low-level file helpers or importing the CLI from domain modules.

Build and CI ownership, including the source-distribution/wheel distinction, is documented in [testing.md](testing.md). Scope exclusions and unverified compatibility are in [compatibility.md](compatibility.md).
