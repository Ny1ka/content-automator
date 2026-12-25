"""Pass 7, SFX: rule-based hits from the pack, on zooms and on inserts, rate-limited."""

from __future__ import annotations

from edit_ir import EditIR, IdAllocator, Item, MediaInsert, Provenance, Range, Sfx, Zoom

from .context import PassContext, wav_seconds, with_items


def sfx(ir: EditIR, ctx: PassContext) -> EditIR:
    ir = _on_inserts(ir, ctx)
    s = ctx.style.sfx
    if not s.enabled or not s.on_zoom:
        return ir
    asset = ctx.sfx_asset(s.on_zoom)
    fps = float(ir.timeline.fps)
    dur = max(1, round(wav_seconds(asset) * fps))
    lead = round(0.08 * fps) if s.on_zoom == "whoosh" else 0  # a whoosh peaks as the zoom lands
    gap = round(s.min_gap_s * fps)
    ids = IdAllocator(i.id for i in ir.items)
    new: list[Item] = []
    last = -(10**9)
    for z in sorted((i for i in ir.items if isinstance(i, Zoom)), key=lambda i: i.record.start):
        start = max(0, z.record.start - lead)
        if start - last < gap:
            continue
        new.append(
            Sfx(
                id=ids.new("sfx"),
                record=Range(start=start, duration=dur),
                provenance=Provenance(pass_name="sfx", rule=f"sfx.on_zoom={s.on_zoom}", style=ctx.style.slug),
                asset=str(asset),
                gain_db=s.gain_db,
                trigger=z.id,
            )
        )
        last = start
    return with_items(ir, [*ir.items, *new])


def _on_inserts(ir: EditIR, ctx: PassContext) -> EditIR:
    """The effect the references start inserts on (M4.3), on every insert that renders. A slot with
    nothing in it gets none: a whoosh over the A-roll would announce media that isn't there (§3.6)."""
    name = ctx.style.inserts.sfx
    shown = [i for i in ir.items if isinstance(i, MediaInsert) and i.asset]
    if not name or not shown:
        return ir
    try:
        asset = ctx.sfx_asset(name)
    except FileNotFoundError:
        return ir
    fps = float(ir.timeline.fps)
    dur = max(1, round(wav_seconds(asset) * fps))
    lead = round(0.08 * fps) if name == "whoosh" else 0
    ids = IdAllocator(i.id for i in ir.items)
    new: list[Item] = [
        Sfx(
            id=ids.new("sfx"),
            record=Range(start=max(0, m.record.start - lead), duration=dur),
            provenance=Provenance(pass_name="sfx", rule=f"inserts.sfx={name}", style=ctx.style.slug),
            asset=str(asset),
            gain_db=ctx.style.sfx.gain_db,
            trigger=m.id,
        )
        for m in shown
    ]
    return with_items(ir, [*ir.items, *new])
