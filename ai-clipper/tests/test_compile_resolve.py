# pyright: reportUnknownMemberType=false
"""Resolve compiler: geometry, keys and a full compile on the fake; the real Resolve vs FFmpeg in pixels."""

from __future__ import annotations

import json
import subprocess
import time
from fractions import Fraction
from pathlib import Path

import numpy as np
import pytest

from compile.resolve import TimelineExists, caption_tilt, compile_resolve, layer_props, zoom_keys, zoom_scale_at
from edit_ir import Caption, Clip, Crop, EditIR, Placement, Provenance, Range, Sfx, Zoom
from index.view import IndexView
from passes import build_short
from resolve_api import SPIKE_PREFIX, ResolveApp, try_connect
from resolve_api.fake import FakeResolve
from styles import load_pack
from tests.test_passes import HAS_FFMPEG, make_index
from tests.test_passes import synth_vod as synth_vod  # pyright: ignore[reportUnusedImport]  # fixture

PROV = Provenance(pass_name="test")


def _run(view: IndexView, preset: str = "shorts_9x16") -> EditIR:
    style, folder = load_pack(preset)
    return build_short(view, style, folder, (0.5, 19.0), job="j", deliverable="d")


def forward(props: dict[str, float], src_w: int, src_h: int, W: int, H: int, u: float, v: float) -> tuple[float, float]:  # noqa: N803
    """Where source point (u, v) (normalized) lands in the timeline, per the measured model (ADR 0012)."""
    s0 = min(W / src_w, H / src_h)
    fw, fh = src_w * s0, src_h * s0
    z = props["ZoomX"]
    x = W / 2 + z * (u * fw - fw / 2) + props["Pan"] * fw / W
    y = H / 2 + z * (v * fh - fh / 2) - props["Tilt"] * fh / H
    return x, y


def test_layer_props_map_crop_corners_to_the_box() -> None:
    crop = Crop(x=0.67, y=0.0, w=0.33, h=0.32)  # wider than the box: cover fills the height, overflows the width
    box = Placement(x=0, y=0, w=1, h=0.38)
    W, H, sw, sh = 1080, 1920, 1920, 1080  # noqa: N806
    p = layer_props(sw, sh, W, H, crop, box, "cover")
    x0, y0 = forward(p, sw, sh, W, H, crop.x, crop.y)
    x1, y1 = forward(p, sw, sh, W, H, crop.x + crop.w, crop.y + crop.h)
    assert (y0, y1) == (pytest.approx(0, abs=0.5), pytest.approx(0.38 * H, abs=0.5))
    assert x0 < 0 and x1 > W and (x0 + x1) / 2 == pytest.approx(W / 2, abs=0.5)
    # the Inspector crop trims the overflow exactly to the box edges
    fw = sw * W / sw
    left_u = p["CropLeft"] / fw
    right_u = 1 - p["CropRight"] / fw
    assert forward(p, sw, sh, W, H, left_u, 0.1)[0] == pytest.approx(0, abs=0.5)
    assert forward(p, sw, sh, W, H, right_u, 0.1)[0] == pytest.approx(W, abs=0.5)


def test_layer_props_identity_and_contain() -> None:
    same = layer_props(1920, 1080, 1920, 1080, None, Placement(), "cover")
    assert same == {
        "ZoomX": 1,
        "ZoomY": 1,
        "Pan": 0,
        "Tilt": 0,
        "CropLeft": 0,
        "CropRight": 0,
        "CropTop": 0,
        "CropBottom": 0,
    }
    contain = layer_props(1920, 1080, 1080, 1920, None, Placement(), "contain")
    assert contain["ZoomX"] == pytest.approx(1.0)  # Resolve's own fit already contains
    cover = layer_props(1920, 1080, 1080, 1920, None, Placement(), "cover")
    assert cover["ZoomX"] == pytest.approx(1920 / (1080 * 1080 / 1920), abs=1e-4)


def test_caption_tilt_matches_ffmpeg_overlay_y() -> None:
    assert caption_tilt(0.5, 200, 1920) == pytest.approx(0, abs=0.01)
    assert caption_tilt(0.7, 200, 1920) < 0  # below centre
    # centre lands at the same y as compile.ffmpeg's overlay: top = even(0.7*H - band/2)
    top = 2 * round((0.7 * 1920 - 100) / 2)
    assert -caption_tilt(0.7, 200, 1920) * 200 / 1920 == pytest.approx(top + 100 - 960)


def _zoom(style: str, **kw: object) -> Zoom:
    return Zoom(id="zoom_0001", record=Range(start=100, duration=60), provenance=PROV, style=style, **kw)  # type: ignore[arg-type]


def test_zoom_keys_follow_ffmpeg_curve() -> None:
    punch = _zoom("punch", scale=1.3)
    assert {v for _, v in zoom_keys(punch, 100, 160, Fraction(1))} == {1.3}
    smooth = _zoom("smooth", scale=1.2, in_frames=10, out_frames=10)
    keys = zoom_keys(smooth, 100, 160, Fraction(2))  # 60 fps source on a 30 fps timeline
    assert keys[0] == (0, 1.0)
    assert max(v for _, v in keys) == pytest.approx(1.2)
    assert keys[-1][0] == 118  # (159 - 100) * 2
    assert zoom_scale_at(smooth, 105) == pytest.approx(1.1)  # smoothstep midpoint
    assert zoom_scale_at(smooth, 99) == 1.0


def _fake_project() -> tuple[FakeResolve, ResolveApp]:
    def info(path: str) -> tuple[float, int, bool]:
        if path.endswith(".wav"):
            return 60.0, 30, True
        if path.endswith(".mov"):
            return 60.0, 100_000, False
        return 60.0, 60 * 20, True

    raw = FakeResolve(media_info=info)
    return raw, ResolveApp(raw)


def _stub_encoder(png: Path, frames: int, fps: Fraction, out: Path) -> Path:  # noqa: ARG001
    out.write_bytes(b"")
    return out


def test_compile_on_fake(tmp_path: Path, synth_vod: Path) -> None:
    ir = _run(make_index(tmp_path, synth_vod))
    _, app = _fake_project()
    project = app.open_project(f"{SPIKE_PREFIX}-unit")
    res = compile_resolve(
        ir, project, work_dir=tmp_path / "w", map_path=tmp_path / "v1.map.json", encoder=_stub_encoder
    )
    tl = project.timeline(ir.timeline.name)
    assert tl is not None
    assert (tl.track_count("video"), tl.track_count("audio")) == (5, 3)
    clips = [i for i in ir.items if isinstance(i, Clip)]
    caps = [i for i in ir.items if isinstance(i, Caption)]
    sfx = [i for i in ir.items if isinstance(i, Sfx)]
    zooms = [i for i in ir.items if isinstance(i, Zoom)]
    assert len(tl.items("video", 4)) == len(caps)
    assert len(tl.items("audio", 2)) == len(sfx)
    v12 = tl.items("video", 1) + tl.items("video", 2)
    assert len(v12) >= len(clips)  # zoom splits add pieces
    marked = {cd.split("|")[0] for it in v12 for cd in it.custom_data()}
    assert marked == {c.id for c in clips}
    zoomed = [cd.split("|")[1] for it in v12 for cd in it.custom_data() if "|" in cd]
    assert set(zoomed) == {z.id for z in zooms}  # a zoom that spans a cut is split, one comp per piece
    assert sum(it.fusion_comp_count() for it in v12) == len(zoomed)
    # record coverage: V1 pieces tile the IR's V1 clips exactly
    v1 = sorted((i.start, i.end) for i in tl.items("video", 1))
    assert v1[0][0] == 0 and v1[-1][1] == ir.duration
    assert all(a[1] == b[0] for a, b in zip(v1, v1[1:], strict=False))
    m = json.loads((tmp_path / "v1.map.json").read_text())
    assert {e["ir_id"] for e in m["items"]} >= {i.id for i in [*clips, *caps, *sfx, *zooms]}
    assert any("loudness" in w for w in res.warnings)
    with pytest.raises(TimelineExists):
        compile_resolve(ir, project, work_dir=tmp_path / "w", encoder=_stub_encoder)
    again = compile_resolve(ir, project, work_dir=tmp_path / "w", encoder=_stub_encoder, replace=True)
    assert again.items == res.items
    assert len([t for t in project.timelines() if t.name == ir.timeline.name]) == 1


def test_full_cam_gets_blurred_fill_on_v1(tmp_path: Path, synth_vod: Path) -> None:
    ir = _run(make_index(tmp_path, synth_vod, kind="full_cam"))
    _, app = _fake_project()
    project = app.open_project(f"{SPIKE_PREFIX}-unit")
    compile_resolve(ir, project, work_dir=tmp_path / "w", encoder=_stub_encoder)
    tl = project.timeline(ir.timeline.name)
    assert tl is not None
    fills, mains = tl.items("video", 1), tl.items("video", 2)
    assert fills and mains
    assert all(f.fusion_comp_count() >= 1 for f in fills)  # the blur comp
    assert float(fills[0].prop("ZoomX")) > float(mains[0].prop("ZoomX"))  # cover vs contain


# ------------------------------------------------------------------ real Resolve vs FFmpeg


def _edges(path: Path, frame: int, w: int, h: int) -> np.ndarray:
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-vf", f"select=eq(n\\,{frame}),format=gray", "-frames:v", "1",
         "-f", "rawvideo", "-"],
        capture_output=True, check=True,
    ).stdout  # fmt: skip
    a = np.frombuffer(raw, np.uint8).reshape(h, w).astype(float)
    gx, gy = np.zeros_like(a), np.zeros_like(a)
    gx[:, 1:-1] = a[:, 2:] - a[:, :-2]
    gy[1:-1] = a[2:] - a[:-2]
    return np.hypot(gx, gy)


def _best_shift(a: np.ndarray, b: np.ndarray, region: tuple[int, int, int, int], r: int = 6) -> tuple[float, int, int]:
    y0, y1, x0, x1 = region
    return min(
        (float(np.abs(a[y0:y1, x0:x1] - b[y0 + dy : y1 + dy, x0 + dx : x1 + dx]).mean()), dx, dy)
        for dy in range(-r, r + 1)
        for dx in range(-r, r + 1)
    )


@pytest.mark.resolve
@pytest.mark.integration
@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg not runnable")
def test_resolve_render_matches_ffmpeg_geometry(tmp_path: Path, synth_vod: Path) -> None:
    """Assert in rendered pixels (ADR 0004): layout, crops, zooms and captions land where FFmpeg puts them."""
    from compile.ffmpeg import compile_ffmpeg

    raw = try_connect()
    if raw is None:
        pytest.skip("Resolve is not running")
    ir = _run(make_index(tmp_path, synth_vod))
    ir = ir.model_copy(
        update={"timeline": ir.timeline.model_copy(update={"name": f"ct_geom_{time.strftime('%H%M%S')}"})}
    )
    ff = compile_ffmpeg(ir, tmp_path / "ff.mp4", work_dir=tmp_path / "ffw")
    app = ResolveApp(raw)
    project = app.open_project(f"{SPIKE_PREFIX}-contract-compile", allow=lambda n: n.startswith(SPIKE_PREFIX))
    res = compile_resolve(ir, project, work_dir=tmp_path / "rw", render_to=tmp_path / "rv" / "rv.mp4")
    app.save_project()
    assert res.render is not None
    W, H = ir.timeline.width, ir.timeline.height  # noqa: N806
    zoom = next(z for z in ir.items if isinstance(z, Zoom))
    held = zoom.record.start + zoom.in_frames + 2
    share = int(0.38 * H)
    for frame in (30, held, ir.duration - 30):
        a, b = _edges(ff.out, frame, W, H), _edges(res.render, frame, W, H)
        for region in ((40, share - 40, 60, W - 60), (share + 40, H - 120, 60, W - 60)):
            diff, dx, dy = _best_shift(a, b, region)
            assert abs(dx) <= 3 and abs(dy) <= 3, (frame, region, dx, dy)
            assert diff < 12, (frame, region, diff)


def test_polish_bw_range_grades_only_its_pieces(tmp_path: Path, synth_vod: Path) -> None:
    from compile.ffmpeg import compile_ffmpeg
    from edit_ir import Span
    from polish.ops import SetEffect, SetVolume, apply_ops

    ir = _run(make_index(tmp_path, synth_vod))
    a, b = 30, 90
    ir2 = apply_ops(
        ir, Span(a, b), [SetEffect(start=a, end=b, effect="bw"), SetVolume(track="A1", start=a, end=b, db=-6)]
    ).ir
    _, app = _fake_project()
    project = app.open_project(f"{SPIKE_PREFIX}-unit")
    compile_resolve(ir2, project, work_dir=tmp_path / "w", encoder=_stub_encoder)
    tl = project.timeline(ir2.timeline.name)
    assert tl is not None
    v1 = sorted(tl.items("video", 1), key=lambda i: i.start)
    graded = [(i.start, i.end) for i in v1 if i.raw.props.get("_cdl", {}).get("Saturation") == "0"]
    assert graded and graded[0][0] == a and graded[-1][1] == b  # pieces cut at the range edges
    assert all(a <= s and e <= b for s, e in graded)
    cmd = compile_ffmpeg(ir2, tmp_path / "o.mp4", work_dir=tmp_path / "f", dry_run=True).command
    graph = Path(cmd[cmd.index("-/filter_complex") + 1]).read_text()
    assert "hue=s=0:enable='between(t,0.5," in graph
    assert "volume=-6dB" in graph


@pytest.mark.integration
@pytest.mark.skipif(not HAS_FFMPEG, reason="needs ffmpeg")
def test_polish_bw_range_renders_grey_only_inside(tmp_path: Path, synth_vod: Path) -> None:
    from compile.ffmpeg import compile_ffmpeg
    from edit_ir import Span
    from polish.ops import SetEffect, apply_ops

    ir = _run(make_index(tmp_path, synth_vod))
    ir2 = apply_ops(ir, Span(60, 120), [SetEffect(start=60, end=120, effect="bw")]).ir
    out = compile_ffmpeg(ir2, tmp_path / "o.mp4", work_dir=tmp_path / "f").out

    def spread(t: float) -> float:
        raw = subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-ss",
                str(t),
                "-i",
                str(out),
                "-frames:v",
                "1",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-",
            ],
            capture_output=True,
            check=True,
        ).stdout
        px = np.frombuffer(raw, np.uint8).reshape(-1, 3).astype(int)
        return float(np.mean(px.max(axis=1) - px.min(axis=1)))

    assert spread(1.5) < 4  # inside [1.0 s, 2.0 s): grey
    assert spread(3.0) > 20  # outside: colour
