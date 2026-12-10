---
name: ncr-state
description: "Change or diagnose Night City Restore snapshot schema, apply markers, restore journals, or undo and recovery contracts, including legacy compatibility. Covers persisted state and recovery rather than ordinary feature work."
---

# NCR state and recovery workflow

Read [state schema](../../../docs/state-schema.md) and [safety](../../../docs/safety.md), then inspect the relevant writers and readers in `ncr.py`, `ncr_snapshot.py`, and `ncr_recovery.py`. Do not infer the on-disk contract from a writer alone.

1. Identify the affected artifact: snapshot, apply marker, journal, workspace pointer, or lock. Trace how it is produced, validated, consumed, and recovered. Separate structural validation from full payload hashing.
2. Preserve schema 1 and legacy marker/journal/lock handling unless the request explicitly authorizes migration. For an authorized format change, define how old readers/writers and interrupted operations behave before implementing it. Never rewrite a user's actual store to construct fixtures.
3. Check mutation ordering and failures: verify/prepare before activation, journal before moves, same-volume recovery, cross-store pending detection, and newest-first undo. Preserve conflicts instead of deleting unexpected user data. Check null settings and optional Steam groups where affected.
4. Use synthetic fixtures for affected round-trip, corruption, interruption, automatic reversal, explicit undo, and legacy regressions. Select existing tests from [testing](../../../docs/testing.md), add cases for new invariants, and run the full suite. Check bytes and hardlink identity where relevant, not just exit status.
5. Update the single owning format section and safety contract when behavior changes. Report compatibility scope and failure cases actually exercised; do not claim atomic multi-target transactions or power-loss durability.
