"""Drift before a polish patch (M6.5): hand edits are read back when trivial, never overwritten otherwise."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from compile.drift import detect, reconcile
from compile.resolve import compile_resolve
from edit_ir import Caption, EditIR, Sfx, Span, VersionStore, Zoom
from engine.polish import PolishService, Selection
from engine.polish_api import apply_in_resolve
from resolve_api import SPIKE_PREFIX, Project
from tests.test_compile_resolve import _fake_project, _run, _stub_encoder  # pyright: ignore[reportPrivateUsage]
from tests.test_passes import make_index
from tests.test_passes import synth_vod as synth_vod  # pyright: ignore[reportUnusedImport]  # fixture


def _built(tmp_path: Path, synth_vod: Path) -> tuple[EditIR, Project, PolishService, dict[str, Any]]:
    ir = _run(make_index(tmp_path, synth_vod))
    store = VersionStore(tmp_path / "edits")
    path = store.save(ir, {"request": "build"})
    _, app = _fake_project()
    project = app.open_project(f"{SPIKE_PREFIX}-unit")
    mp = path.with_name("v1.map.json")
    compile_resolve(ir, project, work_dir=tmp_path / "w", map_path=mp, encoder=_stub_encoder)
    return ir, project, PolishService(tmp_path / "edits"), json.loads(mp.read_text())


def _raw_items(project: Project, name: str, kind: str, track: int) -> list[Any]:
    tl = project.timeline(name)
    assert tl is not None
    return [i.raw for i in tl.items(kind, track)]  # type: ignore[arg-type]


def test_untouched_timeline_has_no_drift(tmp_path: Path, synth_vod: Path) -> None:
    ir, project, _, m = _built(tmp_path, synth_vod)
    tl = project.timeline(ir.timeline.name)
    assert tl is not None
    assert detect(tl, ir, m).none


def test_moved_caption_and_deleted_sound_are_read_back(tmp_path: Path, synth_vod: Path) -> None:
    ir, project, _, m = _built(tmp_path, synth_vod)
    caps = sorted((c for c in ir.items if isinstance(c, Caption)), key=lambda c: c.record.start)
    k = len(caps) - 1  # the last caption has room after it
    card = sorted(_raw_items(project, ir.timeline.name, "video", 4), key=lambda r: r.start)[k]
    card.start += 4
    card.end += 4
    tl = project.timeline(ir.timeline.name)
    assert tl is not None
    sfx_raw = _raw_items(project, ir.timeline.name, "audio", 2)[0]
    tl.delete_items([next(i for i in tl.items("audio", 2) if i.raw is sfx_raw)])
    drift = detect(tl, ir, m)
    assert drift.trivial, drift.to_json()
    kinds = sorted(c.kind for c in drift.changes)
    assert kinds == ["deleted", "moved"]
    rec = reconcile(ir, drift, version=2, timeline_name=ir.timeline.name)
    moved = rec.by_id(caps[k].id)
    assert isinstance(moved, Caption) and moved.record.start == caps[k].record.start + 4
    assert moved.words[0].start == caps[k].words[0].start + 4
    assert sum(isinstance(i, Sfx) for i in rec.items) == sum(isinstance(i, Sfx) for i in ir.items) - 1


def test_hand_added_item_or_footage_change_is_not_trivial(tmp_path: Path, synth_vod: Path) -> None:
    ir, project, _, m = _built(tmp_path, synth_vod)
    v1 = _raw_items(project, ir.timeline.name, "video", 1)
    v1[0].end -= 5
    tl = project.timeline(ir.timeline.name)
    assert tl is not None
    drift = detect(tl, ir, m)
    assert not drift.none and not drift.trivial
    assert "trimmed" in drift.summary() or "changed" in drift.summary()


def _plan(svc: PolishService, ir: EditIR, text: str, span: Span) -> Any:
    out = svc.request(Selection(ir.job, ir.deliverable, 1, span), text)
    assert out["kind"] == "plan", out
    return svc.take(out["plan_id"])


def test_apply_reads_back_trivial_edits_then_patches(tmp_path: Path, synth_vod: Path) -> None:
    ir, project, svc, _ = _built(tmp_path, synth_vod)
    z = next(i for i in ir.items if isinstance(i, Zoom))
    pending = _plan(svc, ir, "no zoom here", z.record.span)
    card = _raw_items(project, ir.timeline.name, "video", 4)[-1]
    card.start += 4
    card.end += 4
    out = apply_in_resolve(svc, pending, tmp_path / "w", project=project)
    assert out is not None and out["reconciled"] == 2 and out["version"] == 3
    assert out["resolve"]["mode"] == "patch"
    hist = svc.store.history(ir.job, ir.deliverable)
    assert hist[1]["note"].startswith("Read back your edits in Resolve")
    v3 = svc.store.load(ir.job, ir.deliverable, 3)
    caps = sorted((c for c in ir.items if isinstance(c, Caption)), key=lambda c: c.record.start)
    assert v3.by_id(caps[-1].id).record.start == caps[-1].record.start + 4  # the hand move survived
    assert not any(i.id == z.id for i in v3.items)  # and so did the polish


def test_apply_after_footage_edits_goes_to_a_fresh_timeline(tmp_path: Path, synth_vod: Path) -> None:
    ir, project, svc, _ = _built(tmp_path, synth_vod)
    z = next(i for i in ir.items if isinstance(i, Zoom))
    pending = _plan(svc, ir, "no zoom here", z.record.span)
    v1 = _raw_items(project, ir.timeline.name, "video", 1)
    v1[-1].end -= 5
    before = [(i.start, i.end) for i in v1]
    out = apply_in_resolve(svc, pending, tmp_path / "w", project=project)
    assert out is not None and out["resolve"]["mode"] == "fresh" and "by hand" in out["warning"]
    assert [(i.start, i.end) for i in _raw_items(project, ir.timeline.name, "video", 1)] == before  # kept
    assert project.timeline(out["timeline"]) is not None
