# ADR 0031: Polish op vocabulary and the scope lock

- Status: accepted (2026-12-22). M6.1 of the master prompt (§7.8, §9).
- Code: `ai-clipper/polish/edit.py` (split, shift, cut and insert time), `ai-clipper/polish/ops.py` (ops,
  `apply_ops`, `check_scope`). `Zoom.scale_at` moved onto the IR model so polish and both compilers draw
  one curve.
- Tests: `ai-clipper/tests/test_polish_ops.py` (one test per op, plus a Hypothesis property over random IRs,
  ranges and op lists), `tests/test_compile_resolve.py` (range effects in both compilers, grey pixels in a
  real render).

## Decision

**The vocabulary is closed and typed** (pydantic, discriminated on `op`). Frames are record frames of the
IR the ops apply to.

| Op | What it does |
|---|---|
| `remove(item)` | Removes the part inside the range. On V1 footage it's a `trim` of that part. An SFX whose `trigger` was the removed item goes too, if it's in the range. |
| `set_param(item, key, value)` | Allowed keys per kind (`PARAM_KEYS`). A keyed zoom's whole path scales, so its shape stays. |
| `retime(item, d_start, d_end)` | Moves an overlay's edges inside the range. Captions follow their words and footage uses trim/extend, so neither retimes. |
| `trim(start, end)` | Cuts record time; later items move earlier (ripple). |
| `extend(clip, head/tail, frames)` | Shows more source before or after a V1 clip; later items move later. Refused without source slack. |
| `add(zoom/sfx/media, start, end, params)` | A new item inside the range. A second zoom on top of one is refused. SFX by name comes from the sound library. |
| `replace_media(item, query/asset)` | Swaps an insert. With neither, it rotates to the next saved alternate. |
| `regenerate(pass, start, end, overrides)` | Re-runs one pass over the range (the engine supplies the regenerator). |
| `set_effect(start, end, bw/saturation/lut/none)` | Colour over a range. It replaces the same family (bw and saturation are one family) only inside. |
| `set_volume(A1/A2/A3, start, end, db/mute)` | Gain on the items of that track inside the range. |

**Crossing items are split at the range edges, and only the inside piece changes.**
- The left piece keeps the id, and a right piece gets a new id that no version has used (`known_ids`).
- A zoom piece keeps drawing the same curve: it's resampled into explicit keys every 2 frames.
- A caption card splits at its words: each piece keeps the words that start inside it.
- Splitting any clip splits every clip at those frames, because the FFmpeg compiler pairs a V1 clip with
  its facecam V2 layer by (record start, source in).
- The preview says when an item was split ("cap_88 crosses the range edge: only the part inside changes").

**The scope lock is checked on every result, not only in tests.** `check_scope(old, new, range, ripple)`
requires:
- items wholly before the range are identical;
- items wholly after it equal the old ones shifted by the ripple;
- the edit's length changed by exactly the ripple.

A failure raises `ScopeLockBroken`, which is a bug and never shown as a refusal. The result is thrown
away. Refusals that the user can fix (a target outside the range, no source slack, an overlap) raise
`OpError` / `ScopeViolation` with a plain sentence.

**Range effects compile per range.**
- **FFmpeg:** `enable='between(t,a,b)'` on the effect. Black and white is `hue=s=0`.
- **Resolve:** cuts V1/V2 pieces at effect edges (like zoom edges) and grades only the pieces inside. Black
  and white is CDL saturation 0.
- **Voice gain:** FFmpeg now applies a V1 clip's `gain_db`.

## Evidence

- The property test runs 600 random cases: 1–3 ops of every kind on IRs with captions, zooms, SFX,
  paired facecam, music and inserts. About half apply (the rest are legitimate refusals, each checked
  by message). No scope-lock breaks, no single-track overlaps, captions stay within their words, and
  lengths match the ripple.
- A real render of a black-and-white range is grey inside it (mean channel spread < 4) and in colour outside
  it (> 20).

## Consequences

- Gain steps at a split are abrupt (no crossfade). That's fine for "music quieter here"; revisit if it clicks.
- Resolve still has no scripted audio level, so A1/A2/A3 gain changes show in FFmpeg renders but not on
  the Resolve timeline yet. M6.3 probes Resolve 21 for an item volume property.
- `extend` leaves the added frames without captions. The preview says so; `regenerate(captions)` fills them.
