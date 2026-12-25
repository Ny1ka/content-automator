# pyright: reportUnknownMemberType=false
"""M3.4: pass 2 (structure), pass 8 (music), the beat tracker, layout "full" and chunked FFmpeg renders."""

from __future__ import annotations

import json
import math
import subprocess
from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from edit_ir import Clip, DuckParams, EditIR, Effect, Music, dump
from index.view import IndexView
from passes import PassContext, build_short, empty_ir
from passes.beats import HOP, SR, beat_times
from passes.music import beat_sync, library_tracks, moods_of, pick_track
from passes.structure import structure, subtract
from passes.trim import trim
from styles import load_pack
from styles.pack import StylePack
from tests.test_passes import HAS_FFMPEG, make_index
from tests.test_passes import synth_vod as synth_vod  # pyright: ignore[reportUnusedImport]  # fixture

WIN = (0.5, 19.0)


def _v1(ir: EditIR) -> list[Clip]:
    return sorted((i for i in ir.items if isinstance(i, Clip) and i.track == "V1"), key=lambda c: c.record.start)


def _pack(slug: str, **section: dict[str, Any]) -> tuple[StylePack, Path]:
    style, folder = load_pack(slug)
    upd = {k: getattr(style, k).model_copy(update=v) for k, v in section.items()}
    return style.model_copy(update=upd), folder


def _src_seconds(ir: EditIR, view: IndexView) -> list[tuple[float, float]]:
    src = Fraction(view.manifest["vod"]["fps"])
    return [
        (float(c.source_in / src), float(c.source_out(ir.timeline.fps, src) / src))
        for c in _v1(ir)
    ]  # fmt: skip


# --- structure -------------------------------------------------------------------------------------


def test_subtract_splits_and_drops() -> None:
    assert subtract([(0, 10), (20, 30)], (5, 25)) == [(0, 5), (25, 30)]
    assert subtract([(0, 10)], (0, 10)) == []
    assert subtract([(0, 10)], (12, 20)) == [(0, 10)]


def test_structure_drops_break_segments_and_repacks(tmp_path: Path, synth_vod: Path) -> None:
    view = make_index(tmp_path, synth_vod)
    segs = [
        {"id": 0, "start": 0, "end": 5, "activity": "gameplay", "title": "a"},
        {"id": 1, "start": 5, "end": 12, "activity": "break", "title": "brb"},
        {"id": 2, "start": 12, "end": 20, "activity": "gameplay", "title": "b"},
    ]
    (view.dir / "context").mkdir()
    (view.dir / "context" / "segments.json").write_text(json.dumps({"segments": segs, "activities": []}))
    style, folder = _pack("longform_16x9", structure={"min_drop_s": 5.0})
    ctx = PassContext(view=view, style=style, style_dir=folder, window=WIN)
    before = trim(empty_ir(ctx, job="j", deliverable="d"), ctx)
    after = structure(before, ctx)
    spans = _src_seconds(after, view)
    assert all(e <= 5.0 + 1e-6 or s >= 12.0 - 1e-6 for s, e in spans)  # nothing from the break survives
    assert after.duration < before.duration
    v1 = _v1(after)
    assert v1[0].record.start == 0 and all(a.record.end == b.record.start for a, b in zip(v1, v1[1:], strict=False))
    assert any(c.provenance.pass_name == "structure" for c in v1)
    assert len({c.id for c in v1}) == len(v1)
    # too short to drop under the pack default (20 s): unchanged
    style2, _ = load_pack("longform_16x9")
    ctx2 = PassContext(view=view, style=style2, style_dir=folder, window=WIN)
    assert structure(before, ctx2) == before


def test_hook_first_makes_a_cold_open(tmp_path: Path, synth_vod: Path) -> None:
    view = make_index(tmp_path, synth_vod)
    seg = view.read_json("transcript.json")["segments"][3]
    style, folder = _pack("shorts_9x16", structure={"hook_first": True, "hook_max_s": 1.0})
    plain = build_short(view, *load_pack("shorts_9x16"), WIN, job="j", deliverable="d")
    hooked = build_short(view, style, folder, WIN, job="j", deliverable="d", hook=str(seg[2]).upper() + "!")
    first = _v1(hooked)[0]
    src = Fraction(view.manifest["vod"]["fps"])
    assert float(first.source_in / src) == pytest.approx(float(seg[0]), abs=0.15)
    ctx = PassContext(view=view, style=style, style_dir=folder, window=WIN, hook=str(seg[2]))
    cold = structure(trim(empty_ir(ctx, job="j", deliverable="d"), ctx), ctx)
    assert _v1(cold)[0].provenance.rule == "structure.hook_first"  # layout later restamps clip provenance
    assert 0 < hooked.duration - plain.duration <= 61  # at most hook_max_s (1 s at 60 fps) added
    assert _src_seconds(hooked, view)[1:] == _src_seconds(plain, view)  # then the clip from its start
    # no matching line: no cold open
    miss = build_short(view, style, folder, WIN, job="j", deliverable="d", hook="nothing like this was said")
    assert _src_seconds(miss, view) == _src_seconds(plain, view)


def test_longform_layout_is_full_frame(tmp_path: Path, synth_vod: Path) -> None:
    view = make_index(tmp_path, synth_vod)
    ir = build_short(view, *load_pack("longform_16x9"), WIN, job="j", deliverable="d")
    assert (ir.timeline.width, ir.timeline.height) == (1920, 1080)
    v1 = _v1(ir)
    assert v1 and all(c.crop is None and c.placement.w == 1 and c.placement.h == 1 for c in v1)
    assert not [i for i in ir.items if isinstance(i, Clip) and i.track == "V2"]


# --- music -----------------------------------------------------------------------------------------


def _library(root: Path) -> Path:
    m = root / "lib" / "music" / "sub"
    m.mkdir(parents=True)
    for name in ("Hype Anthem.wav", "lofi chill.mp3", "untitled 7.wav", ".hidden.wav", "notes.txt"):
        (m / name).write_bytes(b"")
    (m / "untitled 7.json").write_text(json.dumps({"mood": "epic"}))
    return root / "lib"


def test_library_and_mood_picking(tmp_path: Path) -> None:
    lib = _library(tmp_path)
    tracks = library_tracks(lib)
    assert [t.name for t in tracks] == ["Hype Anthem.wav", "lofi chill.mp3", "untitled 7.wav"]
    assert moods_of(tracks[2]) == {"epic"}  # the sidecar wins over the filename
    known = {"hype", "chill", "epic", "upbeat"}
    assert pick_track(tracks, ["chill"], "d1", known) == tracks[1]
    assert pick_track(tracks, ["epic"], "d1", known) == tracks[2]
    picks = {pick_track(tracks, ["hype", "epic"], f"d{i}", known) for i in range(20)}
    assert picks == {tracks[0], tracks[2]}  # spread over the matches, stable per deliverable
    assert pick_track(tracks, ["funny"], "d1", known) is None  # every track is tagged with another mood
    assert library_tracks(None) == [] and library_tracks(tmp_path / "nope") == []


def test_music_bed_tiles_fades_and_ducks(tmp_path: Path, synth_vod: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import passes.beats

    monkeypatch.setattr(passes.beats, "probe_duration", lambda _p: 5.0)  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
    view = make_index(tmp_path, synth_vod)
    lib = _library(tmp_path)
    style, folder = load_pack("longform_16x9")
    ir = build_short(view, style, folder, WIN, job="j", deliverable="d", kind="gameplay", library=lib)
    beds = sorted((i for i in ir.items if isinstance(i, Music)), key=lambda m: m.record.start)
    fps = ir.timeline.fps
    assert len(beds) == math.ceil(ir.duration / (5 * fps))
    assert beds[0].record.start == 0 and beds[-1].record.end == ir.duration
    assert all(a.record.end == b.record.start for a, b in zip(beds, beds[1:], strict=False))
    assert beds[0].fade.in_frames == style.music.fade_in_s * fps and beds[1].fade.in_frames == 0
    assert beds[-1].fade.out_frames > 0 and beds[0].fade.out_frames == 0
    assert all(b.gain_db == style.music.gain_db and Path(b.asset).name == "untitled 7.wav" for b in beds) or all(
        "chill" in moods_of(Path(b.asset)) or "upbeat" in moods_of(Path(b.asset)) for b in beds
    )
    duck = [e for e in ir.items if isinstance(e, Effect) and isinstance(e.params, DuckParams)]
    assert len(duck) == 1 and duck[0].target == "A3" and duck[0].params.depth_db == style.music.duck_db  # type: ignore[union-attr]
    assert beds[0].provenance.inputs["track"] == "lofi chill.mp3"
    assert EditIR.model_validate_json(dump(ir)) == ir
    # no library, or music off: no bed
    bare = build_short(view, style, folder, WIN, job="j", deliverable="d", kind="gameplay")
    assert not [i for i in bare.items if isinstance(i, Music)]
    off = build_short(view, *load_pack("shorts_9x16"), WIN, job="j", deliverable="d", library=lib)
    assert not [i for i in off.items if isinstance(i, Music)]


def test_beat_sync_extends_cuts_into_the_removed_gap(tmp_path: Path, synth_vod: Path) -> None:
    view = make_index(tmp_path, synth_vod)
    style, folder = load_pack("longform_16x9")
    ctx = PassContext(view=view, style=style, style_dir=folder, window=WIN)
    ir = trim(empty_ir(ctx, job="j", deliverable="d"), ctx)
    v1 = _v1(ir)
    cut = v1[0].record.end
    synced, moved = beat_sync(ir, [cut - 10, cut + 3, cut + 40], 4, ctx.src_fps)
    assert moved == 1
    w1 = _v1(synced)
    assert w1[0].record.duration == v1[0].record.duration + 3  # the out point moved into the cut-out pause
    assert w1[1].record.start == v1[1].record.start + 3 and w1[1].source_in == v1[1].source_in
    assert synced.duration == ir.duration + 3
    # a beat beyond max_shift (or the gap) is left alone
    assert beat_sync(ir, [cut + 9], 4, ctx.src_fps)[1] == 0


def test_beat_tracker_finds_a_click_track_tempo() -> None:
    bpm = 128.0
    x = np.zeros(int(SR * 12), dtype=np.float64)
    period = 60 / bpm
    click = np.sin(2 * np.pi * 1000 * np.arange(int(SR * 0.02)) / SR) * np.hanning(int(SR * 0.02))
    t = 0.3
    while t < 12 - 0.05:
        i = int(t * SR)
        x[i : i + len(click)] += click
        t += period
    beats = beat_times(x)
    assert len(beats) > 15
    gaps = np.diff(beats)
    assert float(np.median(gaps)) == pytest.approx(period, abs=HOP / SR * 1.5)
    assert min(abs((b - 0.3) / period - round((b - 0.3) / period)) for b in beats[:3]) < 0.1  # on the clicks


# --- FFmpeg chunking -------------------------------------------------------------------------------


def _music_ir(tmp_path: Path, vod: Path, monkeypatch: pytest.MonkeyPatch, track: Path) -> tuple[EditIR, IndexView]:
    import passes.beats

    if not HAS_FFMPEG:
        monkeypatch.setattr(passes.beats, "probe_duration", lambda _p: 7.0)  # pyright: ignore[reportUnknownLambdaType, reportUnknownArgumentType]
    view = make_index(tmp_path, vod)
    style, folder = load_pack("longform_16x9")
    ir = build_short(view, style, folder, WIN, job="j", deliverable="d", kind="gameplay", library=track.parents[1])
    return ir, view


def _track(tmp_path: Path) -> Path:
    p = tmp_path / "lib" / "music" / "synthetic chill.wav"
    p.parent.mkdir(parents=True)
    if HAS_FFMPEG:
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=f=440:d=7", "-ac", "2", str(p)], check=True
        )
    else:
        p.write_bytes(b"")
    return p


def test_chunk_bounds_and_sub_irs(tmp_path: Path, synth_vod: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from compile.ffmpeg import _sub_ir, chunk_bounds, compile_ffmpeg  # pyright: ignore[reportPrivateUsage]

    ir, _ = _music_ir(tmp_path, synth_vod, monkeypatch, _track(tmp_path))
    v1 = _v1(ir)
    assert len(v1) >= 6
    cuts = chunk_bounds(ir, 3)
    assert cuts and cuts == sorted(cuts) and set(cuts) <= {c.record.start for c in v1}
    edges = [0, *cuts, ir.duration]
    subs = [_sub_ir(ir, a, b, name=f"p{n}") for n, (a, b) in enumerate(zip(edges, edges[1:], strict=False))]
    assert sum(len(_v1(s)) for s in subs) == len(v1)
    assert sum(s.duration for s in subs) == ir.duration
    assert not [i for s in subs for i in s.items if isinstance(i, Music)]
    assert all(min(i.record.start for i in s.items) == 0 for s in subs)
    res = compile_ffmpeg(ir, tmp_path / "out.mp4", work_dir=tmp_path / "w", dry_run=True, chunk_clips=3)
    cmd = " ".join(res.command)
    assert "concat" in cmd and "-c:v copy" in cmd
    graph = (tmp_path / "w" / "final_graph.txt").read_text()
    assert "sidechaincompress" in graph and "afade=t=in" in graph and "loudnorm" in graph
    listing = (tmp_path / "w" / "parts" / "concat.txt").read_text().splitlines()
    assert len(listing) == len(subs)


@pytest.mark.integration
@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg not runnable")
def test_chunked_render_with_music_matches_one_pass(
    tmp_path: Path, synth_vod: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from compile.ffmpeg import compile_ffmpeg, probe_output

    ir, _ = _music_ir(tmp_path, synth_vod, monkeypatch, _track(tmp_path))
    assert [i for i in ir.items if isinstance(i, Music)]
    whole = compile_ffmpeg(ir, tmp_path / "whole.mp4", work_dir=tmp_path / "w1")
    parts = compile_ffmpeg(ir, tmp_path / "parts.mp4", work_dir=tmp_path / "w2", chunk_clips=3)
    for res in (whole, parts):
        info = probe_output(res.out)
        streams: list[dict[str, Any]] = info["streams"]  # type: ignore[assignment]
        v = next(s for s in streams if s["codec_type"] == "video")
        assert (v["width"], v["height"]) == (1920, 1080)
        fmt: dict[str, Any] = info["format"]  # type: ignore[assignment]
        assert float(fmt["duration"]) == pytest.approx(ir.duration / float(ir.timeline.fps), abs=0.15)
    assert json.loads((tmp_path / "w2" / "render.json").read_text())["parts"] >= 2


# --- Resolve ---------------------------------------------------------------------------------------


def test_resolve_places_music_on_a3(tmp_path: Path, synth_vod: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from compile.resolve import compile_resolve
    from resolve_api import SPIKE_PREFIX, ResolveApp
    from resolve_api.fake import FakeResolve
    from tests.test_compile_resolve import _stub_encoder  # pyright: ignore[reportPrivateUsage]

    def info(path: str) -> tuple[float, int, bool]:
        if path.endswith("chill.wav"):
            return 48.0, 48 * 7, True  # the 7 s synthetic track, at a different rate than the timeline
        if path.endswith(".mov"):
            return 60.0, 100_000, False
        return 60.0, 60 * 20, True

    ir, _ = _music_ir(tmp_path, synth_vod, monkeypatch, _track(tmp_path))
    beds = [i for i in ir.items if isinstance(i, Music)]
    app = ResolveApp(FakeResolve(media_info=info))
    project = app.open_project(f"{SPIKE_PREFIX}-unit")
    res = compile_resolve(ir, project, work_dir=tmp_path / "w", encoder=_stub_encoder)
    tl = project.timeline(ir.timeline.name)
    assert tl is not None
    a3 = sorted((i.start, i.end) for i in tl.items("audio", 3))
    assert len(a3) == len(beds) and a3[0][0] == 0
    assert ir.duration - 60 / 48 <= a3[-1][1] <= ir.duration  # within one source frame, never past the end
    assert any("Fairlight" in w for w in res.warnings)  # ducking is reported, not dropped
    assert {e.ir_id for e in res.map if e.role == "music"} == {b.id for b in beds}
