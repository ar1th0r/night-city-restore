---
name: ncr-state
description: "Change or diagnose Night City Restore snapshot schema, apply markers, restore journals, or undo and recovery contracts, including legacy compatibility. Covers persisted state and recovery rather than ordinary feature work."
---

# NCR state and recovery workflow

Read [state schema](../../../docs/state-schema.md) and [safety](../../../docs/safety.md), then inspect the relevant writers/readers in `src/night_city_restore/cli.py`, `core/snapshot.py`, `core/restore.py` and legacy `core/recovery.py`. For central points read [restore](../../../docs/restore.md). Do not infer the on-disk contract from a writer alone.

1. Identify the affected artifact: snapshot, apply marker, journal, workspace pointer, or lock. Trace how it is produced, validated, consumed, and recovered. Separate structural validation from full payload hashing.
2. Preserve schema 1 and legacy marker/journal/lock handling unless the request explicitly authorizes migration. For an authorized format change, define how old readers/writers and interrupted operations behave before implementing it. Never rewrite a user's actual store to construct fixtures.
3. Check mutation ordering and failures: verify/preserve originals before activation, durable journal/pointers, same-volume incoming replacement, cross-volume store copies, cross-store pending detection and newest-first undo. Preserve the current scope before confirmed central undo; `--yes` is not a guard bypass. Keep older differential restrictions distinct. Check null settings and optional Steam groups where affected.
4. Use synthetic fixtures for affected round-trip, corruption, interruption, automatic reversal, explicit undo, and legacy regressions. Select existing tests from [testing](../../../docs/testing.md), add cases for new invariants, and run the full suite. Check bytes and hardlink identity where relevant, not just exit status.
5. Update the single owning format section and safety contract when behavior changes. Report compatibility scope and failure cases actually exercised; do not claim atomic multi-target transactions or power-loss durability.
