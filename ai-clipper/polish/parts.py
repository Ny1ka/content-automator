"""One plan for asks about different parts of an edit: "bigger captions, and no zoom at 0:08".

Each part is planned on its own, inside its own range, so the scope lock (§7.8) holds for each of them. Later parts
of the timeline go first: a cut then never moves a range that still has to be planned.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Any

from edit_ir import EditIR, Span

from .context import RangeContext
from .grammar import parse
from .interpret import interpret
from .ops import Applied, Op, PolishEnv, apply_ops
from .plain import Change, ripple_note
from .plan import Ask, Outcome, Plan, Say, Step


@dataclass(frozen=True)
class Part:
    span: Span
    text: str
    targets: Sequence[str] = ()
    answers: Mapping[str, str] = field(default_factory=lambda: dict[str, str]())


ContextFor = Callable[[EditIR, Part], RangeContext]


def _read(part: Part, ctx: RangeContext, env: PolishEnv, router: Any, version: int) -> Outcome:
    return interpret(part.text, ctx, env, router, version=version, answers=part.answers)


def plan_parts(
    parts: Sequence[Part], ir: EditIR, context_for: ContextFor, env: PolishEnv, router: Any, *, version: int
) -> Outcome:
    """A plan for what could be done, with the rest in `skipped`. A question about any part comes first: half a plan
    would have to be planned again once it's answered."""
    if len(parts) == 1:
        return _read(parts[0], context_for(ir, parts[0]), env, router, version)
    unread = next((i for i, p in enumerate(parts) if parse(p.text) is None), None)
    outs: dict[int, Outcome] = {}
    changes: dict[int, list[Change]] = {}
    steps: list[Step] = []
    ops: list[Op] = []
    notes: list[str] = []
    spans = {i: p.span for i, p in enumerate(parts)}
    now, ripple = ir, 0
    for i in sorted(spans, key=lambda i: (-spans[i].start, spans[i].end)):
        part = replace(parts[i], span=spans[i])
        # §5: one model call for the whole request, for the first ask the rules can't read
        got = _read(part, context_for(now, part), env, router if i == unread else None, version)
        outs[i] = got
        if not isinstance(got, Plan):
            continue
        was, now = now.duration, got.applied.ir
        steps += got.steps
        ops += got.ops
        changes[i] = got.changes
        notes += [n for n in got.applied.notes if n not in notes]
        ripple += got.applied.ripple
        for j, s in spans.items():
            if j not in outs:
                start = min(got.applied.moved(s.start), now.duration - 1)
                end = now.duration if s.end >= was else got.applied.moved(s.end)
                spans[j] = Span(start, max(start + 1, end))
    asks = [replace(o, part=i) for i in range(len(parts)) if isinstance(o := outs[i], Ask)]
    if asks:
        return asks[0]
    said = [(parts[i].text, o.text) for i in range(len(parts)) if isinstance(o := outs[i], Say)]
    if not steps:
        return Say(said[0][1])
    done = [o for i in range(len(parts)) if isinstance(o := outs[i], Plan)]
    whole = RangeContext(ir, Span(0, ir.duration))
    length = ripple_note(whole, ripple)
    source = next((o.source for o in done if o.source != "rule"), "rule")
    return Plan(
        ops=ops,
        lines=[x for o in done for x in o.lines],
        warnings=[*([length] if length else []), *notes],
        applied=Applied(now, Span(0, now.duration), ripple, notes),
        source=source,
        say=f"{len(done)} parts. Check the plan, then apply.",
        steps=steps,
        changes=[{**c, "part": str(i)} for i in range(len(parts)) for c in changes.get(i, [])],
        skipped=said,
    )


def replay(ir: EditIR, steps: Sequence[Step], env: PolishEnv, *, version: int) -> EditIR:
    """The same steps again, on the version they were planned on or on one with hand edits read back into it."""
    for s in steps:
        ir = apply_ops(ir, s.span, s.ops, env, version=version).ir
    return ir
