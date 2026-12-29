"""Intents to ops, checked by a dry run, described in plain words for the PlanPreview (§7.8 step 4).

`build(intents, ctx, env)` returns a `Plan` (ops + preview lines + warnings), an `Ask` (one clarifying
question instead of a guess) or a `Say` (nothing to change, and why).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from edit_ir import Caption, Clip, Item, Sfx, Span, Zoom

from .context import RangeContext, Word, label
from .intent import KIND_OF, Intent
from .ops import (
    Add,
    Applied,
    Extend,
    Op,
    OpError,
    PolishEnv,
    Regenerate,
    Remove,
    ReplaceMedia,
    Retime,
    SetEffect,
    SetParam,
    SetVolume,
    Trim,
    apply_ops,
)
from .plain import choice, plain

# Tuned by hand on the polish eval suite (eval/polish_cases.yaml, M6.7); no eval moved them yet.
PAUSE_MIN_S = 0.3  # a gap between words shorter than this isn't a pause
PAUSE_KEEP_S = 0.06  # breath kept either side of a cut pause, so words aren't clipped
EXTEND_S = 0.5  # "start a bit earlier"
NUDGE_S = 0.25  # "boom a bit later"
CAPTION_STEP = {"bit": 1.1, "": 1.25, "much": 1.5}
ZOOM_STEP = {"bit": 0.25, "": 0.5, "much": 1.0}  # fraction of the zoom's push added or taken away
GAIN_STEP_DB = {"bit": 2.0, "": 4.0, "much": 8.0}
CAPTION_MOVE = 0.08  # of the frame height
ADD_ZOOM_MAX_S = 3.0
ADD_MEDIA_S = 2.0


@dataclass(frozen=True)
class PlanLine:
    verb: str  # Remove, Set, Add, Swap, Trim, Extend, Regenerate, Mute (PlanPreview README)
    target: str  # item ids and the change, shown mono
    detail: str  # the consequence in plain words


@dataclass(frozen=True)
class Step:
    """Ops inside one range, in the frames of the edit as it is when this step's turn comes."""

    span: Span
    ops: list[Op]


@dataclass
class Plan:
    ops: list[Op]
    lines: list[PlanLine]
    warnings: list[str]
    applied: Applied
    source: str = "rule"  # rule | tier1 | tier2 | tier3
    say: str = ""
    steps: list[Step] = field(default_factory=lambda: list[Step]())
    changes: list[dict[str, str]] = field(default_factory=lambda: list[dict[str, str]]())  # polish.plain
    skipped: list[tuple[str, str]] = field(default_factory=lambda: list[tuple[str, str]]())  # (the ask, why not)

    def to_json(self) -> dict[str, Any]:
        return {
            "kind": "plan",
            "ops": [o.model_dump() for o in self.ops],
            "lines": [vars(x) for x in self.lines],
            "warnings": self.warnings,
            "version": self.applied.ir.version,
            "source": self.source,
            "say": self.say,
            "changes": self.changes,
            "ripple": self.applied.ripple,
            "skipped": [{"ask": a, "why": w} for a, w in self.skipped],
        }


@dataclass
class Ask:
    question: str
    options: list[str] = field(default_factory=lambda: list[str]())
    source: str = "rule"
    fill: str = ""  # what the answer settles: the intent's "target", "value" or "item"
    fills: list[str] = field(default_factory=lambda: list[str]())  # its value for each option
    labels: list[str] = field(default_factory=lambda: list[str]())  # the options without item ids
    part: int = 0  # which of the parts it's about, when there are several

    def to_json(self) -> dict[str, Any]:
        out = {"kind": "ask", "question": self.question, "options": self.options, "source": self.source}
        return {**out, "fill": self.fill, "fills": self.fills or self.options, "labels": self.labels or self.options,
                "part": self.part}  # fmt: skip


@dataclass
class Say:
    text: str
    source: str = "rule"

    def to_json(self) -> dict[str, Any]:
        return {"kind": "say", "text": self.text, "source": self.source}


Outcome = Plan | Ask | Say


class _NeedAsk(Exception):
    def __init__(self, ask: Ask) -> None:
        self.ask = ask


class _NeedSay(Exception):
    def __init__(self, text: str) -> None:
        self.text = text


def build(
    intents: list[Intent],
    ctx: RangeContext,
    env: PolishEnv | None = None,
    source: str = "rule",
    *,
    version: int | None = None,
) -> Outcome:
    env = env or PolishEnv()
    ops: list[Op] = []
    try:
        for intent in intents:
            ops += _ops(intent, ctx)
    except _NeedAsk as e:
        e.ask.source = source
        return e.ask
    except _NeedSay as e:
        return Say(e.text, source)
    ops = list({o.model_dump_json(): o for o in ops}.values())  # "fit it, don't crop it" asks once
    if not ops:
        return Say("There's nothing to change for that in this range.", source)
    try:
        applied = apply_ops(ctx.ir, ctx.span, ops, env, version=version)
    except OpError as err:
        return Say(_sentence(str(err)), source)
    return Plan(
        ops=ops,
        lines=describe(ops, ctx),
        warnings=_warnings(applied, ctx),
        applied=applied,
        source=source,
        say=_say(ops, ctx),
        steps=[Step(ctx.span, ops)],
        changes=plain(ops, ctx),
    )


# ------------------------------------------------------------------------------------------- intent → ops


def _items(ctx: RangeContext, intent: Intent, kind: str) -> list[Item]:
    if intent.item and intent.item not in ("emphasis",):
        try:
            it = ctx.ir.by_id(intent.item)
        except KeyError:
            raise _NeedSay(f"There's no {intent.item} in this edit.") from None
        if it.kind != kind:
            raise _NeedSay(f"{it.id} isn't {_a(_noun(kind))}.")
        return [it]
    found = ctx.items(kind)
    if not found:
        raise _NeedSay(f"There's no {_noun(kind)} in this range.")
    return found


def _infer(intent: Intent, ctx: RangeContext) -> str:
    """The target of a request that named none ("make it bigger")."""
    if intent.target != "any":
        return intent.target
    picked = {i.kind for i in ctx.items() if ctx.targets}
    if len(picked) == 1:
        return {"caption": "captions"}.get(next(iter(picked)), next(iter(picked)))
    if intent.action in ("bigger", "smaller"):
        has_c, has_z = bool(ctx.items("caption")), bool(ctx.items("zoom"))
        if has_c and has_z:
            raise _NeedAsk(
                Ask(
                    "Bigger captions or a bigger zoom?"
                    if intent.action == "bigger"
                    else "Smaller captions or a smaller zoom?",
                    ["Captions", "Zoom"],
                    fill="target",
                    fills=["captions", "zoom"],
                )
            )
        return "captions" if has_c else "zoom" if has_z else "captions"
    if intent.action in ("louder", "quieter", "mute"):
        return "voice"
    if intent.action in ("earlier", "later", "longer", "shorter"):
        kinds = [k for k in ("zoom", "sfx", "media") if ctx.items(k)]
        if len(kinds) == 1:
            return kinds[0]
        raise _NeedAsk(Ask("Which one should move?", [_noun(k) for k in kinds], fill="target", fills=kinds))
    return "any"


def _ops(intent: Intent, ctx: RangeContext) -> list[Op]:  # noqa: C901, PLR0911, PLR0912
    a = intent.action
    s, e = ctx.span.start, ctx.span.end
    tgt = _infer(intent, ctx)
    if a == "ask":
        raise _NeedAsk(Ask(intent.question or "Which part should change?"))
    if a == "none":
        raise _NeedSay("I couldn't turn that into an edit. Try “no zoom here”, “captions bigger” or “cut the pause”.")
    if a == "cut":
        picked = [i for i in ctx.items() if ctx.targets and not (isinstance(i, Clip) and i.track == "V1")]
        if picked:  # "delete it" with chips clicked means those items, not the footage
            return [Remove(item=i.id) for i in picked]
        return [Trim(start=s, end=e)]
    if a == "cut_pauses":
        return _cut_pauses(ctx, intent.many)
    if a in ("extend_start", "extend_end"):
        return _extend(ctx, a, intent.value)
    if a == "remove":
        if tgt == "voice":
            return [SetVolume(track="A1", start=s, end=e, mute=True)]
        if tgt in ("footage", "any"):
            return [Trim(start=s, end=e)]
        kind = KIND_OF.get(tgt, tgt)
        return [Remove(item=i.id) for i in _items(ctx, intent, kind)]
    if a in ("bigger", "smaller"):
        if tgt == "zoom":
            return _ops(intent.model_copy(update={"action": "more" if a == "bigger" else "less"}), ctx)
        if tgt != "captions":
            raise _NeedSay(f"Only captions and zooms change size here; {_noun(tgt)} keep the preset's size.")
        return _caption_size(ctx, intent, up=a == "bigger")
    if a in ("more", "less"):
        return _zoom_amount(ctx, intent, up=a == "more")
    if a == "color":
        if tgt not in ("captions", "any"):
            raise _NeedSay("Only captions take a colour here.")
        key = "emphasis_fill" if intent.item == "emphasis" else "fill"
        return [
            SetParam(item=i.id, key=key, value=intent.value)
            for i in _items(ctx, intent.model_copy(update={"item": ""}), "caption")
        ]
    if a in ("uppercase", "lowercase"):
        return [SetParam(item=i.id, key="uppercase", value=a == "uppercase") for i in _items(ctx, intent, "caption")]
    if a in ("higher", "lower"):
        out: list[Op] = []
        for c in _items(ctx, intent, "caption"):
            assert isinstance(c, Caption)
            y = c.style.position_y + (-CAPTION_MOVE if a == "higher" else CAPTION_MOVE)
            out.append(SetParam(item=c.id, key="position_y", value=round(min(0.95, max(0.05, y)), 3)))
        return out
    if a == "add":
        return _add(ctx, intent, tgt)
    if a == "swap":
        media = _items(ctx, intent, "media")
        if len(media) > 1 and not intent.many:
            raise _NeedAsk(
                Ask(
                    "Which picture should change?",
                    [f"{m.id} {label(m)}" for m in media],
                    fill="item",
                    fills=[m.id for m in media],
                    labels=[choice(ctx, m.id) for m in media],
                )
            )
        return [ReplaceMedia(item=m.id, query=intent.value or None) for m in media]
    if a == "bw":
        return [SetEffect(start=s, end=e, effect="bw")]
    if a == "restore_color":
        return [SetEffect(start=s, end=e, effect="none")]
    if a in ("saturate", "desaturate"):
        return [SetEffect(start=s, end=e, effect="saturation", amount=1.3 if a == "saturate" else 0.7)]
    if a in ("louder", "quieter", "mute"):
        track = {"music": "A3", "sfx": "A2"}.get(tgt, "A1")
        if a == "mute":
            return [SetVolume(track=track, start=s, end=e, mute=True)]  # type: ignore[arg-type]
        db = _db(intent.value) * (1 if a == "louder" else -1.5)
        return [SetVolume(track=track, start=s, end=e, db=round(db, 1))]  # type: ignore[arg-type]
    if a == "regenerate":
        name = {"zoom": "zoom", "captions": "captions", "sfx": "sfx", "media": "inserts"}.get(tgt)
        if name is None:
            raise _NeedAsk(Ask("Regenerate what: zooms, captions, sound effects or inserts?"))
        return [Regenerate(pass_name=name, start=s, end=e)]  # type: ignore[arg-type]
    if a in ("earlier", "later", "longer", "shorter"):
        return _retime(ctx, intent, tgt)
    if a in ("punch", "smooth"):
        return [SetParam(item=z.id, key="style", value=a) for z in _items(ctx, intent, "zoom")]
    if a == "fit_whole":
        out = []
        for m in _items(ctx, intent, "media"):
            out += [SetParam(item=m.id, key="fit", value="contain")]
        return out
    raise _NeedSay("I couldn't turn that into an edit.")


def _cut_pauses(ctx: RangeContext, many: bool) -> list[Op]:
    words = sorted(ctx.words, key=lambda w: w.start)
    if not words:
        raise _NeedSay("I can't see the words here. Set In/Out tightly around the pause and say “cut this”.")
    keep, need = ctx.frames(PAUSE_KEEP_S), ctx.frames(PAUSE_MIN_S)
    gaps: list[tuple[int, int]] = []
    for w0, w1 in zip(words, words[1:], strict=False):
        a, b = max(w0.end + keep, ctx.span.start), min(w1.start - keep, ctx.span.end)
        if w1.start - w0.end >= need and b > a:
            gaps.append((a, b))
    if not gaps:
        raise _NeedSay(f"There's no pause longer than {PAUSE_MIN_S:g} s between words in this range.")
    if not many:
        gaps = [max(gaps, key=lambda g: g[1] - g[0])]
    return [Trim(start=a, end=b) for a, b in sorted(gaps, reverse=True)]  # last first: earlier frames stay put


def _extend(ctx: RangeContext, action: str, value: str) -> list[Op]:
    frames = ctx.frames(float(value) if _isnum(value) else EXTEND_S)
    v1 = sorted((c for c in ctx.ir.items if isinstance(c, Clip) and c.track == "V1"), key=lambda c: c.record.start)
    s, e = ctx.span.start, ctx.span.end
    if action == "extend_start":
        c = next((c for c in v1 if s <= c.record.start <= e), None)
        if c is None:
            raise _NeedSay("There's no cut in this range to start earlier from. Put In/Out around the cut.")
        return [Extend(item=c.id, side="head", frames=frames)]
    c = next((c for c in reversed(v1) if s <= c.record.end <= e), None)
    if c is None:
        raise _NeedSay("There's no cut in this range to end later at. Put In/Out around the cut.")
    return [Extend(item=c.id, side="tail", frames=frames)]


def _caption_size(ctx: RangeContext, intent: Intent, up: bool) -> list[Op]:
    out: list[Op] = []
    for c in _items(ctx, intent, "caption"):
        assert isinstance(c, Caption)
        if intent.value.endswith("px") and _isnum(intent.value[:-2]):
            size = int(float(intent.value[:-2]))
        else:
            k = CAPTION_STEP.get(intent.value, CAPTION_STEP[""])
            size = round(c.style.size_px * (k if up else 1 / k))
        out.append(SetParam(item=c.id, key="size_px", value=max(12, min(400, size))))
    return out


def _zoom_amount(ctx: RangeContext, intent: Intent, up: bool) -> list[Op]:
    out: list[Op] = []
    for z in _items(ctx, intent, "zoom"):
        assert isinstance(z, Zoom)
        if _isnum(intent.value):
            scale = float(intent.value)
        else:
            k = ZOOM_STEP.get(intent.value, ZOOM_STEP[""])
            push = z.scale - 1
            scale = 1 + push * (1 + k if up else 1 - k / (1 + k))
        out.append(SetParam(item=z.id, key="scale", value=round(min(4.0, max(1.02, scale)), 2)))
    return out


def _at_word(ctx: RangeContext, word: str) -> Word | None:
    if not word:
        return None
    want = re.sub(r"[^a-z0-9']", "", word.lower())
    for w in ctx.words_in():
        if re.sub(r"[^a-z0-9']", "", w.text.lower()) == want:
            return w
    raise _NeedSay(f"I can't find “{word}” in this range.")


def _add(ctx: RangeContext, intent: Intent, tgt: str) -> list[Op]:
    s, e = ctx.span.start, ctx.span.end
    w = _at_word(ctx, intent.word)
    if tgt == "sfx":
        name = intent.value
        if not name:
            raise _NeedAsk(Ask("Which sound?", ctx.sfx_names[:6] or ["boom", "whoosh", "ding"], fill="value"))
        at = w.start if w else s
        zooms = ctx.items("zoom")
        if not w and zooms and re.search(r"zoom", intent.word or ""):
            at = max(s, zooms[0].record.start)
        return [Add(kind="sfx", start=at, end=at + 1, params={"name": name})]
    if tgt == "zoom":
        if w:
            a = max(s, w.start - 2)
            b = min(e, w.end + ctx.frames(0.6))
        elif ctx.seconds(e - s) <= ADD_ZOOM_MAX_S:
            a, b = s, e
        else:
            mid, half = (s + e) // 2, ctx.frames(1.0)
            a, b = max(s, mid - half), min(e, mid + half)
        scale = float(intent.value) if _isnum(intent.value) else ctx.zoom_scale
        return [Add(kind="zoom", start=a, end=b, params={"scale": scale})]
    if tgt == "media":
        if not intent.value:
            raise _NeedAsk(Ask("What should the picture show?", fill="value"))
        a = w.start if w else s
        b = min(e, a + ctx.frames(ADD_MEDIA_S))
        return [Add(kind="media", start=a, end=max(a + 1, b), params={"query": intent.value, "fit": "contain"})]
    raise _NeedAsk(
        Ask(
            "Add what: a zoom, a sound or an insert?",
            ["Zoom", "Sound", "Insert"],
            fill="target",
            fills=["zoom", "sfx", "media"],
            labels=["A zoom", "A sound", "A picture"],
        )
    )


def _retime(ctx: RangeContext, intent: Intent, tgt: str) -> list[Op]:
    kind = KIND_OF.get(tgt, tgt)
    d = ctx.frames(float(intent.value) if _isnum(intent.value) else NUDGE_S)
    out: list[Op] = []
    for it in _items(ctx, intent, kind):
        if intent.action in ("earlier", "later"):
            dd = -d if intent.action == "earlier" else d
            out.append(Retime(item=it.id, d_start=dd, d_end=0 if isinstance(it, Sfx) else dd))
        else:
            out.append(Retime(item=it.id, d_end=d if intent.action == "longer" else -d))
    return out


# -------------------------------------------------------------------------------------------- descriptions


def describe(ops: list[Op], ctx: RangeContext) -> list[PlanLine]:
    """One line per op, with runs of the same caption change folded into one ("cap_88–cap_92")."""
    lines: list[PlanLine] = []
    i = 0
    while i < len(ops):
        op = ops[i]
        if isinstance(op, SetParam) and op.item.startswith("cap_"):
            j = i
            while (
                j + 1 < len(ops)
                and isinstance(n := ops[j + 1], SetParam)
                and n.item.startswith("cap_")
                and n.key == op.key
                and n.value == op.value
            ):
                j += 1
            first, last = op.item, ops[j].item  # type: ignore[union-attr]
            target = first if first == last else f"{first}–{last}"
            lines.append(PlanLine("Set", f"{target} {_key(op.key)} → {_val(op.value)}", _caption_detail(op, ctx)))
            i = j + 1
            continue
        lines.append(_line(op, ctx))
        i += 1
    return lines


def _line(op: Op, ctx: RangeContext) -> PlanLine:  # noqa: PLR0911
    def tc(frame: int) -> str:
        return short_tc(frame, ctx)

    if isinstance(op, Remove):
        it = _get(ctx, op.item)
        return PlanLine("Remove", op.item, f"No {_noun(it.kind) if it else 'item'} here{_lbl(it)}.")
    if isinstance(op, SetParam):
        it = _get(ctx, op.item)
        old = _current(it, op.key)
        change = f"{_val(old)} → {_val(op.value)}" if old is not None else _val(op.value)
        return PlanLine(
            "Set",
            f"{op.item} {_key(op.key)} {change}",
            f"{_noun(it.kind).capitalize() if it else 'Item'}{_lbl(it)}: {_key(op.key)} {change}.",
        )
    if isinstance(op, Trim):
        secs = ctx.seconds(op.end - op.start)
        return PlanLine("Trim", f"{tc(op.start)}–{tc(op.end)}", f"Cuts {secs:.2f} s; everything after moves earlier.")
    if isinstance(op, Extend):
        secs = ctx.seconds(op.frames)
        where = "before the cut" if op.side == "head" else "after the cut"
        return PlanLine("Extend", f"{op.item} +{secs:.2f} s", f"Shows {secs:.2f} s more of the source {where}.")
    if isinstance(op, Add):
        what = {
            "zoom": f"zoom {op.params.get('scale', '')}×",
            "sfx": str(op.params.get("name", "sound")),
            "media": str(op.params.get("query", "insert")),
        }[op.kind]
        return PlanLine("Add", f"{op.kind} {tc(op.start)}", f"Adds {what} at {tc(op.start)}.")
    if isinstance(op, ReplaceMedia):
        what = f"the best match for “{op.query}”" if op.query else "the next match it found"
        return PlanLine("Swap", op.item, f"Swaps the insert{_lbl(_get(ctx, op.item))} for {what}.")
    if isinstance(op, Regenerate):
        return PlanLine(
            "Regenerate", f"{op.pass_name} {tc(op.start)}–{tc(op.end)}", f"Rebuilds the {op.pass_name} in this range."
        )
    if isinstance(op, SetEffect):
        what = {
            "bw": "black and white",
            "saturation": f"saturation {op.amount}",
            "lut": "a LUT",
            "none": "no colour effect",
        }[op.effect]
        return PlanLine(
            "Set",
            f"picture {tc(op.start)}–{tc(op.end)}",
            f"Makes this range {what}." if op.effect != "none" else "Back to the normal colour here.",
        )
    if isinstance(op, SetVolume):
        track = {"A1": "voice and game", "A2": "sound effects", "A3": "music"}[op.track]
        if op.mute:
            return PlanLine("Mute", f"{op.track} {tc(op.start)}–{tc(op.end)}", f"Mutes the {track} here.")
        return PlanLine(
            "Set",
            f"{op.track} {op.db:+g} dB",
            f"{track.capitalize()} {'louder' if op.db > 0 else 'quieter'} by {abs(op.db):g} dB here.",
        )
    secs = ctx.seconds(abs(op.d_start or op.d_end))
    if op.d_start:  # a move (both edges, or an SFX hit)
        how = "earlier" if op.d_start < 0 else "later"
        return PlanLine("Set", f"{op.item} {how}", f"Moves it {secs:.2f} s {how}.")
    return PlanLine(
        "Set",
        f"{op.item} {'longer' if op.d_end > 0 else 'shorter'}",
        f"Holds it {secs:.2f} s {'longer' if op.d_end > 0 else 'less'}.",
    )


def _warnings(applied: Applied, ctx: RangeContext) -> list[str]:
    out: list[str] = []
    if applied.ripple:
        secs = abs(ctx.seconds(applied.ripple))
        out.append(
            f"Ripple: the edit gets {secs:.2f} s {'shorter' if applied.ripple < 0 else 'longer'}; "
            f"everything after the range moves {'earlier' if applied.ripple < 0 else 'later'} "
            "with its captions and sounds."
        )
    out += [_sentence(n) for n in dict.fromkeys(applied.notes)]
    return out


def short_tc(frame: int, ctx: RangeContext) -> str:
    """0:03.67: minutes and seconds to the hundredth, which is how a short is talked about."""
    secs = ctx.seconds(frame)
    return f"{int(secs // 60)}:{secs % 60:05.2f}"


def _say(ops: list[Op], ctx: RangeContext) -> str:
    rng = f"{short_tc(ctx.span.start, ctx)}–{short_tc(ctx.span.end, ctx)}"
    n = len(ops)
    return f"For {rng}: {n} change{'s' if n != 1 else ''}. Check the plan, then apply."


# --------------------------------------------------------------------------------------------- small helpers


def _get(ctx: RangeContext, item_id: str) -> Item | None:
    try:
        return ctx.ir.by_id(item_id)
    except KeyError:
        return None


def _lbl(it: Item | None) -> str:
    if it is None or isinstance(it, Zoom | Clip):
        return ""
    return f" {label(it)}"


def _current(it: Item | None, key: str) -> Any:
    if it is None:
        return None
    if isinstance(it, Caption):
        return getattr(it.style, key, None)
    return getattr(it, key, None)


def _caption_detail(op: SetParam, ctx: RangeContext) -> str:
    it = _get(ctx, op.item)
    old = _current(it, op.key)
    return f"Captions here: {_key(op.key)} {_val(old)} → {_val(op.value)}."


def _key(key: str) -> str:
    return {
        "size_px": "size",
        "fill": "colour",
        "emphasis_fill": "highlight colour",
        "position_y": "height",
        "gain_db": "level",
        "uppercase": "all caps",
        "scale": "scale",
        "fit": "fit",
    }.get(key, key.replace("_", " "))


def _val(v: Any) -> str:
    if isinstance(v, bool):
        return "on" if v else "off"
    if isinstance(v, float):
        return f"{v:g}"
    return str(v)


def _noun(kind: str) -> str:
    return {
        "zoom": "zoom",
        "caption": "captions",
        "captions": "captions",
        "media": "insert",
        "sfx": "sound effect",
        "music": "music",
        "clip": "footage",
        "effect": "effect",
        "voice": "voice",
        "footage": "footage",
    }.get(kind, kind)


def _a(noun: str) -> str:
    return noun if noun.endswith("s") or noun in ("music", "footage") else f"a {noun}"


def _isnum(v: str) -> bool:
    try:
        float(v)
    except ValueError:
        return False
    return True


def _db(v: str) -> float:
    if v.endswith("db") and _isnum(v[:-2]):
        return float(v[:-2])
    return GAIN_STEP_DB.get(v, GAIN_STEP_DB[""])


def _sentence(text: str) -> str:
    text = text.strip()
    if not text:
        return text
    if not re.match(r"^[a-z]+_\d+", text):  # an item id stays as written
        text = text[0].upper() + text[1:]
    return text if text.endswith((".", "?", "!")) else text + "."


__all__ = ["Ask", "Outcome", "Plan", "PlanLine", "Say", "Span", "build", "describe"]
