# Compatibility, saves, and portability

These are implementation boundaries, not a list of certified mod combinations. See the [README](../README.md) for user workflows and [steam.md](steam.md)/[vortex.md](vortex.md) for integration mechanics.

## Mods and historical versions

An ordinary snapshot captures game-tree bytes, the selected staging tree, and optional settings. Manual mods and deployed loose files can be captured because NCR inventories files rather than maintaining a mod catalog. It does not resolve dependencies, inspect plugin versions, evaluate conflicts, or validate a game launch.

A historical snapshot combines the selected older Steam content with the **current** captured mod overlay, staging tree, and settings. It is not a time machine for earlier mod versions. Compatibility with the target patch remains unverified until separately tested. Preserve a snapshot of a known working setup when those exact mod versions matter.

For files Steam owns, historical assembly normally uses target depot content; automatic mod overlay classification and explicit overrides have precedence described in [steam.md](steam.md). Generated caches can be omitted from that automatic overlay to regenerate later. This does not guarantee that all mod caches or every incompatible leftover are recognized.

## Savegames and external configuration

NCR does not discover, back up, restore, or migrate Cyberpunk savegames. Steam Cloud behavior is outside its scope. It also excludes Vortex's external profile/load-order database and download archives, plus configuration located outside the selected trees except for `UserSettings.json`.

If the settings file was absent at backup, live apply leaves the current settings alone. A standalone game copy still runs in the user's normal environment and may use regular saves/settings. Neither file integrity checks nor a successful restore establish savegame compatibility between game patches or mod sets. Keep separate backups before any authorized launch experiment.

## Paths, storage, and operating systems

The supported target is Windows Steam with Python 3.11–3.15. Some pure-Python operations run elsewhere, but process guarding and executable version discovery are Windows-specific, and the launcher/PATH helper are Windows-oriented. GOG, Epic, Linux/Proton, and other mod managers are not implemented integrations.

Live apply requires all recorded game, staging, and settings paths to match, even if the snapshot did not contain settings. There is no live relocation/migration command. A copied snapshot can be structurally verified in another store, but that does not make its live targets portable. Standalone output is an independent game tree and does not rewrite embedded Vortex metadata. Use it for inspection without promising a portable mod-manager setup.

Recovery journals and sibling workspaces contain absolute target/store references. Keep them together and finish or undo a restore before moving storage or changing versions. The legacy compatibility details are in [state-schema.md](state-schema.md).

Symbolic links, junctions, unsafe Windows path aliases, and case collisions are rejected. Hardlink restoration needs same-volume targets and filesystem support; NTFS is the documented target. NCR stores full copies of game and staging payloads rather than a deduplicated archive. Storage accounting and failure boundaries are in [safety.md](safety.md).
