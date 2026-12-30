"""The polish service and daemon methods (M6.3–M6.6): selection, plan, apply as a new version, revert,
preset suggestions from repeated corrections."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from edit_ir import Clip, EditIR, VersionStore, Zoom
from engine.polish import PolishService, Selection, lanes
from engine.polish_api import apply_handler, selection
from engine.settings import Settings
from eval.polish_fixture import f
from eval.polish_fixture import ir as fixture_ir
from polish.feedback import dismiss, read, suggestions
from styles import load_pack
from tests.test_compile_resolve import _run  # pyright: ignore[reportPrivateUsage]
from tests.test_passes import HAS_FFMPEG, make_index
from tests.test_passes import synth_vod as synth_vod  # pyright: ignore[reportUnusedImport]  # fixture


def _svc(tmp_path: Path, ir: EditIR, styles: Path | None = None) -> PolishService:
    store = VersionStore(tmp_path / "edits")
    store.save(ir, {"request": "build", "preset": ir.style or "shorts_9x16"})
    return PolishService(tmp_path / "edits", styles_dir=styles, library_dir=tmp_path / "lib")


def _sel(ir: EditIR, a: float, b: float, targets: list[str] | None = None) -> Selection:
    from edit_ir import Span

    return Selection(ir.job, ir.deliverable, ir.version, Span(f(a), f(b)), targets or [])


def test_locate_finds_a_timeline_by_its_name(tmp_path: Path) -> None:
    ir = fixture_ir()
    svc = _svc(tmp_path, ir)
    assert svc.locate("short_ranking_v1") == (ir.job, ir.deliverable, 1)
    assert svc.locate("short_ranking_v9") is None
    assert svc.locate("Timeline 1") is None


def test_describe_gives_chips_lanes_words_versions(tmp_path: Path) -> None:
    ir = fixture_ir()
    svc = _svc(tmp_path, ir)
    d = svc.describe(_sel(ir, 2.0, 4.5))
    assert d["range"]["label"] == "0:02.00–0:04.50"
    assert [ln["name"] for ln in d["lanes"]][:3] == ["Video", "Facecam", "Zoom"]
    assert "what was that" in d["transcript"]
    assert d["versions"][0]["note"] == "Built with commentary" and d["versions"][0]["current"]


def test_request_then_apply_saves_the_next_version_and_logs_feedback(tmp_path: Path, monkeypatch: Any) -> None:
    ir = fixture_ir()
    styles = tmp_path / "styles"
    svc = _svc(tmp_path, ir, styles)
    out = svc.request(_sel(ir, 2.0, 4.5), "no zoom here")
    assert out["kind"] == "plan" and out["version"] == 2 and out["plan_id"]
    _, new, path = svc.save(svc.take(out["plan_id"]))
    assert new.version == 2 and path.name == "v2.ir.json" and new.timeline.name == "short_ranking_v2"
    assert svc.store.current(ir.job, ir.deliverable) == 2
    hist = svc.store.history(ir.job, ir.deliverable)
    assert hist[0]["note"].startswith("Remove zoom_0001") and hist[0]["base"] == 1
    fb = read(styles / "commentary")
    assert fb and fb[0]["op"] == "remove" and fb[0]["kind"] == "zoom"
    with pytest.raises(KeyError, match="expired or was already applied"):
        svc.take(out["plan_id"])


def test_polish_after_revert_branches_without_overwriting(tmp_path: Path) -> None:
    ir = fixture_ir()
    svc = _svc(tmp_path, ir)
    svc.save(svc.take(svc.request(_sel(ir, 2.0, 4.5), "no zoom here")["plan_id"]))
    svc.revert(ir.job, ir.deliverable, 1)
    out = svc.request(_sel(ir, 14.5, 17.0), "less zoom")
    assert out["version"] == 3
    _, new, _ = svc.save(svc.take(out["plan_id"]))
    assert new.version == 3 and any(isinstance(i, Zoom) and i.id == "zoom_0001" for i in new.items)  # built on v1
    assert svc.store.versions(ir.job, ir.deliverable) == [1, 2, 3]


def test_selection_from_resolve_in_out_and_markers(tmp_path: Path) -> None:
    ir = fixture_ir()
    svc = _svc(tmp_path, ir)

    def reader() -> dict[str, Any]:
        return {"state": "ok", "timeline": "short_ranking_v1", "in_out": (f(2.0), f(4.5)),
                "markers": [{"in": f(6.0), "out": f(9.0), "note": "swap the meme"}],
                "slots": [{"in": f(14.8), "out": f(16.4), "note": "Fill: Neymar", "id": "media_0002"}]}  # fmt: skip

    got = selection(svc, {}, reader)
    assert got["state"] == "ok" and got["range"]["in"] == f(2.0)
    assert got["reviews"] == [{"in": f(6.0), "out": f(9.0), "note": "swap the meme"}]
    assert [s["id"] for s in got["slots"]] == ["media_0002"]  # slots are offered apart from review asks

    def other() -> dict[str, Any]:
        return {"state": "ok", "timeline": "Timeline 1", "in_out": None, "markers": []}

    def unset() -> dict[str, Any]:
        return {"state": "ok", "timeline": "short_ranking_v1", "in_out": None, "markers": []}

    assert selection(svc, {}, other)["state"] == "not_ours"
    empty = selection(svc, {}, unset)
    assert empty["state"] == "no_range" and empty["versions"]


@pytest.mark.skipif(not HAS_FFMPEG, reason="needs ffmpeg")
def test_apply_job_renders_with_ffmpeg_when_resolve_is_closed(
    tmp_path: Path, synth_vod: Path, monkeypatch: Any
) -> None:
    import importlib

    # the package exports a function named `connect`, so reach the module itself
    monkeypatch.setattr(importlib.import_module("resolve_api.connect"), "running", lambda: False)
    ir = _run(make_index(tmp_path, synth_vod))
    svc = _svc(tmp_path, ir)
    settings = Settings(tmp_path)
    settings.patch({"folders": {"renders": str(tmp_path / "renders")}})
    v1 = next(c for c in ir.items if isinstance(c, Clip) and c.track == "V1")
    from edit_ir import Span

    sel = Selection(ir.job, ir.deliverable, 1, Span(v1.record.start, v1.record.start + 60))
    out = svc.request(sel, "make this black and white")
    assert out["kind"] == "plan"

    def progress(stage: str, frac: float, eta_s: float | None = None) -> None:
        pass

    ctx = SimpleNamespace(
        job=SimpleNamespace(params={"plan_id": out["plan_id"]}), progress=progress, check_cancelled=lambda: None
    )
    res = apply_handler(svc, settings)(ctx)  # type: ignore[arg-type]
    assert res["version"] == 2 and Path(res["video"]).exists()
    assert res["versions"][0]["current"]


def test_suggestions_after_three_zoom_reductions_never_change_the_preset(tmp_path: Path) -> None:
    import shutil

    from styles.pack import BUILTIN_DIR

    styles = tmp_path / "styles"
    shutil.copytree(BUILTIN_DIR / "shorts_9x16", styles / "shorts_9x16")
    pack, folder = load_pack("shorts_9x16", styles)
    ir = fixture_ir().model_copy(update={"style": "shorts_9x16"})
    svc = _svc(tmp_path, ir, styles)
    for a, b in ((2.0, 4.5), (14.5, 17.0), (2.0, 4.5)):
        cur = svc.store.current(ir.job, ir.deliverable)
        sel = Selection(ir.job, ir.deliverable, cur or 1, _sel(ir, a, b).span)
        out = svc.request(sel, "less zoom")
        assert out["kind"] == "plan", out
        svc.save(svc.take(out["plan_id"]))
    before = sorted((p.name, p.read_bytes()) for p in Path(folder).iterdir() if p.suffix != ".jsonl")
    got = suggestions(Path(folder), pack)
    assert got and got[0].id == "zoom.down" and "Lower default zoom" in got[0].text
    after = sorted((p.name, p.read_bytes()) for p in Path(folder).iterdir() if p.suffix != ".jsonl")
    assert before == after  # a suggestion only proposes: the preset's files are untouched
    dismiss(Path(folder), "zoom.down")
    assert not [s for s in suggestions(Path(folder), pack) if s.id == "zoom.down"]


def test_the_empty_spots_are_those_of_the_version_shown(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import importlib

    from edit_ir import MediaInsert
    from engine.edit import Understanding, restyle_and_render
    from styles.store import PresetStore

    ir = fixture_ir()
    svc = _svc(tmp_path, ir)
    media = next(i for i in ir.items if isinstance(i, MediaInsert))
    empty = media.model_copy(update={"slot": True, "asset": "", "query": "Lisbon"})
    svc.store.save(ir.model_copy(update={"version": 2, "items": [empty if i is media else i for i in ir.items]}), {})

    def render(*_: Any, **__: Any) -> None:
        return None

    def check(*_: Any) -> dict[str, Any]:
        return {"score": 1.0}

    monkeypatch.setattr(importlib.import_module("compile.ffmpeg"), "compile_ffmpeg", render)
    monkeypatch.setattr("styles.check.check_output", check)
    result = SimpleNamespace(
        ir_path=tmp_path / "edits" / ir.job / ir.deliverable / "v1.ir.json", deliverable=ir.deliverable
    )
    settings = Settings(tmp_path)
    store = PresetStore(tmp_path / "styles")
    out = restyle_and_render(svc, result, Understanding(), settings, store, "shorts_9x16")
    assert [s["query"] for s in out["slots"]] == ["Lisbon", "Neymar"]  # one was empty already
    out = restyle_and_render(svc, result, Understanding(style=["no memes"]), settings, store, "shorts_9x16")
    assert out["applied"] == ["no memes"] and out["slots"] == []


def test_lanes_follow_the_track_map_and_hide_empty_ones() -> None:
    ir = fixture_ir()
    names = [ln["name"] for ln in lanes(ir, 0, f(20))]
    assert names == ["Video", "Facecam", "Zoom", "Media", "Captions", "SFX", "Music"]


def test_built_in_preset_feedback_lives_in_the_user_styles_folder(tmp_path: Path) -> None:
    """Corrections on a built-in preset are suggested (read from the user's Styles folder, where they're
    recorded), marked not editable, and a dismissal never writes into the package."""
    from engine import polish_api
    from styles.pack import BUILTIN_DIR

    settings = Settings(tmp_path)
    styles = tmp_path / "styles"
    settings.patch({"folders": {"styles": str(styles)}})
    ir = fixture_ir().model_copy(update={"style": "shorts_9x16"})
    svc = _svc(tmp_path, ir, styles)
    for a, b in ((2.0, 4.5), (14.5, 17.0), (2.0, 4.5)):
        cur = svc.store.current(ir.job, ir.deliverable)
        out = svc.request(Selection(ir.job, ir.deliverable, cur or 1, _sel(ir, a, b).span), "less zoom")
        svc.save(svc.take(out["plan_id"]))
    before = sorted(p.name for p in (BUILTIN_DIR / "shorts_9x16").iterdir())
    got = polish_api.suggestions(settings, {"preset": "shorts_9x16"})
    assert got["editable"] is False and [s["id"] for s in got["suggestions"]] == ["zoom.down"]
    dismiss(polish_api.feedback_dir(settings, "shorts_9x16"), "zoom.down")
    assert polish_api.suggestions(settings, {"preset": "shorts_9x16"})["suggestions"] == []
    assert sorted(p.name for p in (BUILTIN_DIR / "shorts_9x16").iterdir()) == before
    with pytest.raises(ValueError):
        polish_api.feedback_dir(settings, "../etc")
    assert polish_api.suggestions(settings, {"preset": "gone"}) == {
        "preset": "gone",
        "editable": False,
        "suggestions": [],
    }


def test_an_edit_with_cuts_still_becomes_a_timeline(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from engine import build
    from engine.edit import timeline_of

    ir = fixture_ir()
    svc = _svc(tmp_path, ir)
    asked: list[tuple[int, bool]] = []

    def built(ir: Any, *_: Any, launch: bool) -> tuple[Any, bool]:
        asked.append((ir.version, launch))
        return SimpleNamespace(to_json=lambda: {"timeline": ir.timeline.name}), False

    def closed(*_: Any, **__: Any) -> Any:
        raise RuntimeError("Resolve went away")

    def gone(_: Exception) -> bool:
        return True

    monkeypatch.setattr(build, "to_resolve", built)
    made = {"job": ir.job, "name": ir.deliverable, "version": 1}
    assert timeline_of(svc, made, Settings(tmp_path), launch=True) == {"timeline": ir.timeline.name}
    assert asked == [(1, True)]
    monkeypatch.setattr(build, "to_resolve", closed)
    monkeypatch.setattr(build, "resolve_gone", gone)
    assert timeline_of(svc, made, Settings(tmp_path), launch=False) == {"resolve_closed": True}
