"""Sound effects that repeat at visual events (M4.2, ADR 0023).

An editor reuses one effect sample for every zoom (a whoosh, a pop). Mixed under speech, the classifier
rarely hears it, but the sample is identical each time: the audio around two zooms shares it, and
whitened cross-correlation (GCC-PHAT) peaks where they line up. Effects placed at a fixed offset from
the zoom line up at a lag near zero (give or take the frame each zoom start was measured to); speech and
game audio around two different moments almost never do.

Which effect it is comes from matching each available effect (the pack's, the builtins) at those
events: a reference that used one of them matches it closely; one with its own sample gets the nearest.

Constants (checked on renders with known effects, eval/m42_measure_eval.py):
- `HALF_S`: each event's window is this long either side of it.
- `MATCH_LAG_S`: a correlation peak at a lag within this (a zoom start is measured to a 30 fps frame)...
- `MATCH_Z`: ...at least this many standard deviations over the correlation at lags `RING_S` away. The
  windows' taper makes the correlation swing widest near lag zero, so the spread is taken there, not over
  all lags. Independent noise peaks at 8 at most; random moment pairs in the eval renders reach 12
  0.8-1.6% of the time; a pop at two zooms scores 18-23, a whoosh under speech 3-9 (not found).
- `BAND_HZ`: the band compared (speech's low end and hum left out).
"""

# pyright: reportUnknownMemberType=false
from __future__ import annotations

import subprocess
from collections.abc import Sequence
from itertools import combinations
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

SR = 48000
HALF_S = 0.6
MATCH_Z = 12.0
MATCH_LAG_S = 0.05
RING_S = (0.08, 0.3)
BAND_HZ = (300.0, 16000.0)
MIN_RMS = 1e-4  # windows quieter than this (digital silence) can't be compared

F32 = npt.NDArray[np.float32]


def load_audio(video: Path, sr: int = SR) -> F32:
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(video), "-map", "0:a:0", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
        capture_output=True, check=False,
    ).stdout  # fmt: skip
    return (np.frombuffer(raw, dtype=np.int16) / 32768).astype(np.float32)


def _window(x: F32, t: float, sr: int) -> F32 | None:
    a, b = int((t - HALF_S) * sr), int((t + HALF_S) * sr)
    if a < 0 or b > len(x):
        return None
    w = x[a:b]
    if float(np.sqrt(np.mean(w * w))) < MIN_RMS:
        return None
    return (w * np.hanning(len(w))).astype(np.float32)


def _spectra(a: F32, b: F32, sr: int) -> tuple[npt.NDArray[np.complex128], npt.NDArray[np.float64], int]:
    n = 1 << int(np.ceil(np.log2(len(a) + len(b))))
    cross = np.fft.rfft(a.astype(np.float64), n) * np.conj(np.fft.rfft(b.astype(np.float64), n))
    freqs: npt.NDArray[np.float64] = np.fft.rfftfreq(n, 1 / sr)
    return cross.astype(np.complex128), freqs, n


def gcc_phat(a: F32, b: F32, sr: int = SR) -> tuple[float, float]:
    """(height of the peak within MATCH_LAG_S of lag zero, in standard deviations of the correlation
    around it; its lag in s, which moves `b` onto `a`)."""
    cross, f, n = _spectra(a, b, sr)
    r = cross / np.maximum(np.abs(cross), 1e-12)
    r[(f < BAND_HZ[0]) | (f > BAND_HZ[1])] = 0
    c = np.fft.irfft(r, n)
    c = np.concatenate([c[-len(b) + 1 :], c[: len(a)]])
    lags = (np.arange(len(c)) - len(b) + 1) / sr
    near = np.abs(lags) <= MATCH_LAG_S
    ring = (np.abs(lags) > RING_S[0]) & (np.abs(lags) <= RING_S[1])
    k = int(np.argmax(np.where(near, c, -np.inf)))
    return float(c[k]) / (float(np.std(c[ring])) + 1e-12), float(lags[k])


def repeated(x: F32, times: Sequence[float], sr: int = SR) -> dict[str, Any]:
    """Which events share a repeated sound with another event, and the matching pairs."""
    wins = [_window(x, t, sr) for t in times]
    pairs: list[tuple[int, int, float, float]] = []
    for i, j in combinations(range(len(times)), 2):
        a, b = wins[i], wins[j]
        if a is None or b is None:
            continue
        z, lag = gcc_phat(a, b, sr)
        if z >= MATCH_Z:
            pairs.append((i, j, round(z, 1), round(lag, 4)))
    hit = sorted({k for i, j, _, _ in pairs for k in (i, j)})
    out: dict[str, Any] = {
        "checked": sum(w is not None for w in wins),
        "share": round(len(hit) / len(times), 2) if times else None,
        "times": [round(float(times[k]), 3) for k in hit],
        "pairs": [[round(float(times[i]), 3), round(float(times[j]), 3), z, lag] for i, j, z, lag in pairs],
    }
    return out


def nearest_asset(x: F32, times: Sequence[float], assets: dict[str, Path], sr: int = SR) -> tuple[str, float] | None:
    """Which available effect it is: each asset's best normalized match near the matched events, averaged.
    A reference that used its own sample still gets the closest one; the score says how close."""
    best: tuple[str, float] | None = None
    for name, wav in sorted(assets.items()):
        if not wav.exists() or not times:
            continue
        tpl = load_audio(wav, sr)[: 2 * sr]
        if len(tpl) < sr // 50:
            continue
        score = float(np.mean([_match(x, tpl, t, sr) for t in times]))
        if best is None or score > best[1]:
            best = (name, round(score, 3))
    return best


def _match(x: F32, tpl: F32, t: float, sr: int) -> float:
    """Peak normalized cross-correlation of `tpl` against `x` within HALF_S of `t`."""
    a, b = max(0, int((t - HALF_S) * sr)), min(len(x), int((t + HALF_S) * sr) + len(tpl))
    seg = x[a:b]
    n = len(tpl)
    if len(seg) <= n:
        return 0.0
    size = 1 << int(np.ceil(np.log2(len(seg) + n)))
    c = np.fft.irfft(np.fft.rfft(seg, size) * np.conj(np.fft.rfft(tpl, size)), size)[: len(seg) - n + 1]
    norm = float(np.linalg.norm(tpl))
    energy = np.sqrt(np.maximum(np.convolve(seg * seg, np.ones(n), "valid"), 0.0)) * norm
    # digital silence would divide by ~0: a window quieter than MIN_RMS counts as that quiet
    return float(np.max(c / np.maximum(energy, MIN_RMS * np.sqrt(n) * norm)))
