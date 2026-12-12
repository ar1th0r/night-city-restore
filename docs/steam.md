# Steam integration

This is a source-verified account of NCR's local metadata and downloader integration. It is not a promise that Steam will retain branches, serve historical content, or accept a modified install record indefinitely. Sources: [plans.py](../src/night_city_restore/steam/plans.py), [depots.py](../src/night_city_restore/steam/depots.py), [login.py](../src/night_city_restore/steam/login.py), and `installed_plan`/`plan_steam_sync` in [cli.py](../src/night_city_restore/cli.py).

## Discovery and version plans

The target app is `1091500`; the required Windows base depot is `1091501`. Steam root discovery uses the current user's registry entry on Windows, then the standard installation fallback. Library discovery reads `steamapps/libraryfolders.vdf`; installations require a matching appmanifest and game executable.

NCR reads build, installed depots, language, and branch from `appmanifest_1091500.acf`. The game patch comes from the executable's Windows ProductVersion resource without launching it and may be unknown. An apply marker can supply the last restored depot plan; its rules are in [state-schema.md](state-schema.md).

Branch metadata comes from `appcache/appinfo/appinfo_*.vdf` when shards exist, otherwise `appcache/appinfo.vdf`. The parser accepts cache versions 39–42 and selected binary KeyValues types; this is a finite parser, not general support for every Steam cache format. Branch listing filters password-protected entries. Selection prefers an exact case-insensitive branch name, then an exact build ID or patch extracted from the description; ambiguity fails.

Branch plans map the **installed depot set** to that branch, retaining installed language/DLC selection. A non-base-app depot may be omitted when the branch build timestamp predates its owner's release timestamp. Missing manifests otherwise fail and require an explicit plan. REDmod depot ownership has special handling in `installed`; do not generalize it into a universal DLC rule.

## Binary manifests and historical assembly

NCR searches additional `--manifests`, Steam/client and library depot caches, then its private DepotDownloader cache. The manifest parser checks magic values, depot/manifest IDs, unencrypted names, relative paths, file hashes, and optional chunk layouts. Links are rejected; directory entries are skipped; Steam's zero hash for an empty file is normalized to SHA-1 of empty content. `DepotSources.catalog` lets later depots own shared paths.

Historical assembly runs when the requested depot list differs from the installed list. It selects target Steam files, then overlays recorded deployments and loose non-depot game files. Explicit `--keep-file` retains selected current files, but cannot replace the target executable. Generated REDscript paths in `GENERATED_CACHE` and `r6/cache/modded/` are excluded from the automatic loose-file overlay; explicit overrides and recorded hardlinks have separate precedence. See [compatibility.md](compatibility.md).

Matching complete files are reused after size/SHA-1 checks. Otherwise NCR looks in private downloads and Steam console content roots. Chunk reuse checks SHA-1 at target offsets or uses current-manifest offsets for moved chunks. Download estimates use compressed chunk sizes where available; they are estimates, not measured network usage.

The cache is `downloads/app_<app>/depot_<depot>/<manifest>/` beneath the selected store. Only private, single-link cache files may be moved into a snapshot; installed files and console content are copied. Files are verified before admission and copied/moved with snapshot SHA-256 records.

## DepotDownloader and authentication

Historical save can discover `DepotDownloader.exe` on PATH or use `--downloader`. NCR invokes its command-line flags, including `-manifest-only` or `-validate -filelist` when needed. It does not implement its own Steam network API. Requested downloads/manifest fetches may require user entitlement and approval in the Steam Mobile App.

`DepotLogin` creates a temporary working directory for the downloader account store and reuses the sign-in across depots in that operation. Recognized rejected sessions fall back to QR. Recognized transient initialization failures retry every five seconds until success or cancellation; other failures surface immediately. The output parser depends on specific downloader messages. Do not introduce unattended infinite retries for additional error classes.

Keep authentication output, account stores, and real cache fixtures private. Existing synthetic tests exercise subprocess output and fake content, not successful authentication against Steam.

## Optional install-record sync

`--sync-steam` requires a snapshot branch/build matching the local branch cache, complete depot records, and exact depot SHA-1 content. A mod replacing a Steam-owned file can therefore prevent sync even when snapshot SHA-256 verification succeeds.

`steam_install_record` also checks the app/installation name and an idle record (`StateFlags == 4`, zero `StagingSize`, no different `TargetBuildID`). Read-only appmanifests are refused. NCR prepares new installed-depot metadata, sizes, build IDs, and branch keys in UserConfig/MountedConfig, retaining unrelated parsed fields. It preserves BOM/line-ending style, but reserializes the ACF rather than preserving comments/formatting verbatim. The original bytes participate in normal restore recovery.

Sync does not disable future Steam updates. `--safe-start` launches directly and likewise makes no persistent update-policy change. User procedures remain in the [README](../README.md); regression targets and integration limits are in [testing.md](testing.md). If changing external tool flags or service assumptions, verify current official documentation rather than inferring capabilities from these local parsers.
