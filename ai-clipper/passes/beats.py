"""A small beat tracker for music beds: onset envelope → tempo by autocorrelation → best phase.

Good enough to nudge cuts onto beats within a few frames; not a general MIR tool. No new dependency:
FFmpeg decodes, numpy does the rest.
"""

# numpy's overloaded stubs report Unknown members under strict mode.
# pyright: reportUnknownMemberType=false

from __future__ import annotations

import subprocess
from pathlib import Path

import numpy as np
import numpy.typing as npt

SR = 11025
HOP = 256  # ~23 ms
WIN = 1024
F64 = npt.NDArray[np.float64]


def decode(path: Path, *, max_s: float | None = None) -> F64:
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-i", str(path)]
    if max_s:
        cmd += ["-t", f"{max_s:.2f}"]
    cmd += ["-ac", "1", "-ar", str(SR), "-f", "f32le", "-"]
    r = subprocess.run(cmd, capture_output=True, check=True)
    return np.frombuffer(r.stdout, dtype=np.float32).astype(np.float64)


def onset_envelope(x: F64) -> F64:
    n = max(0, (len(x) - WIN) // HOP + 1)
    if n < 2:
        return np.zeros(0)
    frames = np.lib.stride_tricks.sliding_window_view(x, WIN)[::HOP][:n]
    energy = np.log1p(1000 * np.sqrt((frames**2).mean(axis=1)))
    flux = np.clip(np.diff(energy, prepend=energy[0]), 0, None)
    return flux - flux.mean()


def tempo_period(env: F64, lo_bpm: float = 60, hi_bpm: float = 180) -> int:
    """Beat period in hops; autocorrelation weighted toward ~120 BPM (log-Gaussian prior)."""
    fps = SR / HOP
    lags = np.arange(int(fps * 60 / hi_bpm), int(fps * 60 / lo_bpm) + 1)
    if len(env) <= lags[-1] + 1:
        return int(fps * 0.5)
    ac = np.array([float(env[:-lag] @ env[lag:]) for lag in lags])
    bpm = 60 * fps / lags
    prior = np.exp(-0.5 * (np.log2(bpm / 120.0) / 0.9) ** 2)
    return int(lags[int(np.argmax(ac * prior))])


def beat_times(x: F64) -> list[float]:
    env = onset_envelope(x)
    if len(env) < 8:
        return []
    period = tempo_period(env)
    phase = int(np.argmax([env[p::period].sum() for p in range(period)]))
    return [round(i * HOP / SR, 4) for i in range(phase, len(env), period)]


def track_beats(path: Path, *, max_s: float | None = None) -> list[float]:
    return beat_times(decode(path, max_s=max_s))


def probe_duration(path: Path) -> float:
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(r.stdout.strip())
