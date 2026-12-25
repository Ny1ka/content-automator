"""Drift (M6.5, §7 "Drift safety"): did the user edit a built timeline by hand before polishing it?

`detect(tl, ir, map)` compares what's on the Resolve timeline with what version v{n} placed there.
- **Video items** are matched by their customData marker (ADR 0003). An item with no marker of ours was
  added by hand.
- **Audio items on A2/A3** are matched by the v{n} map's record ranges. A1 follows V1.

**Trivial drift** is a trimmed, moved or deleted caption, insert, sound or music bed. `reconcile` reads it
back into a new IR version, so the polish lands on top of the user's edits. Anything else is non-trivial:
- a hand-added item;
- footage (V1/V2) changed;
- an item split in two.

Then the polish goes to a fresh timeline, and the hand-edited one is kept as it is. Their work is never
overwritten.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any

from edit_ir import Caption, EditIR, Item, MediaInsert, Music, Range, Sfx

TRIVIAL_TRACKS = {"V3", "V4", "A2", "A3"}


@dataclass(frozen=True)
class Change:
    kind: str  # moved | trimmed | deleted | added | split | changed
    track: str
    id: str | None  # None for an item we didn't place
    old: tuple[int, int] | None = None
    new: tuple[int, int] | None = None
    source_shift: int = 0  # how far the item's source start moved (a head trim)

    def sentence(self) -> str:
        what = self.id or f"an item on {self.track}"
        return {
            "moved": f"{what} was moved",
            "trimmed": f"{what} was trimmed",
            "deleted": f"{what} was deleted",
            "added": f"an item was added on {self.track}",
            "split": f"{what} was cut in two",
            "changed": f"{what} was changed",
        }[self.kind]


@dataclass
class Drift:
    changes: list[Change] = field(default_factory=lambda: list[Change]())

    @property
    def none(self) -> bool:
        return not self.changes

    @property
    def trivial(self) -> bool:
        return bool(self.changes) and all(
            c.track in TRIVIAL_TRACKS and c.kind in ("moved", "trimmed", "deleted") and c.id for c in self.changes
        )

    def summary(self) -> str:
        if self.none:
            return "No hand edits."
        lines = [c.sentence() for c in self.changes[:4]]
        more = len(self.changes) - len(lines)
        return "; ".join(lines) + (f"; and {more} more" if more > 0 else "") + "."

    def to_json(self) -> dict[str, Any]:
        return {
            "none": self.none,
            "trivial": self.trivial,
            "summary": self.summary(),
            "changes": [vars(c) for c in self.changes],
        }


def _observed(
    tl: Any,
) -> tuple[dict[tuple[str, str], list[tuple[int, int, int]]], list[tuple[str, int, int]], dict[int, list[Any]]]:
    """((ir id, track) → [(start, end, source start)], unmarked video items, audio items by track)."""
    marked: dict[tuple[str, str], list[tuple[int, int, int]]] = defaultdict(list)
    unmarked: list[tuple[str, int, int]] = []
    for t in range(1, tl.track_count("video") + 1):
        for it in tl.items("video", t):
            ids = {cd.split("|")[0] for cd in it.custom_data() if not cd.startswith("slot|")}
            if not ids:
                unmarked.append((f"V{t}", it.start, it.end))
            for i in ids:
                marked[(i, f"V{t}")].append((it.start, it.end, it.source_start))
    audio = {t: list(tl.items("audio", t)) for t in range(1, tl.track_count("audio") + 1)}
    return marked, unmarked, audio


def detect(tl: Any, ir: EditIR, old_map: dict[str, Any]) -> Drift:  # noqa: C901
    entries: list[dict[str, Any]] = list(old_map.get("items", []))
    expected: dict[tuple[str, str], list[tuple[int, int, int | None]]] = defaultdict(list)
    for e in entries:
        if e["track"].startswith("V") and e.get("role") != "zoom":
            src = e.get("source_range")
            expected[(e["ir_id"], e["track"])].append(
                (int(e["record"][0]), int(e["record"][1]), int(src[0]) if src else None)
            )
    marked, unmarked, audio = _observed(tl)
    changes: list[Change] = []
    for key, want in expected.items():
        got = sorted(marked.get(key, []))
        want = sorted(want)
        i, track = key
        if [(a, b) for a, b, _ in got] == [(a, b) for a, b, _ in want]:
            continue
        if not got:
            changes.append(Change("deleted", track, i, (want[0][0], want[-1][1])))
        elif len(got) != len(want):
            changes.append(Change("split" if len(got) > len(want) else "changed", track, i))
        elif len(want) == 1:
            (a0, b0, s0), (a1, b1, s1) = want[0], got[0]
            kind = "moved" if (b1 - a1) == (b0 - a0) and (s0 is None or s1 == s0) else "trimmed"
            changes.append(Change(kind, track, i, (a0, b0), (a1, b1), (s1 - s0) if s0 is not None else 0))
        else:
            changes.append(Change("changed", track, i))
    for key in marked:
        if key not in expected:
            changes.append(Change("added", key[1], key[0]))
    changes += [Change("added", t, None, None, (a, b)) for t, a, b in unmarked]
    for track in (2, 3):  # sounds and music: by the map's ranges
        want_ranges = {
            (int(e["record"][0]), int(e["record"][1])): e["ir_id"] for e in entries if e["track"] == f"A{track}"
        }
        seen = [(it.start, it.end, it.source_start) for it in audio.get(track, [])]
        got_ranges = {(a, b) for a, b, _ in seen}
        missing = {r: i for r, i in want_ranges.items() if r not in got_ranges}
        extra = [(a, b, s) for a, b, s in seen if (a, b) not in want_ranges]
        for r, i in missing.items():  # pair a missing range with an extra one: a move or a trim
            hit = next((x for x in extra if x[1] - x[0] == r[1] - r[0]), None) or (extra[0] if extra else None)
            if hit is None:
                changes.append(Change("deleted", f"A{track}", i, r))
                continue
            extra.remove(hit)
            kind = "moved" if hit[1] - hit[0] == r[1] - r[0] else "trimmed"
            changes.append(Change(kind, f"A{track}", i, r, (hit[0], hit[1])))
        changes += [Change("added", f"A{track}", None, None, (a, b)) for a, b, _ in extra]
    return Drift(changes)


def reconcile(ir: EditIR, drift: Drift, *, version: int, timeline_name: str) -> EditIR:
    """`ir` with the user's trivial hand edits read back, as `version`. Its timeline name stays the
    hand-edited Resolve timeline's, so the next patch duplicates that one."""
    if not drift.trivial:
        raise ValueError("only trivial drift can be read back")
    from polish.edit import rebuild, shift

    items: list[Item] = []
    by_id = {c.id: c for c in drift.changes}
    for it in ir.items:
        c = by_id.get(it.id)
        if c is None:
            items.append(it)
            continue
        if c.kind == "deleted" or c.new is None:
            continue
        a, b = c.new
        if isinstance(it, Caption):
            if c.kind == "moved":
                items.append(shift(it, a - it.record.start))
            else:
                words = [rebuild(w, end=min(w.end, b)) for w in it.words if a <= w.start < b]
                if words:
                    items.append(
                        rebuild(
                            it, record=Range(start=a, duration=b - a), words=words, text=" ".join(w.text for w in words)
                        )
                    )
        elif isinstance(it, MediaInsert | Music):
            head = max(0, a - it.record.start) if c.kind == "trimmed" else 0
            items.append(rebuild(it, record=Range(start=a, duration=b - a), source_in=it.source_in + head))
        elif isinstance(it, Sfx):
            items.append(rebuild(it, record=Range(start=a, duration=b - a)))
        else:
            items.append(rebuild(it, record=Range(start=a, duration=b - a)))
    return rebuild(ir, version=version, items=sorted(items, key=lambda i: (i.record.start, i.id)),
                   timeline=rebuild(ir.timeline, name=timeline_name))  # fmt: skip


def observed_map(tl: Any, ir: EditIR, old_map: dict[str, Any], drift: Drift) -> dict[str, Any]:
    """v{n}'s map with the read-back changes applied, for patching on top of the hand-edited timeline."""
    by_id = {c.id: c for c in drift.changes}
    out: list[dict[str, Any]] = []
    for e in old_map.get("items", []):
        c = by_id.get(e["ir_id"])
        if c is None:
            out.append(e)
        elif c.kind != "deleted" and c.new is not None:
            out.append({**e, "record": list(c.new)})
    return {"timeline": tl.name, "ir_version": ir.version, "items": out}
