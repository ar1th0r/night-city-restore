# Open questions and candidate improvements

The items below are **not implemented features or approved work**. They come from the source audit on 2026-12-10. Confirm a concrete requirement and inspect current code before taking one on. Existing behavior and limits are documented in [architecture.md](architecture.md), [compatibility.md](compatibility.md), and [testing.md](testing.md).

| Candidate | Verified starting point | Evidence needed before implementation |
| --- | --- | --- |
| Broader malformed-metadata coverage | Snapshot, deployment, ACF, appinfo, and depot readers reject many invalid forms, but current tests are not exhaustive. | Synthetic cases for specific parser boundaries, with expected failure before live mutation. |
| Recovery fault-injection expansion | Tests simulate failed installation and failed automatic rollback; journals flush and replace files. | Tests at additional preparation/journal/move boundaries; a separate durability design before any power-loss guarantee. |
| Versioned external-format fixtures | Appinfo reader accepts versions 39–42; generated test fixtures cover selected current layouts. Downloader auth parsing recognizes specific output messages. | Sanitized/generated fixtures and current authoritative format/tool evidence; no account-bearing cache dumps. |
| Explicit relocation design | Live apply and undo require recorded absolute paths; current recovery pointers reference the store absolutely. | A migration contract for paths, deployment metadata, and outstanding recovery; preserve existing safety checks. |
| Separate savegame support | NCR currently handles only selected game/staging trees and optional UserSettings outside them. | User-approved scope, save discovery/Cloud boundaries, reversible restore rules, and patch/mod compatibility limits. |
| Compatibility metadata | Snapshots contain files and depot plans, not a mod compatibility catalog. | A reliable metadata source and a definition of advisory versus enforced checks; no automatic compatibility guarantee. |
| Release-guide maintenance | [RELEASING.md](../RELEASING.md) includes first-public-export instructions from a parent repository as well as later public release steps. | Confirm whether that historical bootstrap procedure should remain, be archived, or be generalized. |

Do not add a decisions directory just for structure. When an approved change makes a lasting architectural tradeoff, add a focused decision record with context, chosen behavior, consequences, and links to the owning contract. Avoid duplicating the full architecture there.
