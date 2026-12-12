# Vortex integration boundary

NCR captures game/staging file evidence and optionally persistent profile metadata. The offline provider never starts Vortex or calls its CLI. Source: [cli.py](../src/night_city_restore/cli.py), [capture.py](../src/ncr_vortex/capture.py) and [database.py](../src/ncr_vortex/database.py). On-disk contracts belong in [state-schema.md](state-schema.md).

## Profile metadata capture

`--safe --sync-vortex` reads a checked copy of the closed Vortex 2.12 database, selects a Cyberpunk profile, joins manager records and raw activation flags, validates paths, and writes component format 3 with allowlisted package registration data. Existing states remain readable. Node and classic-level 3.0.0 are optional feature dependencies; no extension is needed for capture.

The [offline adapter contract](vortex-offline.md) owns source-code evidence, runtime selection, read leases, limits, separate status-changing commands, full backups and pending-write recovery. [README](../README.md#capture-vortex-profile-metadata) owns setup/examples, and [TESTS.md](../TESTS.md) owns manual qualification. The earlier automatic-start bridge remains research history and is not the capture provider.

Separate `ncr-vortex` commands can edit selected-profile persistent flags in a backed-up batch. Without `--deploy` they do not deploy files, activate a different profile or implement `ncr --apply --sync-vortex`. Explicit `deploy`/`--deploy` now delegates whole-profile deployment to a separate [native extension/coordinator](vortex-deploy.md). Direct writes bypass native hooks/dependency checks. See the offline contract before changing that boundary.

## Capturing deployments

NCR scans the game inventory for files named `vortex.deployment.json`, case-insensitively, including those in subdirectories. For each manifest, it requires:

- An object with `gameId` equal to `cyberpunk2077`.
- `stagingPath` matching the selected staging root and `targetPath` matching the directory containing that deployment manifest, after path validation.
- A `files` list whose rows supply `source`, `relPath`, and optional `target` paths.

For a row, the game path is the manifest directory plus optional `target` plus `relPath`; the staging path is `source` plus `relPath`. Relative components use NCR's safe-path validation. Duplicate deployment destinations across manifests are rejected.

A deployment becomes a recorded link only when both inventory entries exist and `os.path.samefile` confirms that game and staging refer to the same file. A matching filename or checksum alone is insufficient. Other deployment rows generate a warning and mark the destination as loose; only files actually present can be captured. Staging-only mods remain in the staging snapshot and are not newly deployed by NCR.

Both trees are copied into independent snapshot payloads. Captured link pairs must have identical file records. NCR checks the source inventories and manifest bytes indirectly through the ordinary source fingerprints/copies; it does not coordinate a Vortex database transaction. Keep Vortex closed as required by the process guard.

## Restoring deployments

Live apply prepares staging first, then game hardlinks to the appropriate prepared or unchanged staging file. Actual link creation requires a filesystem supporting hardlinks and the same volume; the README targets NTFS. Existing correct links can remain unchanged. A loose game file is copied independently even if it currently has an obsolete hardlink and identical bytes.

Standalone `--output-game` copies game payloads independently of staging. It does not relocate Vortex deployment metadata or reconnect Vortex to that directory. Treat it as a file inspection/game-copy workflow, not a portable Vortex profile.

Ordinary apply restores captured deployment files as file content without manager metadata. Opt-in [managed apply](vortex-apply-plan.md) creates a state-named profile and selects it offline. Format 3 can add isolated package instances after removal/update/edit, remap saved flags/per-mod references and deployment-manifest sources, and rebuild actual hardlinks while preserving existing packages/profiles. Formats 1/2 require a matching library. Complete game load order, collections, archives and arbitrary hooks remain outside that contract. A later **Deploy Mods** uses Vortex's current state and may change restored files; startup with autodeploy is not a passive check.

Managed matching distinguishes package bytes from the known root-level deployment-manifest backups. Current `vortex.deployment.[TYPE.]json`/`msgpack` files or their absence are retained; their captured copies still undergo snapshot integrity checking. Names inside mod directories, manager-owned paths and recorded hardlink sources remain package content; they are never exempted as root bookkeeping. Unknown root files, including the staging ownership marker, must still match. The [managed contract](vortex-apply-plan.md#strict-preflight-and-shared-library) owns exact classification and its source evidence. Ordinary file-only staging reconciliation is unchanged.

## Validation for changes

Use the synthetic deployment fixtures in [test_ncr.py](../tests/test_ncr.py), not a live staging directory. The [central regression index](testing.md#coverage-and-prerequisites) identifies the owning suites for hardlink/copy semantics, staging integrity, and restore/undo coverage. Verify restored bytes and actual file identity, including independent loose files and standalone copies.

For altered manifest parsing, additionally exercise malformed paths/rows, duplicate targets, and missing source/target files as relevant; existing tests do not establish exhaustive Vortex-format coverage. Follow [testing.md](testing.md) for safe execution and [compatibility.md](compatibility.md) for mod limits.
