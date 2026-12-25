"""Time primitives for polish: split an item at a frame, shift it, cut or insert record time (ripple).

Every primitive keeps the item's id on its left piece and gives a right piece a fresh id, so an item that
survives keeps its id (master prompt §6). Pieces that would be empty, or a zoom piece that never leaves
1.0×, are dropped. V1 and V2 clips are split together: the FFmpeg compiler pairs a V1 clip with its
facecam V2 layer by (record start, source in).
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any, TypeVar

from pydantic import BaseModel

from edit_ir import (
    Caption,
    Clip,
    EditIR,
    Effect,
    Graphic,
    IdAllocator,
    Item,
    MediaInsert,
    Music,
    Range,
    Sfx,
    VolumeKey,
    VolumeParams,
    Zoom,
    ZoomKey,
    rescale,
)
from edit_ir.timebase import Fps

I = TypeVar("I", bound=Item)  # noqa: E741
M = TypeVar("M", bound=BaseModel)

ZOOM_SAMPLE = 2  # frames between sampled keys when a smooth ramp is cut into pieces


def rebuild(item: M, **update: Any) -> M:
    """A validated copy of `item` with `update` applied (pydantic's model_copy skips validation)."""
    data = item.model_dump()
    data.update({k: (v.model_dump() if hasattr(v, "model_dump") else v) for k, v in update.items()})
    return type(item).model_validate(data)


def hits(item: Item, start: int, end: int) -> bool:
    """Does `item` take part in the record range [start, end)? An SFX hit counts where it starts."""
    if isinstance(item, Sfx):
        return start <= item.record.start < end
    return item.record.start < end and start < item.record.end


def inside(item: Item, start: int, end: int) -> bool:
    if isinstance(item, Sfx):
        return start <= item.record.start < end
    return start <= item.record.start and item.record.end <= end


def shift(item: I, delta: int) -> I:
    """Move an item along the record timeline. Caption words move with their card."""
    if delta == 0:
        return item
    upd: dict[str, Any] = {"record": Range(start=item.record.start + delta, duration=item.record.duration)}
    if isinstance(item, Caption):
        upd["words"] = [rebuild(w, start=w.start + delta, end=w.end + delta) for w in item.words]
    return rebuild(item, **upd)


class Splitter:
    """Splits items at record frames. Needs the IR's fps and sources to keep clip sources in step."""

    def __init__(self, ir: EditIR, ids: IdAllocator) -> None:
        self.fps: Fps = ir.timeline.fps
        self.sources = ir.sources
        self.ids = ids

    # -- one item, one cut --------------------------------------------------------------------------------
    def split(self, item: Item, f: int) -> tuple[Item | None, Item | None]:
        """(left, right) of `item` cut at record frame f. An item not crossing f comes back on its side."""
        s, e = item.record.start, item.record.end
        if f <= s:
            return None, item
        if f >= e:
            return item, None
        if isinstance(item, Sfx):  # a hit isn't cut; it stays whole on the side where it starts
            return item, None
        left, right = self._piece(item, s, f), self._piece(item, f, e)
        if left is None and right is not None:
            right = rebuild(right, id=item.id)
        elif right is not None:
            right = rebuild(right, id=self.ids.new(item.kind))
        return left, right

    def piece(self, item: Item, a: int, b: int) -> Item | None:
        """The part of `item` inside [a, b), keeping its id (None if nothing is left)."""
        a, b = max(a, item.record.start), min(b, item.record.end)
        if b <= a:
            return None
        if isinstance(item, Sfx):
            return item if a <= item.record.start < b else None
        return self._piece(item, a, b)

    def _piece(self, item: Item, a: int, b: int) -> Item | None:
        s = item.record.start
        rec = Range(start=a, duration=b - a)
        if isinstance(item, Clip):
            src = self.sources[item.source_id]
            fade = item.fade
            fade = rebuild(
                fade,
                in_frames=fade.in_frames if a == s else 0,
                out_frames=fade.out_frames if b == item.record.end else 0,
            )
            return rebuild(item, record=rec, source_in=item.source_in + rescale(a - s, self.fps, src.fps), fade=fade)
        if isinstance(item, MediaInsert):
            return rebuild(item, record=rec, source_in=item.source_in + (a - s))
        if isinstance(item, Music):
            fade = rebuild(
                item.fade,
                in_frames=item.fade.in_frames if a == s else 0,
                out_frames=item.fade.out_frames if b == item.record.end else 0,
            )
            return rebuild(item, record=rec, source_in=item.source_in + (a - s), fade=fade)
        if isinstance(item, Graphic):
            return rebuild(item, record=rec)
        if isinstance(item, Caption):
            return _caption_piece(item, a, b)
        if isinstance(item, Zoom):
            return _zoom_piece(item, a, b)
        if isinstance(item, Effect):
            return _effect_piece(item, a, b)
        return rebuild(item, record=rec)

    # -- many items -----------------------------------------------------------------------------------------
    def isolate(self, items: list[Item], start: int, end: int, which: Callable[[Item], bool]) -> list[Item]:
        """Split every item matching `which` at `start` and `end`, so each piece is inside or outside.
        Splitting any clip splits every clip at those frames (V1 and V2 stay paired)."""
        clips = any(isinstance(it, Clip) and which(it) for it in items)
        out: list[Item] = []
        for it in items:
            if not (which(it) or (clips and isinstance(it, Clip))) or isinstance(it, Sfx):
                out.append(it)
                continue
            pieces = [it]
            for f in (start, end):
                nxt: list[Item] = []
                for p in pieces:
                    left, right = self.split(p, f)
                    nxt += [x for x in (left, right) if x is not None]
                pieces = nxt
            out += pieces
        return out

    def cut(self, items: list[Item], a: int, b: int) -> list[Item]:
        """Remove record time [a, b) and close the gap: later items move earlier by b - a (ripple)."""
        n = b - a
        out: list[Item] = []
        for it in items:
            s, e = it.record.start, it.record.end
            if e <= a:
                out.append(it)
            elif s >= b:
                out.append(shift(it, -n))
            elif isinstance(it, Sfx):
                if s < a:  # starts before the cut: keep it whole
                    out.append(it)
            else:
                left = self._piece(it, s, a) if s < a else None
                right = self._piece(it, b, e) if e > b else None
                if right is not None:
                    right = shift(rebuild(right, id=it.id if left is None else self.ids.new(it.kind)), -n)
                out += [x for x in (left, right) if x is not None]
        return out

    def insert(self, items: list[Item], f: int, n: int, *, keep: Iterable[str] = ()) -> list[Item]:
        """Open n frames of record time at frame f: items from f on move later; items crossing f split.
        Items in `keep` are left alone (the caller resizes them to fill the gap)."""
        skip = set(keep)
        out: list[Item] = []
        for it in items:
            if it.id in skip:
                out.append(it)
            elif it.record.start >= f:
                out.append(shift(it, n))
            elif it.record.end > f and not isinstance(it, Sfx):
                left, right = self.split(it, f)
                out += [x for x in (left, right and shift(right, n)) if x is not None]
            else:
                out.append(it)
        return out


def _caption_piece(cap: Caption, a: int, b: int) -> Caption | None:
    """The card cut to [a, b): the words that start inside it, their ends cut at b."""
    words = [rebuild(w, end=min(w.end, b)) for w in cap.words if a <= w.start < b]
    if not words:
        return None
    return rebuild(cap, record=Range(start=a, duration=b - a), words=words, text=" ".join(w.text for w in words))


def _zoom_piece(z: Zoom, a: int, b: int) -> Zoom | None:
    """The part of zoom `z` inside [a, b) drawing the same curve, as explicit keys. None if it stays 1.0×."""
    s = z.record.start
    if a == s and b == z.record.end:
        return z
    rec = Range(start=a, duration=b - a)
    if not z.keys and (z.style == "punch" or (z.in_frames == 0 and z.out_frames == 0)):
        return rebuild(z, record=rec, in_frames=0, out_frames=0)
    lo, hi = a - s, b - s
    marks = {lo, hi}
    if z.keys:
        marks |= {k.frame for k in z.keys if lo < k.frame < hi}
    else:
        marks |= set(range(lo, hi, ZOOM_SAMPLE))
    keys: list[ZoomKey] = []
    for off in sorted(marks):
        x, y = z.anchor_x, z.anchor_y
        if z.keys:  # keep the pan path where the source had one
            near = min(z.keys, key=lambda kk: abs(kk.frame - off))
            x, y = near.x, near.y
        k = ZoomKey(frame=off - lo, scale=max(1.0, round(z.scale_at(off), 5)), x=x, y=y)
        if len(keys) >= 2 and keys[-1].scale == k.scale == keys[-2].scale:
            keys[-1] = k
        else:
            keys.append(k)
    top = max(k.scale for k in keys)
    if top <= 1.0001:
        return None
    return rebuild(z, record=rec, scale=top, in_frames=0, out_frames=0, style="smooth", keys=keys)


def _effect_piece(fx: Effect, a: int, b: int) -> Effect:
    rec = Range(start=a, duration=b - a)
    p = fx.params
    if isinstance(p, VolumeParams):
        lo, hi = a - fx.record.start, b - fx.record.start
        keys = [VolumeKey(frame=0, gain_db=_gain_at(p.keys, lo))]
        keys += [rebuild(k, frame=k.frame - lo) for k in p.keys if lo < k.frame < hi]
        keys.append(VolumeKey(frame=hi - lo, gain_db=_gain_at(p.keys, hi)))
        return rebuild(fx, record=rec, params=VolumeParams(keys=keys))
    return rebuild(fx, record=rec)


def _gain_at(keys: list[VolumeKey], off: int) -> float:
    if off <= keys[0].frame:
        return keys[0].gain_db
    for x, y in zip(keys, keys[1:], strict=False):
        if off <= y.frame:
            return x.gain_db + (y.gain_db - x.gain_db) * (off - x.frame) / max(1, y.frame - x.frame)
    return keys[-1].gain_db
