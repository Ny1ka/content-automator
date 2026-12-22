"""Polish → Resolve patch on a duplicated timeline (M6.3), on the fake Resolve; version history and revert."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from compile.patch import patch_resolve, plan_patch
from compile.resolve import compile_resolve
from edit_ir import Caption, Clip, EditIR, Span, VersionStore, Zoom
from polish.ops import Op, Remove, SetEffect, SetParam, Trim, apply_ops
from resolve_api import SPIKE_PREFIX, Project, Timeline
from tests.test_compile_resolve import _fake_project, _run, _stub_encoder  # pyright: ignore[reportPrivateUsage]
from tests.test_passes import make_index
from tests.test_passes import synth_vod as synth_vod  # pyright: ignore[reportUnusedImport]  # fixture


def _built(tmp_path: Path, synth_vod: Path) -> tuple[EditIR, Project, dict[str, object]]:
    ir = _run(make_index(tmp_path, synth_vod))
    _, app = _fake_project()
    project = app.open_project(f"{SPIKE_PREFIX}-unit")
    mp = tmp_path / "v1.map.json"
    compile_resolve(ir, project, work_dir=tmp_path / "w", map_path=mp, encoder=_stub_encoder)
    return ir, project, json.loads(mp.read_text())


def _layout(tl: Timeline) -> list[tuple[str, int, int, tuple[str, ...]]]:
    out: list[tuple[str, int, int, tuple[str, ...]]] = []
    for kind, n in (("video", 5), ("audio", 3)):
        for t in range(1, n + 1):
            out += [(f"{kind}{t}", i.start, i.end, tuple(i.custom_data())) for i in tl.items(kind, t)]  # type: ignore[arg-type]
    return sorted(out)


def _check_v1(tl: Timeline, duration: int) -> None:
    v1 = sorted((i.start, i.end) for i in tl.items("video", 1))
    assert v1[0][0] == 0 and v1[-1][1] == duration
    assert all(a[1] == b[0] for a, b in zip(v1, v1[1:], strict=False)), v1
    a1 = sorted((i.start, i.end) for i in tl.items("audio", 1))
    assert a1 == v1  # the linked audio follows its pieces


def _patch(tmp_path: Path, ir: EditIR, project: Project, m: dict[str, object], span: Span, ops: list[Op]):  # type: ignore[no-untyped-def]
    new = apply_ops(ir, span, ops).ir
    res = patch_resolve(project, ir, new, work_dir=tmp_path / "w", old_map=m, map_path=tmp_path / "v2.map.json",
                        encoder=_stub_encoder)  # fmt: skip
    tl = project.timeline(new.timeline.name)
    assert tl is not None
    return new, res, tl


def test_patch_removes_a_zoom_and_leaves_v1_alone(tmp_path: Path, synth_vod: Path) -> None:
    ir, project, m = _built(tmp_path, synth_vod)
    v1_tl = project.timeline(ir.timeline.name)
    assert v1_tl is not None
    before = _layout(v1_tl)
    z = next(i for i in ir.items if isinstance(i, Zoom))
    new, res, tl = _patch(tmp_path, ir, project, m, z.record.span, [Remove(item=z.id)])
    assert res.mode == "patch" and res.placed < len(new.items)
    assert _layout(v1_tl) == before  # the previous version is kept as it was
    marks = {cd for it in tl.items("video", 1) for cd in it.custom_data()}
    assert not any(z.id in cd for cd in marks)
    _check_v1(tl, new.duration)
    mp = json.loads((tmp_path / "v2.map.json").read_text())
    placeable = {i.id for i in new.items if i.kind not in ("effect", "graphic")}
    assert {e["ir_id"] for e in mp["items"]} == placeable  # unchanged zooms keep their entries; z is gone


def test_patch_recolours_captions_only_in_range(tmp_path: Path, synth_vod: Path) -> None:
    ir, project, m = _built(tmp_path, synth_vod)
    caps = [i for i in ir.items if isinstance(i, Caption)]
    c = caps[1]
    new, res, tl = _patch(tmp_path, ir, project, m, c.record.span, [SetParam(item=c.id, key="fill", value="#FFD400")])
    gone, come = plan_patch(ir, new)
    assert gone == {c.id} and come == {c.id}
    assert res.deleted == 1 and res.placed == 1
    assert len(tl.items("video", 4)) == len(caps)


def test_patch_bw_range_replaces_the_pieces_it_covers(tmp_path: Path, synth_vod: Path) -> None:
    ir, project, m = _built(tmp_path, synth_vod)
    new, res, tl = _patch(tmp_path, ir, project, m, Span(30, 90), [SetEffect(start=30, end=90, effect="bw")])
    assert res.mode == "patch"
    _check_v1(tl, new.duration)
    grey = [(i.start, i.end) for i in tl.items("video", 1) if i.raw.props.get("_cdl", {}).get("Saturation") == "0"]
    assert grey and grey[0][0] == 30 and grey[-1][1] == 90


def test_patch_ripple_trim_keeps_the_timeline_whole(tmp_path: Path, synth_vod: Path) -> None:
    ir, project, m = _built(tmp_path, synth_vod)
    v1 = [i for i in ir.items if isinstance(i, Clip) and i.track == "V1"]
    a = v1[-1].record.start + 10
    new, _, tl = _patch(tmp_path, ir, project, m, Span(a, a + 30), [Trim(start=a, end=a + 30)])
    assert new.duration == ir.duration - 30
    _check_v1(tl, new.duration)
    assert len(tl.items("video", 4)) == sum(1 for i in new.items if isinstance(i, Caption))


def test_mostly_changed_edits_rebuild(tmp_path: Path, synth_vod: Path) -> None:
    ir, project, m = _built(tmp_path, synth_vod)
    new = apply_ops(ir, Span(0, 20), [Trim(start=2, end=20)]).ir
    res = patch_resolve(project, ir, new, work_dir=tmp_path / "w", old_map=m, encoder=_stub_encoder, rebuild_over=0.1)
    assert res.mode == "rebuild"
    tl = project.timeline(new.timeline.name)
    assert tl is not None
    _check_v1(tl, new.duration)


def test_history_revert_and_branching(tmp_path: Path, synth_vod: Path) -> None:
    ir = _run(make_index(tmp_path, synth_vod))
    store = VersionStore(tmp_path / "edits")
    store.save(ir, {"request": "build", "preset": "shorts_9x16"})
    z = next(i for i in ir.items if isinstance(i, Zoom))
    v2 = apply_ops(ir, z.record.span, [Remove(item=z.id)]).ir
    store.save(v2, {"request": "no zoom here", "note": "Removed a zoom", "base": 1})
    store.set_current(ir.job, ir.deliverable, 1)
    assert store.current(ir.job, ir.deliverable) == 1
    nxt = store.next_version(ir.job, ir.deliverable)
    v3 = apply_ops(ir, z.record.span, [SetParam(item=z.id, key="scale", value=1.5)], version=nxt).ir
    assert v3.version == 3 and v3.timeline.name.endswith("_v3")
    store.save(v3, {"request": "more zoom", "note": "Zoom 1.5×", "base": 1})
    store.set_current(ir.job, ir.deliverable, 3)
    hist = store.history(ir.job, ir.deliverable)
    assert [h["version"] for h in hist] == [3, 2, 1]
    assert hist[0]["current"] and hist[2]["note"] == "Built with shorts_9x16"
    assert store.versions(ir.job, ir.deliverable) == [1, 2, 3]  # revert never deletes
    with pytest.raises(KeyError):
        store.set_current(ir.job, ir.deliverable, 9)


@pytest.mark.resolve
def test_patch_on_real_resolve_renders_the_change(tmp_path: Path, synth_vod: Path) -> None:
    """Real Resolve: v2 is a patched duplicate (v1 untouched, linked audio follows), and the render of v2 is
    grey only inside the polished range (asserted in pixels, ADR 0004)."""
    import subprocess
    import time

    import numpy as np

    from resolve_api import ResolveApp, try_connect

    raw = try_connect()
    if raw is None:
        pytest.skip("Resolve is not running")
    ir = _run(make_index(tmp_path, synth_vod))
    stamp = time.strftime("%H%M%S")
    ir = ir.model_copy(update={"timeline": ir.timeline.model_copy(update={"name": f"pp_{stamp}_v1"})})
    app = ResolveApp(raw)
    project = app.open_project(f"{SPIKE_PREFIX}-polish-patch", allow=lambda n: n.startswith(SPIKE_PREFIX))
    mp = tmp_path / "v1.map.json"
    compile_resolve(ir, project, work_dir=tmp_path / "w", map_path=mp)
    v1_tl = project.timeline(ir.timeline.name)
    assert v1_tl is not None
    before = _layout(v1_tl)
    z = next(i for i in ir.items if isinstance(i, Zoom))
    a, b = 60, 120
    new = apply_ops(ir, Span(a, b), [SetEffect(start=a, end=b, effect="bw")]).ir
    new = apply_ops(new, z.record.span, [Remove(item=z.id)]).ir if not z.record.span.overlaps(Span(a, b)) else new
    res = patch_resolve(project, ir, new, work_dir=tmp_path / "w", old_map=json.loads(mp.read_text()),
                        map_path=tmp_path / "v2.map.json")  # fmt: skip
    app.save_project()
    assert res.mode == "patch", res.reason
    print("patch", json.dumps(res.to_json()))
    tl = project.timeline(new.timeline.name)
    assert tl is not None
    assert _layout(v1_tl) == before
    _check_v1(tl, new.duration)
    from compile.resolve import render_timeline

    out = render_timeline(project, tl, tmp_path / "r" / "v2.mp4", fps=new.timeline.fps,
                          width=new.timeline.width, height=new.timeline.height)  # fmt: skip

    def spread(t: float) -> float:
        rawpx = subprocess.run(
            ["ffmpeg", "-v", "error", "-ss", str(t), "-i", str(out), "-frames:v", "1", "-f", "rawvideo",
             "-pix_fmt", "rgb24", "-"],
            capture_output=True, check=True,
        ).stdout  # fmt: skip
        px = np.frombuffer(rawpx, np.uint8).reshape(-1, 3).astype(int)  # pyright: ignore[reportUnknownMemberType]
        return float(np.mean(px.max(axis=1) - px.min(axis=1)))

    assert spread(1.5) < 6  # inside [1 s, 2 s)
    assert spread(3.2) > 20
