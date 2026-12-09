# Changelog

## 1.0.0

- First public release of Night City Restore for Steam and Vortex on Windows.
- Use `ncr`, `ncr --version` for the tool version, and `--game-version` for a Cyberpunk patch, branch, or Steam build.
- Create and verify complete local snapshots, build historical Steam snapshots, and review or apply differential restores with undo.
- Check restore recovery across snapshot stores, validate paths, and verify downloaded files before admitting them into a snapshot.
- Keep existing schema 1 snapshots readable. See Upgrading in the README for previous storage and recovery instructions.
