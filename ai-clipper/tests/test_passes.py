# pyright: reportUnknownMemberType=false
from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from edit_ir import Caption, Clip, EditIR, Sfx, Zoom, dump
from index.view import IndexView
from passes import PHASE1_PASSES, PassContext, build_short, empty_ir
from passes.layout import cover_crop, screen_crop
from styles import builtin_slugs, load_pack

HAS_FFMPEG = shutil.which("ffmpeg") is not None and (
    subprocess.run(["ffmpeg", "-version"], capture_output=True).returncode == 0
)


def make_index(root: Path, vod: Path, *, dur: float = 20.0, kind: str = "corner_cam") -> IndexView:
    d = root / "idx"
    d.mkdir(parents=True)
    manifest = {
        "vod": {
            "path": str(vod),
            "hash": "f" * 16,
            "fps": "60/1",
            "width": 1280,
            "height": 720,
            "duration_s": dur,
            "has_audio": True,
        },
        "stages": {},
    }
    (d / "manifest.json").write_text(json.dumps(manifest))
    words: list[list[Any]] = []
    segments: list[list[Any]] = []
    t = 1.0
    vocab = ["so", "this", "is", "the", "pick", "no", "way", "he", "did", "that", "bro"]
    k = 0
    while t < dur - 1.5:
        seg_words: list[list[Any]] = []
        for _ in range(4):
            w = vocab[k % len(vocab)]
            seg_words.append([w, round(t, 2), round(t + 0.3, 2), 0.9])
            t += 0.4
            k += 1
        words += seg_words
        segments.append([seg_words[0][1], seg_words[-1][2], " ".join(w[0] for w in seg_words)])
        t += 1.2  # a pause between sentences
    (d / "transcript.json").write_text(json.dumps({"words": words, "segments": segments}))
    voice = [
        {"start": s[2] + 0.05, "end": n[1] - 0.05} for s, n in zip(words, words[1:], strict=False) if n[1] - s[2] > 0.3
    ]
    (d / "silences.json").write_text(json.dumps({"voice": voice, "energy": []}))
    m = np.full(int(dur * 10), -26.0, dtype=np.float32)
    m[80:95] = -12.0
    np.save(d / "loudness_m.npy", m)
    (d / "audio_events.json").write_text(
        json.dumps({"events": [{"type": "loud_spike", "start": 8.0, "end": 9.5, "delta_lu": 14.0}], "onsets": []})
    )
    (d / "shots.json").write_text(json.dumps({"shots": [{"start": 0, "end": dur, "cut_score": 0}]}))
    (d / "layout.json").write_text(
        json.dumps(
            {"facecam": [0.7, 0.0, 0.3, 0.3], "runs": [{"start": 0, "end": dur, "kind": kind}], "frame_kinds": {}}
        )
    )
    return IndexView(d)


@pytest.fixture
def synth_vod(tmp_path: Path) -> Path:
    vod = tmp_path / "vod.mp4"
    if HAS_FFMPEG:
        subprocess.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-y",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=s=1280x720:r=60:d=20",
                "-f",
                "lavfi",
                "-i",
                "sine=f=220:d=20",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                "-pix_fmt",
                "yuv420p",
                "-c:a",
                "aac",
                "-shortest",
                str(vod),
            ],
            check=True,
        )
    else:
        vod.write_bytes(b"")
    return vod


def _run(view: IndexView, preset: str = "shorts_9x16") -> EditIR:
    style, folder = load_pack(preset)
    return build_short(view, style, folder, (0.5, 19.0), job="j", deliverable="d")


def test_builtin_packs_load() -> None:
    assert {"shorts_9x16", "shorts_1x1"} <= set(builtin_slugs())


def test_trim_tightens_pauses_and_keeps_order(tmp_path: Path, synth_vod: Path) -> None:
    view = make_index(tmp_path, synth_vod)
    style, folder = load_pack("shorts_9x16")
    ctx = PassContext(view=view, style=style, style_dir=folder, window=(0.5, 19.0))
    ir = PHASE1_PASSES[0][1](empty_ir(ctx, job="j", deliverable="d"), ctx)
    v1 = [i for i in ir.items if isinstance(i, Clip)]
    assert len(v1) > 1  # the 1.2 s pauses were compressed into cuts
    assert ir.duration < 18.5 * 60  # shorter than the window
    assert all(a.source_in < b.source_in for a, b in zip(v1, v1[1:], strict=False))
    assert all(c.provenance.pass_name == "trim" for c in v1)


@pytest.mark.parametrize(("fps", "dur"), [("960000/32099", 32.099), ("5888000/98053", 19.16347), ("30000/1001", 20.0)])
def test_a_clip_used_whole_ends_on_its_last_frame(tmp_path: Path, synth_vod: Path, fps: str, dur: float) -> None:
    """Twitch clips have odd frame rates (these are real ones), and rounding asked for one frame too many."""
    view = make_index(tmp_path, synth_vod, dur=dur)
    view.manifest["vod"]["fps"] = fps
    view.silences["voice"] = []
    words = json.loads((view.dir / "transcript.json").read_text())
    words["words"].append(["bye", dur - 0.4, dur, 0.9])
    (view.dir / "transcript.json").write_text(json.dumps(words))
    style, folder = load_pack("shorts_9x16")
    for kept in ("tighten", "silence"):
        s = style.model_copy(update={"pacing": style.pacing.model_copy(update={"pause_mode": kept})})
        ctx = PassContext(view=IndexView(view.dir), style=s, style_dir=folder, window=(0.0, dur))
        ctx.view.manifest["vod"]["fps"] = fps
        ir = PHASE1_PASSES[0][1](empty_ir(ctx, job="j", deliverable="d"), ctx)
        src = ir.sources["src_vod"]
        last = [i for i in ir.items if isinstance(i, Clip)][-1]
        end = last.source_out(ir.timeline.fps, src.fps)
        assert src.duration_frames - 3 <= end <= src.duration_frames


def test_full_build_9x16(tmp_path: Path, synth_vod: Path) -> None:
    ir = _run(make_index(tmp_path, synth_vod))
    v1 = [i for i in ir.items if isinstance(i, Clip) and i.track == "V1"]
    v2 = [i for i in ir.items if isinstance(i, Clip) and i.track == "V2"]
    assert len(v2) == len(v1)  # facecam layer for every segment
    assert all(c.placement.y == pytest.approx(0.38) for c in v1)
    assert all(not c.audio and c.placement.h == pytest.approx(0.38) for c in v2)
    zooms = [i for i in ir.items if isinstance(i, Zoom)]
    assert zooms and all(z.target == "V2" for z in zooms)  # reactions zoom the facecam
    sfx = [i for i in ir.items if isinstance(i, Sfx)]
    assert sfx and sfx[0].trigger == zooms[0].id
    caps = [i for i in ir.items if isinstance(i, Caption)]
    assert caps and all(len(c.words) <= 3 for c in caps)
    assert all(a.record.end <= b.record.start for a, b in zip(caps, caps[1:], strict=False))
    assert any(w.emphasis for c in caps for w in c.words)  # "no way" / the loud bit
    assert ir.loudness_lufs == -14
    # every pass left provenance, and the IR round-trips
    assert {i.provenance.pass_name for i in ir.items} >= {"layout", "zoom", "captions", "sfx", "color_loudness"}
    assert EditIR.model_validate_json(dump(ir)) == ir


def test_full_cam_uses_contain_with_blur_and_1x1_pip(tmp_path: Path, synth_vod: Path) -> None:
    ir = _run(make_index(tmp_path, synth_vod, kind="full_cam"))
    v1 = [i for i in ir.items if isinstance(i, Clip) and i.track == "V1"]
    assert all(c.fit == "contain" and c.background == "blur" for c in v1)
    assert not [i for i in ir.items if isinstance(i, Clip) and i.track == "V2"]
    sq = _run(make_index(tmp_path / "sq", synth_vod), "shorts_1x1")
    pip = [i for i in sq.items if isinstance(i, Clip) and i.track == "V2"]
    assert pip and all(p.placement.x > 0.5 and p.placement.w == pytest.approx(0.4) for p in pip)
    assert all(z.style == "punch" for z in sq.items if isinstance(z, Zoom))


def test_crop_helpers_respect_aspect_and_bounds() -> None:
    c = cover_crop((0.7, 0.0, 0.3, 0.3), 1920, 1080, 1080 / (1920 * 0.38))
    assert (c.w * 1920) / (c.h * 1080) == pytest.approx(1080 / (1920 * 0.38), rel=1e-3)
    assert c.x >= 0.7 - 1e-9 and c.x + c.w <= 1.0 + 1e-9
    s = screen_crop((0.7, 0.0, 0.3, 0.3), 1920, 1080, 1080 / (1920 * 0.62))
    assert s.h == 1.0 and s.x + s.w <= 0.7 + 1e-6  # stays left of the facecam


@pytest.mark.integration
@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg not runnable")
def test_ffmpeg_compiler_renders_9x16_and_1x1(tmp_path: Path, synth_vod: Path) -> None:
    from compile.ffmpeg import compile_ffmpeg, probe_output

    view = make_index(tmp_path, synth_vod)
    for preset, (w, h) in (("shorts_9x16", (1080, 1920)), ("shorts_1x1", (1080, 1080))):
        ir = _run(view, preset)
        out = tmp_path / f"{preset}.mp4"
        res = compile_ffmpeg(ir, out, work_dir=tmp_path / f"work_{preset}")
        info = probe_output(out)
        streams: list[dict[str, Any]] = info["streams"]  # type: ignore[assignment]
        v = next(s for s in streams if s["codec_type"] == "video")
        assert (v["width"], v["height"]) == (w, h)
        assert any(s["codec_type"] == "audio" for s in streams)
        fmt: dict[str, Any] = info["format"]  # type: ignore[assignment]
        assert float(fmt["duration"]) == pytest.approx(res.seconds, abs=0.1)
