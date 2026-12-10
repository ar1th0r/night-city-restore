# Development validation and packaging

Run checks from the repository root. NCR has no runtime dependencies; tests use `unittest` and the standard library. Build tooling is separate from application dependencies.

## Routine checks

```powershell
python -B -m unittest -v
python -m compileall -q . .github/scripts
python -B -m ncr --help
python -B -m ncr --version
```

The syntax command creates ignored `__pycache__` files. For a check without bytecode writes, parse the root Python modules and `.github/scripts/*.py` with `ast.parse` instead. `-B` alone does not prevent explicit `compileall` output.

Focused checks use standard dotted unittest names, for example:

```powershell
python -B -m unittest -v test_ncr.NightCityRestoreTests.test_raw_round_trip_preserves_previous_and_vortex_hardlink
python -B -m unittest -v test_ncr.NightCityRestoreTests.test_sync_steam_records_the_target_branch_and_is_reversible
python -B -m unittest -v test_ncr.DepotLoginTests
```

Choose regressions for behavior that changed; do not add wording-only tests for documentation edits. Run the full suite before reporting application work complete, or state the exact environment blocker.

## Fixture safety and coverage

[test_ncr.py](../test_ncr.py) creates temporary mock game/staging/store trees with a real local hardlink, fake ACF/depot/appinfo data, and synthetic subprocess output. The general CLI harness patches `guard_processes` and passes explicit Steam, staging, settings, and store paths; it does not depend on running user applications. Launch tests mock `Popen`; PATH setup tests mock the registry. Preserve these isolation properties when extending tests.

| Change area | Existing regression entry points in `test_ncr.py` |
| --- | --- |
| Ordinary restore and standalone output | `test_raw_round_trip_preserves_previous_and_vortex_hardlink`, `test_file_and_directory_changes_are_reversible` |
| Integrity and paths | `test_corrupted_snapshot_cannot_change_active_files`, `test_same_size_corrupt_staging_file_is_detected_before_restore`, `test_path_overrides_and_overlap_checks`, `test_rejects_windows_relative_path_aliases`, `test_rejects_junction_inside_game_without_reading_its_contents` |
| Failures and recovery | `test_failed_live_restore_reverses_the_file_moves`, `test_interrupted_restore_is_recovered_using_the_journal`, `test_insufficient_space_leaves_snapshot_unpublished_and_restore_untouched`, `test_cancelled_backup_is_retryable`, `test_stale_backup_lock_and_partial_leave_an_existing_snapshot_readable` |
| Legacy compatibility | `test_previous_restore_marker_is_read_and_excluded_from_backups`, `test_can_undo_a_previous_version_journal` |
| Vortex file semantics | `test_vortex_copy_deployment_remains_independent` plus the ordinary round trip and staging integrity checks |
| Historical Steam content | `test_historical_console_import_checks_content_and_keeps_configuration`, `test_download_moves_private_cache_only_and_checks_binary_manifest`, `test_historical_download_reuses_shifted_chunks_and_builds_empty_marker`, `test_hardlinked_download_cannot_enter_a_snapshot` |
| Plans and Steam sync | `test_branch_from_sharded_cache_preserves_language_and_matches_dlc`, `test_explicit_manifest_plan_does_not_require_a_cached_branch`, `test_sync_steam_records_the_target_branch_and_is_reversible`, `test_sync_steam_rejects_a_modified_depot_file_even_with_a_valid_snapshot`, `test_steam_sync_refuses_an_unfinished_update` |
| Downloader sign-in | `DepotLoginTests` tests QR refresh, cancellation, transient failure, non-retryable errors, and sign-in reuse/rejection. |

Hardlinks require filesystem and process permissions even though tests are synthetic. Restricted sandboxes can fail in `setUp` with `WinError 5` before testing NCR. Report that as an environment failure, not a passed or skipped suite. If permitted, rerun the unchanged suite in an environment supporting local hardlinks; do not substitute file copies to make it pass. The Windows junction test can explicitly skip if junction creation is unavailable. Never resolve a test limitation by using a real installation.

The suite does not establish real Steam/Vortex interoperability, Windows process enumeration completeness, all binary cache layouts, power-loss durability, or game/mod/save compatibility. There is no configured coverage threshold, linter, or type checker.

## Build and CI

[pyproject.toml](../pyproject.toml) uses `setuptools.build_meta` with `setuptools>=77`. With the `build` frontend available:

```powershell
python -m build
```

Default build isolation may fetch declared build tools. Use an existing suitable build environment for offline validation, with `python -m build --no-isolation` only when its dependencies already meet the declarations. Do not silently use older setuptools or install unrelated packages.

The wheel contains the eight modules listed in `tool.setuptools.py-modules` and the `ncr` console entry point. The source distribution additionally carries the launcher, optional PATH helper, tests, release-note script, and repository documentation/skills selected by [MANIFEST.in](../MANIFEST.in). These authoring resources are not runtime wheel modules. When changing the manifest, inspect both archives and check that all relative documentation links resolve in the source archive. Build in a temporary source copy if generated `build/`, `dist/`, and egg-info files should stay out of the checkout.

[ci.yml](../.github/workflows/ci.yml) runs synthetic tests, syntax compilation, and installed CLI version checks on Windows for Python 3.11–3.15. [release.yml](../.github/workflows/release.yml) reuses CI, validates version/tag/changelog, builds both distributions on Python 3.14, and creates a draft GitHub Release. Local success on one interpreter is not evidence that the remote matrix ran. Release actions require the authorization described in [RELEASING.md](../RELEASING.md).

## Agent infrastructure checks

For `AGENTS.md`, `docs/`, and `.agents/skills/` changes:

- Resolve relative links, including skill links relative to each skill directory; verify named source symbols/test cases still exist.
- Check frontmatter names/descriptions, concise task boundaries, and missing/unfinished content. Use the built-in skill-creator validator when available; its PyYAML dependency is validation tooling, not an NCR dependency.
- Confirm new public files are allowed by the explicit `.gitignore` list and included in the source distribution when linked from its documentation.
- Inspect the diff for private data and accidental source/test changes. Run `git diff --check`; review untracked files too, because ordinary `git diff` omits their contents.
- Estimate context size from actual text and state the estimation method; do not claim a tokenizer measurement if none was taken.

Audit baseline on 2026-12-10: 35 tests passed under Windows/Python 3.11.8 outside the hardlink-restricting sandbox, all 11 Python files parsed, and help/version smoke checks passed. This is historical evidence, not a claim about a future checkout or a live installation.
