"""The index pipeline: stage list, default params, entry point."""

from __future__ import annotations

from collections.abc import Mapping
from pathlib import Path
from typing import Any

from . import stages as s
from .paths import index_root
from .runner import ProgressFn, Stage, StageRecord, run_stages
from .vod import VodInfo, probe

DEFAULT_PARAMS: dict[str, Any] = {
    "jobs": 4,
    "proxy_fps": 2,
    "proxy_height": 360,
    "proxy_segment_s": 300,
    "transcript_path": None,
    "twitch_vod": None,
    "chat_path": None,
    "chat_sig": None,  # size:mtime of the chat file, so an updated export re-runs the stage
    "whisper_model": "medium",
    "scdet_threshold": 10.0,
    "vision_faces_every": 1,
    "vision_ocr_every": 4,
    "vision_print_every": 1,
    "vision_classify_every": 4,
    "vision_ocr_accurate": False,  # references: True (small caption text)
    "context_window_s": 20.0,
    "ai_tiers": None,  # model tiers for segment labels, from Settings; None = rules only
}

STAGES: tuple[Stage, ...] = (
    Stage("proxy", 1, s.stage_proxy, params=("proxy_fps", "proxy_height"), outputs=("proxy.mp4",)),
    Stage("audio", 1, s.stage_audio, outputs=("audio.wav",)),
    Stage(
        "transcript", 1, s.stage_transcript, params=("transcript_path", "whisper_model"), outputs=("transcript.json",)
    ),
    Stage("silences", 1, s.stage_silences, outputs=("silences.json",)),
    Stage("loudness", 2, s.stage_loudness, deps=("audio",), outputs=("loudness_m.npy", "audio_events.json")),
    Stage("sounds", 1, s.stage_sounds, deps=("audio",), optional=True, outputs=("sounds.json", "sounds.npy")),
    Stage("shots", 1, s.stage_shots, deps=("proxy",), params=("scdet_threshold",), outputs=("shots.json",)),
    Stage(
        "vision",
        1,
        s.stage_vision,
        deps=("proxy",),
        optional=True,
        # vision_ocr_accurate is read but not hashed: adding it would re-run vision on every VOD index.
        # Only references (indexed in their own folder) turn it on.
        params=("vision_faces_every", "vision_ocr_every", "vision_print_every", "vision_classify_every"),
        outputs=("vision.jsonl",),
    ),
    Stage("layout", 2, s.stage_layout, deps=("vision",), optional=True, outputs=("layout.json",)),
    Stage(
        "twitch",
        3,  # 2 (M5.4): also keeps the chat messages, for chat-card callbacks. 3: in the recording's own time
        s.stage_twitch,
        optional=True,
        params=("twitch_vod", "chat_path", "chat_sig"),
        outputs=("twitch.json",),
    ),
    Stage(
        "context",
        1,
        s.stage_context,
        deps=("transcript", "loudness"),
        after=("vision", "layout", "twitch", "shots", "sounds"),
        optional=True,
        params=("context_window_s", "ai_tiers"),
        outputs=("context/timeline.json", "context/segments.json"),
    ),
)


def index_dir(vod: VodInfo) -> Path:
    return index_root() / vod.hash


def index_vod(
    path: str | Path,
    *,
    params: Mapping[str, Any] | None = None,
    only: set[str] | None = None,
    force: set[str] | None = None,
    progress: ProgressFn | None = None,
    root: Path | None = None,
) -> tuple[VodInfo, Path, dict[str, StageRecord]]:
    vod = probe(path)
    merged = {**DEFAULT_PARAMS, **(params or {})}
    out = (root / vod.hash) if root is not None else index_dir(vod)
    kwargs: dict[str, Any] = {"only": only, "force": force}
    if progress is not None:
        kwargs["progress"] = progress
    records = run_stages(vod, out, STAGES, merged, **kwargs)
    return vod, out, records
