"""Pass 4, emphasis: zooms at trigger points (loud spikes, cue phrases), rate-limited per the style."""

from __future__ import annotations

from edit_ir import Clip, EditIR, IdAllocator, Item, Provenance, Range, Zoom
from index.cues import match_cues

from .context import PassContext, RecordMap, with_items


def triggers(ctx: PassContext) -> list[tuple[float, float, str]]:
    """(source seconds, strength, reason) inside the window."""
    ws, we = ctx.window
    z = ctx.style.zoom
    out: list[tuple[float, float, str]] = []
    if "loud_spike" in z.triggers and ctx.view.has("audio_events.json"):
        for e in ctx.view.audio_events:
            if ws <= float(e["start"]) < we:
                out.append((float(e["start"]), float(e["delta_lu"]) / 8.0, f"loud_spike +{e['delta_lu']}LU"))
    if "cue" in z.triggers:
        words = ctx.view.words_between(ws, we)
        for i, phrase, wt in match_cues([w.text for w in words]):
            if wt >= 1.0:
                out.append((words[i].start, wt, f"cue '{phrase}'"))
    return out


def zoom(ir: EditIR, ctx: PassContext) -> EditIR:
    z = ctx.style.zoom
    if not z.enabled:
        return ir
    fps = float(ir.timeline.fps)
    rmap = RecordMap(ir, ctx.src_fps)
    total = rmap.duration
    cands: list[tuple[int, float, str]] = []
    for t, strength, why in triggers(ctx):
        rec = rmap.to_record(t)
        if rec is not None:
            cands.append((rec, strength, why))
    cands.sort(key=lambda c: -c[1])
    gap = round(z.min_gap_s * fps)
    per_min = max(1, int(z.max_per_min))
    punch = z.style == "punch"
    in_f, out_f = (0, 0) if punch else (round(z.in_s * fps), round(z.out_s * fps))
    dur = in_f + round(z.hold_s * fps) + out_f
    chosen: list[tuple[int, float, str]] = []
    for rec, strength, why in cands:
        start = max(0, rec - in_f // 2)
        if start + dur > total:
            continue
        if any(abs(start - c[0]) < max(gap, dur) for c in chosen):
            continue
        if sum(1 for c in chosen if abs(c[0] - start) < 60 * fps) >= per_min:
            continue
        chosen.append((start, strength, why))
    chosen.sort()
    ids = IdAllocator(i.id for i in ir.items)
    v2 = [i for i in ir.items if isinstance(i, Clip) and i.track == "V2"]
    new: list[Item] = []
    for start, strength, why in chosen:
        on_cam = any(c.record.start <= start < c.record.end for c in v2)
        new.append(
            Zoom(
                id=ids.new("zoom"),
                record=Range(start=start, duration=dur),
                provenance=Provenance(
                    pass_name="zoom",
                    rule=f"zoom.triggers={why.split()[0]}",
                    style=ctx.style.slug,
                    inputs={"reason": why, "strength": round(strength, 2)},
                ),
                target="V2" if on_cam else "V1",
                style="punch" if punch else "smooth",
                scale=z.punch_scale if punch else z.scale,
                in_frames=in_f,
                out_frames=out_f,
                anchor_y=0.45 if on_cam else 0.5,
            )
        )
    return with_items(ir, [*ir.items, *new])
