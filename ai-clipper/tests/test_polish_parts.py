"""One plan for several parts of an edit (Chat UI milestone 3), and plans that outlive the engine."""

from __future__ import annotations

import importlib
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from edit_ir import Caption, EditIR, VersionStore, Zoom
from engine.polish import PolishService
from engine.polish_api import apply_handler, request
from engine.settings import Settings
from eval.polish_fixture import f
from eval.polish_fixture import ir as fixture_ir


@pytest.fixture
def ir() -> EditIR:
    return fixture_ir()


@pytest.fixture
def svc(tmp_path: Path, ir: EditIR) -> PolishService:
    VersionStore(tmp_path / "edits").save(ir, {"request": "build", "preset": "shorts_9x16"})
    return PolishService(tmp_path / "edits", library_dir=tmp_path / "lib")


def ask(svc: PolishService, ir: EditIR, *parts: dict[str, Any]) -> dict[str, Any]:
    return request(svc, {"job": ir.job, "deliverable": ir.deliverable, "parts": list(parts)})


def sizes(ir: EditIR) -> list[tuple[int, float]]:
    return [(c.record.start, c.style.size_px) for c in ir.items if isinstance(c, Caption)]


def test_each_part_changes_only_its_own_range(svc: PolishService, ir: EditIR) -> None:
    out = ask(svc, ir, {"in_s": 0, "out_s": 5, "text": "bigger captions"},
              {"in_s": 14.5, "out_s": 17, "text": "no zoom"})  # fmt: skip
    assert out["kind"] == "plan" and [c["label"] for c in out["changes"]] == ["Bigger captions", "Remove the zoom"]
    _, new, _ = svc.save(svc.take(out["plan_id"]))
    usual = sizes(ir)[0][1]
    assert {start < f(5) for start, _ in sizes(new)} == {True, False}
    assert all((size > usual) == (start < f(5)) for start, size in sizes(new))  # one that crosses 0:05 is split
    gone = {i.id for i in ir.items} - {i.id for i in new.items}
    assert all(isinstance(ir.by_id(g), Zoom) and f(14.5) <= ir.by_id(g).record.start < f(17) for g in gone) and gone


def test_a_cut_does_not_move_the_part_before_or_after_it(svc: PolishService, ir: EditIR) -> None:
    """In either order the words are said, the cut at 0:02 leaves "0:14 to 0:17" where the user saw it."""
    for flip in (False, True):
        parts = [{"in_s": 2.0, "out_s": 3.0, "text": "cut this"}, {"in_s": 14.5, "out_s": 17, "text": "no zoom"}]
        out = ask(svc, ir, *(parts[::-1] if flip else parts))
        assert out["kind"] == "plan" and out["ripple"] == -f(1.0)
        new = svc.take(out["plan_id"]).plan.applied.ir
        assert new.duration == ir.duration - f(1.0)
        left = [z.record.start for z in new.items if isinstance(z, Zoom)]
        assert not [z for z in left if f(13.5) <= z < f(16)]
        assert [c["kind"] for c in out["changes"]] == (["zoom", "cut"] if flip else ["cut", "zoom"])


def test_a_part_that_ends_inside_a_cut_ends_where_the_cut_is(svc: PolishService, ir: EditIR) -> None:
    """Captions from after 0:06 are pulled in to 0:05 by the cut. They weren't asked about."""
    out = ask(svc, ir, {"in_s": 0, "out_s": 5.5, "text": "bigger captions"},
              {"in_s": 5.0, "out_s": 6.0, "text": "cut this"})  # fmt: skip
    new = svc.take(out["plan_id"]).plan.applied.ir
    usual = max(s for _, s in sizes(ir))
    assert [start for start, size in sizes(new) if size > usual and start >= f(5)] == []
    assert [start for start, size in sizes(new) if size > usual]


def test_overlapping_parts_with_a_cut_still_make_a_valid_edit(svc: PolishService, ir: EditIR) -> None:
    out = ask(svc, ir, {"text": "bigger captions"}, {"in_s": 2.0, "out_s": 3.0, "text": "cut this"})
    assert out["kind"] == "plan"
    new = svc.take(out["plan_id"]).plan.applied.ir
    assert min(s for _, s in sizes(new)) > max(s for _, s in sizes(ir))


def test_what_cannot_be_done_is_said_and_the_rest_is_planned(svc: PolishService, ir: EditIR) -> None:
    out = ask(svc, ir, {"in_s": 0, "out_s": 5, "text": "bigger captions"},
              {"in_s": 6.2, "out_s": 6.4, "text": "no zoom"})  # fmt: skip
    assert out["kind"] == "plan" and [s["ask"] for s in out["skipped"]] == ["no zoom"] and out["skipped"][0]["why"]


def test_an_answer_settles_the_question(svc: PolishService, ir: EditIR) -> None:
    part = {"in_s": 14.5, "out_s": 17, "text": "make it bigger"}
    out = ask(svc, ir, part)
    assert out["kind"] == "ask" and out["fill"] == "target" and len(out["fills"]) == len(out["labels"])
    again = ask(svc, ir, {**part, "answers": {out["fill"]: "captions"}})
    assert again["kind"] == "plan" and again["changes"][0]["label"] == "Bigger captions"


def test_a_plan_outlives_the_engine_and_does_what_it_showed(tmp_path: Path, svc: PolishService, ir: EditIR) -> None:
    out = ask(svc, ir, {"in_s": 14.5, "out_s": 17, "text": "no zoom"})
    shown = svc.take(out["plan_id"]).plan.applied.ir
    later = PolishService(tmp_path / "edits")
    assert later.planned(out["plan_id"])
    _, new, _ = later.save(later.take(out["plan_id"]))
    assert new == shown and not later.planned(out["plan_id"])
    assert later.made(ir.job, ir.deliverable, out["plan_id"]) == new.version


def test_plan_ids_cannot_reach_other_files(svc: PolishService, ir: EditIR) -> None:
    for bad in ("../v1", "*", "", "v1.ir"):
        assert not svc.planned(bad)
        svc.discard(bad)
    assert svc.store.versions(ir.job, ir.deliverable) == [1]


def test_a_run_that_was_cut_short_does_not_make_a_second_version(
    tmp_path: Path, svc: PolishService, ir: EditIR, monkeypatch: Any
) -> None:
    """Saved, then stopped before the render; and Resolve failing after the save: one version either way."""
    rendered: list[Path] = []

    def render(new: EditIR, video: Path, *, work_dir: Path) -> Any:
        del new, work_dir
        rendered.append(video)
        return SimpleNamespace(out=video, render_s=0.1)

    monkeypatch.setattr(importlib.import_module("compile.ffmpeg"), "compile_ffmpeg", render)
    settings = Settings(tmp_path)
    settings.patch({"folders": {"renders": str(tmp_path / "renders")}})
    run = apply_handler(svc, settings)

    def quiet(stage: str, frac: float, eta_s: float | None = None) -> None:
        del stage, frac, eta_s

    def job(plan_id: str) -> Any:
        params = {"plan_id": plan_id, "job": ir.job, "deliverable": ir.deliverable}
        return SimpleNamespace(job=SimpleNamespace(params=params), progress=quiet, check_cancelled=quiet)

    monkeypatch.setattr(importlib.import_module("resolve_api.connect"), "running", lambda: False)
    first = ask(svc, ir, {"in_s": 14.5, "out_s": 17, "text": "no zoom"})["plan_id"]
    svc.save(svc.take(first))
    assert run(job(first))["version"] == 2 and svc.store.versions(ir.job, ir.deliverable) == [1, 2]

    monkeypatch.setattr(importlib.import_module("resolve_api.connect"), "running", lambda: True)

    def fails_late(s: PolishService, pending: Any, work: Path) -> None:
        del work
        s.save(pending)
        raise RuntimeError("Resolve went away")

    monkeypatch.setattr(importlib.import_module("engine.polish_api"), "apply_in_resolve", fails_late)
    second = ask(svc, ir, {"in_s": 0, "out_s": 5, "text": "bigger captions"})["plan_id"]
    out = run(job(second))
    assert out["version"] == 3 and out["resolve_error"] and svc.store.versions(ir.job, ir.deliverable) == [1, 2, 3]
    assert [v.name for v in rendered] == ["short_ranking_v2.mp4", "short_ranking_v3.mp4"]
