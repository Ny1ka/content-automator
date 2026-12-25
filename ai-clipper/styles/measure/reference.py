"""Index one reference video for measurement (M4.2).

A reference is indexed with the same pipeline as a VOD (proxy, audio, transcript, loudness, sounds, shots,
vision, layout), at settings fit for short edited videos: a 30 fps proxy 640 px tall, OCR every third
frame (10 Hz, enough to time caption pops), and Whisper `small`. Then two reference-only passes:
frame-to-frame motion (Apple Vision registration, `motion_helper/`) and per-frame picture stats.
"""

from __future__ import annotations

import json
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

from index.pipeline import index_vod
from index.runner import StageSkipped
from index.stages import swift_helper
from index.view import IndexView

MOTION_SRC = Path(__file__).parent / "motion_helper" / "main.swift"

REFERENCE_PARAMS: dict[str, Any] = {
    "proxy_fps": 30,
    "proxy_height": 960,
    "proxy_segment_s": 120,
    "whisper_model": "small",
    "scdet_threshold": 10.0,
    "vision_faces_every": 3,
    "vision_ocr_every": 5,  # 6 a second: a caption card shows for about a second
    "vision_print_every": 6,  # embeddings, for external-media detection (M4.3)
    "vision_classify_every": 15,
    "vision_ocr_accurate": True,
    "ai_tiers": None,  # no segment labels: a reference is one piece
}
SKIP_STAGES = {"twitch", "context"}
# Registration width (0: the proxy's 540). 360 saved ~40 s a reference but lost a zoom and a jump cut
# and let page changes through as cuts (eval/m42_measure_eval.py), so it stays at full size.
# Shift thresholds in cuts.py are in these pixels.
MOTION_W = 0

Progress = Callable[[str, float], None]


def motion_helper() -> Path:
    return swift_helper(MOTION_SRC, "ca-motion", "zoom measurement")


def index_reference(
    video: Path, work: Path, *, progress: Progress | None = None, layout_hint: dict[str, Any] | None = None
) -> IndexView:
    """Index `video` under `work/<hash>/` and add motion.jsonl and frames.json. Re-running resumes.

    `layout_hint` replaces the measured layout's facecam fields: for the engine's own output, where the
    IR says where the facecam is (a busy game can hide it from the face count)."""
    from index.pipeline import STAGES

    only = {s.name for s in STAGES} - SKIP_STAGES

    def report(stage: str, f: float) -> None:
        if progress is not None:
            progress(stage, f)

    _, out, _ = index_vod(
        video, params=REFERENCE_PARAMS, only=only, root=work, progress=lambda st, f, msg="": report(st, f)
    )
    view = IndexView(out)
    if not view.has("layout_ref.json"):
        from .inserts import insert_spans
        from .layout import measure_layout

        # inserted media isn't the creator's layout (a screenshot full of faces moves "the face")
        spans = insert_spans(view.dir / "proxy.mp4")
        lay = measure_layout(view, exclude=spans)
        if layout_hint:
            lay = {**lay, **layout_hint, "hinted": True}
        (view.dir / "layout_ref.json").write_text(json.dumps(lay))
    if not view.has("motion.jsonl"):
        from .layout import bands

        report("motion", 0.0)
        write_motion(view.dir / "proxy.mp4", view.dir / "motion.jsonl", bands(view.read_json("layout_ref.json")))
    if not view.has("frames.json"):
        report("frames", 0.0)
        (view.dir / "frames.json").write_text(json.dumps(frame_stats(view.dir / "proxy.mp4")))
    return IndexView(out)


def write_motion(proxy: Path, dest: Path, strips: Sequence[Sequence[float]]) -> None:
    try:
        exe = motion_helper()
    except StageSkipped:
        dest.write_text("")  # no swiftc: zooms can't be measured; the report says so
        return
    tmp = dest.with_suffix(".tmp")
    with open(tmp, "w") as f:
        arg = ",".join(":".join(f"{v:.3f}" for v in band) for band in strips)
        r = subprocess.run(
            [str(exe), str(proxy), "--bands", arg, "--width", str(MOTION_W)],
            stdout=f,
            stderr=subprocess.PIPE,
            text=True,
            check=False,
        )
    if r.returncode != 0:
        raise RuntimeError(f"ca-motion failed: {r.stderr.strip()[-400:]}")
    tmp.replace(dest)


def read_motion(view: IndexView) -> list[dict[str, Any]]:
    if not view.has("motion.jsonl"):
        return []
    # Vision sometimes prints a warning on stdout; keep only the JSON rows
    return [json.loads(x) for x in (view.dir / "motion.jsonl").read_text().splitlines() if x.startswith("{")]


_STAT_KEYS = ("YAVG", "YLOW", "YHIGH", "SATAVG", "UAVG", "VAVG", "YDIF")


def frame_stats(proxy: Path) -> dict[str, Any]:
    """Per proxy frame: luma average/low/high, saturation, chroma averages and luma change (signalstats)."""
    r = subprocess.run(
        [
            "ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-i", str(proxy),
            "-vf", "signalstats,metadata=print:file=-", "-f", "null", "-",
        ],
        capture_output=True, text=True, check=True,
    )  # fmt: skip
    t: list[float] = []
    cols: dict[str, list[float]] = {k: [] for k in _STAT_KEYS}
    cur: dict[str, float] = {}
    for line in r.stdout.splitlines():
        if line.startswith("frame:"):
            if cur:
                _push(cur, t, cols)
            pts = line.split("pts_time:")[-1].strip()
            cur = {"t": float(pts) if pts else float(len(t))}
        elif line.startswith("lavfi.signalstats."):
            k, _, v = line[len("lavfi.signalstats.") :].partition("=")
            if k in _STAT_KEYS:
                cur[k] = float(v)
    if cur:
        _push(cur, t, cols)
    return {"t": t, **{k.lower(): v for k, v in cols.items()}}


def _push(cur: dict[str, float], t: list[float], cols: dict[str, list[float]]) -> None:
    t.append(round(cur["t"], 3))
    for k in _STAT_KEYS:
        cols[k].append(round(cur.get(k, 0.0), 2))


def frames(view: IndexView) -> dict[str, npt.NDArray[np.float64]]:
    data: dict[str, list[float]] = view.read_json("frames.json")
    return {k: np.asarray(v, dtype=np.float64) for k, v in data.items()}
