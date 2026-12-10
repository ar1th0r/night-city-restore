---
name: ncr-review
description: "Review a Night City Restore change for regressions, restore safety, compatibility, and missing validation when a code or change review is requested. Produces findings; does not automatically implement fixes."
---

# NCR review workflow

Inspect the diff and affected callers/tests first. Read [architecture](../../../docs/architecture.md) only for unfamiliar boundaries, [safety](../../../docs/safety.md) for mutation paths, and the affected domain contract rather than all documentation.

1. Establish the reviewed revision or working-tree scope, including relevant untracked files. Follow changed values from CLI validation through preparation, activation, and recovery where applicable.
2. Prioritize user-data loss and unrecoverable states: live mutation before verification, unsafe/overlapping paths, lost journal/workspace references, skipped pending checks, incorrect reversal order, and newly bypassed locks/process guards. Distinguish an actual changed-path defect from a hypothetical concern.
3. For persisted state, compare old/new writers and readers plus legacy behavior against [state schema](../../../docs/state-schema.md). For deployment or Steam changes, read [Vortex](../../../docs/vortex.md) or [Steam](../../../docs/steam.md) and check identity versus byte equality, nullable plans, depot ownership, and sync verification as relevant.
4. Use [testing](../../../docs/testing.md) to select safe synthetic checks. Evaluate whether coverage demonstrates unchanged files, failure-before-mutation, and recovery, not only successful output. Do not run real installs, downloads, launches, or deployment as review validation.
5. Present relevant findings using the fields below. If no findings remain, say so and state meaningful untested risks. Treat documentation drift as a finding only when it misdirects real workflows or contradicts implementation. Leave fixes to the requested scope.

## Finding presentation

For each relevant finding, include:

- **Type and priority:** Bug, documentation error, security risk, or improvement; distinguish category from severity.
- **Current behavior:** The triggering scenario and what actually happens, including any mismatch between documentation and implementation.
- **Practical impact:** Who or what is affected; distinguish a present defect from a future maintenance risk.
- **Recommended solution:** The concrete change and its intended result.
- **Evidence:** Precise file/line references and verification; label assumptions explicitly.

Add a compact before/after comparison when it clarifies the change. Explain the finding in the main response; inline source comments alone are insufficient. Combine fields in a short paragraph or table when clearer, following the user's communication preferences.
