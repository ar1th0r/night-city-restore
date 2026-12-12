# Changelog

## Unreleased

- Organize implementation under `src/ncr` and `src/ncr_vortex`, with active tests under `tests`; preserve commands and documented source launchers. Tests/scripts use the new module paths directly; obsolete internal import adapters and root Vortex/setup/helper folders/files are removed. Both public CLI spellings support `python -m`; Windows batch launchers provide the same commands and a convenient full setup entry. Validate wheel/sdist resources and installed entry points outside the checkout. User-store paths and persisted formats are unchanged.

- Capture format 3 installed-package registration and reconstruct fully captured missing/updated/edited mod packages during managed apply, preserving current versions alongside mapped saved instances. Central undo restores the exact supported pre-apply package presence/absence. Earlier metadata formats remain readable with strict matching; collections and native lifecycle qualification remain outside this feature.

- Capture Vortex 2.12 profile metadata from a checked offline LevelDB copy and inspect saved intent with `--mods STATE`; ordinary schema 1 snapshots remain readable.
- Add the separate `ncr-vortex` CLI for profile/mod lists, backed-up offline status batches and database backup/recovery. Optional `deploy`/`--deploy` delegates whole-profile deployment to a dedicated Vortex extension.
- Add strict `--apply --sync-vortex`: validate the existing library, create/select a fresh state-derived profile with numbered names on collision, and keep Vortex closed.
- Store new live recovery points centrally under `--store`; reuse protected identical snapshot contents and support confirmed undo after later scoped mod/deployment/file changes. Preserve existing journal readers and their original limits.
- Add private per-user setup with a pinned Node/classic-level runtime and installed CLI launchers; preserve the abandoned capture bridge as an inactive source archive.
- Recheck file stability after pre-undo preservation, refusing activation if live files changed during the backup.
- Explicitly set current-user ownership and an exact protected user-only DACL on newly created private roots, including elevated Windows sessions; retain strict validation without takeover for existing roots.

Compatibility review before release: new central undo prompts with default no; noninteractive callers must explicitly pass `--yes`. New schema 2 snapshots and schema 3 recovery journals need a supporting NCR reader. Release-version selection remains pending; no new release is declared here.

## 1.0.0

- First public release of Night City Restore for Steam and Vortex on Windows.
- Use `ncr`, `ncr --version` for the tool version, and `--game-version` for a Cyberpunk patch, branch, or Steam build.
- Create and verify complete local snapshots, build historical Steam snapshots, and review or apply differential restores with undo.
- Check restore recovery across snapshot stores, validate paths, and verify downloaded files before admitting them into a snapshot.
- Keep existing schema 1 snapshots readable. See Upgrading in the README for previous storage and recovery instructions.
