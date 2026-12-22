"""Tier 0 clip finding (§7.4 steps 1-2): score windows from free signals, NMS, top-K candidates.

No model calls. Phase 3 adds chat/viewer-clip signals and the per-candidate model call. Weights are still
starting values. The M3.5 eval (ADR 0020) could not tune them: the labelled VOD survives only as a
transcript (no audio, shots or chat) and has 4 labels, too few to fit 7 weights without overfitting.
"""

# numpy's overloaded stubs report Unknown members under strict mode.
# pyright: reportUnknownMemberType=false

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np
import numpy.typing as npt

from index.cues import CUE_PHRASES, norm
from index.view import IndexView

F64 = npt.NDArray[np.float64]

DEFAULT_WEIGHTS: dict[str, float] = {"loud": 1.0, "spike": 1.5, "cue": 1.0, "speech": 0.4, "cuts": 0.3}
# Twitch signals (M3.1). All zeros (so no effect on ranking) for VODs without chat or viewer clips.
# Untuned starting weights: no labelled VOD has chat yet (ADR 0020).
TWITCH_WEIGHTS: dict[str, float] = {"chat": 1.5, "clips": 2.0}
REACTIONS = ("laugh", "hype", "shock")
# Sound events (ADR 0022). All zeros for indexes without the sounds stage. Starting weights; ADR 0022 has
# the eval on the ranking VOD that kept them.
SOUND_WEIGHTS: dict[str, float] = {"laugh": 2.0, "scream": 1.5, "gasp": 0.8, "cheer": 1.0}


def all_weights() -> dict[str, float]:
    return {**DEFAULT_WEIGHTS, **TWITCH_WEIGHTS, **SOUND_WEIGHTS}


@dataclass(frozen=True)
class Candidate:
    rank: int
    start: float
    end: float
    score: float
    signals: dict[str, float]
    cues: list[str]
    snippet: str
    reason: str = ""
    extra: dict[str, Any] = field(default_factory=lambda: dict[str, Any]())

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


def _z(x: F64) -> F64:
    sd = float(x.std())
    return (x - float(x.mean())) / sd if sd > 1e-9 else np.zeros_like(x)


def per_second_signals(view: IndexView) -> tuple[dict[str, F64], dict[int, list[str]]]:
    n = max(1, int(np.ceil(view.duration)))
    sig: dict[str, F64] = {k: np.zeros(n) for k in all_weights()}
    cue_hits: dict[int, list[str]] = {}
    if view.has("loudness_m.npy"):
        lm = view.loudness.astype(np.float64)
        if len(lm):
            # LU above a 30 s rolling median, max per second
            from index.stages import rolling_median

            base = rolling_median(lm.astype(np.float32), 300).astype(np.float64)
            above = np.clip(lm - base, 0, None)
            m = min(n, len(above) // 10)
            sig["loud"][:m] = above[: m * 10].reshape(m, 10).max(axis=1)
        for e in view.audio_events:
            a, b = int(e["start"]), int(np.ceil(e["end"]))
            sig["spike"][a : min(n, b + 1)] += float(e["delta_lu"]) / 10.0
    words = view.words if view.has("transcript.json") else []
    for w in words:
        s = min(n - 1, int(w.start))
        sig["speech"][s] += 1.0
    # cue phrases over a sliding 4-word window
    texts = [norm(w.text) for w in words]
    for i, w in enumerate(words):
        window = " ".join(texts[i : i + 4])
        for phrase, wt in CUE_PHRASES.items():
            if window.startswith(phrase + " ") or window == phrase:
                s = min(n - 1, int(w.start))
                sig["cue"][s] += wt
                cue_hits.setdefault(s, []).append(phrase)
    if view.has("shots.json"):
        for a, _ in view.shots[1:]:
            sig["cuts"][min(n - 1, int(a))] += 1.0
    _twitch_signals(view, sig, n)
    _sound_signals(view, sig, n)
    return sig, cue_hits


def _sound_signals(view: IndexView, sig: dict[str, F64], n: int) -> None:
    series = view.sounds
    if series is None:
        return
    from index.sounds import signal

    for kind in SOUND_WEIGHTS:
        s = signal(series, kind)[:n]
        sig[kind][: len(s)] = s


def _twitch_signals(view: IndexView, sig: dict[str, F64], n: int) -> None:
    """Chat: messages above a 2-minute rolling median, plus reaction emotes counted double.
    Clips: each viewer clip adds log(1 + views) + 1 across its span (viewers already picked it)."""
    if view.has("chat.json"):
        chat: dict[str, Any] = view.read_json("chat.json")
        rate = np.asarray(chat.get("rate") or [], dtype=np.float64)[:n]
        if len(rate):
            from index.stages import rolling_median

            base = rolling_median(rate.astype(np.float32), 120).astype(np.float64)
            react = np.zeros(len(rate))
            cats: dict[str, list[float]] = chat.get("categories") or {}
            for c in REACTIONS:
                series = np.asarray(cats.get(c, [0.0] * len(rate)), dtype=np.float64)[: len(rate)]
                react[: len(series)] += series
            sig["chat"][: len(rate)] = np.clip(rate - base, 0, None) + 2.0 * react
    if view.has("twitch.json"):
        clips: list[dict[str, Any]] = view.read_json("twitch.json").get("clips") or []
        for c in clips:
            a = int(float(c["vod_offset"]))
            b = int(np.ceil(float(c["vod_offset"]) + float(c.get("duration", 30))))
            sig["clips"][max(0, a) : min(n, b)] += float(np.log1p(float(c.get("views", 0)))) + 1.0


def find_candidates(
    view: IndexView,
    *,
    k: int = 15,
    window_s: int = 30,
    min_len: float = 15.0,
    max_len: float = 60.0,
    weights: dict[str, float] | None = None,
) -> list[Candidate]:
    w = {**all_weights(), **(weights or {})}
    sig, cue_hits = per_second_signals(view)
    n = len(next(iter(sig.values())))
    total = np.zeros(n)
    for name, series in sig.items():
        total += w.get(name, 0.0) * _z(series)
    kernel = np.ones(window_s)
    win = np.convolve(total, kernel, mode="valid") if n >= window_s else np.array([total.sum()])
    order = np.argsort(-win)
    taken: list[tuple[int, int]] = []
    picks: list[int] = []
    for idx in order.tolist():
        a, b = int(idx), int(idx) + window_s
        if any(a < tb and ta < b for ta, tb in taken):
            continue
        taken.append((a - window_s // 2, b + window_s // 2))  # keep candidates apart
        picks.append(a)
        if len(picks) >= k:
            break
    segs = _sentence_bounds(view)
    out: list[Candidate] = []
    for rank, a in enumerate(picks, start=1):
        start, end = _snap(float(a), float(a + window_s), segs, min_len, max_len, view.duration)
        sl = slice(int(start), int(np.ceil(end)))
        signals = {name: round(float(series[sl].sum()), 2) for name, series in sig.items()}
        cues = sorted({c for s in range(int(start), int(np.ceil(end))) for c in cue_hits.get(s, [])})
        snippet = " ".join(x.text for x in view.words_between(start, end))[:400] if view.has("transcript.json") else ""
        top = max(signals, key=lambda key: w.get(key, 0) * signals[key]) if signals else ""
        out.append(
            Candidate(
                rank=rank,
                start=round(start, 2),
                end=round(end, 2),
                score=round(float(win[a]), 3),
                signals=signals,
                cues=cues,
                snippet=snippet,
                reason=f"strongest signal: {top}",
            )
        )
    return out


def _sentence_bounds(view: IndexView) -> list[tuple[float, float]]:
    if not view.has("transcript.json"):
        return []
    raw = view.read_json("transcript.json")["segments"]
    return [(float(s[0]), float(s[1])) for s in raw]


def _snap(
    start: float, end: float, segs: list[tuple[float, float]], min_len: float, max_len: float, dur: float
) -> tuple[float, float]:
    """Extend to transcript segment edges so clips don't start or end mid-sentence, within length limits."""
    for a, b in segs:
        if a <= start < b and end - a <= max_len:
            start = a
        if a < end <= b and b - start <= max_len:
            end = b
    if end - start < min_len:
        pad = (min_len - (end - start)) / 2
        start, end = start - pad, end + pad
    start = max(0.0, start)
    end = min(dur, max(end, start + 1.0))
    return start, end


def search_transcript(view: IndexView, query: str, *, context_s: float = 8.0, limit: int = 20) -> list[dict[str, Any]]:
    """Case-insensitive phrase search over the transcript with a little context."""
    q = norm(query).split()
    if not q:
        return []
    words = view.words
    texts = [norm(w.text) for w in words]
    hits: list[dict[str, Any]] = []
    for i in range(len(words) - len(q) + 1):
        if texts[i : i + len(q)] == q:
            t = words[i].start
            ctx = " ".join(w.text for w in view.words_between(t - context_s / 2, t + context_s))
            hits.append({"t": round(t, 2), "text": ctx})
            if len(hits) >= limit:
                break
    return hits
