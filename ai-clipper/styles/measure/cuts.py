"""Cuts, pacing and transitions of a reference (M4.2).

A cut is any frame where the picture jumps: FFmpeg's scene detector (`shots.json`), a luma-change spike
well over its neighbourhood (jump cuts on a static frame), or every motion band failing to register.
A one-frame scale jump that registers is a punch zoom, not a cut (`motion.py`). In a split layout, a
change while the facecam strip holds still (registers as identity) is the screen changing (a page,
a menu), not an edit: an edit cuts both strips.

Transitions: around each cut, a luma dip near black is a "dip"; a change spread over several frames is a
"fade"; else a hard "cut".

Constants (checked against renders with known cuts, eval/m42_measure_eval.py):
- `SPIKE_RATIO`, `SPIKE_MIN`: YDIF over this multiple of its ±0.5 s median, and at least this, is a cut.
- `MERGE_S`: detections closer than this are one cut.
- `JUMP_YDIF`, `JUMP_RATIO`, `JUMP_PX`: a jump cut on a still shot is YDIF at least this and this many
  times its neighbourhood, with the facecam (or whole frame) jumping at least this many px (and as many
  times its neighbourhood) in that one frame.
- `PIXEL_JUMP_*`, `PAUSE_NEAR_S`: a jump cut on a still facecam is a one-frame change in its pixels at
  least this big, this many times its ±0.5 s median and both neighbours, within this of a voice pause.
- `STEADY_LOG_Z`, `STEADY_PX`: a band whose frame-to-frame scale and shift stay under these (on the
  540 px wide reference proxy) held still across the frame.
- `DIP_Y`: average luma (0–255) under this is black. `FADE_FRAMES`: changes spread over this many
  frames or more are a fade, in every layout band that changed by `FADE_BAND_MIN`: a caption popping
  in on a cut spreads the change in its own band only.
"""

# pyright: reportUnknownMemberType=false
from __future__ import annotations

import math
from collections.abc import Sequence
from typing import Any

import numpy as np
import numpy.typing as npt

SPIKE_RATIO = 8.0
SPIKE_MIN = 6.0
MERGE_S = 0.2
JUMP_YDIF = 0.5
JUMP_RATIO = 4.0
JUMP_PX = 1.5
PIXEL_JUMP_MIN = 1.0  # gray levels of mean change in the facecam band
PIXEL_JUMP_RATIO = 3.5
PIXEL_JUMP_ISOLATED = 3.0  # and this many times both neighbouring frames' change
PAUSE_NEAR_S = 0.15
STEADY_LOG_Z = 0.01
STEADY_PX = 3.0
DIP_Y = 24.0
FADE_FRAMES = 4
FADE_BAND_MIN = 1.0  # gray levels
HOOK_S = 3.0
PACING_BINS = 5

F64 = npt.NDArray[np.float64]


def detect_cuts(
    shots: Sequence[float],
    t: F64,
    ydif: F64,
    motion: Sequence[dict[str, Any]],
    fps: float,
    steady_band: int | None = None,
    face_bands: Sequence[int] | None = None,
    pixel_cuts: Sequence[float] = (),
) -> list[float]:
    found = [float(x) for x in shots]
    if len(ydif):
        k = max(1, round(fps / 2))
        pad = np.pad(ydif, k, mode="edge")
        local = np.asarray([np.median(pad[i : i + 2 * k + 1]) for i in range(len(ydif))])
        spikes = (ydif > SPIKE_RATIO * np.maximum(local, 0.1)) & (ydif >= SPIKE_MIN)
        found += [float(x) for x in t[spikes]]
    for r in motion:
        b = r.get("b")
        if b and all(x is None for x in b):
            found.append(float(r["t"]))
    found.sort()
    cuts: list[float] = []
    for c in found:
        if not cuts or c - cuts[-1] > MERGE_S:
            cuts.append(round(c, 3))
    cuts = [c for c in cuts if c > 0.05]
    if steady_band is not None and motion:
        cuts = [c for c in cuts if not _held(motion, c, steady_band, fps)]
    # jumps are found in the facecam itself, so the facecam-held veto doesn't apply to them
    for j in [*jump_cuts(t, ydif, motion, fps, face_bands), *pixel_cuts]:
        if all(abs(j - c) > MERGE_S for c in cuts):
            cuts.append(j)
    return sorted(cuts)


def jump_cuts(
    t: F64, ydif: F64, motion: Sequence[dict[str, Any]], fps: float, face_bands: Sequence[int] | None = None
) -> list[float]:
    """Jump cuts on a near-still shot (a talking head cut mid-sentence): a small luma bump that comes
    with a one-frame jump (a shift, no scale change) of the person while the frames around it hold still.
    With a facecam, only bands inside it count: a jump elsewhere is the screen (a scroll, a page)."""
    if not len(ydif) or not motion:
        return []
    k = max(1, round(fps / 2))
    nb = max(len(r.get("b") or []) for r in motion)
    shift = np.asarray([[_disp(r, b) for b in range(nb)] for r in motion], dtype=np.float64)
    mt = np.asarray([float(r["t"]) for r in motion])
    out: list[float] = []
    pad = np.pad(ydif, k, mode="edge")
    for i in range(len(ydif)):
        local = float(np.median(pad[i : i + 2 * k + 1]))
        if ydif[i] < JUMP_YDIF or ydif[i] < JUMP_RATIO * max(local, 0.05):
            continue
        j = int(np.argmin(np.abs(mt - t[i])))
        if abs(mt[j] - t[i]) > 0.5 / fps:
            continue
        for b in face_bands if face_bands is not None else range(1, nb):
            if b >= nb:
                continue
            here = shift[j, b]
            around = np.concatenate([shift[max(0, j - k) : max(0, j - 1), b], shift[j + 2 : j + k + 1, b]])
            around = around[np.isfinite(around)]
            if (
                np.isfinite(here)
                and len(around) >= k
                and here >= JUMP_PX
                and here >= JUMP_RATIO * max(float(np.median(around)), 0.1)
            ):
                out.append(round(float(t[i]), 3))
                break
    return out


def pixel_jumps(
    diffs: npt.NDArray[np.float64],
    fps: float,
    face_bands: Sequence[int],
    pauses: Sequence[tuple[float, float]],
) -> list[float]:
    """Jump cuts the registration can't see (a small facecam barely moves): the facecam's pixels change in
    one frame far more than around it, inside or right at a pause in the voice. Cutting dead air is what
    a jump cut is for; a frame the stream dropped mid-sentence changes the picture the same way but not
    the voice."""
    out: list[float] = []
    k = max(1, round(fps / 2))
    for b in face_bands:
        if b >= diffs.shape[1]:
            continue
        d = diffs[:, b]
        for i in range(1, len(d) - 1):
            around = np.concatenate([d[max(0, i - k) : i - 1], d[i + 2 : i + k + 1]])
            if len(around) < k or d[i] < PIXEL_JUMP_MIN:
                continue
            if d[i] < PIXEL_JUMP_RATIO * max(float(np.median(around)), 0.05):
                continue
            if d[i] < PIXEL_JUMP_ISOLATED * max(d[i - 1], d[i + 1]):
                continue
            t = (i + 1) / fps
            if any(a - PAUSE_NEAR_S <= t <= b2 + PAUSE_NEAR_S for a, b2 in pauses):
                out.append(round(t, 3))
    return sorted(set(out))


def _disp(row: dict[str, Any], band: int) -> float:
    """How far `band` moved this frame, in px; NaN when it didn't register or changed scale."""
    b: list[Any] = row.get("b") or []
    h: list[Any] | None = b[band] if band < len(b) else None
    if not h or float(h[8]) <= 0:
        return math.nan
    det = abs(float(h[0]) * float(h[4]) - float(h[1]) * float(h[3])) / float(h[8]) ** 2
    if det <= 0 or abs(0.5 * math.log(det)) > STEADY_LOG_Z:
        return math.nan
    return math.hypot(float(h[2]), float(h[5]))


def _held(motion: Sequence[dict[str, Any]], cut: float, band: int, fps: float) -> bool:
    """True when `band` registered as still on every frame within one frame of `cut`."""
    near = [r for r in motion if abs(float(r["t"]) - cut) <= 1.5 / fps]
    if not near:
        return False
    for r in near:
        b: list[Any] = r.get("b") or []
        h: list[Any] | None = b[band] if band < len(b) else None
        if not h:
            return False
        det = abs(float(h[0]) * float(h[4]) - float(h[1]) * float(h[3]))
        if det <= 0 or abs(0.5 * math.log(det)) > STEADY_LOG_Z:
            return False
        if abs(float(h[2])) > STEADY_PX or abs(float(h[5])) > STEADY_PX:
            return False
    return True


def classify(cut: float, t: F64, yavg: F64, ydif: F64, fps: float, band_diffs: F64 | None = None) -> str:
    if not len(t):
        return "cut"
    i = int(np.searchsorted(t, cut))
    k = max(2, round(fps * 0.25))
    a, b = max(0, i - k), min(len(t), i + k + 1)
    if float(yavg[a:b].min()) < DIP_Y and float(np.median(yavg)) > 2 * DIP_Y:
        return "dip"
    window = ydif[a:b]
    high = window > max(2.0, 0.25 * float(window.max()))
    if int(high.sum()) < FADE_FRAMES:
        return "cut"
    if band_diffs is not None and len(band_diffs):
        j = round(cut * fps) - 1  # row j is frame j+1 against frame j
        k = max(2, round(fps * 0.25))
        rows = band_diffs[max(0, j - k) : j + k + 1]
        for b in range(rows.shape[1] if rows.ndim == 2 else 0):
            col: F64 = rows[:, b] - float(np.median(rows[:, b]))  # over the band's own motion
            peak = float(col.max())
            if peak >= FADE_BAND_MIN and int((col > 0.5 * peak).sum()) < FADE_FRAMES:
                return "cut"  # this band changed in one go: the spread elsewhere is something else moving
    return "fade"


def measure_cuts(
    cuts: Sequence[float],
    duration_s: float,
    t: F64,
    yavg: F64,
    ydif: F64,
    fps: float,
    band_diffs: F64 | None = None,
) -> dict[str, Any]:
    bounds = [0.0, *cuts, duration_s]
    shots = [b - a for a, b in zip(bounds, bounds[1:], strict=False) if b > a]
    minutes = max(duration_s / 60.0, 1e-6)
    kinds = [classify(c, t, yavg, ydif, fps, band_diffs) for c in cuts]
    width = duration_s / PACING_BINS if duration_s > 0 else 1.0
    curve = [0.0] * PACING_BINS
    for c in cuts:
        curve[min(PACING_BINS - 1, int(c / width))] += 1
    non_cut = [k for k in kinds if k != "cut"]
    return {
        "count": len(cuts),
        "per_min": round(len(cuts) / minutes, 2),
        "shot_s": {"p25": _q(shots, 25), "median": _q(shots, 50), "p75": _q(shots, 75)},
        "pacing_per_min": [round(c / (width / 60.0), 2) for c in curve],
        "hook": {
            "cuts_first_3s": sum(1 for c in cuts if c < HOOK_S),
            "first_cut_s": round(cuts[0], 3) if cuts else None,
        },
        "transitions": {
            "counts": {k: kinds.count(k) for k in ("cut", "dip", "fade")},
            "kind": max(set(non_cut), key=non_cut.count) if non_cut and len(non_cut) >= 0.3 * len(kinds) else "cut",
            "per_min": round(len(non_cut) / minutes, 2),
        },
        "times": list(cuts),
    }


def _q(xs: Sequence[float], q: float) -> float | None:
    if not xs:
        return None
    s = sorted(xs)
    k = (len(s) - 1) * q / 100
    lo, hi = math.floor(k), math.ceil(k)
    return round(s[lo] + (s[hi] - s[lo]) * (k - lo), 3)
