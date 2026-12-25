"""OpenTimelineIO export (M7.3, ADR 0037): positions and source ranges survive a round trip; what OTIO
can't carry is listed for the person, and slots become markers."""

from __future__ import annotations

import importlib
from fractions import Fraction
from pathlib import Path
from typing import Any

import pytest

from compile.otio import KEY, compile_otio
from edit_ir import Caption, Clip, EditIR, MediaInsert, Music, Sfx, Zoom
from edit_ir.timebase import rescale
from eval.polish_fixture import ir as fixture_ir
from tests.test_compile_resolve import _run, _stub_encoder  # pyright: ignore[reportPrivateUsage]
from tests.test_passes import make_index
from tests.test_passes import synth_vod as synth_vod  # pyright: ignore[reportUnusedImport]  # fixture

otio: Any = importlib.import_module("opentimelineio")


def _still(path: Path, frames: int, fps: Fraction, out: Path, w: int, h: int) -> tuple[Path, int, int]:  # noqa: ARG001
    out.write_bytes(b"")
    return out, w, h


def _picture(ir: EditIR, out: Path, work: Path) -> Path:  # noqa: ARG001
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(b"")
    _baked.append(ir)
    return out


_baked: list[EditIR] = []


def _export(ir: EditIR, tmp_path: Path, bake: bool | None = False, media: str = "link") -> tuple[Any, Any]:
    res = compile_otio(ir, tmp_path / "out.otio", work_dir=tmp_path / "w", card_encoder=_stub_encoder,
                       still_encoder=_still, bake=bake, picture_renderer=_picture,
                       media="copy" if media == "copy" else "link")  # fmt: skip
    return res, otio.adapters.read_from_file(str(res.out))


def _placed(tl: Any, track: str) -> dict[str, tuple[int, int]]:
    """clip name -> (record start, duration) in timeline frames, read back from the .otio."""
    tr = next(t for t in tl.tracks if t.name == track)
    out: dict[str, tuple[int, int]] = {}
    for c in tr:
        if isinstance(c, otio.schema.Clip):
            r = c.range_in_parent()
            out[c.name] = (round(r.start_time.value), round(r.duration.value))
    return out


def test_the_cut_round_trips_frame_exact(tmp_path: Path, synth_vod: Path) -> None:
    ir = _run(make_index(tmp_path, synth_vod))
    res, tl = _export(ir, tmp_path)
    v1 = sorted((c for c in ir.items if isinstance(c, Clip) and c.track == "V1"), key=lambda c: c.record.start)
    assert _placed(tl, "V1") == {c.id: (c.record.start, c.record.duration) for c in v1}
    assert _placed(tl, "A1") == {f"{c.id}_audio": (c.record.start, c.record.duration) for c in v1 if c.audio}
    for c in v1:  # source ranges at the source's own rate
        clip = next(x for x in next(t for t in tl.tracks if t.name == "V1") if getattr(x, "name", "") == c.id)
        src = ir.sources[c.source_id]
        assert clip.source_range.start_time.value == c.source_in
        assert clip.source_range.duration.value == rescale(c.record.duration, ir.timeline.fps, src.fps)
        assert clip.source_range.start_time.rate == float(src.fps)
        linked = Path(clip.media_reference.target_url.removeprefix("file://"))
        assert linked.parent == tmp_path / "media" and linked.resolve() == Path(src.path).resolve()
        assert clip.metadata[KEY]["id"] == c.id
    caps = [c for c in ir.items if isinstance(c, Caption)]
    assert _placed(tl, "V4") == {c.id: (c.record.start, c.record.duration) for c in caps}
    assert round(tl.duration().value) <= ir.duration
    assert res.tracks["V1"] == len(v1)
    for z in (i for i in ir.items if isinstance(i, Zoom)):  # each zoom rides on the clips it covers
        assert any("zoom" in m for m in res.manual)
        clips = [c for t in tl.tracks if t.name == z.target for c in t if isinstance(c, otio.schema.Clip)]
        ids: set[str] = set()
        for c in clips:
            ids |= {str(zz["id"]) for zz in c.metadata[KEY].get("zooms", list[Any]())}
        assert z.id in ids, (z.id, z.target, ids)


def test_a_vertical_short_bakes_its_picture_and_keeps_captions_and_sound_separate(tmp_path: Path) -> None:
    ir = fixture_ir()  # facecam on V2, zooms, a saturation effect: OTIO can't carry any of them
    _baked.clear()
    res, tl = _export(ir, tmp_path, bake=None)
    assert res.baked and tl.metadata[KEY]["baked_picture"] is True
    assert [t.name for t in tl.tracks if t.kind == "Video"][0] == "V1"
    assert _placed(tl, "V1") == {f"{ir.timeline.name}_picture": (0, ir.duration)}
    assert not any(t.name == "V2" for t in tl.tracks)  # the facecam is in the picture
    kinds = {i.kind for i in _baked[0].items}
    assert kinds == {"clip", "zoom", "effect"}  # no captions, inserts or sound in the bake
    v1 = [c for c in ir.items if isinstance(c, Clip) and c.track == "V1" and c.audio]
    assert _placed(tl, "A1") == {f"{c.id}_audio": (c.record.start, c.record.duration) for c in v1}  # cut audio
    assert not any("crop" in m or "zoom" in m or "saturation" in m for m in res.manual)
    assert any("music volume" in m for m in res.manual)


def test_inserts_sounds_music_and_slots(tmp_path: Path) -> None:
    ir = fixture_ir()
    res, tl = _export(ir, tmp_path)
    media = [m for m in ir.items if isinstance(m, MediaInsert)]
    placed = [m for m in media if not m.slot]
    assert _placed(tl, "V3") == {m.id: (m.record.start, m.record.duration) for m in placed}
    assert _placed(tl, "A2") == {s.id: (s.record.start, s.record.duration) for s in ir.items if isinstance(s, Sfx)}
    assert _placed(tl, "A3") == {m.id: (m.record.start, m.record.duration) for m in ir.items if isinstance(m, Music)}
    v1 = next(t for t in tl.tracks if t.name == "V1")
    slot = next(m for m in media if m.slot)
    marks = [mk for mk in v1.markers if mk.metadata[KEY]["id"] == slot.id]
    assert marks and marks[0].name.startswith("Fill this slot: Neymar")
    assert round(marks[0].marked_range.start_time.value) == slot.record.start
    joined = " ".join(res.manual)
    assert "zoom" in joined and "music volume" in joined and "saturation" in joined
    assert list(tl.metadata[KEY]["manual"]) == res.manual and tl.metadata[KEY]["version"] == ir.version


def test_the_export_is_one_folder_with_its_media_beside_it(tmp_path: Path, synth_vod: Path) -> None:
    """Resolve's importer finds source clips only in the .otio's folder (ADR 0037): every reference points
    into `media/`, one entry per file, links by default and real copies on request."""
    ir = _run(make_index(tmp_path, synth_vod))
    res, tl = _export(ir, tmp_path / "link")
    urls = [Path(c.media_reference.target_url.removeprefix("file://")) for c in tl.find_clips()]
    assert set(urls) == set(res.media) and all(u.parent == tmp_path / "link" / "media" for u in urls)
    assert len(urls) > len(res.media)  # the VOD under V1 and A1 is one file
    assert all("%" not in c.media_reference.target_url for c in tl.find_clips())
    assert all(u.is_symlink() and u.resolve().exists() for u in res.media)
    stale = tmp_path / "link" / "media" / "old_name.mp4"
    stale.symlink_to(synth_vod)
    again, _ = _export(ir, tmp_path / "link")
    assert not stale.is_symlink() and sorted(again.media) == sorted(res.media)
    copied, _ = _export(ir, tmp_path / "copy", media="copy")
    assert copied.media and not any(u.is_symlink() for u in copied.media)
    assert sorted(u.name for u in copied.media) == sorted(u.name for u in res.media)


def test_a_missing_file_keeps_its_path_and_is_listed_to_relink(tmp_path: Path) -> None:
    res, tl = _export(fixture_ir(), tmp_path)
    assert "relink whoosh.wav: the file is missing" in res.manual
    sfx = next(c for c in tl.find_clips() if c.name.startswith("sfx_"))
    assert sfx.media_reference.target_url == "file:///sfx/whoosh.wav"


def test_overlapping_sound_effects_go_on_a_second_lane_not_dropped(tmp_path: Path) -> None:
    from polish.edit import rebuild

    ir = fixture_ir()
    sfx = [s for s in ir.items if isinstance(s, Sfx)]
    moved = rebuild(sfx[1], record=sfx[0].record)  # two sound effects at once: allowed on A2
    ir2 = rebuild(ir, items=[moved if i.id == sfx[1].id else i for i in ir.items])
    _, tl = _export(ir2, tmp_path)
    a2 = {**_placed(tl, "A2"), **_placed(tl, "A2 (2)")}
    assert a2 == {s.id: (sfx[0].record.start, sfx[0].record.duration) for s in sfx}


@pytest.mark.resolve
def test_resolve_imports_the_otio_and_its_xml_with_the_cut_in_place(tmp_path: Path, synth_vod: Path) -> None:
    """The same importer free Resolve uses, on both files: every V1 clip lands on its record frames, the
    captions on theirs, and every item is linked to its file (not offline)."""
    from resolve_api import SPIKE_PREFIX, ResolveApp, try_connect

    raw = try_connect()
    if raw is None:
        pytest.skip("Resolve is not running")
    ir = _run(make_index(tmp_path, synth_vod))
    out = tmp_path / "export" / "cut.otio"
    res = compile_otio(ir, out, work_dir=tmp_path / "w", bake=False)  # real cards, real encoders
    app = ResolveApp(raw)
    project = app.open_project(f"{SPIKE_PREFIX}-otio")
    name = f"otio_{tmp_path.name[-8:]}"
    stale = [t for t in (project.timeline(f"{name}_{x}") for x in ("otio", "xml")) if t is not None]
    project.media_pool.delete_timelines(stale)
    caps = sorted((c.record.start, c.record.end) for c in ir.items if isinstance(c, Caption))
    v1 = sorted((c for c in ir.items if isinstance(c, Clip) and c.track == "V1"), key=lambda c: c.record.start)
    assert res.xml is not None and res.xml.exists()
    for path in (res.out, res.xml):  # the .otio, and its FCP XML twin for Premiere
        tl = project.media_pool.import_timeline_file(path, name=f"{name}_{path.suffix[1:]}", media=res.media)
        start = tl.start_frame
        got = sorted((i.start - start, i.end - start) for i in tl.items("video", 1))
        assert got == [(c.record.start, c.record.end) for c in v1], path.suffix
        tracks = [sorted((i.start - start, i.end - start) for i in tl.items("video", t))
                  for t in range(2, tl.track_count("video") + 1)]  # fmt: skip
        assert caps in tracks, path.suffix
        assert float(tl.setting("timelineFrameRate") or 0) == pytest.approx(float(ir.timeline.fps), abs=0.01)
        items = [i for k in ("video", "audio") for t in range(1, tl.track_count(k) + 1) for i in tl.items(k, t)]
        assert items and all(i.media is not None for i in items), path.suffix
