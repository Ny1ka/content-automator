"""VOD identity (content hash, ADR 0001) and probing."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

from edit_ir.timebase import parse_fps

SAMPLE_BYTES = 4 * 1024 * 1024


def vod_hash(path: str | Path) -> str:
    """SHA-256 over the size and three 4 MB samples (start, middle, end); 16 hex chars.

    Fast on multi-GB files, survives renames/moves, changes when the content does.
    """
    p = Path(path)
    size = p.stat().st_size
    h = hashlib.sha256(str(size).encode())
    with open(p, "rb") as f:
        for off in (0, max(0, size // 2 - SAMPLE_BYTES // 2), max(0, size - SAMPLE_BYTES)):
            f.seek(off)
            h.update(f.read(SAMPLE_BYTES))
    return h.hexdigest()[:16]


@dataclass(frozen=True)
class VodInfo:
    path: str
    hash: str
    size: int
    duration_s: float
    fps: Fraction
    width: int
    height: int
    video_codec: str
    has_audio: bool
    audio_rate: int | None

    def to_json(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "hash": self.hash,
            "size": self.size,
            "duration_s": self.duration_s,
            "fps": f"{self.fps.numerator}/{self.fps.denominator}",
            "width": self.width,
            "height": self.height,
            "video_codec": self.video_codec,
            "has_audio": self.has_audio,
            "audio_rate": self.audio_rate,
        }


def ffprobe_json(path: str | Path, *args: str) -> dict[str, Any]:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-of", "json", *args, str(path)],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    data: dict[str, Any] = json.loads(out)
    return data


def probe(path: str | Path) -> VodInfo:
    p = Path(path).resolve()
    data = ffprobe_json(p, "-show_streams", "-show_format")
    streams: list[dict[str, Any]] = data.get("streams", [])
    video = next((s for s in streams if s.get("codec_type") == "video"), None)
    if video is None:
        raise ValueError(f"{p} has no video stream")
    audio = next((s for s in streams if s.get("codec_type") == "audio"), None)
    rate = video.get("avg_frame_rate") or video.get("r_frame_rate") or "0/1"
    if rate in ("0/0", "0/1"):
        rate = video.get("r_frame_rate", "30/1")
    return VodInfo(
        path=str(p),
        hash=vod_hash(p),
        size=os.path.getsize(p),
        duration_s=float(data["format"]["duration"]),
        fps=parse_fps(rate),
        width=int(video["width"]),
        height=int(video["height"]),
        video_codec=str(video.get("codec_name", "?")),
        has_audio=audio is not None,
        audio_rate=int(audio["sample_rate"]) if audio is not None else None,
    )


def keyframe_interval(path: str | Path, *, start: float = 0.0, span: float = 20.0) -> float:
    """Median seconds between keyframes over a short span (decodes keyframes only)."""
    data = ffprobe_json(
        path,
        "-select_streams",
        "v:0",
        "-skip_frame",
        "nokey",
        "-read_intervals",
        f"{start}%+{span}",
        "-show_entries",
        "frame=pts_time",
    )
    frames: list[dict[str, Any]] = data.get("frames", [])
    times = sorted(float(f["pts_time"]) for f in frames if "pts_time" in f)
    gaps = sorted(b - a for a, b in zip(times, times[1:], strict=False))
    return gaps[len(gaps) // 2] if gaps else float("inf")
