---
name: ncr-feature
description: "Implement Night City Restore CLI features and bug fixes spanning orchestration, Steam depot assembly, or packaging. Use ncr-state for persisted-format/recovery work and ncr-vortex for Vortex database/profile/deployment integration."
---

# NCR feature workflow

Read [architecture](../../../docs/architecture.md) to locate the owning module, then inspect its code and existing tests. Read only the task-specific contract: [CLI](../../../docs/cli.md), [Steam](../../../docs/steam.md), or [compatibility](../../../docs/compatibility.md). User-facing examples belong in the README.

1. Establish whether the request changes an implemented behavior, adds a capability, or addresses a documented limitation. A roadmap entry alone is not authorization.
2. Trace the relevant CLI validation, selection/preflight, and side-effect path. Preserve the separation between installed capture, historical assembly, live apply, and standalone output. Check nullable patch/branch metadata instead of assuming it exists.
3. Before changing filesystem effects, read [safety](../../../docs/safety.md). Keep experiments in synthetic trees with explicit path overrides and fake metadata; do not invoke the real downloader, game, registry setup, or client operations as a smoke test.
4. Add or adapt behavior-level regressions when application behavior changes, using the existing fixture builders. For packaging, preserve the declared module/entry-point contract and inspect both archives. Follow [testing](../../../docs/testing.md) for focused checks and the full suite.
5. Update the owning technical reference and affected user examples without repeating implementation detail. Report verified results separately from external integration assumptions and any unrun checks.

When a feature crosses state or deployment boundaries, use the relevant specialized workflow for that portion; do not load every repository skill or document by default.
