---
name: ncr-vortex
description: "Change or diagnose NCR's Vortex offline database/profile integration, staging and deployment manifests, hardlink reconstruction, or explicit native deployment. Use ncr-state for the persisted recovery contract."
---

# NCR Vortex workflow

Read [Vortex integration](../../../docs/vortex.md), then only the affected contract: [offline database](../../../docs/vortex-offline.md), [managed apply](../../../docs/vortex-apply-plan.md), or [native deployment](../../../docs/vortex-deploy.md). Locate code through [architecture](../../../docs/architecture.md). Consult [compatibility](../../../docs/compatibility.md) for historical mod or full-manager assumptions.

1. Establish whether the case concerns package files, saved profile intent, native records or actual deployment. Reproduce with the owning synthetic tree/database/host fixture. Check current Vortex 2.12 source evidence before assuming new schema/API behavior. Format 3 supports qualified package reconstruction; older formats retain strict matching. Full game load-order restoration, collection reconstruction and arbitrary hooks remain outside that contract.
2. Preserve safe manifest path matching and duplicate-destination rejection. Record links only from actual file identity; equal hashes alone must not create deployment links. Keep snapshot payloads independent of live staging.
3. Before mutations, read [safety](../../../docs/safety.md). Preserve source leases, backups, native pending/commit checks and other profiles/games. Offline operations never start Vortex; explicit deploy must release database handles first and use the native whole-profile engine. For restore/schema changes use `ncr-state`; retain same-volume link checks, loose-file independence and standalone behavior.
4. Run affected native-DB, managed-apply, deployment or file tests from [testing](../../../docs/testing.md), then the full suite for behavior changes. Check logical records, unaffected scopes and recovery, plus bytes/`samefile` where relevant. Skipped native tests are not qualification. Never open/deploy a real profile as an automatic validation step.
5. Update the owning contract for observable behavior. Keep implemented limits distinct from the latest product requirement. Do not infer native deployment from enabled flags/`needToDeploy`, or full metadata restoration from file samples. Report unqualified startup/hooks/version behavior explicitly.
