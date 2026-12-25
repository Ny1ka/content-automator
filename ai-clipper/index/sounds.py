"""Sound events from Apple's built-in classifier (SoundAnalysis `version1`, 303 classes; ADR 0022).

The Swift helper (`index/sound_helper/main.swift`) emits one row per 1 s window, hop 0.5 s:
`{"t": start_s, "d": 1.0, "c": {class: confidence}}` for every class at or above `HELPER_MIN`. This module
folds the classes into the few kinds that mark a moment (a laugh, a scream, a gasp, a cheer) and turns
the rows into a per-second score per kind and merged events.

Constants: starting values, picked from the 142-min ranking VOD (eval/vods), not fitted:
- `THRESHOLD`: a confidence at which the class was clearly audible when spot-checked there. At 0.5, laughter
  fired in 134 windows (about 67 s of 142 min) and screaming in 28. "sigh" fired in 447 windows (mic
  breathing) and is left out. ADR 0022 has the measured effect on Detect Clips.
- `MERGE_GAP_S`: windows of one kind closer than this become one event.
"""

from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Any

import numpy as np
import numpy.typing as npt

CLASSIFIER = "apple-soundanalysis-v1"
HELPER_WINDOW_S = 1.0
HELPER_OVERLAP = 0.5
HELPER_MIN = 0.15

KINDS: dict[str, tuple[str, ...]] = {
    "laugh": ("laughter", "belly_laugh", "giggling", "chuckle_chortle", "snicker"),
    "scream": ("screaming", "shout", "yell", "battle_cry", "children_shouting"),
    "gasp": ("gasp",),
    "cheer": ("cheering", "applause", "crowd"),
}
THRESHOLD: dict[str, float] = {"laugh": 0.5, "scream": 0.4, "gasp": 0.5, "cheer": 0.5}
MERGE_GAP_S = 1.0
KIND_ORDER = tuple(KINDS)


def kind_scores(classes: dict[str, float]) -> dict[str, float]:
    """The strongest class confidence per kind in one window."""
    return {k: max((float(classes.get(c, 0.0)) for c in names), default=0.0) for k, names in KINDS.items()}


def per_second(rows: Iterable[dict[str, Any]], duration_s: float) -> npt.NDArray[np.float32]:
    """[seconds, kinds]: the highest confidence of each kind in any window touching that second."""
    n = max(1, math.ceil(duration_s))
    out = np.zeros((n, len(KIND_ORDER)), dtype=np.float32)
    for r in rows:
        a = int(float(r["t"]))
        b = min(n, max(a + 1, math.ceil(float(r["t"]) + float(r.get("d", HELPER_WINDOW_S)))))
        if a >= n:
            continue
        s = kind_scores(r.get("c") or {})
        for j, k in enumerate(KIND_ORDER):
            if s[k] > 0:
                out[a:b, j] = np.maximum(out[a:b, j], s[k])
    return out


def events(rows: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    """Windows over each kind's threshold, merged across gaps under MERGE_GAP_S, sorted by start."""
    open_: dict[str, dict[str, Any]] = {}
    done: list[dict[str, Any]] = []
    for r in sorted(rows, key=lambda x: float(x["t"])):
        t, d = float(r["t"]), float(r.get("d", HELPER_WINDOW_S))
        for k, v in kind_scores(r.get("c") or {}).items():
            if v < THRESHOLD[k]:
                continue
            cur = open_.get(k)
            if cur is not None and t - cur["end"] <= MERGE_GAP_S:
                cur["end"] = max(cur["end"], t + d)
                cur["peak"] = max(cur["peak"], v)
            else:
                if cur is not None:
                    done.append(cur)
                open_[k] = {"type": k, "start": t, "end": t + d, "peak": v}
    done += open_.values()
    for e in done:
        e["start"], e["end"], e["peak"] = round(e["start"], 2), round(e["end"], 2), round(e["peak"], 3)
    return sorted(done, key=lambda e: (e["start"], e["type"]))


def signal(series: npt.NDArray[np.float32], kind: str) -> npt.NDArray[np.float64]:
    """Per-second strength of one kind: confidence above its threshold, else 0."""
    j = KIND_ORDER.index(kind)
    col = series[:, j].astype(np.float64)
    return col * (col >= THRESHOLD[kind])
