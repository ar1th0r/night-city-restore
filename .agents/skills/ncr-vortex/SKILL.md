---
name: ncr-vortex
description: "Change or diagnose Night City Restore handling of Vortex deployment manifests, staging files, hardlink reconstruction, and loose-file semantics. Applies to file deployment integration, not Vortex profile or load-order management."
---

# NCR Vortex workflow

Read [Vortex integration](../../../docs/vortex.md) and the affected code in `deployed_links`, `save_locked`, `compare_tree`, and `apply_live`. Consult [compatibility](../../../docs/compatibility.md) when a request assumes complete mod-manager state or historical mod compatibility.

1. Reproduce with a synthetic game/staging tree and deployment JSON using the existing test fixture. Identify whether the case is an observed hardlink, an independent deployed copy, a missing deployment entry, a manual file, or a staging-only mod.
2. Preserve safe manifest path matching and duplicate-destination rejection. Record links only from actual file identity; equal hashes alone must not create deployment links. Keep snapshot payloads independent of live staging.
3. For restore changes, read [safety](../../../docs/safety.md). Check staging-before-game preparation, same-volume link requirements, independence of loose files, standalone output, and undo. For serialized link-map changes, consult the relevant [state contract](../../../docs/state-schema.md).
4. Run affected hardlink/copy/integrity/recovery tests listed in [testing](../../../docs/testing.md), then the full suite. Assert `samefile` relationships as well as restored bytes. Keep all mutations in temporary fixtures; never redeploy a user's Vortex profile for validation.
5. Update the Vortex reference for observable behavior. Describe unsupported metadata/profile behavior as a limit. Do not invent Vortex internals, public API support, or compatibility guarantees from the deployment samples.
