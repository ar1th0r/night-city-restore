# Vortex integration boundary

This describes NCR's implemented file-based integration, not a Vortex API or a guarantee about all Vortex releases. Sources: `deployed_links`, `save_locked`, `compare_tree`, and `apply_live` in [ncr.py](../ncr.py). On-disk metadata is specified in [state-schema.md](state-schema.md).

## Capturing deployments

NCR scans the game inventory for files named `vortex.deployment.json`, case-insensitively, including those in subdirectories. For each manifest, it requires:

- An object with `gameId` equal to `cyberpunk2077`.
- `stagingPath` matching the selected staging root and `targetPath` matching the directory containing that deployment manifest, after path validation.
- A `files` list whose rows supply `source`, `relPath`, and optional `target` paths.

For a row, the game path is the manifest directory plus optional `target` plus `relPath`; the staging path is `source` plus `relPath`. Relative components use NCR's safe-path validation. Duplicate deployment destinations across manifests are rejected.

A deployment becomes a recorded link only when both inventory entries exist and `os.path.samefile` confirms that game and staging refer to the same file. A matching filename or checksum alone is insufficient. Other deployment rows generate a warning and mark the destination as loose; only files actually present can be captured. Staging-only mods remain in the staging snapshot and are not newly deployed by NCR.

Both trees are copied into independent snapshot payloads. Captured link pairs must have identical file records. NCR checks the source inventories and manifest bytes indirectly through the ordinary source fingerprints/copies; it does not coordinate a Vortex database transaction. Close Vortex as required by the process guard.

## Restoring deployments

Live apply prepares staging first, then game hardlinks to the appropriate prepared or unchanged staging file. Actual link creation requires a filesystem supporting hardlinks and the same volume; the README targets NTFS. Existing correct links can remain unchanged. A loose game file is copied independently even if it currently has an obsolete hardlink and identical bytes.

Standalone `--output-game` copies game payloads independently of staging. It does not relocate Vortex deployment metadata or reconnect Vortex to that directory. Treat it as a file inspection/game-copy workflow, not a portable Vortex profile.

NCR restores captured deployment files as file content. It does not read/write Vortex profiles, load order state, conflict rules, download archives, or the Vortex application database. A later **Deploy Mods** uses Vortex's current state and may change restored files. Do not promise that restoring files restores Vortex's full understanding of the setup.

## Validation for changes

Use the synthetic deployment fixtures in [test_ncr.py](../test_ncr.py), not a live staging directory. Relevant tests are:

- `test_raw_round_trip_preserves_previous_and_vortex_hardlink`
- `test_vortex_copy_deployment_remains_independent`
- `test_same_size_corrupt_staging_file_is_detected_before_restore`
- `test_failed_live_restore_reverses_the_file_moves`
- `test_interrupted_restore_is_recovered_using_the_journal`

For altered manifest parsing, additionally exercise malformed paths/rows, duplicate targets, and missing source/target files as relevant; existing tests do not establish exhaustive Vortex-format coverage. See [testing.md](testing.md) for safe execution and [compatibility.md](compatibility.md) for mod limits.
