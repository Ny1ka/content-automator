from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from index import IndexView, Stage, StageContext, StageSkipped, run_stages, vod_hash
from index.runner import params_hash, topo
from index.stages import (
    classify_frames,
    facecam_zone,
    loud_events,
    parse_ebur128,
    parse_scdet,
    smooth_runs,
    wav_data_offset,
)
from index.vod import VodInfo

HAS_FFMPEG = (
    shutil.which("ffmpeg") is not None and subprocess.run(["ffmpeg", "-version"], capture_output=True).returncode == 0
)


def _vod(tmp_path: Path) -> VodInfo:
    from fractions import Fraction

    return VodInfo(str(tmp_path / "v.mp4"), "deadbeef", 1, 10.0, Fraction(60), 1920, 1080, "h264", True, 48000)


# ---------------------------------------------------------------- identity


def test_vod_hash_survives_rename_and_changes_with_content(tmp_path: Path) -> None:
    a = tmp_path / "a.bin"
    a.write_bytes(bytes(range(256)) * 100_000)  # 25.6 MB: exercises all three samples
    h = vod_hash(a)
    b = tmp_path / "renamed.bin"
    a.rename(b)
    assert vod_hash(b) == h
    data = bytearray(b.read_bytes())
    data[len(data) // 2] ^= 0xFF
    b.write_bytes(bytes(data))
    assert vod_hash(b) != h
    assert len(h) == 16


# ---------------------------------------------------------------- runner


def _stages(calls: list[str], *, fail: set[str] | None = None) -> list[Stage]:
    def make(name: str) -> Any:
        def fn(ctx: StageContext) -> dict[str, Any]:
            calls.append(name)
            if fail and name in fail:
                raise RuntimeError(f"{name} broke")
            ctx.path(f"{name}.out").write_text("x")
            return {"n": len(calls)}

        return fn

    return [
        Stage("b", 1, make("b"), deps=("a",), outputs=("b.out",)),
        Stage("a", 1, make("a"), params=("p",), outputs=("a.out",)),
        Stage("c", 1, make("c"), deps=("b",), optional=True, outputs=("c.out",)),
    ]


def test_runner_orders_caches_and_resumes(tmp_path: Path) -> None:
    calls: list[str] = []
    vod = _vod(tmp_path)
    recs = run_stages(vod, tmp_path / "idx", _stages(calls), {"p": 1})
    assert calls == ["a", "b", "c"] and all(r.status == "done" for r in recs.values())
    run_stages(vod, tmp_path / "idx", _stages(calls), {"p": 1})
    assert calls == ["a", "b", "c"]  # all cached
    (tmp_path / "idx" / "b.out").unlink()  # lost output -> recompute just that stage
    run_stages(vod, tmp_path / "idx", _stages(calls), {"p": 1})
    assert calls == ["a", "b", "c", "b"]
    run_stages(vod, tmp_path / "idx", _stages(calls), {"p": 2})  # param change invalidates a only
    assert calls[-1] == "a"
    run_stages(vod, tmp_path / "idx", _stages(calls), {"p": 2}, force={"c"})
    assert calls[-1] == "c"


def test_soft_deps_order_and_invalidate(tmp_path: Path) -> None:
    calls: list[str] = []

    def mk(name: str) -> Stage:
        def fn(ctx: StageContext) -> dict[str, Any]:
            calls.append(name)
            ctx.path(f"{name}.out").write_text("x")
            return {}

        return Stage(name, 1, fn, outputs=(f"{name}.out",), optional=True)

    ctx_stage = Stage("ctx", 1, mk("ctx").fn, after=("chat", "missing"), outputs=("ctx.out",))
    chat = Stage("chat", 1, mk("chat").fn, params=("chat",), outputs=("chat.out",))
    stages = [ctx_stage, chat]  # listed out of order: `after` still orders them
    run_stages(_vod(tmp_path), tmp_path / "idx", stages, {"chat": 1})
    assert calls == ["chat", "ctx"]
    run_stages(_vod(tmp_path), tmp_path / "idx", stages, {"chat": 1})
    assert calls == ["chat", "ctx"]  # cached
    run_stages(_vod(tmp_path), tmp_path / "idx", stages, {"chat": 2})
    assert calls == ["chat", "ctx", "chat", "ctx"]  # chat re-ran, so ctx re-reads it


def test_runner_failure_and_optional_stages(tmp_path: Path) -> None:
    calls: list[str] = []
    with pytest.raises(RuntimeError, match="a broke"):
        run_stages(_vod(tmp_path), tmp_path / "idx", _stages(calls, fail={"a"}), {"p": 1})
    manifest = json.loads((tmp_path / "idx" / "manifest.json").read_text())
    assert manifest["stages"]["a"]["status"] == "failed"
    calls.clear()
    recs = run_stages(_vod(tmp_path), tmp_path / "idx2", _stages(calls, fail={"c"}), {"p": 1})
    assert recs["c"].status == "failed" and recs["b"].status == "done"  # optional failure is not fatal


def test_runner_only_runs_deps_and_records_skips(tmp_path: Path) -> None:
    calls: list[str] = []
    run_stages(_vod(tmp_path), tmp_path / "idx", _stages(calls), {"p": 1}, only={"b"})
    assert calls == ["a", "b"]

    def skipper(ctx: StageContext) -> dict[str, Any]:
        raise StageSkipped("no tool")

    recs = run_stages(_vod(tmp_path), tmp_path / "idx3", [Stage("s", 1, skipper, optional=True)], {})
    assert recs["s"].status == "skipped" and recs["s"].error == "no tool"


def test_topo_rejects_cycles_and_unknown_deps() -> None:
    def fn(ctx: StageContext) -> dict[str, Any]:
        return {}

    with pytest.raises(ValueError, match="cycle"):
        topo([Stage("x", 1, fn, deps=("y",)), Stage("y", 1, fn, deps=("x",))])
    with pytest.raises(ValueError, match="unknown"):
        topo([Stage("x", 1, fn, deps=("nope",))])


def test_params_hash_only_sees_declared_params() -> None:
    def fn(ctx: StageContext) -> dict[str, Any]:
        return {}

    st = Stage("x", 1, fn, params=("a",))
    assert params_hash(st, {"a": 1, "b": 2}) == params_hash(st, {"a": 1, "b": 3})
    assert params_hash(st, {"a": 1}) != params_hash(st, {"a": 2})


# ---------------------------------------------------------------- parsers and heuristics


def test_parse_ebur128_and_scdet() -> None:
    log = (
        "[Parsed_ebur128_0 @ 0x1] t: 0.0999375  TARGET:-23 LUFS    M:-120.7 S:-120.7     I: -70.0 LUFS\n"
        "[Parsed_ebur128_0 @ 0x1] t: 0.199938   TARGET:-23 LUFS    M: -18.2 S:-120.7     I: -70.0 LUFS\n"
    )
    assert parse_ebur128(log).tolist() == pytest.approx([-120.7, -18.2])
    sc = "[Parsed_scdet_0 @ 0x9] lavfi.scd.score: 19.489, lavfi.scd.time: 4\nnoise\n"
    assert parse_scdet(sc) == [(4.0, 19.489)]


def test_loud_events_finds_spikes_over_local_baseline() -> None:
    m = np.full(600, -30.0, dtype=np.float32)  # 60 s at 10 Hz
    m[200:210] = -15.0  # 1 s spike, +15 LU
    m[400:401] = -15.0  # 0.1 s blip: too short
    ev = loud_events(m)
    assert len(ev) == 1 and ev[0]["start"] == 20.0 and ev[0]["delta_lu"] == pytest.approx(15.0)


def test_facecam_zone_and_frame_classes() -> None:
    faces = [(t * 0.5, (0.77 + 0.002 * (t % 5), 0.12, 0.05, 0.08)) for t in range(200)]
    faces += [(t * 0.5, (0.92, 0.11, 0.04, 0.07)) for t in range(200)]
    faces += [(3.0, (0.2, 0.5, 0.06, 0.07))]  # a stray portrait elsewhere
    zone = facecam_zone(faces)
    assert zone is not None
    x, y, w, h = zone
    assert y == 0.0 and x + w == 1.0  # snapped to the top-right corner
    assert 0.6 < x < 0.77 and 0.2 < h < 0.45
    rows: list[dict[str, Any]] = [
        {"t": 0, "faces": [[0.78, 0.12, 0.05, 0.08, 0.9]]},
        {"t": 0.5, "faces": [[0.3, 0.3, 0.2, 0.3, 0.9]]},
        {"t": 1.0, "faces": []},
        {"t": 1.5, "faces": [[0.78, 0.12, 0.05, 0.08, 0.3]]},  # low confidence ignored
    ]
    assert classify_frames(rows, zone) == ["corner_cam", "full_cam", "screen", "screen"]


def test_smooth_runs_merges_flicker() -> None:
    times = [i * 0.5 for i in range(40)]
    kinds = ["corner_cam"] * 20 + ["full_cam"] * 20
    kinds[5] = "screen"  # one-frame flicker
    runs = smooth_runs(times, kinds, end=20.0)
    assert [(r["kind"], r["start"], r["end"]) for r in runs] == [("corner_cam", 0.0, 10.0), ("full_cam", 10.0, 20.0)]


def test_wav_data_offset_skips_list_chunk(tmp_path: Path) -> None:
    pcm = (np.arange(100, dtype=np.int16)).tobytes()
    fmt = (1).to_bytes(2, "little") + (1).to_bytes(2, "little") + (16000).to_bytes(4, "little")
    fmt += (32000).to_bytes(4, "little") + (2).to_bytes(2, "little") + (16).to_bytes(2, "little")
    lst = b"INFOISFT\x0e\x00\x00\x00Lavf62.3.100\x00\x00"
    body = b"WAVE" + b"fmt " + len(fmt).to_bytes(4, "little") + fmt
    body += b"LIST" + len(lst).to_bytes(4, "little") + lst + b"data" + len(pcm).to_bytes(4, "little") + pcm
    p = tmp_path / "x.wav"
    p.write_bytes(b"RIFF" + len(body).to_bytes(4, "little") + body)
    off, n = wav_data_offset(p)
    assert n == len(pcm) and p.read_bytes()[off : off + 4] == pcm[:4]


# ---------------------------------------------------------------- end to end (ffmpeg + Vision)


@pytest.mark.integration
@pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg not runnable")
def test_index_synthetic_vod_end_to_end(tmp_path: Path) -> None:
    from index import index_vod

    vod = tmp_path / "synth.mp4"
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=8", "-f", "lavfi",
            "-i", "sine=f=440:d=8,volume='if(between(t,3,4),1,0.05)':eval=frame", "-c:v", "libx264", "-g", "15",
            "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(vod),
        ],
        check=True,
    )  # fmt: skip
    tr = tmp_path / "tr.json"
    words = [{"word": " hi", "start": 0.5, "end": 0.9, "confidence": 0.9}]
    tr.write_text(json.dumps({"segments": [{"start": 0.5, "end": 0.9, "text": "hi", "words": words}],
                              "duration": 8.0, "model_size": "tiny"}))  # fmt: skip
    info, out, recs = index_vod(vod, params={"transcript_path": str(tr)}, root=tmp_path / "index")
    assert {k: r.status for k, r in recs.items()} == dict.fromkeys(
        ["proxy", "audio", "transcript", "silences", "loudness", "sounds", "shots", "vision", "layout"], "done"
    ) | {"twitch": "skipped", "context": "done"}
    view = IndexView(out)
    assert view.words[0].text == "hi"
    assert view.sounds is not None and view.sounds.shape[1] == 4  # the real Apple classifier ran
    assert len(view.loudness) == pytest.approx(80, abs=2)
    assert any(e["start"] == pytest.approx(3.0, abs=0.2) for e in view.audio_events)
    emb = view.embeddings
    assert emb is not None and emb[0].shape[1] == 768 and len(emb[1]) >= 15
    # second run is fully cached
    _, _, again = index_vod(vod, params={"transcript_path": str(tr)}, root=tmp_path / "index")
    # cache hit: every stage that ran is reused (a skipped stage is re-checked; it costs nothing)
    ran = [k for k, r in recs.items() if r.status == "done"]
    assert all(recs[k].finished == again[k].finished for k in ran)
    assert info.hash == vod_hash(vod)


def test_find_legacy_transcript_matches_name_and_duration(tmp_path: Path) -> None:
    from index.stages import find_legacy_transcript

    def put(name: str, vod: str, dur: float, model: str) -> None:
        (tmp_path / name).write_text(
            json.dumps({"segments": [], "vod_path": vod, "duration": dur, "model_size": model})
        )

    put("a_small.json", "/old/place/My VOD.mp4", 100.0, "small")
    put("b_medium.json", "/elsewhere/My VOD.mp4", 100.2, "medium")
    put("c_medium.json", "/x/Other.mp4", 100.0, "medium")
    put("d_large.json", "/x/My VOD.mp4", 250.0, "large")  # same name, different duration
    (tmp_path / "junk.json").write_text("[1, 2]")
    found = find_legacy_transcript("/new/My VOD.mp4", 100.0, tmp_path)
    assert found is not None and found[0].name == "b_medium.json"
    assert find_legacy_transcript("/new/Nope.mp4", 100.0, tmp_path) is None
