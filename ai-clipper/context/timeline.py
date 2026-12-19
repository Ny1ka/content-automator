"""`context/timeline.json`: fixed windows (~20 s), each a few hundred bytes the model can read (§7.2).

Everything here is measured by code from the index. A window carries:
  text      transcript excerpt (trimmed), words = speech density
  energy    mean momentary loudness (LUFS) and its z-score against the whole VOD
  chat      message rate, its z-score and reaction mix (when a chat replay was indexed)
  events    audio event counts (loud spikes, ...)
  ocr       on-screen text that isn't a stream overlay (overlays sit in the same spot all stream)
  labels    top Apple Vision scene labels
  layout    full_cam / corner_cam / screen
  scene     visual cluster id from frame embeddings; `scenes` describes each cluster
  markers   Twitch stream markers that fall in the window; clips = viewer clips overlapping it
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
import numpy.typing as npt

from index.view import IndexView

VERSION = 1
WINDOW_S = 20.0
TEXT_CHARS = 240
OVERLAY_SHARE = 0.15  # an OCR position seen in more than this share of OCR'd frames is an overlay
SCENE_SIM = 0.85  # cosine similarity to join an existing visual cluster (calibrated on the ranking VOD)
MAX_SCENES = 12

F32 = npt.NDArray[np.float32]


View = IndexView  # anything with IndexView's surface (tests pass light fakes)


@dataclass(frozen=True)
class Window:
    i: int
    start: float
    end: float


def windows_for(duration: float, window_s: float = WINDOW_S) -> list[Window]:
    n = max(1, int(np.ceil(duration / window_s)))
    return [Window(i, round(i * window_s, 3), round(min(duration, (i + 1) * window_s), 3)) for i in range(n)]


def _excerpt(words: list[str]) -> str:
    text = re.sub(r"\s+", " ", " ".join(w.strip() for w in words)).strip()
    if len(text) <= TEXT_CHARS:
        return text
    cut = text[:TEXT_CHARS].rsplit(" ", 1)[0]
    return cut + " …"


def _z(x: npt.NDArray[np.float64]) -> npt.NDArray[np.float64]:
    sd = float(x.std())
    return (x - float(x.mean())) / sd if sd > 1e-9 else np.zeros_like(x)


def overlay_positions(rows: list[dict[str, Any]]) -> set[tuple[int, int]]:
    """Grid cells (5% of the frame) where text shows up in many frames: follower counts, handles, sub goals."""
    frames = [r for r in rows if "text" in r]
    if not frames:
        return set()
    seen: Counter[tuple[int, int]] = Counter()
    for r in frames:
        seen.update({_cell(t) for t in r["text"]})
    return {c for c, k in seen.items() if k > OVERLAY_SHARE * len(frames)}


def _cell(t: Sequence[Any]) -> tuple[int, int]:
    return int(float(t[2]) * 20), int(float(t[3]) * 20)


def scene_clusters(emb: F32, t: F32, wins: list[Window]) -> tuple[list[int], F32]:
    """Leader clustering of per-window mean embeddings (deterministic, no k to pick).

    Returns a cluster id per window (-1 when the window has no frames) and the unit-length window means.
    """
    dim = emb.shape[1] if emb.ndim == 2 else 0
    means = np.zeros((len(wins), dim), np.float32)
    if not len(wins) or not dim:
        return [-1] * len(wins), means
    width = wins[0].end - wins[0].start or WINDOW_S
    idx = np.minimum((t // width).astype(int), len(wins) - 1)
    has = np.zeros(len(wins), bool)
    for i in range(len(wins)):
        rows = emb[idx == i]
        if len(rows):
            means[i] = rows.mean(0)
            has[i] = True
    means /= np.linalg.norm(means, axis=1, keepdims=True) + 1e-9
    cents: list[F32] = []
    labels: list[int] = []
    for i, x in enumerate(means):
        if not has[i]:
            labels.append(-1)
            continue
        if cents:
            c = np.stack(cents)
            sims = (c @ x) / (np.linalg.norm(c, axis=1) + 1e-9)
            j = int(sims.argmax())
            if sims[j] >= SCENE_SIM or len(cents) >= MAX_SCENES:
                cents[j] = cents[j] + x
                labels.append(j)
                continue
        cents.append(x.copy())
        labels.append(len(cents) - 1)
    return labels, means


def build_timeline(view: View, *, window_s: float = WINDOW_S) -> dict[str, Any]:
    wins = windows_for(view.duration, window_s)
    n = len(wins)

    def slot(t: float) -> int:
        return min(n - 1, max(0, int(t // window_s)))

    # transcript
    texts: list[list[str]] = [[] for _ in wins]
    for w in view.words:
        texts[slot(w.start)].append(w.text)

    # loudness (10 Hz)
    lm = np.asarray(view.loudness, dtype=np.float64)
    lufs = np.full(n, -70.0)
    for wi in wins:
        seg = lm[int(wi.start * 10) : int(wi.end * 10)]
        seg = seg[seg > -69]
        if len(seg):
            lufs[wi.i] = float(seg.mean())
    energy_z = _z(lufs)

    # audio events
    events: list[Counter[str]] = [Counter() for _ in wins]
    for e in view.audio_events:
        events[slot(float(e["start"]))][str(e["type"])] += 1

    # vision: OCR minus overlays, labels
    rows = view.vision_rows
    overlays = overlay_positions(rows)
    ocr: list[Counter[str]] = [Counter() for _ in wins]
    labels: list[dict[str, float]] = [{} for _ in wins]
    for r in rows:
        k = slot(float(r["t"]))
        for t in r.get("text", []):
            s = re.sub(r"\s+", " ", str(t[0])).strip()
            if len(s) >= 4 and sum(ch.isalnum() for ch in s) >= 3 and _cell(t) not in overlays:
                ocr[k][s] += 1
        for lab, conf in r.get("labels", []):
            labels[k][str(lab)] = labels[k].get(str(lab), 0.0) + float(conf)

    # scenes
    scene = [-1] * n
    emb = view.embeddings
    if emb is not None:
        scene, _ = scene_clusters(emb[0], emb[1], wins)

    # twitch
    chat_rate = chat_z = None
    chat_mix: list[dict[str, int]] = [{} for _ in wins]
    if view.has("chat.json"):
        chat: dict[str, Any] = view.read_json("chat.json")
        rate = np.asarray(chat.get("rate") or [], dtype=np.float64)
        per = np.array([rate[int(w.start) : int(np.ceil(w.end))].mean() if len(rate) > w.start else 0.0 for w in wins])
        chat_rate, chat_z = per, _z(per)
        for cat, series in (chat.get("categories") or {}).items():
            arr = np.asarray(series, dtype=np.float64)
            for w in wins:
                c = int(arr[int(w.start) : int(np.ceil(w.end))].sum())
                if c:
                    chat_mix[w.i][str(cat)] = c
    markers: list[list[str]] = [[] for _ in wins]
    clip_hits = [0] * n
    if view.has("twitch.json"):
        tw: dict[str, Any] = view.read_json("twitch.json")
        for m in tw.get("markers") or []:
            markers[slot(float(m["t"]))].append(str(m.get("text") or "marker")[:60])
        for c in tw.get("clips") or []:
            a, b = float(c["vod_offset"]), float(c["vod_offset"]) + float(c.get("duration", 30))
            for w in wins:
                if w.start < b and a < w.end:
                    clip_hits[w.i] += 1

    out: list[dict[str, Any]] = []
    for w in wins:
        row: dict[str, Any] = {
            "i": w.i,
            "start": w.start,
            "end": w.end,
            "text": _excerpt(texts[w.i]),
            "words": len(texts[w.i]),
            "energy": {"lufs": round(float(lufs[w.i]), 1), "z": round(float(energy_z[w.i]), 2)},
        }
        if chat_rate is not None and chat_z is not None:
            row["chat"] = {
                "rate": round(float(chat_rate[w.i]), 2),
                "z": round(float(chat_z[w.i]), 2),
                "mix": chat_mix[w.i],
            }
        if events[w.i]:
            row["events"] = dict(events[w.i])
        if ocr[w.i]:
            row["ocr"] = [s for s, _ in ocr[w.i].most_common(4)]
        if labels[w.i]:
            row["labels"] = [s for s, _ in sorted(labels[w.i].items(), key=lambda kv: -kv[1])[:3]]
        row["layout"] = view.layout_at((w.start + w.end) / 2)
        row["scene"] = scene[w.i]
        if markers[w.i]:
            row["markers"] = markers[w.i]
        if clip_hits[w.i]:
            row["clips"] = clip_hits[w.i]
        out.append(row)

    scenes: list[dict[str, Any]] = []
    for sid in sorted({s for s in scene if s >= 0}):
        members = [r for r in out if r["scene"] == sid]
        lab: Counter[str] = Counter(x for r in members for x in r.get("labels", []))
        lay: Counter[str] = Counter(str(r["layout"]) for r in members)
        scenes.append(
            {
                "id": sid,
                "windows": len(members),
                "labels": [s for s, _ in lab.most_common(4)],
                "layout": lay.most_common(1)[0][0],
            }
        )
    return {"version": VERSION, "window_s": window_s, "duration": view.duration, "scenes": scenes, "windows": out}
