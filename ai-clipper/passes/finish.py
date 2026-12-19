"""Pass 9, color & loudness: saturation/LUT effects over the whole edit; the loudness target."""

from __future__ import annotations

from edit_ir import EditIR, Effect, IdAllocator, Item, LutParams, Provenance, Range, SaturationParams

from .context import PassContext, RecordMap, with_items


def color_loudness(ir: EditIR, ctx: PassContext) -> EditIR:
    total = RecordMap(ir, ctx.src_fps).duration
    col = ctx.style.color
    ids = IdAllocator(i.id for i in ir.items)
    new: list[Item] = []
    prov = Provenance(pass_name="color_loudness", rule="color", style=ctx.style.slug)
    if total > 0 and abs(col.saturation - 1.0) > 1e-3:
        new.append(
            Effect(
                id=ids.new("effect"),
                record=Range(start=0, duration=total),
                provenance=prov,
                target="V1",
                params=SaturationParams(amount=col.saturation),
            )
        )
    if total > 0 and col.lut:
        new.append(
            Effect(
                id=ids.new("effect"),
                record=Range(start=0, duration=total),
                provenance=prov,
                target="V1",
                params=LutParams(path=col.lut),
            )
        )
    return with_items(ir, [*ir.items, *new], loudness_lufs=ctx.style.audio.loudness_lufs)
