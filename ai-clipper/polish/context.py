"""What a polish request sees: the range, the items in it (as chips), its words, and the preset's defaults.

Only this goes to the grammar or the model (§7.8: "given ONLY the range context").
"""

from __future__ import annotations

from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path
from typing import Any, Protocol

from edit_ir import (
    BwParams,
    Caption,
    Clip,
    EditIR,
    Effect,
    Item,
    LutParams,
    MediaInsert,
    Music,
    SaturationParams,
    Sfx,
    Span,
    Zoom,
    frames_to_seconds,
    seconds_to_frames,
)

from .edit import hits

CONTEXT_PAD_S = 1.0  # words this far either side of the range are context, not targets


@dataclass(frozen=True)
class Word:
    text: str
    start: int  # record frames
    end: int


class _Words(Protocol):
    def words_between(self, start: float, end: float, /) -> Any: ...


@dataclass
class RangeContext:
    ir: EditIR
    span: Span
    targets: list[str] = field(default_factory=lambda: list[str]())  # chips the user clicked
    words: list[Word] = field(default_factory=lambda: list[Word]())
    zoom_scale: float = 1.2  # the preset's default, for "add a zoom"
    sfx_names: list[str] = field(default_factory=lambda: list[str]())

    @property
    def fps(self) -> Fraction:
        return self.ir.timeline.fps

    def items(self, kind: str | None = None) -> list[Item]:
        """Items in the range (narrowed to the clicked chips when there are any), in time order."""
        out = [i for i in self.ir.items if hits(i, self.span.start, self.span.end)]
        if kind is not None:
            out = [i for i in out if i.kind == kind]
        if self.targets:
            picked = [i for i in out if i.id in self.targets]
            if picked or kind is None:
                out = picked
        return sorted(out, key=lambda i: (i.record.start, i.id))

    def words_in(self) -> list[Word]:
        return [w for w in self.words if self.span.start <= w.start < self.span.end]

    def seconds(self, frames: int) -> float:
        return float(frames_to_seconds(frames, self.fps))

    def frames(self, seconds: float) -> int:
        return seconds_to_frames(seconds, self.fps)


def words_for(ir: EditIR, view: _Words, span: Span, pad_s: float = CONTEXT_PAD_S) -> list[Word]:
    """Transcript words around `span`, mapped from source seconds through the V1 clips to record frames."""
    fps = ir.timeline.fps
    pad = seconds_to_frames(pad_s, fps)
    lo, hi = max(0, span.start - pad), span.end + pad
    out: list[Word] = []
    for c in sorted((i for i in ir.items if isinstance(i, Clip) and i.track == "V1"), key=lambda c: c.record.start):
        if c.record.end <= lo or c.record.start >= hi:
            continue
        src = ir.sources[c.source_id]
        s0 = float(frames_to_seconds(c.source_in, src.fps))
        s1 = s0 + float(frames_to_seconds(c.record.duration, fps))
        for w in view.words_between(s0, s1):
            a = c.record.start + seconds_to_frames(max(0.0, w.start - s0), fps)
            b = c.record.start + seconds_to_frames(min(s1, w.end) - s0, fps)
            if lo <= a < hi and b > a:
                out.append(Word(str(w.text).strip(), a, b))
    return out


def label(it: Item) -> str:
    """A chip's short name: from the IR id or the asset, never an internal path (Chip README)."""
    if isinstance(it, Zoom):
        return f"{it.id} {it.scale:.2f}×".replace(".00×", "×")
    if isinstance(it, Caption):
        text = it.text if len(it.text) <= 24 else it.text[:23] + "…"
        return f"“{text}”"
    if isinstance(it, MediaInsert):
        if it.slot and not it.asset:
            return f"open slot: {it.query or it.line or 'insert'}"
        return f"“{it.query or _stem(it.asset)}”"
    if isinstance(it, Sfx):
        return _stem(it.asset)
    if isinstance(it, Music):
        return f"music: {_stem(it.asset)}"
    if isinstance(it, Clip):
        return "footage" if it.track == "V1" else "facecam"
    if isinstance(it, Effect):
        p = it.params
        if isinstance(p, BwParams):
            return "black and white"
        if isinstance(p, SaturationParams):
            return f"saturation {p.amount:g}"
        if isinstance(p, LutParams):
            return f"LUT {_stem(p.path)}"
        return p.type
    return it.id


def chip_kind(it: Item) -> str:
    return {"clip": "clip", "graphic": "media"}.get(it.kind, it.kind)


def chips(ctx: RangeContext) -> list[dict[str, Any]]:
    """The range's items for the panel: captions grouped into one chip per run, like "cap_88–cap_92"."""
    items = [i for i in ctx.ir.items if hits(i, ctx.span.start, ctx.span.end)]
    items.sort(key=lambda i: (i.record.start, i.id))
    out: list[dict[str, Any]] = []
    caps = [i for i in items if isinstance(i, Caption)]
    for it in items:
        if isinstance(it, Caption) or (isinstance(it, Clip) and it.track == "V2"):
            continue
        out.append({"ids": [it.id], "kind": chip_kind(it), "label": label(it), "meta": _meta(it)})
    if caps:
        name = caps[0].id if len(caps) == 1 else f"{caps[0].id}–{caps[-1].id}"
        out.append({"ids": [c.id for c in caps], "kind": "caption", "label": name, "meta": f"{len(caps)} cards"})
    order = ["clip", "zoom", "media", "caption", "effect", "sfx", "music"]
    out.sort(key=lambda c: order.index(c["kind"]) if c["kind"] in order else 99)
    return out


def _meta(it: Item) -> str | None:
    if isinstance(it, Zoom):
        return f"{it.scale:.2f}×"
    if isinstance(it, Sfx | Music) and it.gain_db:
        return f"{it.gain_db:+.0f} dB"
    if isinstance(it, MediaInsert) and it.slot:
        return "slot"
    return None


def _stem(path: str) -> str:
    return Path(path).stem.replace("_", " ").replace("-", " ").strip() or path
