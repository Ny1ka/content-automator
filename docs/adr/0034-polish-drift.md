# ADR 0034: Hand edits in Resolve before a polish (drift)

- Status: accepted (2026-12-22). M6.5 of the master prompt (§7 "Drift safety").
- Code:
  - `ai-clipper/compile/drift.py`: `detect`, `reconcile`, `observed_map`;
  - `engine/polish_api.py`: `apply_in_resolve`;
  - `engine/polish.py`: `save(ir=, base=)`, `save_reconciled`.
- Tests: `tests/test_polish_drift.py` (fake Resolve).

## Problem

A polish patches the duplicate of the timeline it was built on, v{n}. The user may have changed that
timeline by hand since. If so, patching it as though it were v{n} would quietly drop or fight their edits.

## Decision

Before patching, compare the Resolve timeline with v{n} and its map.
- **Video:** items are matched by their customData marker (ADR 0003). An item with no marker was added
  by hand.
- **A2/A3:** sounds and music are matched by the map's record ranges.
- **A1:** follows V1.

Three outcomes:

| Hand edits | What happens |
|---|---|
| None | Patch as in ADR 0033. |
| Trivial: a caption, insert, sound or music bed (V3/V4/A2/A3) was moved, trimmed or deleted | Read the edits back as their own version ("Read back your edits in Resolve: …", `request: reconcile`). Re-apply the plan's ops on that version, then patch from it. The user's edits survive, and the polish lands on top. |
| Anything else: footage (V1/V2) changed, an item added by hand, an item cut in two, or edits that don't read back into a valid edit (e.g. two captions now overlap) | Compile the polished version to a fresh timeline. Leave the hand-edited timeline untouched, with a warning that names it. |

- If the re-applied plan no longer fits the read-back version (its ops now refuse), the job fails with "ask
  again on the new version". The read-back version is already saved, so asking again starts from it.
- A head trim of an insert or music bed moves its `source_in` by the same amount. Trimming a caption keeps
  the words that start inside it.

## Why not reconcile everything

- **V1/V2 edits** change which source frames are on the timeline. Reading them back means rebuilding
  captions, zooms and every later item's position. That is the full reverse-compile the spec rules out
  for v2.
- **Hand-added items** have no IR id. Inventing one would make the IR claim something it didn't place.

A fresh timeline is always safe. The user can copy the polish across, or redo their footage edit on it.

## Unverified

- Drift has been tested only on the fake Resolve.
- Reading back item positions on real Resolve depends on ADR 0003's pending check that markers survive a
  manual trim. That check is in HUMAN_TEST_PLAN.md (Phase 6).
