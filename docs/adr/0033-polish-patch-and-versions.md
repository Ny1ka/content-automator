# ADR 0033: Polish applies as a patch on a duplicated timeline; versions and undo

- Status: accepted (2026-12-22). M6.3 of the master prompt (§6 versions, §6.1 patches, §7.8 steps 4–5).
- Code:
  - `ai-clipper/compile/patch.py`;
  - `compile/resolve.py` (`into=`, `only=`: compile into an existing timeline);
  - `edit_ir/store.py` (`current`, `set_current`, `next_version`, `history`);
  - `engine/polish.py` (service), `engine/polish_api.py` (daemon methods, `polish.apply` job),
    `engine polish` CLI.
- Spike: `ai-clipper/spikes/polish_patch_probe.py`.
- Tests: `tests/test_polish_patch.py` (fake Resolve; plus a `resolve` test on real Resolve with a render),
  `tests/test_engine_polish.py`.

## Evidence (Resolve Studio 21.0.3, headless)

- Deleting a V1 timeline item leaves its linked A1 audio item on the timeline (2 → 1 video, 2 → 2 audio),
  so the patcher deletes A1 items with the same record range itself.
- No item exposes a volume property: `GetProperty()` on audio and video items has no volume key, and
  `SetProperty("Volume", -6)` returns False. Audio gain changes stay FFmpeg-only. Resolve gets the
  existing warning.
- A real patch:
  - **Edit:** black and white over 1–2 s plus a removed zoom on the synthetic short.
  - **Speed:** 0.65 s (25 timeline items out, 20 in).
  - **v1:** unchanged item for item.
  - **v2:** V1 and A1 tile the edit with no gaps.
  - **Render:** grey only inside the range (mean channel spread < 6 inside, > 20 outside).
- A real short from the ranking VOD:
  - **Request:** "no zoom here" → v3 rendered with FFmpeg in 10.5 s end to end.
  - **Pixels:** v3 is identical to v2 everywhere except inside the removed zoom (mean abs diff 0.0 at 2, 12,
    20 and 30 s; 2.35 at 5.8 s).

## Decision

**Patch, don't rebuild.**
- **What changes:** `plan_patch(old, new)` lists ids whose timeline items leave and ids to place.
  - Zooms and colour effects live on the V1/V2 pieces, so every clip a changed overlay touches is re-placed.
  - Ripple edits make every later item "changed". They patch the same way, just with more items.
- **How it's applied:** `patch_resolve` duplicates `<name>_v{n}` to `<name>_v{n+1}`, deletes the old items
  and compiles only the new ones into the duplicate.
  - **Finding old items:** video by their customData marker (ADR 0003); A2/A3 by the v{n} map; A1 by
    their V1 piece's range.
  - **Fresh compile instead** when more than 60% of the placeable items changed, or when v{n}'s timeline
    isn't in the project.
  - **The map** is v{n}'s entries minus the stale ones, plus the new ones.

**Versions are immutable; undo moves a pointer.**
- `current.json` says which version the user is on.
- Revert sets it and switches Resolve to that timeline; it never deletes newer versions.
- A polish after a revert branches: it builds on the current version and takes the next free number
  (v1 → v2, revert to v1, polish → v3 built on v1).
- `changes.log.jsonl` records the request, plan note, base, source, ops, diff and range for each version.
  The VersionList reads `history()`.

**The apply job:**
- saves the version;
- logs the ops to the preset's `feedback.jsonl` (M6.6);
- patches the user's current Resolve project if v{n}'s timeline is in it, otherwise renders with FFmpeg.

A failed patch leaves the version saved and says so (`resolve_error`). Plans live in the daemon's memory
for 30 minutes, and Apply consumes one, so a plan can't be applied twice.

## Consequences

- Caption cards re-render only for cards that changed (cards are cached by content).
- Audio gain changes and `extend`'s new frames need the FFmpeg render or a hand tweak in Resolve. The plan
  preview should say so when Resolve is the target (done in M6.4).
- Drift (the user edited v{n} by hand) is M6.5: until then a patch assumes v{n} is as built.
