"""Zooms from frame-to-frame registration (M4.2).

`ca-motion` gives, per proxy frame and per horizontal band (a facecam strip, the gameplay strip, or the
whole frame), the homography H that maps the band onto the same band of the frame before it. A zoom in
makes the current frame larger, so H shrinks it: scale(H) < 1. Here `z = 1 / scale(H)` is the zoom step
from the previous frame (z > 1 is zooming in), and `log z` is summed within a shot.

Constants (one module, checked against renders with known zooms in `eval/m42_measure_eval.py`):
- `START` / `DEADBAND`: a zoom starts at a step of at least START and continues while steps stay over
  DEADBAND (hysteresis: an eased zoom's first and last steps are tiny). A still image measured
  0.9999–1.0007 per frame.
- `MIN_ZOOM`: a run of steps must change the scale by at least this factor to count as a zoom.
- `PUNCH_FRAMES`: a zoom done in this many frames or fewer is a punch (a cut-in), not an eased move.
- `MIN_RATE`: an eased zoom changes log-scale by at least this per frame on average. Edit zooms on the
  renders measured about 0.027 per frame; a streamer leaning toward the camera 0.004–0.007, and it
  looks just like a slow zoom. So slow push-ins over a second or more aren't counted (a known limit).
- `PUNCH_HOLD_MAX_S`: a punch out only counts after a punch in, within this long, on the same band.
  A page change on screen registers as a random one-frame "zoom", and those are mostly outs.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any

START = 0.004
DEADBAND = 0.001
MIN_ZOOM = 1.04
PUNCH_MIN = 1.08  # one-frame jumps under this are page changes on screen, not punch zooms
MAX_STEP = math.log(2.5)  # one-frame changes bigger than this are a cut, not a zoom
PUNCH_FRAMES = 2
MAX_PERSPECTIVE = 2e-3  # |h6|, |h7| on a 360 px proxy: real zooms have almost none
MAX_ANISO = 0.03  # x and y scale may differ by this share
MAX_SHEAR = 0.03
MIN_RATE = 0.015
PUNCH_HOLD_MAX_S = 8.0
CORE_SHARE = 0.25  # steps under this share of a run's biggest are its head/tail, not the zoom
GAP_FRAMES = 1  # a one-frame pause inside a zoom (an encoder repeat) doesn't split it


@dataclass(frozen=True)
class ZoomEvent:
    start: float
    end: float
    factor: float  # >1 zoom in, <1 zoom out
    frames: int

    @property
    def kind(self) -> str:
        return "in" if self.factor > 1 else "out"

    @property
    def punch(self) -> bool:
        return self.frames <= PUNCH_FRAMES

    def to_json(self) -> dict[str, Any]:
        return {**asdict(self), "kind": self.kind, "punch": self.punch}


def step(row: dict[str, Any], band: int = 0) -> float | None:
    """log z for one band of one row, or None when the pair can't be a zoom (no registration, perspective,
    too big a jump)."""
    bands: list[Any] = row.get("b") or [row.get("h")]
    h = bands[band] if band < len(bands) else None
    if not h:
        return None
    if abs(float(h[6])) > MAX_PERSPECTIVE or abs(float(h[7])) > MAX_PERSPECTIVE or float(h[8]) <= 0:
        return None
    a, b, c, d = (float(h[i]) / float(h[8]) for i in (0, 1, 3, 4))
    # a zoom is a similarity: equal scale on both axes, (almost) no shear
    if abs(a - d) > MAX_ANISO * (a + d) / 2 or abs(b) > MAX_SHEAR or abs(c) > MAX_SHEAR:
        return None
    det = abs(a * d - b * c)
    if det <= 0:
        return None
    lz = -0.5 * math.log(det)
    return lz if abs(lz) <= MAX_STEP else None


def zoom_events(rows: Sequence[dict[str, Any]], cuts: Sequence[float], fps: float, band: int = 0) -> list[ZoomEvent]:
    """Runs of same-sign steps (started over START, continued over DEADBAND), within a shot, whose product
    is at least MIN_ZOOM."""
    half = 0.5 / max(1.0, fps)
    cut_frames = sorted(cuts)
    events: list[ZoomEvent] = []
    run: list[tuple[float, float]] = []  # (t, log z)
    gap = 0

    def close() -> None:
        nonlocal run
        run = _core(run)
        if run:
            total = sum(lz for _, lz in run)
            fast = len(run) <= PUNCH_FRAMES or abs(total) / len(run) >= MIN_RATE
            least = math.log(PUNCH_MIN if len(run) <= PUNCH_FRAMES else MIN_ZOOM)
            if abs(total) >= least and fast:
                e = ZoomEvent(round(run[0][0] - 1 / fps, 3), round(run[-1][0], 3), round(math.exp(total), 3), len(run))
                if not (e.punch and e.kind == "out" and not _after_punch_in(events, e)):
                    events.append(e)
        run = []

    ci = 0
    for r in rows:
        t = float(r["t"])
        crossed = False
        while ci < len(cut_frames) and cut_frames[ci] <= t + half:
            crossed = True
            ci += 1
        lz = step(r, band)
        if crossed or lz is None:
            # a punch is a one-frame scale jump the cut detector may also flag: keep it if it registered
            if lz is not None and abs(lz) >= math.log(MIN_ZOOM) and (not run or (run[-1][1] > 0) == (lz > 0)):
                close()
                run = [(t, lz)]
                close()
            else:
                close()
            gap = 0
            continue
        if abs(lz) < (DEADBAND if run else START):
            gap += 1
            if gap > GAP_FRAMES:
                close()
            continue
        if run and (run[-1][1] > 0) != (lz > 0):
            close()
        gap = 0
        run.append((t, lz))
    close()
    return events


def _core(run: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Drop the weak head and tail of a run (drift, a lean after the zoom lands) so it doesn't dilute the
    rate or the scale."""
    if len(run) <= PUNCH_FRAMES:
        return run
    floor = CORE_SHARE * max(abs(lz) for _, lz in run)
    a, b = 0, len(run)
    while a < b and abs(run[a][1]) < floor:
        a += 1
    while b > a and abs(run[b - 1][1]) < floor:
        b -= 1
    return run[a:b]


def _after_punch_in(events: Sequence[ZoomEvent], e: ZoomEvent) -> bool:
    last_in = next((x for x in reversed(events) if x.kind == "in"), None)
    return last_in is not None and last_in.punch and e.start - last_in.end <= PUNCH_HOLD_MAX_S


def summarize(events: Sequence[ZoomEvent], duration_s: float) -> dict[str, Any]:
    ins = [e for e in events if e.kind == "in"]
    outs = [e for e in events if e.kind == "out"]
    minutes = max(duration_s / 60.0, 1e-6)
    out: dict[str, Any] = {
        "count": len(ins),
        "per_min": round(len(ins) / minutes, 2),
        "punch_share": round(sum(e.punch for e in ins) / len(ins), 2) if ins else None,
        "scale": _median([e.factor for e in ins if not e.punch]),
        "punch_scale": _median([e.factor for e in ins if e.punch]),
        "in_s": _median([e.end - e.start for e in ins if not e.punch]) or 0.0 if ins else None,
        "out_s": _median([e.end - e.start for e in outs if not e.punch]) or 0.0 if outs else None,
        "hold_s": _median(_holds(events)),
        "min_gap_s": _percentile([b.start - a.end for a, b in zip(ins, ins[1:], strict=False)], 10),
        "events": [e.to_json() for e in events],
    }
    return out


def _holds(events: Sequence[ZoomEvent]) -> list[float]:
    """Time between a zoom in and the zoom out that follows it."""
    holds: list[float] = []
    for a, b in zip(events, events[1:], strict=False):
        if a.kind == "in" and b.kind == "out":
            holds.append(round(b.start - a.end, 3))
    return holds


def _median(xs: Sequence[float]) -> float | None:
    return _percentile(xs, 50)


def _percentile(xs: Sequence[float], q: float) -> float | None:
    if not xs:
        return None
    s = sorted(xs)
    k = (len(s) - 1) * q / 100
    lo, hi = math.floor(k), math.ceil(k)
    return round(s[lo] + (s[hi] - s[lo]) * (k - lo), 3)


def all_band_events(rows: Sequence[dict[str, Any]], cuts: Sequence[float], fps: float) -> list[tuple[int, ZoomEvent]]:
    """Zooms across every band: overlapping events of the same kind are one zoom, measured in the band
    where it's strongest (the strip that holds the zoomed picture)."""
    n = max((len(r.get("b") or [None]) for r in rows), default=0)
    found = sorted(((b, e) for b in range(n) for e in zoom_events(rows, cuts, fps, band=b)), key=lambda be: be[1].start)
    merged: list[tuple[int, ZoomEvent]] = []
    for b, e in found:
        if merged:
            _, pe = merged[-1]
            if pe.kind == e.kind and e.start < pe.end + 1 / fps:
                if abs(math.log(e.factor)) > abs(math.log(pe.factor)):
                    merged[-1] = (b, e)
                continue
        merged.append((b, e))
    return merged
