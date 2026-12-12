# Night City Restore agent guide

## Working rules

- Communicate with the user in German. Write code, comments, and documentation in English.
- Inspect relevant code and tests first. Prefer simple changes; preserve unrelated work.
- NCR targets Windows Steam, Cyberpunk 2077, and Python 3.11–3.15 with the standard library. Justify new runtime dependencies.
- Keep user workflows in [README.md](README.md), technical contracts in `docs/`, and task workflows in `.agents/skills/`; update owners rather than duplicate content.
- Separate verified behavior from assumptions. Consult current official documentation for external integration changes.
- Exclude credentials, QR output, payloads, and personal paths from public changes.

## Autonomy and authorization

- The user grants standing authorization to complete requested repository work: create branches/worktrees, implement, validate, commit, push, and create/update draft PRs. Do not request separate approval for these routine steps within the assigned scope.
- A request to finish or close out a PR authorizes marking it ready and, for targets other than `main`, merging after required checks pass and no blocking findings remain. Recheck CI on the exact PR head and respect branch protections; report the result.
- **Merges into `main` always require approval after validation.** First present the PR and exact head, check results, findings and material risks, then ask for explicit merge approval. A general request to finish does not replace this approval. If the head changes, revalidate and request approval again. Do not enable auto-merge or enter a merge queue before approval, push directly to `main`, bypass protection, or weaken it to complete a merge.
- Explicit limits in the current task take precedence until a later user instruction lifts or supersedes them. Dated handover restrictions describe their original task, not a permanent ban on later requested work. A roadmap or handover alone does not assign work.
- Resolve routine implementation choices autonomously. Ask only for consequential unresolved scope decisions or actions outside the requested outcome. Releases, unrelated destructive operations and changes to real installations require a specific request; once authorized, do not ask again for necessary steps within that scope.

## Safety requirements

Use synthetic temporary trees; never test restore, undo, downloads, launches, PATH setup, or cleanup against real installations unless specifically requested. Preserve process guards, locks, integrity/path checks, and recovery defenses. Preserve schema 1 and legacy compatibility unless migration is authorized. Read [safety.md](docs/safety.md) before changing filesystem mutations or recovery.

## Read only what the task needs

- New chat or context handover: start with [continuation checkpoint](docs/architecture.md#continuation-checkpoint-2026-12-12), then follow the owning references.
- Module boundaries: [architecture](docs/architecture.md).
- Snapshots, markers, journals: [state schema](docs/state-schema.md); use `ncr-state`.
- CLI: [cli.md](docs/cli.md). Packaging/tests: [testing](docs/testing.md). Releases: [RELEASING.md](RELEASING.md).
- Vortex database/profiles/deployment/hardlinks: [Vortex](docs/vortex.md); use `ncr-vortex`.
- Plans/manifests/downloads/authentication: [Steam](docs/steam.md).
- Mods/saves/platforms/relocation: [compatibility](docs/compatibility.md).
- General features: `ncr-feature`; requested reviews: `ncr-review`.
- Future proposals only: [roadmap](docs/roadmap.md).

## Validation and definition of done

From the repository root:

```powershell
python -B -m unittest -v
python -m compileall -q . .github/scripts
python -B -m ncr --help
python -B -m ncr --version
```

Packaging changes: `python -m build` with `build` and `setuptools>=77` available. See [testing](docs/testing.md) for focused checks and environment limits.

Done means requested scope complete, relevant checks passed, owning docs current, and diff free of private data/generated artifacts. Use the standing authorization above for Git completion. Report changes, checks actually run, commit/PR/merge results where applicable, remaining risks, and blocked validation.
