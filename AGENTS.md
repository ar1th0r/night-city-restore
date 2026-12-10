# Night City Restore agent guide

## Working rules

- Communicate with the user in German. Write code, comments, and documentation in English.
- Inspect relevant code and tests first. Prefer simple changes; preserve unrelated work.
- NCR targets Windows Steam, Cyberpunk 2077, and Python 3.11–3.15 with the standard library. Justify new runtime dependencies.
- Keep user workflows in [README.md](README.md), technical contracts in `docs/`, and task workflows in `.agents/skills/`; update owners rather than duplicate content.
- Separate verified behavior from assumptions. Consult current official documentation for external integration changes.
- Do not commit, push, publish, or change user installations without authorization. Exclude credentials, QR output, payloads, and personal paths.

## Safety requirements

Use synthetic temporary trees; never test restore, undo, downloads, launches, PATH setup, or cleanup against real installations unless specifically requested. Preserve process guards, locks, integrity/path checks, and recovery defenses. Preserve schema 1 and legacy compatibility unless migration is authorized. Read [safety.md](docs/safety.md) before changing filesystem mutations or recovery.

## Read only what the task needs

- Module boundaries: [architecture](docs/architecture.md).
- Snapshots, markers, journals: [state schema](docs/state-schema.md); use `ncr-state`.
- CLI: [cli.md](docs/cli.md). Packaging/tests: [testing](docs/testing.md). Releases: [RELEASING.md](RELEASING.md).
- Deployment/hardlinks: [Vortex](docs/vortex.md); use `ncr-vortex`.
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

Done means requested scope complete, relevant checks passed, owning docs current, and diff free of private data/generated artifacts. Report changes, checks actually run, remaining risks, and blocked validation. Obtain approval before committing or pushing.
