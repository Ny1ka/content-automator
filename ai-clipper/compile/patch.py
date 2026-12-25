"""Polish → Resolve: a new version as a patch on a duplicate of the previous timeline (§6.1, §7.8, ADR 0033).

`plan_patch(old, new)` says which timeline items go (old ids) and which come (new ids). A zoom or a colour
effect isn't a timeline item: it lives on the V1/V2 pieces, so the clips it touches are re-placed. Then
`patch_resolve` duplicates `<name>_v{n}` to `<name>_v{n+1}`, deletes the old items (found by their
customData marker, ADR 0003; audio by the v{n} map), and compiles only the new ones into the duplicate.
When most of the edit changed (a ripple near the start), a fresh compile is quicker and cleaner.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from edit_ir import Clip, EditIR, Effect, Item, Span, Zoom, diff
from resolve_api import Project, TimelineItem

from .resolve import CardEncoder, ResolveBuildResult, compile_resolve, encode_card

REBUILD_OVER = 0.6  # share of placeable items that changed above which a fresh compile is used


@dataclass
class PatchResult:
    timeline: str
    mode: str  # patch | rebuild
    deleted: int
    placed: int
    seconds: float
    warnings: list[str] = field(default_factory=lambda: list[str]())
    reason: str = ""
    map_path: Path | None = None

    def to_json(self) -> dict[str, Any]:
        return {
            "timeline": self.timeline,
            "mode": self.mode,
            "deleted": self.deleted,
            "placed": self.placed,
            "seconds": round(self.seconds, 2),
            "warnings": self.warnings,
            "reason": self.reason,
        }


def _overlay(it: Item) -> bool:
    return isinstance(it, Zoom) or (isinstance(it, Effect) and it.target in ("V1", "V2"))


def plan_patch(old: EditIR, new: EditIR) -> tuple[set[str], set[str]]:
    """(ids whose items leave the old timeline, ids to place from the new IR)."""
    d = diff(old, new)
    a = {i.id: i for i in old.items}
    b = {i.id: i for i in new.items}
    gone = set(d.removed) | set(d.changed)
    come = set(d.added) | set(d.changed)
    spans: list[Span] = []
    for i in gone | come:  # overlays touched: their clips re-place
        for it in (a.get(i), b.get(i)):
            if it is not None and _overlay(it):
                spans.append(it.record.span)
    for it in old.items:
        if isinstance(it, Clip) and any(it.record.span.overlaps(s) for s in spans):
            gone.add(it.id)
    for it in new.items:
        if isinstance(it, Clip) and any(it.record.span.overlaps(s) for s in spans):
            come.add(it.id)
    gone = {i for i in gone if i in a and not _overlay(a[i]) and a[i].kind != "graphic"}
    come = {i for i in come if i in b and not _overlay(b[i]) and b[i].kind != "graphic"}
    return gone, come


def patch_resolve(
    project: Project,
    old: EditIR,
    new: EditIR,
    *,
    work_dir: Path,
    old_map: dict[str, Any] | None = None,
    map_path: Path | None = None,
    encoder: CardEncoder = encode_card,
    rebuild_over: float = REBUILD_OVER,
) -> PatchResult:
    t0 = time.perf_counter()
    gone, come = plan_patch(old, new)
    placeable = [i for i in new.items if not _overlay(i) and i.kind != "graphic"]
    base = project.timeline(old.timeline.name)
    reason = ""
    if base is None:
        reason = f"{old.timeline.name} isn't in the project"
    elif placeable and len(come) / len(placeable) > rebuild_over:
        reason = f"{len(come)} of {len(placeable)} items changed"
    if reason:
        res = compile_resolve(new, project, work_dir=work_dir, replace=True, map_path=map_path, encoder=encoder)
        return PatchResult(new.timeline.name, "rebuild", 0, res.items, time.perf_counter() - t0, res.warnings,
                           reason, map_path)  # fmt: skip
    assert base is not None
    stale = project.timeline(new.timeline.name)
    if stale is not None:  # a half-made v{n+1} from an attempt that failed
        project.media_pool.delete_timelines([stale])
    dup = base.duplicate(new.timeline.name)
    doomed = _find(dup, gone, old_map or {})
    if doomed:
        dup.delete_items(doomed)
    for i in gone:  # a filled or removed slot takes its "Fill this slot" marker with it
        it = next((x for x in old.items if x.id == i), None)
        if it is not None and getattr(it, "slot", False):
            dup.delete_marker(f"slot|{i}")
    res: ResolveBuildResult = compile_resolve(new, project, work_dir=work_dir, encoder=encoder, into=dup, only=come)
    if map_path is not None:
        d = diff(old, new)
        stale = gone | set(d.removed) | set(d.changed)  # a changed zoom's pieces were all re-placed
        kept = [e for e in (old_map or {}).get("items", []) if e["ir_id"] not in stale]
        entries = kept + [m.to_json() for m in res.map]
        map_path.parent.mkdir(parents=True, exist_ok=True)
        map_path.write_text(
            json.dumps({"timeline": new.timeline.name, "ir_version": new.version, "items": entries}, indent=1)
        )
    warnings = [w for w in res.warnings if not w.startswith("loudness:")]
    return PatchResult(new.timeline.name, "patch", len(doomed), res.items, time.perf_counter() - t0, warnings,
                       f"{len(gone)} items out, {len(come)} in", map_path)  # fmt: skip


def _find(tl: Any, gone: set[str], old_map: dict[str, Any]) -> list[TimelineItem]:
    """Timeline items of the ids in `gone`: video by marker; their linked A1 audio and A2/A3 by the map."""
    out: list[TimelineItem] = []
    v1_ranges: set[tuple[int, int]] = set()
    for track in range(1, tl.track_count("video") + 1):
        for it in tl.items("video", track):
            ids = {cd.split("|")[0] for cd in it.custom_data()}
            if ids & gone:
                out.append(it)
                if track == 1:  # only V1 is placed with its audio (A1)
                    v1_ranges.add((it.start, it.end))
    audio_ranges: dict[int, set[tuple[int, int]]] = {1: v1_ranges, 2: set(), 3: set()}
    for e in old_map.get("items", []):
        if e["ir_id"] in gone and e["track"] in ("A2", "A3"):
            audio_ranges[int(e["track"][1])].add((int(e["record"][0]), int(e["record"][1])))
    for track, ranges in audio_ranges.items():
        if not ranges or track > tl.track_count("audio"):
            continue
        out += [it for it in tl.items("audio", track) if (it.start, it.end) in ranges]
    return out
