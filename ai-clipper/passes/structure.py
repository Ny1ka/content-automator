"""Pass 2, structure (§7.5): runs on the trimmed V1 clips, before layout.

- Long-form: cut the stretches whose segment label (ADR 0017) is in `structure.drop_activities`
  (breaks, stream setup), when at least `min_drop_s` of one falls inside the window.
- Shorts: `structure.hook_first` plays the hook line first (up to `hook_max_s`), then the clip from its
  start: a cold open. The hook comes from the clip label (`PassContext.hook`).
"""

from __future__ import annotations

import re
from fractions import Fraction
from typing import Any

from edit_ir import Clip, EditIR, IdAllocator, Provenance, Range, rescale, seconds_to_frames

from .context import PassContext, with_items

Span = tuple[int, int]  # source frames, half-open


def _spans(ir: EditIR, src_fps: Fraction) -> list[tuple[Clip, Span]]:
    v1 = sorted((i for i in ir.items if isinstance(i, Clip) and i.track == "V1"), key=lambda c: c.record.start)
    return [(c, (c.source_in, c.source_out(ir.timeline.fps, src_fps))) for c in v1]


def subtract(spans: list[Span], cut: Span) -> list[Span]:
    a, b = cut
    out: list[Span] = []
    for s, e in spans:
        if e <= a or s >= b:
            out.append((s, e))
            continue
        if s < a:
            out.append((s, a))
        if e > b:
            out.append((b, e))
    return out


def repack(ir: EditIR, pieces: list[tuple[Clip, Span, Provenance]], src_fps: Fraction) -> list[Clip]:
    """Lay pieces end to end on V1 from frame 0, each a copy of its parent clip with a new source range."""
    ids = IdAllocator(i.id for i in ir.items if not (isinstance(i, Clip) and i.track == "V1"))
    cursor = 0
    out: list[Clip] = []
    for parent, (s, e), prov in pieces:
        dur = rescale(e - s, src_fps, ir.timeline.fps)
        if dur <= 0:
            continue
        out.append(
            parent.model_copy(
                update={
                    "id": ids.new("clip"),
                    "source_in": s,
                    "record": Range(start=cursor, duration=dur),
                    "provenance": prov,
                }
            )
        )
        cursor += dur
    return out


def drop_ranges(ctx: PassContext) -> list[tuple[float, float, str]]:
    spec = ctx.style.structure
    if not spec.drop_activities or not ctx.view.has("context/segments.json"):
        return []
    ws, we = ctx.window
    out: list[tuple[float, float, str]] = []
    for sg in ctx.view.read_json("context/segments.json").get("segments", []):
        a, b = max(ws, float(sg["start"])), min(we, float(sg["end"]))
        if sg.get("activity") in spec.drop_activities and b - a >= spec.min_drop_s:
            out.append((a, b, str(sg["activity"])))
    return out


def _norm(t: str) -> str:
    return " ".join(re.findall(r"[a-z0-9']+", t.lower()))


def hook_span(ctx: PassContext) -> tuple[float, float] | None:
    """The transcript sentence the hook line came from, clipped to `hook_max_s`."""
    if not ctx.hook or not ctx.view.has("transcript.json"):
        return None
    want = _norm(ctx.hook)[:60]
    if not want:
        return None
    ws, we = ctx.window
    for seg in ctx.view.read_json("transcript.json")["segments"]:
        a, b, text = float(seg[0]), float(seg[1]), str(seg[2])
        if ws <= a < we and (want in _norm(text) or _norm(text)[:60] in want):
            return a, min(b, a + ctx.style.structure.hook_max_s, we)
    return None


def structure(ir: EditIR, ctx: PassContext) -> EditIR:
    src_fps = ctx.src_fps
    spec = ctx.style.structure
    clips = _spans(ir, src_fps)
    if not clips:
        return ir
    pieces: list[tuple[Clip, Span, Provenance]] = []
    drops = drop_ranges(ctx)
    for c, span in clips:
        parts = [span]
        for a, b, _ in drops:
            parts = subtract(parts, (seconds_to_frames(a, src_fps), seconds_to_frames(b, src_fps)))
        prov = c.provenance
        if parts != [span]:
            prov = Provenance(
                pass_name="structure",
                rule=f"structure.drop_activities={spec.drop_activities}",
                style=ctx.style.slug,
                inputs={"dropped": [[round(a, 2), round(b, 2), k] for a, b, k in drops]},
            )
        pieces += [(c, p, prov) for p in parts]
    hook = hook_span(ctx) if spec.hook_first else None
    if hook is not None:
        ha, hb = seconds_to_frames(hook[0], src_fps), seconds_to_frames(hook[1], src_fps)
        cold: list[tuple[Clip, Span, Provenance]] = []
        for c, (s, e), _ in pieces:
            a, b = max(s, ha), min(e, hb)
            if b > a:
                prov = Provenance(
                    pass_name="structure",
                    rule="structure.hook_first",
                    style=ctx.style.slug,
                    inputs={"hook": ctx.hook, "span": [round(hook[0], 2), round(hook[1], 2)]},
                )
                cold.append((c, (a, b), prov))
        pieces = cold + pieces
    if not drops and hook is None:
        return ir
    others: list[Any] = [i for i in ir.items if not (isinstance(i, Clip) and i.track == "V1")]
    return with_items(ir, [*repack(ir, pieces, src_fps), *others])
