# CLI contract

User examples and default path tables are maintained in the [README](../README.md). This reference describes argument semantics from `parser` and `main` in [ncr.py](../ncr.py). Use `python -B -m ncr --help` from a checkout; option abbreviation is disabled.

## Actions

Exactly one action is required, apart from argparse's `--help` exit.

| Action | Contract |
| --- | --- |
| `--version` | Print NCR's release version and exit before installation discovery. |
| `--branches` | List public, non-password branches in the local Steam cache. |
| `--plan` | Report the installed/requested game plan and `download_depot` commands. Does not download content. |
| `--safe` | Save installed files, or assemble a historical snapshot when its depot list differs. |
| `--verify STATE` | Validate/hash a snapshot in the selected store without requiring Steam. |
| `--apply STATE` | Restore to recorded live paths or a new `--output-game` directory. |
| `--undo RESTORE` | Reverse a live restore from its journal and sibling workspaces. |
| `--safe-start` | Launch `bin/x64/Cyberpunk2077.exe` directly after safety checks. |

## Selectors and modifiers

| Option | Accepted use / behavior |
| --- | --- |
| `--game-version PATCH\|BRANCH\|BUILD` | With `--safe` or `--plan`; mutually exclusive with `--depots`. Selection uses the installed plan or locally cached branches. |
| `--depots JSON` | With `--safe` or `--plan`; exact plan or snapshot `state.json`. See [state-schema.md](state-schema.md). |
| `--json` | Requires `--plan`; emits reusable plan JSON. Diagnostics may still appear on stderr. |
| `--keep-file RELPATH` | Repeatable; requires historical `--safe`. Explicitly retain a current game file in the overlay. The target executable cannot be overridden. |
| `--downloader EXE` | Requires historical `--safe` and an existing `.exe`. NCR may discover `DepotDownloader.exe` on PATH for that workflow. See [steam.md](steam.md). |
| `--output-game DIR` | Requires `--apply`; destination must be new, disjoint, and below a volume root. Copies only game files and writes a marker. |
| `--dry-run` | Requires live `--apply`, incompatible with `--output-game`. Compares and verifies without acquiring restore locks or mutating targets. Does not test preparation, hardlink creation, free-space preflight, or activation. |
| `--sync-steam` | Requires live `--apply`; may accompany `--dry-run`. Validates the cached branch and exact depot content before planning an appmanifest replacement. |

These are enforced combinations. The parser does not reject every irrelevant option/action pairing; do not infer strict validation beyond `main`'s checks.

## Path overrides and discovery

`--steam`, `--game`, `--staging`, `--settings`, and `--store` override the paths in the README. Path options normally expand environment variables and `~` and pass through shared filesystem validation. `--content` chooses a Steam console content root containing `app_*/depot_*`; `--manifests` adds a binary manifest directory with priority over standard depot caches.

Absent `--game`, exactly one valid Steam game installation must be discovered. `--safe` and `--plan` still need a Steam root and appmanifest with an explicit game path. Apply, undo, or safe-start with explicit `--game` can avoid Steam root discovery unless sync is requested. Verify exits before game/path discovery; branches exits before game discovery.

Mutating save/apply/undo actions take the store lock. Dry-run bypasses it. Verify and plan do not provide a locked, transactionally stable view. The complete safety boundaries are in [safety.md](safety.md).

## Exit behavior

- `0`: successful operation, help, or version.
- `1`: handled filesystem, metadata, validation, or subprocess error; diagnostics start with `ncr:` on stderr.
- `2`: argparse syntax or enforced option-combination error.
- `130`: caught keyboard cancellation.

Unexpected programming exceptions are not guaranteed to use these handled paths. Preserve existing spelling, action relationships, and compatibility when changing arguments. CLI smoke tests and packaging entry-point checks are in [testing.md](testing.md).
