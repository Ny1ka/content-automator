"""The closed polish vocabulary (master prompt §7.8) and how each op changes an IR.

`apply_ops(ir, span, ops, env)` returns a new IR (version + 1) or raises `OpError` with a sentence the
panel can show. The **scope lock** is checked on every result, not only in tests: items wholly before
the range are identical; items wholly after it are identical apart from the ripple shift; only items
touching the range change. Frames in ops are record frames of the IR they apply to.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Annotated, Any, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field

from edit_ir import (
    BwParams,
    Caption,
    Clip,
    EditIR,
    Effect,
    IdAllocator,
    Item,
    LutParams,
    MediaInsert,
    Music,
    Provenance,
    Range,
    SaturationParams,
    Sfx,
    Span,
    Zoom,
    ZoomKey,
    rescale,
)

from .edit import Splitter, hits, inside, rebuild, shift

MUTE_DB = -96.0
MAX_ZOOM = 4.0


class _Op(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Remove(_Op):
    op: Literal["remove"] = "remove"
    item: str


class SetParam(_Op):
    op: Literal["set_param"] = "set_param"
    item: str
    key: str
    value: float | int | bool | str


class Retime(_Op):
    op: Literal["retime"] = "retime"
    item: str
    d_start: int = 0
    d_end: int = 0


class Trim(_Op):
    """Cut record time [start, end) out of the edit; later items move earlier (ripple)."""

    op: Literal["trim"] = "trim"
    start: int
    end: int


class Extend(_Op):
    """Show more of the source around a V1 clip: `head` pulls earlier frames, `tail` later ones (ripple)."""

    op: Literal["extend"] = "extend"
    item: str
    side: Literal["head", "tail"]
    frames: int = Field(gt=0)


class Add(_Op):
    op: Literal["add"] = "add"
    kind: Literal["zoom", "sfx", "media"]
    start: int
    end: int
    params: dict[str, Any] = Field(default_factory=lambda: dict[str, Any]())


class ReplaceMedia(_Op):
    """Swap an insert: to `asset`, to the best result for `query`, or (neither) to its next alternate."""

    op: Literal["replace_media"] = "replace_media"
    item: str
    query: str | None = None
    asset: str | None = None


class Regenerate(_Op):
    op: Literal["regenerate"] = "regenerate"
    pass_name: Literal["captions", "zoom", "sfx", "inserts"]
    start: int
    end: int
    overrides: dict[str, Any] = Field(default_factory=lambda: dict[str, Any]())


class SetEffect(_Op):
    """Colour over [start, end) of the picture: black and white, saturation, a LUT, or none (remove)."""

    op: Literal["set_effect"] = "set_effect"
    start: int
    end: int
    effect: Literal["bw", "saturation", "lut", "none"]
    amount: float | None = None
    path: str | None = None


class SetVolume(_Op):
    """Change a track's level over [start, end) by `db` (relative), or mute it."""

    op: Literal["set_volume"] = "set_volume"
    track: Literal["A1", "A2", "A3"]
    start: int
    end: int
    db: float = 0.0
    mute: bool = False


Op = Annotated[
    Remove | SetParam | Retime | Trim | Extend | Add | ReplaceMedia | Regenerate | SetEffect | SetVolume,
    Field(discriminator="op"),
]


class OpList(BaseModel):
    ops: list[Op]


class OpError(ValueError):
    """An op that can't apply. The message is a plain sentence for the panel."""


class ScopeViolation(OpError):
    """The op asked for something outside the selected range (a normal refusal)."""


class ScopeLockBroken(OpError):
    """A result changed something outside the range. Always a bug in an op: the result is thrown away."""


# --------------------------------------------------------------------------------------------- environment


@dataclass(frozen=True)
class FoundMedia:
    asset: str
    source: str | None = None
    license: str | None = None
    credit: str | None = None
    alternates: tuple[str, ...] = ()


class MediaResolver(Protocol):
    def __call__(self, query: str, /) -> FoundMedia | None: ...


class Regenerator(Protocol):
    def __call__(self, ir: EditIR, pass_name: str, span: Span, overrides: dict[str, Any]) -> list[Item]: ...


@dataclass
class PolishEnv:
    """What ops may use beyond the IR. All optional: an op that needs a missing one raises OpError."""

    media: MediaResolver | None = None
    sfx: Callable[[str], tuple[str, int] | None] | None = None  # name -> (asset, frames)
    regenerate: Regenerator | None = None
    known_ids: Sequence[str] = ()  # ids used by any version, so new ids never collide


@dataclass
class Applied:
    ir: EditIR
    span: Span  # the range after ripple
    ripple: int  # frames the edit grew (+) or shrank (-)
    notes: list[str] = field(default_factory=lambda: list[str]())
    # each cut (start, end, -length) and insertion (at, at, +length), in order, in the frames of the moment it was made
    moves: list[tuple[int, int, int]] = field(default_factory=lambda: list[tuple[int, int, int]]())

    def moved(self, frame: int) -> int:
        """Where a frame of the old edit is now. One that was cut out is where the cut is."""
        for a, b, by in self.moves:
            if by > 0:
                frame += by if frame > a else 0
            else:
                frame = frame if frame <= a else a if frame < b else frame + by
        return frame


# ------------------------------------------------------------------------------------------------- params

_CAPTION_KEYS = {
    "size_px",
    "fill",
    "emphasis_fill",
    "stroke_px",
    "stroke_color",
    "position_y",
    "uppercase",
    "animation",
}
PARAM_KEYS: dict[str, set[str]] = {
    "zoom": {"scale", "style"},
    "caption": _CAPTION_KEYS,
    "sfx": {"gain_db", "asset"},
    "media": {"fit", "background"},
    "music": {"gain_db"},
    "clip": {"gain_db"},
    "effect": {"amount", "strength"},
}


def _set_param(it: Item, key: str, value: Any) -> Item:
    if key not in PARAM_KEYS.get(it.kind, set()):
        allowed = ", ".join(sorted(PARAM_KEYS.get(it.kind, set()))) or "nothing"
        raise OpError(f"{it.id}: can't set {key!r} on a {it.kind} (it takes {allowed})")
    try:
        if isinstance(it, Caption):
            return rebuild(it, style=rebuild(it.style, **{key: value}))
        if isinstance(it, Zoom) and key == "scale":
            v = float(value)
            if not 1.0 < v <= MAX_ZOOM:
                raise OpError(f"{it.id}: zoom scale must be above 1.0 and at most {MAX_ZOOM}")
            if it.keys:  # scale the whole path so its shape stays
                k = (v - 1) / max(1e-6, it.scale - 1)
                keys = [rebuild(z, scale=max(1.0, 1 + (z.scale - 1) * k)) for z in it.keys]
                return rebuild(it, scale=v, keys=keys)
            return rebuild(it, scale=v)
        if isinstance(it, Zoom) and key == "style":
            if value == "punch":
                return rebuild(it, style="punch", in_frames=0, out_frames=0, keys=[])
            ramp = min(8, it.record.duration // 3)
            return rebuild(it, style="smooth", in_frames=ramp, out_frames=ramp)
        if isinstance(it, Effect):
            return rebuild(it, params=rebuild(it.params, **{key: value}))
        return rebuild(it, **{key: value})
    except OpError:
        raise
    except (ValueError, TypeError) as err:
        raise OpError(f"{it.id}: {key} = {value!r} isn't valid") from err


# ------------------------------------------------------------------------------------------------- applying


class _Run:
    def __init__(self, ir: EditIR, span: Span, env: PolishEnv) -> None:
        self.ir = ir
        self.env = env
        self.ids = IdAllocator([*env.known_ids, *(i.id for i in ir.items)])
        self.sp = Splitter(ir, self.ids)
        self.items: list[Item] = list(ir.items)
        self.start, self.end = span.start, span.end
        self.ripple = 0
        self.notes: list[str] = []
        self.moves: list[tuple[int, int, int]] = []

    # -- lookups ----------------------------------------------------------------------------------------------
    def get(self, item_id: str) -> Item:
        for it in self.items:
            if it.id == item_id:
                return it
        raise OpError(f"there's no {item_id} in this edit")

    def target(self, item_id: str) -> Item:
        it = self.get(item_id)
        if not hits(it, self.start, self.end):
            raise ScopeViolation(f"{item_id} is outside the selected range")
        return it

    def window(self, a: int, b: int) -> tuple[int, int]:
        if not (self.start <= a < b <= self.end):
            raise ScopeViolation("that change reaches outside the selected range")
        return a, b

    # -- helpers ----------------------------------------------------------------------------------------------
    def _edit_inside(self, it: Item, fn: Callable[[Item], Item | None]) -> None:
        """Apply fn to the part of `it` inside the range (splitting it first if it crosses an edge)."""
        if isinstance(it, Sfx) or inside(it, self.start, self.end):
            pieces = [it]
        else:
            if isinstance(it, Caption | Zoom | Clip | Music | MediaInsert | Effect):
                self.notes.append(f"{it.id} crosses the range edge: only the part inside changes")
            pieces = self.sp.isolate([it], self.start, self.end, lambda _x: True)
        out: list[Item] = []
        for p in pieces:
            if inside(p, self.start, self.end):
                q = fn(p)
                if q is not None:
                    out.append(q)
            else:
                out.append(p)
        i = next(k for k, x in enumerate(self.items) if x.id == it.id)
        self.items[i : i + 1] = out
        if isinstance(it, Clip) and len(pieces) > 1:  # its partner layer splits at the same frames
            self.items = self.sp.isolate(self.items, self.start, self.end, lambda x: isinstance(x, Clip))

    def _drop_triggered(self, removed: str) -> None:
        for s in [x for x in self.items if isinstance(x, Sfx) and x.trigger == removed]:
            if hits(s, self.start, self.end):
                self.items.remove(s)
                self.notes.append(f"{s.id} went with it (it was the sound for {removed})")

    # -- ops --------------------------------------------------------------------------------------------------
    def apply(self, op: Op) -> None:
        handler = getattr(self, f"_op_{op.op}")
        handler(op)

    def _op_remove(self, op: Remove) -> None:
        it = self.target(op.item)
        if isinstance(it, Clip) and it.track == "V1":
            a, b = max(it.record.start, self.start), min(it.record.end, self.end)
            self._op_trim(Trim(start=a, end=b))
            return
        self._edit_inside(it, lambda _p: None)
        self._drop_triggered(it.id)

    def _op_set_param(self, op: SetParam) -> None:
        it = self.target(op.item)
        if isinstance(it, Clip) and op.key == "gain_db":
            self._op_set_volume(
                SetVolume(
                    track="A1",
                    start=max(it.record.start, self.start),
                    end=min(it.record.end, self.end),
                    db=float(op.value) - it.gain_db,
                )
            )
            return
        self._edit_inside(it, lambda p: _set_param(p, op.key, op.value))

    def _op_retime(self, op: Retime) -> None:
        it = self.target(op.item)
        if isinstance(it, Caption):
            raise OpError(f"{it.id}: captions follow the words, so they can't be moved by hand")
        if isinstance(it, Clip):
            raise OpError(f"{it.id}: to change footage use trim or extend")
        s, e = it.record.start, it.record.end
        if isinstance(it, Sfx):
            ns = s + op.d_start
            self.window(ns, ns + 1)
            self._replace(it, shift(it, op.d_start))
            return
        ns, ne = s + op.d_start, e + op.d_end
        if op.d_start and not self.start <= s:
            raise ScopeViolation(f"{it.id} starts before the range, so its start can't move")
        if op.d_end and not e <= self.end:
            raise ScopeViolation(f"{it.id} ends after the range, so its end can't move")
        if ne <= ns:
            raise OpError(f"{it.id} would have no length left")
        if op.d_start:
            self.window(ns, max(ns + 1, min(ne, self.end)))
        if op.d_end:
            self.window(max(self.start, min(ns, ne - 1)), ne)
        rec = Range(start=ns, duration=ne - ns)
        upd: dict[str, Any] = {"record": rec}
        if isinstance(it, Zoom):
            if it.keys:
                k = rec.duration / it.record.duration
                frames: list[int] = []
                keys: list[ZoomKey] = []
                for z in it.keys:
                    f = min(rec.duration, round(z.frame * k))
                    if frames and f <= frames[-1]:
                        continue
                    frames.append(f)
                    keys.append(rebuild(z, frame=f))
                upd["keys"] = keys
            else:
                room = rec.duration
                upd["in_frames"] = min(it.in_frames, room // 2)
                upd["out_frames"] = min(it.out_frames, room // 2)
        if isinstance(it, MediaInsert):
            upd["source_in"] = max(0, it.source_in + max(0, op.d_start))
        self._replace(it, rebuild(it, **upd))

    def _op_trim(self, op: Trim) -> None:
        a, b = self.window(op.start, op.end)
        if self._duration() - (b - a) <= 0:
            raise OpError("that would cut the whole edit")
        self.items = self.sp.cut(self.items, a, b)
        self.end -= b - a
        self.ripple -= b - a
        self.moves.append((a, b, a - b))

    def _op_extend(self, op: Extend) -> None:
        it = self.get(op.item)
        if not (isinstance(it, Clip) and it.track == "V1"):
            raise OpError(f"{op.item}: only footage (V1 clips) can be extended")
        f = it.record.start if op.side == "head" else it.record.end
        if not self.start <= f <= self.end:
            raise ScopeViolation(f"{op.item}'s {op.side} is outside the selected range")
        src = self.ir.sources[it.source_id]
        n_src = rescale(op.frames, self.ir.timeline.fps, src.fps)
        partners = [x for x in self.items if isinstance(x, Clip) and x.track == "V2" and _paired(x, it)]
        grow = [it, *partners]
        for c in grow:
            if op.side == "head" and c.source_in - n_src < 0:
                raise OpError(f"{op.item}: the source has only {c.source_in} frames before this")
            if op.side == "tail" and c.source_out(self.ir.timeline.fps, src.fps) + n_src > src.duration_frames:
                raise OpError(f"{op.item}: the source ends before that")
        self.items = self.sp.insert(self.items, f, op.frames, keep=[c.id for c in grow])
        for c in grow:
            dur = Range(start=c.record.start, duration=c.record.duration + op.frames)
            if op.side == "head":
                self._replace(
                    c, rebuild(c, record=dur, source_in=c.source_in - n_src, fade=rebuild(c.fade, in_frames=0))
                )
            else:
                self._replace(c, rebuild(c, record=dur, fade=rebuild(c.fade, out_frames=0)))
        self.end += op.frames
        self.ripple += op.frames
        self.moves.append((f, f, op.frames))
        self.notes.append("the added frames have no captions: regenerate captions to fill them")

    def _op_add(self, op: Add) -> None:
        a, b = self.window(op.start, op.end)
        prov = Provenance(pass_name="polish", inputs={"op": "add"})
        rec = Range(start=a, duration=b - a)
        new: Item
        if op.kind == "zoom":
            if any(
                isinstance(z, Zoom) and z.target == op.params.get("target", "V1") and hits(z, a, b) for z in self.items
            ):
                raise OpError("there's already a zoom here: change that one instead")
            scale = float(op.params.get("scale", 1.2))
            style = op.params.get("style", "smooth")
            ramp = 0 if style == "punch" else min(8, rec.duration // 3)
            try:
                new = Zoom(
                    id=self.ids.new("zoom"),
                    record=rec,
                    provenance=prov,
                    scale=scale,
                    style=style,
                    in_frames=ramp,
                    out_frames=ramp,
                    target=op.params.get("target", "V1"),
                    anchor_x=float(op.params.get("anchor_x", 0.5)),
                    anchor_y=float(op.params.get("anchor_y", 0.5)),
                )
            except ValueError as err:
                raise OpError(f"that zoom isn't valid ({scale}×)") from err
        elif op.kind == "sfx":
            name = str(op.params.get("asset") or op.params.get("name") or "")
            asset, frames = name, b - a
            if not name.startswith("/"):
                found = self.env.sfx(name) if self.env.sfx else None
                if found is None:
                    raise OpError(f"there's no sound called {name!r} in the sound library")
                asset, frames = found
            new = Sfx(
                id=self.ids.new("sfx"),
                record=Range(start=a, duration=max(1, frames)),
                provenance=prov,
                asset=asset,
                gain_db=float(op.params.get("gain_db", 0.0)),
            )
        else:
            found_m = self._find(str(op.params.get("query", "")), op.params.get("asset"))
            new = MediaInsert(
                id=self.ids.new("media"),
                record=rec,
                provenance=prov,
                asset=found_m.asset,
                fit=op.params.get("fit", "cover"),
                query=op.params.get("query"),
                alternates=list(found_m.alternates),
                source=found_m.source,
                license=found_m.license,
                credit=found_m.credit,
            )
        self.items.append(new)

    def _find(self, query: str, asset: Any = None) -> FoundMedia:
        if asset:
            return FoundMedia(asset=str(asset), source="user")
        if not query:
            raise OpError("say what to show (a word or two to search for)")
        if self.env.media is None:
            raise OpError("media search isn't available here")
        found = self.env.media(query)
        if found is None:
            raise OpError(f"nothing found for {query!r}; nothing was changed")
        return found

    def _op_replace_media(self, op: ReplaceMedia) -> None:
        it = self.target(op.item)
        if not isinstance(it, MediaInsert):
            raise OpError(f"{op.item} isn't a media insert")
        if op.asset or op.query:
            f = self._find(op.query or "", op.asset)
            upd: dict[str, Any] = {
                "asset": f.asset,
                "source": f.source,
                "license": f.license,
                "credit": f.credit,
                "slot": False,
                "source_in": 0,
                "query": op.query or it.query,
            }
            if f.alternates:
                upd["alternates"] = list(f.alternates)
        elif it.alternates:
            nxt, *rest = it.alternates
            upd = {
                "asset": nxt,
                "alternates": [*rest, *([it.asset] if it.asset else [])],
                "slot": False,
                "source_in": 0,
                "credit": None,
                "license": None,
            }
            self.notes.append(f"{it.id}: swapped to the next match it found")
        else:
            raise OpError(f"{it.id} has no other matches saved: say what to show instead")
        self._edit_inside(it, lambda p: rebuild(p, **upd))

    def _op_regenerate(self, op: Regenerate) -> None:
        a, b = self.window(op.start, op.end)
        if self.env.regenerate is None:
            raise OpError("regenerating a pass isn't available here")
        kind = {"captions": "caption", "zoom": "zoom", "sfx": "sfx", "inserts": "media"}[op.pass_name]
        current = self._ir()
        fresh = self.env.regenerate(current, op.pass_name, Span(a, b), dict(op.overrides))
        self.items = self.sp.isolate(self.items, a, b, lambda x: x.kind == kind)
        self.items = [x for x in self.items if not (x.kind == kind and inside(x, a, b))]
        for it in fresh:
            if it.kind != kind or not inside(it, a, b):
                raise ScopeViolation(f"regenerating {op.pass_name} made {it.id} outside the range")
            self.items.append(rebuild(it, id=self.ids.new(kind)))

    def _op_set_effect(self, op: SetEffect) -> None:
        a, b = self.window(op.start, op.end)
        family = {"bw": "sat", "saturation": "sat", "lut": "lut", "none": None}[op.effect]

        def same(x: Item) -> bool:
            if not (isinstance(x, Effect) and x.target in ("V1", "V2")):
                return False
            fam = (
                "lut"
                if isinstance(x.params, LutParams)
                else "sat"
                if isinstance(x.params, SaturationParams | BwParams)
                else "x"
            )
            return family is None and fam in ("sat", "lut") or fam == family

        self.items = self.sp.isolate(self.items, a, b, same)
        self.items = [x for x in self.items if not (same(x) and inside(x, a, b))]
        if op.effect == "none":
            return
        params: Any
        if op.effect == "bw":
            params = BwParams(strength=1.0 if op.amount is None else op.amount)
        elif op.effect == "saturation":
            if op.amount is None:
                raise OpError("say how much saturation (1.0 is unchanged)")
            params = SaturationParams(amount=op.amount)
        else:
            if not op.path:
                raise OpError("a LUT needs a file")
            params = LutParams(path=op.path, strength=1.0 if op.amount is None else op.amount)
        self.items.append(
            Effect(
                id=self.ids.new("effect"),
                record=Range(start=a, duration=b - a),
                provenance=Provenance(pass_name="polish", inputs={"op": "set_effect"}),
                target="V1",
                params=params,
            )
        )

    def _op_set_volume(self, op: SetVolume) -> None:
        a, b = self.window(op.start, op.end)

        def on_track(x: Item) -> bool:
            if op.track == "A1":
                return isinstance(x, Clip) and x.audio
            if op.track == "A2":
                return isinstance(x, Sfx)
            return isinstance(x, Music)

        self.items = self.sp.isolate(self.items, a, b, on_track)
        changed = 0
        out: list[Item] = []
        for x in self.items:
            if isinstance(x, Clip | Sfx | Music) and on_track(x) and inside(x, a, b):
                g = MUTE_DB if op.mute else max(MUTE_DB, min(24.0, x.gain_db + op.db))
                x = rebuild(x, gain_db=g)
                changed += 1
            out.append(x)
        if not changed:
            raise OpError(
                {"A1": "there's no voice audio", "A2": "there are no sound effects", "A3": "there's no music"}[op.track]
                + " in this range"
            )
        self.items = out

    # -- result -----------------------------------------------------------------------------------------------
    def _replace(self, old: Item, new: Item) -> None:
        i = next(k for k, x in enumerate(self.items) if x.id == old.id)
        self.items[i] = new

    def _duration(self) -> int:
        return max((c.record.end for c in self.items if isinstance(c, Clip) and c.track == "V1"), default=0)

    def _ir(self) -> EditIR:
        try:
            return rebuild(self.ir, items=sorted(self.items, key=_order))
        except ValueError as err:
            raise OpError(_explain(err)) from err


def apply_ops(
    ir: EditIR, span: Span, ops: Sequence[Op], env: PolishEnv | None = None, *, version: int | None = None
) -> Applied:
    """Apply `ops` inside `span` (record frames of `ir`). Raises OpError; never returns a scope violation.
    The result is `version` (default ir.version + 1; after a revert the engine passes the next free one)."""
    if span.end <= span.start:
        raise OpError("select a range first")
    run = _Run(ir, span, env or PolishEnv())
    for op in ops:
        run.apply(op)
        run._ir()  # pyright: ignore[reportPrivateUsage]  # fail on the op that broke it
    out = run._ir()  # pyright: ignore[reportPrivateUsage]
    v = version or ir.version + 1
    out = rebuild(out, version=v, timeline=rebuild(ir.timeline, name=_versioned(ir.timeline.name, v)))
    check_scope(ir, out, span, run.ripple)
    return Applied(
        ir=out, span=Span(run.start, max(run.start + 1, run.end)), ripple=run.ripple, notes=run.notes, moves=run.moves
    )


def check_scope(old: EditIR, new: EditIR, span: Span, ripple: int) -> None:
    """The scope lock (§7.8): raise ScopeLockBroken if anything wholly outside `span` changed."""
    after = {i.id: i for i in new.items}
    for it in old.items:
        if it.record.end <= span.start:
            want = it
        elif it.record.start >= span.end:
            want = shift(it, ripple)
        else:
            continue
        got = after.get(it.id)
        if got is None:
            raise ScopeLockBroken(f"{it.id} is outside the range but was removed")
        if got != want:
            raise ScopeLockBroken(f"{it.id} is outside the range but changed")
    if new.duration != old.duration + ripple:
        raise ScopeLockBroken("the edit's length doesn't match the ripple")


def _paired(v2: Clip, v1: Clip) -> bool:
    return v2.record.start < v1.record.end and v1.record.start < v2.record.end and v2.source_id == v1.source_id


def _order(it: Item) -> tuple[int, str]:
    return it.record.start, it.id


def _versioned(name: str, version: int) -> str:
    import re

    return f"{re.sub(r'_v[0-9]+$', '', name)}_v{version}"


def _explain(err: ValueError) -> str:
    text = str(err)
    if "overlap on V3" in text:
        return "two inserts would overlap there"
    if "overlap on" in text:
        return "two items would overlap on the same track"
    return text.splitlines()[0] if text else "that change isn't valid"
