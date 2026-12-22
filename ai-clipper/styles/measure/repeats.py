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

With many events, pairs waste what they have in common. From `COHERENT_MIN` events, the windows are
lined up on the one that matches the rest best, and each is matched against the average of all the
others (leave-one-out): speech averages away while the reused sample adds up.
- The others are lined up on the one that matches them best, chosen without the event being scored.
  Otherwise the choice inflates the score where nothing repeats.
- The match is weighted, per frequency, by how consistently the others share their sound there
  (`COHERENCE_SMOOTH`). That puts the weight where the effect is, not where speech is.
- A hit needs `COHERENT_Z` and must beat every score of the same procedure on `NULL_RUNS` sets of random
  moments from the same audio.

eval/sfx_under_speech_eval.py mixes the builtin effects under four minutes of the ranking VOD's
speech:
- The pop is found at 90–100% of 10–20 events down to −18 dB.
- The whoosh is found at 70–100% at −6 dB, and only about a quarter at −12 dB.
- Without the effect, nothing is found.

Three events gain nothing over pairs, so below `COHERENT_MIN` pairs are used.
`repeated_across` pools events from several references, since a creator reuses the same sample in every
video.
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
COHERENT_MIN = 5
COHERENT_Z = 14.0
COHERENT_MAX = 40  # events used at most (the alignment compares every pair)
NULL_RUNS = 4
COHERENCE_SMOOTH = 64  # FFT bins (about 23 Hz) the coherence is averaged over
NULL_AWAY_S = 1.3  # random moments at least this far from any event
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


def gcc_phat(a: F32, b: F32, sr: int = SR, weight: npt.NDArray[np.float64] | None = None) -> tuple[float, float]:
    """(height of the peak within MATCH_LAG_S of lag zero, in standard deviations of the correlation
    around it; its lag in s, which moves `b` onto `a`)."""
    cross, f, n = _spectra(a, b, sr)
    r = cross / np.maximum(np.abs(cross), 1e-12)
    r[(f < BAND_HZ[0]) | (f > BAND_HZ[1])] = 0
    if weight is not None:
        r = r * weight
    c = np.fft.irfft(r, n)
    c = np.concatenate([c[-len(b) + 1 :], c[: len(a)]])
    lags = (np.arange(len(c)) - len(b) + 1) / sr
    near = np.abs(lags) <= MATCH_LAG_S
    ring = (np.abs(lags) > RING_S[0]) & (np.abs(lags) <= RING_S[1])
    k = int(np.argmax(np.where(near, c, -np.inf)))
    return float(c[k]) / (float(np.std(c[ring])) + 1e-12), float(lags[k])


def _segment(x: F32, t: float, sr: int, half: float) -> F32 | None:
    a, b = int((t - half) * sr), int((t + half) * sr)
    if a < 0 or b > len(x):
        return None
    w = x[a:b]
    return w if float(np.sqrt(np.mean(w * w))) >= MIN_RMS else None


def coherent(segs: Sequence[F32 | None], sr: int = SR) -> list[float | None]:
    """Leave-one-out z per event (None where it couldn't be checked). Each segment is HALF_S + MATCH_LAG_S
    either side of its event, so it can be shifted onto the others."""
    idx = [i for i, s in enumerate(segs) if s is not None][:COHERENT_MAX]
    out: list[float | None] = [None] * len(segs)
    if len(idx) < 2:
        return out
    m, n = int(MATCH_LAG_S * sr), int(2 * HALF_S * sr)
    taper = np.hanning(n).astype(np.float32)
    mid: dict[int, F32] = {i: segs[i][m : m + n] * taper for i in idx}  # type: ignore[index]
    zl = {(i, j): gcc_phat(mid[i], mid[j], sr) for i, j in combinations(idx, 2)}

    def z(i: int, j: int) -> float:
        return zl[(min(i, j), max(i, j))][0]

    def lag(ref: int, j: int) -> float:  # moves j onto ref
        return 0.0 if j == ref else (zl[(ref, j)][1] if ref < j else -zl[(j, ref)][1])

    def shifted(j: int, by: float) -> F32:
        start = min(2 * m, max(0, m - round(by * sr)))
        whole = segs[j]
        assert whole is not None
        seg = whole[start : start + n]
        return (seg * np.float32(1.0 / (float(seg.std()) + 1e-9))).astype(np.float32)

    for i in idx:
        # the others, lined up on the one that matches them best: chosen without i, so i's own score
        # involves no choice but its lag against their average
        rest = [j for j in idx if j != i]
        ref = max(rest, key=lambda r: sum(z(r, j) for j in rest if j != r))
        group = [shifted(j, lag(ref, j)) * taper for j in rest]
        avg = np.mean(group, axis=0).astype(np.float32)
        out[i] = round(gcc_phat(shifted(i, 0.0) * taper, avg, sr, _coherence(group, len(avg) * 2, sr))[0], 1)
    return out


def _coherence(group: Sequence[F32], n_len: int, sr: int) -> npt.NDArray[np.float64]:
    """Per frequency, how consistently the lined-up windows share their sound (0: not at all, 1: the same
    in every one), smoothed over neighbouring bins. Weights the match towards where the effect is."""
    n = 1 << int(np.ceil(np.log2(n_len)))
    spec = np.fft.rfft(np.asarray(group, dtype=np.float64), n, axis=1)
    k = len(group)
    num = np.abs(spec.sum(axis=0)) ** 2
    den = k * (np.abs(spec) ** 2).sum(axis=0) + 1e-12
    smooth = np.ones(COHERENCE_SMOOTH) / COHERENCE_SMOOTH
    c = np.convolve(num, smooth, "same") / np.convolve(den, smooth, "same")
    return np.clip((c - 1 / k) / (1 - 1 / k), 0.0, 1.0)


def repeated(x: F32, times: Sequence[float], sr: int = SR) -> dict[str, Any]:
    """Which events share a repeated sound with the others (coherent from COHERENT_MIN events, else pairs)."""
    return repeated_across([(x, times)], sr)[0]


def repeated_across(sources: Sequence[tuple[F32, Sequence[float]]], sr: int = SR) -> list[dict[str, Any]]:
    """`repeated` over events pooled from several audios (references); one result per source, and each
    result's `pooled` says how many events were compared together."""
    segs = [_segment(x, t, sr, HALF_S + MATCH_LAG_S) for x, ts in sources for t in ts]
    owner = [k for k, (_, ts) in enumerate(sources) for _ in ts]
    valid = sum(s is not None for s in segs)
    if valid >= COHERENT_MIN:
        zs = coherent(segs, sr)
        bar = max(COHERENT_Z, _null_bar(sources, sr))
        outs: list[dict[str, Any]] = []
        for k, (_, ts) in enumerate(sources):
            mine = [z for z, o in zip(zs, owner, strict=True) if o == k]
            hit = [i for i, z in enumerate(mine) if z is not None and z >= bar]
            outs.append({
                "method": "coherent", "pooled": valid, "bar": round(bar, 1),
                "checked": sum(z is not None for z in mine),
                "share": round(len(hit) / len(ts), 2) if ts else None,
                "times": [round(float(ts[i]), 3) for i in hit],
                "z": mine,
            })  # fmt: skip
        return outs
    return [_pairwise(x, ts, sr) for x, ts in sources]


def _null_bar(sources: Sequence[tuple[F32, Sequence[float]]], sr: int) -> float:
    """The highest coherent score over NULL_RUNS sets of random moments (as many per audio as it has
    events), away from the events."""
    rng = np.random.default_rng(0)
    top = 0.0
    for _ in range(NULL_RUNS):
        segs: list[F32 | None] = []
        for x, ts in sources:
            dur = len(x) / sr
            for _t in ts:
                for _try in range(20):
                    t = float(rng.uniform(HALF_S + MATCH_LAG_S, max(HALF_S + MATCH_LAG_S + 1e-3, dur - 1.0)))
                    if all(abs(t - e) > NULL_AWAY_S for e in ts):
                        segs.append(_segment(x, t, sr, HALF_S + MATCH_LAG_S))
                        break
        if sum(s is not None for s in segs) >= COHERENT_MIN:
            top = max(top, max((z for z in coherent(segs, sr) if z is not None), default=0.0))
    return top


def _pairwise(x: F32, times: Sequence[float], sr: int = SR) -> dict[str, Any]:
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
        "method": "pairs",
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
