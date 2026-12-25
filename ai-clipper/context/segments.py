"""Segments: group timeline windows where the activity changes (§7.2), then label each from a short summary.

Boundaries are code, the model only names segments:
  1. Lexical cohesion (TextTiling, Hearst 1997): vocabulary in the windows before a gap vs. after it.
     A game switch changes the words people say ("loot", "storm" → "operator", "defuse").
  2. Visual cohesion: mean frame embeddings before vs. after (a scene change).
  3. Stream markers are hard boundaries; layout flips (full cam ↔ corner cam) are not, streamers toggle
     those every few minutes.
Each gap gets a depth score per signal (how far it dips below the peaks on either side). Gaps whose
combined depth clears `mean + DEPTH_SD * sd` become boundaries, strongest first, keeping every
segment at least `MIN_SEGMENT_S` long. A boundary then snaps to the quietest moment within
`SNAP_S`, so it lands between sentences rather than mid-word.
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Sequence
from typing import Any

import numpy as np
import numpy.typing as npt

from .timeline import F32, View, windows_for

BLOCK = 6  # windows on each side of a gap (2 min at 20 s)
MIN_SEGMENT_S = 300.0
DEPTH_SD = 1.0
VISUAL_WEIGHT = 0.5
SNAP_S = 30.0

F64 = npt.NDArray[np.float64]

STOP = frozenset(
    """the and that this with you your for are was were but not have has had they them their what when
    where who why how just like yeah okay know think going gonna wanna really there here then than
    about because from into out get got can could would should will all some any one two three him
    her his she he its it's i'm you're that's don't didn't dont didnt bro dude man guys right well
    also very even still much more most only over make made want need see say said look come came""".split()
)
_TOKEN = re.compile(r"[a-z][a-z']{2,}")


def tokens(text: str) -> list[str]:
    return [t for t in _TOKEN.findall(text.lower()) if t not in STOP]


def _cos(a: Counter[str], b: Counter[str]) -> float:
    if not a or not b:
        return 0.0
    dot = sum(v * b.get(k, 0) for k, v in a.items())
    na = float(np.sqrt(sum(v * v for v in a.values())))
    nb = float(np.sqrt(sum(v * v for v in b.values())))
    return dot / (na * nb) if na and nb else 0.0


def depth_scores(sim: F64) -> F64:
    """Hearst's depth: for each gap, climb to the highest similarity on the left and on the right."""
    out = np.zeros_like(sim)
    for g in range(len(sim)):
        left = g
        while left > 0 and sim[left - 1] >= sim[left]:
            left -= 1
        right = g
        while right < len(sim) - 1 and sim[right + 1] >= sim[right]:
            right += 1
        out[g] = (sim[left] - sim[g]) + (sim[right] - sim[g])
    return out


def lexical_similarity(win_tokens: Sequence[Counter[str]], block: int = BLOCK) -> F64:
    """Similarity across gap g (between window g-1 and g), for g = 1..n-1."""
    n = len(win_tokens)
    sim = np.zeros(max(0, n - 1))
    for g in range(1, n):
        a: Counter[str] = Counter()
        b: Counter[str] = Counter()
        for c in win_tokens[max(0, g - block) : g]:
            a.update(c)
        for c in win_tokens[g : g + block]:
            b.update(c)
        sim[g - 1] = _cos(a, b)
    return sim


def visual_similarity(means: F32, block: int = BLOCK) -> F64:
    n = len(means)
    sim = np.ones(max(0, n - 1))
    if not means.size:
        return sim
    for g in range(1, n):
        a = means[max(0, g - block) : g].sum(0)
        b = means[g : g + block].sum(0)
        na, nb = float(np.linalg.norm(a)), float(np.linalg.norm(b))
        if na > 1e-9 and nb > 1e-9:
            sim[g - 1] = float(a @ b) / (na * nb)
    return sim


def pick_boundaries(depth: F64, starts: Sequence[float], duration: float, forced: Sequence[float] = ()) -> list[float]:
    """Gap g (window g starts at starts[g]) → boundary time. Strongest first, min segment length kept."""
    chosen = sorted({float(t) for t in forced if 0 < t < duration})
    if len(depth):
        cut = float(depth.mean() + DEPTH_SD * depth.std())
        for g in np.argsort(-depth, kind="stable"):
            if depth[g] <= cut or depth[g] <= 1e-6:
                break
            t = float(starts[g + 1])
            edges = [0.0, *chosen, duration]
            if all(abs(t - e) >= MIN_SEGMENT_S for e in edges):
                chosen = sorted([*chosen, t])
    return chosen


def snap(t: float, gaps: Sequence[tuple[float, float]], window: float = SNAP_S) -> float:
    """Move a boundary to the middle of the longest speech gap within ±window seconds."""
    best: tuple[float, float] | None = None
    for a, b in gaps:
        mid = (a + b) / 2
        if abs(mid - t) <= window and (best is None or b - a > best[1] - best[0]):
            best = (a, b)
    return round((best[0] + best[1]) / 2, 2) if best else t


def speech_gaps(view: View, min_gap: float = 0.6) -> list[tuple[float, float]]:
    words = view.words
    out: list[tuple[float, float]] = []
    for prev, nxt in zip(words, words[1:], strict=False):
        end = float(getattr(prev, "end", prev.start))
        if nxt.start - end >= min_gap:
            out.append((end, float(nxt.start)))
    return out


def segment_bounds(view: View, timeline: dict[str, Any], means: F32 | None = None) -> list[tuple[float, float]]:
    duration = float(timeline["duration"])
    rows: list[dict[str, Any]] = timeline["windows"]
    win_tokens = [Counter(tokens(str(r["text"]))) for r in rows]
    # the timeline keeps only an excerpt; the full words give TextTiling more to work with
    full: list[Counter[str]] = [Counter() for _ in rows]
    width = float(timeline["window_s"])
    for w in view.words:
        full[min(len(rows) - 1, int(w.start // width))].update(tokens(w.text))
    win_tokens = [f or t for f, t in zip(full, win_tokens, strict=True)]
    depth = depth_scores(lexical_similarity(win_tokens))
    if means is not None and means.size and len(depth):
        depth = depth + VISUAL_WEIGHT * depth_scores(visual_similarity(means))
    forced = [r["start"] for r in rows if r.get("markers")]
    starts = [float(r["start"]) for r in rows]
    cuts = pick_boundaries(depth, starts, duration, forced)
    gaps = speech_gaps(view)
    cuts = [c if c in forced else snap(c, gaps) for c in cuts]
    edges = [0.0, *cuts, duration]
    return [(round(a, 2), round(b, 2)) for a, b in zip(edges, edges[1:], strict=False) if b > a]


def window_means(view: View, window_s: float) -> F32 | None:
    emb = view.embeddings
    if emb is None:
        return None
    from .timeline import scene_clusters

    _, means = scene_clusters(emb[0], emb[1], windows_for(view.duration, window_s))
    return means
