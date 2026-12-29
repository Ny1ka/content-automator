"""Learning from polish (M6.6, §7.8): every applied op goes to the preset's `feedback.jsonl`, and a
correction that keeps coming back becomes a suggested preset change. A preset never changes without the
user's confirmation: `suggestions()` only proposes; the panel applies one through `presets.update`.

The log holds only what the user changed in polish and on which preset (kind, key, before and after),
never footage or transcript text beyond the request itself.
"""

from __future__ import annotations

import json
import statistics
import time
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

from edit_ir import Caption, EditIR, Item, Zoom

from .ops import Add, Op, Remove, SetEffect, SetParam, SetVolume

FEEDBACK = "feedback.jsonl"
DISMISSED = "feedback_dismissed.json"
OFFERED = "feedback_offered.json"
REPEATS = 3  # the same kind of correction this many times in one preset → suggest (master prompt §7.8)


def _old(ir: EditIR, item_id: str) -> Item | None:
    try:
        return ir.by_id(item_id)
    except KeyError:
        return None


def entries_for(base: EditIR, ops: list[Op], request: str, source: str) -> list[dict[str, Any]]:
    """One log line per op: what kind of correction it was, with before/after where there is one."""
    out: list[dict[str, Any]] = []
    for op in ops:
        e: dict[str, Any] = {"op": op.op, "request": request[:200], "source": source}
        if isinstance(op, SetParam):
            it = _old(base, op.item)
            e |= {"kind": it.kind if it else None, "key": op.key, "new": op.value}
            if isinstance(it, Caption):
                e["old"] = getattr(it.style, op.key, None)
            elif it is not None:
                e["old"] = getattr(it, op.key, None)
        elif isinstance(op, Remove):
            it = _old(base, op.item)
            e |= {"kind": it.kind if it else None}
            if isinstance(it, Zoom):
                e["old"] = it.scale
        elif isinstance(op, Add):
            e |= {"kind": op.kind, "params": {k: v for k, v in op.params.items() if k in ("scale", "name", "style")}}
        elif isinstance(op, SetVolume):
            kind = {"A1": "voice", "A2": "sfx", "A3": "music"}[op.track]
            e |= {"kind": kind, "key": "gain_db", "delta": op.db, "mute": op.mute}
        elif isinstance(op, SetEffect):
            e |= {"kind": "effect", "key": op.effect}
        else:
            e |= {"kind": None}
        out.append(e)
    return out


def record(style_dir: Path, base: EditIR, ops: list[Op], request: str, source: str) -> None:
    style_dir.mkdir(parents=True, exist_ok=True)
    ts = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    with open(style_dir / FEEDBACK, "a") as f:
        for e in entries_for(base, ops, request, source):
            f.write(json.dumps({"ts": ts, "deliverable": base.deliverable, **e}, sort_keys=True) + "\n")


def read(style_dir: Path) -> list[dict[str, Any]]:
    p = style_dir / FEEDBACK
    if not p.exists():
        return []
    out: list[dict[str, Any]] = []
    for line in p.read_text().splitlines():
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


@dataclass(frozen=True)
class Suggestion:
    id: str  # stable for a (rule, direction), so a dismissal sticks
    text: str  # "Lower default zoom 1.25→1.15 for 'geo-shorts'?"
    patch: dict[str, Any]  # what presets.update gets if the user says yes
    evidence: int  # how many corrections back it up
    offered: int = 0  # how many there were when it was last asked about, if it was

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


def suggestions(style_dir: Path, pack: Any) -> list[Suggestion]:
    """Recurring corrections in this preset as proposed preset changes (never applied here)."""
    log = read(style_dir)
    dismissed, asked = _dismissed(style_dir), _offered(style_dir)
    name = getattr(pack, "name", None) or style_dir.name
    out: list[Suggestion] = []

    def add(s: Suggestion) -> None:
        if s.id not in dismissed and s.evidence >= REPEATS:
            out.append(replace(s, offered=asked.get(s.id, 0)))

    zoom = getattr(pack, "zoom", None)
    if zoom is not None:
        punch = getattr(zoom, "style", "smooth") == "punch"
        key = "punch_scale" if punch else "scale"
        cur = float(getattr(zoom, key))

        def scaled(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
            return [e for e in rows if e.get("kind") == "zoom" and e.get("key") == "scale" and _num(e.get("old"))]

        lower = _since(log, "zoom.down")
        downs = [float(e["new"]) for e in scaled(lower) if float(e["new"]) < float(e["old"])]
        ups = [float(e["new"]) for e in scaled(_since(log, "zoom.up")) if float(e["new"]) > float(e["old"])]
        removed = sum(1 for e in lower if e.get("op") == "remove" and e.get("kind") == "zoom")
        if len(downs) >= len(ups):
            target = round(statistics.median(downs), 2) if downs else round(1 + (cur - 1) * 0.75, 2)
            add(Suggestion("zoom.down", f"Lower default zoom {cur:g}→{target:g} for “{name}”?", {"zoom": {key: target}},
                           len(downs) + removed // 2))  # fmt: skip
        if ups:
            target = round(statistics.median(ups), 2)
            add(
                Suggestion(
                    "zoom.up", f"Raise default zoom {cur:g}→{target:g} for “{name}”?", {"zoom": {key: target}}, len(ups)
                )
            )
    caps = getattr(pack, "captions", None)
    if caps is not None:
        cur_px = int(getattr(caps, "size_px", 0) or 0)
        for ids, up, word in (("captions.bigger", True, "Bigger"), ("captions.smaller", False, "Smaller")):
            sizes = [e for e in _since(log, ids)
                     if e.get("kind") == "caption" and e.get("key") == "size_px" and _num(e.get("old"))]  # fmt: skip
            by = [(float(e["new"]), float(e["old"])) for e in sizes]
            ratios = [new / old for new, old in by if (new > old if up else new < old)]
            if ratios and cur_px:
                px = round(cur_px * statistics.median(ratios))
                text = f"{word} captions by default ({cur_px}→{px} px) for “{name}”?"
                add(Suggestion(ids, text, {"captions": {"size_px": px}}, _deliverables(sizes, up)))
        fills = [e for e in _since(log, "captions.fill") if e.get("kind") == "caption" and e.get("key") == "fill"]
        if fills:
            top = statistics.mode(str(e["new"]) for e in fills)
            if str(getattr(caps, "fill", "")).upper() != top.upper():
                add(Suggestion(f"captions.fill.{top}", f"Make captions {top} by default for “{name}”?",
                               {"captions": {"fill": top}}, _runs(fills, top)))  # fmt: skip
    quieter = [e for e in _since(log, "music.down") if e.get("kind") == "music"]
    music_down = [e for e in quieter if e.get("mute") or (e.get("delta") or 0) < 0]
    mus = getattr(pack, "music", None)
    if mus is not None and music_down:
        cur_db = float(getattr(mus, "gain_db", -18.0))
        deltas = [float(e.get("delta") or 0) for e in music_down if not e.get("mute")]
        step = statistics.median(deltas) if deltas else -6.0
        add(Suggestion("music.down", f"Quieter music by default ({cur_db:g}→{cur_db + step:g} dB) for “{name}”?",
                       {"music": {"gain_db": round(cur_db + step, 1)}}, len(music_down)))  # fmt: skip
    return out


SETTLED = "settled"


def settle(style_dir: Path, suggestion_id: str) -> None:
    """The user said yes: the corrections behind it have been dealt with, and only new ones count from here."""
    line = {"kind": SETTLED, "id": suggestion_id, "ts": time.time()}
    with (style_dir / FEEDBACK).open("a") as f:
        f.write(json.dumps(line) + "\n")
    offered(style_dir, suggestion_id, 0)


def _since(log: list[dict[str, Any]], suggestion: str) -> list[dict[str, Any]]:
    """The corrections made after this suggestion was last accepted. Others keep theirs."""
    yes = [i for i, e in enumerate(log) if e.get("kind") == SETTLED and str(e.get("id")).startswith(suggestion)]
    at = max(yes, default=-1)
    return [e for e in log[at + 1 :] if e.get("kind") != SETTLED]


def offered(style_dir: Path, suggestion_id: str, evidence: int) -> None:
    """It's been asked about, with this many corrections behind it. No answer isn't a no."""
    now = {**_offered(style_dir), suggestion_id: evidence}
    (style_dir / OFFERED).write_text(json.dumps({k: v for k, v in now.items() if v}, sort_keys=True))


def _offered(style_dir: Path) -> dict[str, int]:
    try:
        return dict(json.loads((style_dir / OFFERED).read_text()))
    except (OSError, ValueError):
        return {}


def dismiss(style_dir: Path, suggestion_id: str) -> None:
    d = _dismissed(style_dir)
    d.add(suggestion_id)
    (style_dir / DISMISSED).write_text(json.dumps(sorted(d)))


def _dismissed(style_dir: Path) -> set[str]:
    p = style_dir / DISMISSED
    try:
        return set(json.loads(p.read_text())) if p.exists() else set()
    except ValueError:
        return set()


def _num(x: Any) -> bool:
    return isinstance(x, int | float) and not isinstance(x, bool)


def _deliverables(entries: list[dict[str, Any]], up: bool) -> int:
    """Corrections count once per deliverable: resizing five cards in one request is one correction."""
    keys = {(e.get("deliverable"), e.get("ts")) for e in entries if (float(e["new"]) > float(e["old"])) == up}
    return len(keys)


def _runs(entries: list[dict[str, Any]], value: str) -> int:
    return len({(e.get("deliverable"), e.get("ts")) for e in entries if str(e["new"]) == value})
