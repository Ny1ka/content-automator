"""A plan in words a person would use, for the chat: what each change does ("Bigger captions"), and its numbers
apart ("80 to 100, 0:04–0:19"). `polish.plan.describe` says the same for the old Polish tab, by item id."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from edit_ir import Caption, Item, MediaInsert, Sfx

from .context import RangeContext, label
from .grammar import COLORS
from .ops import Add, Extend, Op, Remove, ReplaceMedia, Retime, SetEffect, SetParam, SetVolume, Trim

_COLOR_NAME = {v.lower(): k for k, v in COLORS.items()}
_TRACK = {"A1": ("voice", "clip"), "A2": ("sound effects", "sfx"),
          "A3": ("music", "music")}  # fmt: skip
_KIND = {"caption": "caption", "zoom": "zoom", "sfx": "sfx", "media": "media", "music": "music", "effect": "effect"}
_ONE = {"zoom": "zoom", "sfx": "sound", "media": "picture", "music": "music", "caption": "captions",
        "effect": "color effect"}  # fmt: skip
_MANY = {"zoom": "zooms", "sfx": "sounds", "media": "pictures", "effect": "color effects"}

Change = dict[str, str]  # {kind, label, detail}, and `part`: which of several asks it answers


def clock(ctx: RangeContext, frame: int) -> str:
    s = round(ctx.seconds(frame))
    return f"{s // 60}:{s % 60:02d}"


def where(ctx: RangeContext) -> str:
    """The part it's about. Empty for the whole edit."""
    if ctx.span.start <= 0 and ctx.span.end >= ctx.ir.duration:
        return ""
    return f"{clock(ctx, ctx.span.start)}–{clock(ctx, ctx.span.end)}"


def plain(ops: Sequence[Op], ctx: RangeContext) -> list[Change]:
    """One entry per thing that changes: thirty captions getting bigger is one change."""
    groups: dict[tuple[Any, ...], list[Op]] = {}
    for op in ops:
        groups.setdefault(_same(op, ctx), []).append(op)
    return [_say(same, ctx) for same in groups.values()]


def _item(ctx: RangeContext, item_id: str) -> Item | None:
    try:
        return ctx.ir.by_id(item_id)
    except KeyError:
        return None


def _kind(ctx: RangeContext, item_id: str) -> str:
    it = _item(ctx, item_id)
    return it.kind if it is not None else ""


def _same(op: Op, ctx: RangeContext) -> tuple[Any, ...]:
    if isinstance(op, Remove):
        return ("remove", _kind(ctx, op.item))
    if isinstance(op, SetParam):
        value = op.value if op.key in ("fill", "emphasis_fill", "uppercase", "style", "fit") else None
        return ("set", _kind(ctx, op.item), op.key, value, _up(op, ctx))
    if isinstance(op, Retime):
        return ("retime", _kind(ctx, op.item), op.d_start, op.d_end)
    if isinstance(op, Trim):
        return ("trim",)
    if isinstance(op, ReplaceMedia):
        return ("swap", op.query)
    return (op.op, op.model_dump_json())


def _up(op: SetParam, ctx: RangeContext) -> bool | None:
    old = _old(op, ctx)
    if isinstance(old, int | float) and isinstance(op.value, int | float):
        return op.value > old
    return None


def _old(op: SetParam, ctx: RangeContext) -> Any:
    it = _item(ctx, op.item)
    return getattr(it.style, op.key, None) if isinstance(it, Caption) else getattr(it, op.key, None)


def _with(ctx: RangeContext, *bits: str) -> str:
    return ", ".join(b for b in (*bits, where(ctx)) if b)


def _at(ctx: RangeContext, ids: Sequence[str]) -> str:
    """ "At 0:08", "At 0:01, 0:09 and 0:16"; only the part when there are many."""
    times = [clock(ctx, it.record.start) for i in ids if (it := _item(ctx, i)) is not None]
    times = list(dict.fromkeys(times))
    if not times or len(times) > 3:
        return where(ctx)
    return "At " + (times[0] if len(times) == 1 else f"{', '.join(times[:-1])} and {times[-1]}")


def _n(kind: str, n: int) -> str:
    """ "the zoom", "3 zooms", "the captions"."""
    if n > 1 and kind in _MANY:
        return f"{n} {_MANY[kind]}"
    return f"the {_ONE.get(kind, 'item')}"


def _secs(ctx: RangeContext, frames: int) -> str:
    s = round(ctx.seconds(abs(frames)), 1) or 0.1
    return f"{s:g} second{'' if s == 1 else 's'}"


def _say(ops: list[Op], ctx: RangeContext) -> Change:  # noqa: C901, PLR0911, PLR0912
    op, n = ops[0], len(ops)

    def out(kind: str, text: str, detail: str) -> Change:
        return {"kind": kind, "label": text, "detail": detail}

    if isinstance(op, Remove):
        kind = _kind(ctx, op.item)
        ids = [o.item for o in ops if isinstance(o, Remove)]
        detail = where(ctx) if kind in ("caption", "music") else _at(ctx, ids)
        return out(_KIND.get(kind, "cut"), f"Remove {_n(kind, n)}", detail)
    if isinstance(op, SetParam):
        return _param(ops, op, ctx)
    if isinstance(op, Trim):
        cut = sum(o.end - o.start for o in ops if isinstance(o, Trim))
        if n > 1:
            return out("cut", f"Cut {n} pauses", _with(ctx, f"{_secs(ctx, cut)} shorter"))
        return out("cut", f"Cut {_secs(ctx, cut)}", f"{clock(ctx, op.start)}–{clock(ctx, op.end)}")
    if isinstance(op, Extend):
        text = "Start {} earlier" if op.side == "head" else "Let it run {} longer"
        return out("clip", text.format(_secs(ctx, op.frames)), where(ctx))
    if isinstance(op, Add):
        what = {"zoom": "a zoom", "sfx": f"a {op.params.get('name', 'sound')}",
                "media": f"a picture of {op.params.get('query', 'it')}"}[op.kind]  # fmt: skip
        return out(op.kind, f"Add {what}", f"At {clock(ctx, op.start)}")
    if isinstance(op, ReplaceMedia):
        text = f"Swap {_n('media', n)} for {op.query}" if op.query else f"Swap {_n('media', n)} for another"
        return out("media", text, _at(ctx, [o.item for o in ops if isinstance(o, ReplaceMedia)]))
    if isinstance(op, SetEffect):
        text = {"bw": "Black and white", "lut": "A color filter", "none": "Normal colors",
                "saturation": "Stronger colors" if (op.amount or 1) > 1 else "Softer colors"}[op.effect]  # fmt: skip
        return out("effect", text, where(ctx))
    if isinstance(op, SetVolume):
        name, kind = _TRACK[op.track]
        if op.mute:
            return out(kind, f"Mute the {name}", where(ctx))
        return out(kind, f"{'Louder' if op.db > 0 else 'Quieter'} {name}", _with(ctx, f"By {abs(op.db):g} dB"))
    if isinstance(op, Retime):
        kind = _kind(ctx, op.item)
        by = _secs(ctx, op.d_start or op.d_end)
        if op.d_start:
            return out(_KIND.get(kind, "clip"), f"Move {_n(kind, n)} {'earlier' if op.d_start < 0 else 'later'}",
                       _with(ctx, f"By {by}"))  # fmt: skip
        return out(_KIND.get(kind, "clip"), f"Hold {_n(kind, n)} {'longer' if op.d_end > 0 else 'less'}",
                   _with(ctx, f"By {by}"))  # fmt: skip
    return out("clip", "Redo this part", where(ctx))


def _param(ops: list[Op], op: SetParam, ctx: RangeContext) -> Change:  # noqa: PLR0911
    kind, n, old, up = _kind(ctx, op.item), len(ops), _old(op, ctx), _up(op, ctx)
    icon = _KIND.get(kind, "clip")
    ids = [o.item for o in ops if isinstance(o, SetParam)]
    plural = "s" if n > 1 else ""

    def out(text: str, *bits: str) -> Change:
        return {"kind": icon, "label": text, "detail": _with(ctx, *bits)}

    if op.key == "size_px":
        return out("Bigger captions" if up else "Smaller captions", f"{old:g} to {op.value:g}" if old else "")
    if op.key in ("fill", "emphasis_fill"):
        color = _COLOR_NAME.get(str(op.value).lower(), "recolored")
        return out(f"{color.capitalize()} {'highlighted words' if op.key == 'emphasis_fill' else 'captions'}")
    if op.key == "uppercase":
        return out("Captions in capitals" if op.value else "Captions without the capitals")
    if op.key == "position_y":
        return out("Captions lower down" if up else "Captions higher up")
    if op.key == "scale":
        text = f"{'Stronger' if up else 'Softer'} zoom{plural}"
        return {"kind": icon, "label": text, "detail": ", ".join(
            x for x in (f"{old:g}× to {op.value:g}×" if n == 1 and old else "", _at(ctx, ids)) if x)}  # fmt: skip
    if op.key == "style":
        return {"kind": icon, "label": f"{'Snappy' if op.value == 'punch' else 'Smooth'} zoom{plural}",
                "detail": _at(ctx, ids)}  # fmt: skip
    if op.key == "fit":
        return {"kind": icon, "label": f"Show the whole picture{plural}", "detail": _at(ctx, ids)}
    return out(f"Change {_n(kind, n)}")


def choice(ctx: RangeContext, item_id: str) -> str:
    """An item as one of the choices of a question: "The picture at 0:12, “distracted boyfriend”"."""
    it = _item(ctx, item_id)
    if it is None:
        return item_id
    name = f", {label(it)}" if isinstance(it, MediaInsert | Sfx) and not label(it).startswith("open slot") else ""
    return f"The {_ONE.get(it.kind, 'item')} at {clock(ctx, it.record.start)}{name}"


def ripple_note(ctx: RangeContext, frames: int) -> str:
    """Said once under a plan that changes the length."""
    if not frames:
        return ""
    return f"The edit gets {_secs(ctx, frames)} {'shorter' if frames < 0 else 'longer'}."


__all__ = ["Change", "choice", "clock", "plain", "ripple_note", "where"]
