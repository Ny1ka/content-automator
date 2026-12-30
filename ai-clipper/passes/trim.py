"""Pass 1, trim: the legacy keep-ranges (unchanged) inside the clip window, as V1 clips (ADR 0001 §4)."""

from __future__ import annotations

from typing import Any, cast

from cutting.keep_ranges import LEADING_PAD, TRAILING_PAD, build_keep_ranges  # pyright: ignore[reportUnknownVariableType]
from edit_ir import Clip, EditIR, IdAllocator, Provenance, Range, rescale, seconds_to_frames

from .context import SOURCE_ID, PassContext, with_items


def dead_air_pads(ctx: PassContext) -> dict[str, float]:
    """A dead-air cut keeps TRAILING_PAD + LEADING_PAD of silence (1.4 s). When the preset's longest pause
    was measured from references or set by hand, scale both pads down to fit it (same 5:2 split)."""
    pacing = ctx.style.pacing
    if ctx.style.provenance.get("pacing.max_dead_air_s") not in ("measured", "hand"):
        return {}
    total = TRAILING_PAD + LEADING_PAD
    if pacing.max_dead_air_s >= total:
        return {}
    k = pacing.max_dead_air_s / total
    return {"trailing_pad": round(TRAILING_PAD * k, 3), "leading_pad": round(LEADING_PAD * k, 3)}


def trim(ir: EditIR, ctx: PassContext) -> EditIR:
    ws, we = ctx.window
    words = [{"word": w.text, "start": w.start, "end": w.end} for w in ctx.view.words_between(ws, we)]
    pacing = ctx.style.pacing
    sil = ctx.view.silences if ctx.view.has("silences.json") else {}
    kwargs: dict[str, Any] = {"pause_mode": pacing.pause_mode}
    if pacing.dead_air_gap is not None:
        kwargs["dead_air_gap"] = pacing.dead_air_gap
    if pacing.pause_mode == "tighten":
        if pacing.min_pause_s is not None:
            kwargs["tighten_min_gap"] = pacing.min_pause_s
        kwargs.update(dead_air_pads(ctx))
    if pacing.pause_mode == "tighten":
        kwargs["voice_silences"] = sil.get("voice")
        if kwargs["voice_silences"] is None:
            kwargs["voice_guard"] = False  # no index silences: skip rather than re-decode the VOD here
    else:
        kwargs["energy_silences"] = sil.get("energy")
    res = cast(
        dict[str, Any],
        build_keep_ranges([{"words": words}], ctx.vod_path, ws, we, float(ctx.src_fps), **kwargs),
    )
    keep = cast(list[dict[str, float]], res["keep_ranges"])
    diag = cast(dict[str, Any], res["_diagnostics"])
    ids = IdAllocator(i.id for i in ir.items)
    src_fps, tl_fps = ctx.src_fps, ir.timeline.fps
    last = ir.sources[SOURCE_ID].duration_frames
    cursor = 0
    clips: list[Clip] = []
    for r in keep:
        a, b = seconds_to_frames(r["start"], src_fps), seconds_to_frames(r["end"], src_fps)
        b = min(b, last)  # a clip used whole ends on its last frame, whatever the rounding says
        if b <= a:
            continue
        dur = rescale(b - a, src_fps, tl_fps)
        while dur > 0 and a + rescale(dur, tl_fps, src_fps) > last:
            dur -= 1
        if dur <= 0:
            continue
        clips.append(
            Clip(
                id=ids.new("clip"),
                record=Range(start=cursor, duration=dur),
                provenance=Provenance(
                    pass_name="trim",
                    rule=f"pacing.pause_mode={pacing.pause_mode}",
                    style=ctx.style.slug,
                    inputs={"keep": [r["start"], r["end"]], "removed_s": diag.get("removed_sec")},
                ),
                source_id=SOURCE_ID,
                source_in=a,
            )
        )
        cursor += dur
    others = [i for i in ir.items if not (isinstance(i, Clip) and i.track == "V1")]
    return with_items(ir, [*clips, *others])
