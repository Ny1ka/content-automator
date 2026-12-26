"""Check zooms in pixels (M4.2).

Vision's registration (`motion.py`) is good at smooth zooms but breaks on big one-frame jumps: a 1.25x
punch comes back as a sheared, stretched fit. It also can't tell a zoom from a head leaning in, or from
a page changing on screen. So each zoom is checked on the frames themselves: zoom the earlier frame by
s (about the centre; a shift found by phase correlation takes care of any other anchor) and compare it
with the later frame. A zoom is real when some s explains the whole band, background included, much
better than a plain shift does.

Punches are found here: a row where a band jumped but didn't register cleanly is checked the same way.

Constants (checked on renders with known zooms, eval/m42_measure_eval.py):
- `FIT_NCC`: the zoomed frame matches the later one at least this well (normalized cross-correlation).
- `FIT_GAIN`: and at least this much better than without the zoom.
- `SCALES`: the zoom factors tried.
- `MAX_CHECKS`: punch candidates checked per reference, at most.
"""

# pyright: reportUnknownMemberType=false
from __future__ import annotations

import math
import subprocess
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

from . import motion as mo
from .media import frame_size

FIT_NCC = 0.8
FIT_GAIN = 0.1
SCALES = tuple(math.exp(x) for x in np.linspace(math.log(1.03), math.log(1.8), 41))
MAX_CHECKS = 400
INNER = 0.8  # compare the middle of the band: edges lose pixels to the zoom and the shift

F32 = npt.NDArray[np.float32]
Band = Sequence[float]


def frames_at(proxy: Path, idx: Sequence[int]) -> dict[int, F32]:
    """Gray frames by index: one sequential decode up to the last wanted frame, counting frames (a
    `select` filter with many terms is unreliable, and a miscount would pair the wrong frames)."""
    want = set(i for i in idx if i >= 0)
    if not want:
        return {}
    dims = frame_size(proxy)
    if dims is None:
        return {}
    w, h = dims
    size = w * h
    last = max(want)
    out: dict[int, F32] = {}
    proc = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-i", str(proxy), "-frames:v", str(last + 1),
         "-f", "rawvideo", "-pix_fmt", "gray", "-"],
        stdout=subprocess.PIPE,
    )  # fmt: skip
    assert proc.stdout is not None
    try:
        for n in range(last + 1):
            buf = proc.stdout.read(size)
            if len(buf) < size:
                break
            if n in want:
                out[n] = np.frombuffer(buf, dtype=np.uint8).reshape(h, w).astype(np.float32)
    finally:
        proc.stdout.close()
        proc.wait()
    return out


def band_diffs(proxy: Path, bands: Sequence[Band]) -> npt.NDArray[np.float64]:
    """Mean absolute gray change per band, frame to frame: row k is frame k+1 against frame k."""
    dims = frame_size(proxy)
    if dims is None:
        return np.zeros((0, len(bands)))
    w, h = dims
    rects = [(0.0, b[0], 1.0, b[1]) if len(b) == 2 else tuple(b) for b in bands]
    sl = [(slice(int(y0 * h), max(int(y0 * h) + 1, int(y1 * h))), slice(int(x0 * w), max(int(x0 * w) + 1, int(x1 * w))))
          for x0, y0, x1, y1 in rects]  # fmt: skip
    proc = subprocess.Popen(
        ["ffmpeg", "-v", "error", "-i", str(proxy), "-f", "rawvideo", "-pix_fmt", "gray", "-"], stdout=subprocess.PIPE
    )
    assert proc.stdout is not None
    rows: list[list[float]] = []
    prev: F32 | None = None
    try:
        while len(buf := proc.stdout.read(w * h)) == w * h:
            f = np.frombuffer(buf, dtype=np.uint8).reshape(h, w).astype(np.float32)
            if prev is not None:
                rows.append([float(np.abs(f[s] - prev[s]).mean()) for s in sl])
            prev = f
    finally:
        proc.stdout.close()
        proc.wait()
    return np.asarray(rows, dtype=np.float64).reshape(-1, len(bands))


def crop(img: F32, band: Band) -> F32:
    h, w = img.shape
    x0, y0, x1, y1 = (0.0, band[0], 1.0, band[1]) if len(band) == 2 else tuple(band)
    return img[int(y0 * h) : max(int(y0 * h) + 2, int(y1 * h)), int(x0 * w) : max(int(x0 * w) + 2, int(x1 * w))]


def _zoom(a: F32, s: float) -> F32:
    """`a` zoomed in by s about its centre, same size."""
    from PIL import Image

    h, w = a.shape
    ch, cw = h / s, w / s
    y0, x0 = (h - ch) / 2, (w - cw) / 2
    im = Image.fromarray(a).resize((w, h), Image.Resampling.BILINEAR, box=(x0, y0, x0 + cw, y0 + ch))
    return np.asarray(im, dtype=np.float32)


_WINDOWS: dict[tuple[int, int], F32] = {}


def _window(shape: tuple[int, int]) -> F32:
    if shape not in _WINDOWS:
        if len(_WINDOWS) > 32:
            _WINDOWS.clear()
        _WINDOWS[shape] = np.outer(np.hanning(shape[0]), np.hanning(shape[1])).astype(np.float32)
    return _WINDOWS[shape]


def _spectrum(a: F32) -> npt.NDArray[np.complexfloating[Any, Any]]:
    return np.fft.fft2((a - a.mean()) * _window(a.shape))


def _shift(a: F32, b: F32, fb: npt.NDArray[np.complexfloating[Any, Any]] | None = None) -> tuple[int, int]:
    """Integer (dy, dx) that moves `a` onto `b` (phase correlation). `fb`: b's spectrum, when the caller
    compares many frames against the same b."""
    fa = _spectrum(a)
    r = (_spectrum(b) if fb is None else fb) * np.conj(fa)
    r /= np.maximum(np.abs(r), 1e-9)
    corr = np.fft.ifft2(r).real
    dy, dx = np.unravel_index(int(np.argmax(corr)), corr.shape)
    h, w = a.shape
    return (int(dy) - h if dy > h // 2 else int(dy)), (int(dx) - w if dx > w // 2 else int(dx))


def _ncc(a: F32, b: F32, dy: int, dx: int) -> float:
    h, w = a.shape
    my, mx = int(h * (1 - INNER) / 2), int(w * (1 - INNER) / 2)
    ys, xs = slice(my, h - my), slice(mx, w - mx)
    sa = np.roll(a, (dy, dx), axis=(0, 1))[ys, xs]
    sb = b[ys, xs]
    sa, sb = sa - sa.mean(), sb - sb.mean()
    den = float(np.sqrt((sa * sa).sum() * (sb * sb).sum()))
    return float((sa * sb).sum()) / den if den > 1e-6 else 0.0


def _half(a: F32) -> F32:
    """Half size by 2×2 averaging (the sweep runs on this; the verdict on full size)."""
    h, w = (a.shape[0] // 2) * 2, (a.shape[1] // 2) * 2
    return a[:h, :w].reshape(h // 2, 2, w // 2, 2).mean(axis=(1, 3), dtype=np.float32)


def _match(
    a: F32,
    b: F32,
    s: float,
    fa: npt.NDArray[np.complexfloating[Any, Any]],
    fb: npt.NDArray[np.complexfloating[Any, Any]],
) -> float:
    """How well a zoom by s explains the pair: s > 1 zooms `a` onto `b`, s < 1 zooms `b` onto `a`."""
    if s >= 1:
        az = _zoom(a, s)
        return _ncc(az, b, *_shift(az, b, fb))
    bz = _zoom(b, 1 / s)
    return _ncc(bz, a, *_shift(bz, a, fa))


COARSE = 4  # the sweep tries every 4th scale, then the neighbours of the best one


def fit(a: F32, b: F32, scales: Sequence[float] = SCALES) -> tuple[float, float, float]:
    """(best factor, its match, the match with no zoom). Factor > 1: `b` is `a` zoomed in.

    The sweep over factors runs on half-size frames, coarse to fine; the best factor is then measured on
    the full frames, so `passes` judges full-size matches as before. A pair a plain shift already
    explains too well for any zoom to gain FIT_GAIN skips the sweep."""
    if min(a.shape) < 16:
        return 1.0, 0.0, 0.0
    fa, fb = _spectrum(a), _spectrum(b)
    base = _ncc(a, b, *_shift(a, b, fb))
    if base > 1 - FIT_GAIN:
        return 1.0, base, base
    small = min(a.shape) >= 64
    ha, hb = (_half(a), _half(b)) if small else (a, b)
    hfa, hfb = (_spectrum(ha), _spectrum(hb)) if small else (fa, fb)
    cands = sorted({*scales, *(1 / s for s in scales)})
    tried: dict[float, float] = {}

    def score(s: float) -> float:
        if s not in tried:
            tried[s] = _match(ha, hb, s, hfa, hfb)
        return tried[s]

    ups = [s for s in cands if s > 1]
    downs = [s for s in cands if s < 1]
    for side in (ups, downs):
        coarse = side[COARSE // 2 :: COARSE] or side
        best_i = side.index(max(coarse, key=score))
        for s in side[max(0, best_i - COARSE + 1) : best_i + COARSE]:
            score(s)
    if not tried:
        return 1.0, base, base
    s_best = max(tried, key=lambda s: tried[s])
    m = _match(a, b, s_best, fa, fb) if small else tried[s_best]
    return (s_best, m, base) if m > base else (1.0, base, base)


def passes(factor: float, match: float, base: float) -> bool:
    return factor != 1.0 and match >= FIT_NCC and match - base >= FIT_GAIN


def check(
    proxy: Path, events: Sequence[tuple[int, mo.ZoomEvent]], bands: Sequence[Band], fps: float
) -> list[tuple[int, mo.ZoomEvent]]:
    """Keep the zooms whose end frame is the start frame zoomed, in the band that found them."""
    if not events or not proxy.exists():
        return list(events)
    idx = [(round(e.start * fps), round(e.end * fps)) for _, e in events]
    fr = frames_at(proxy, [i for p in idx for i in p])
    kept: list[tuple[int, mo.ZoomEvent]] = []
    for (b, e), (i0, i1) in zip(events, idx, strict=True):
        if i0 not in fr or i1 not in fr or b >= len(bands):
            kept.append((b, e))  # can't check: keep what registration said
            continue
        f, m, base = fit(crop(fr[i0], bands[b]), crop(fr[i1], bands[b]), _around(e.factor))
        if passes(f, m, base) and (f > 1) == (e.factor > 1):
            kept.append((b, replace(e, factor=round(f, 3))))  # pixels measure the factor; registration reads low
    return kept


def _around(factor: float) -> list[float]:
    """Scales near a registered factor, both ways (registration reads a few % low)."""
    s = factor if factor > 1 else 1 / factor
    return [x for x in SCALES if abs(math.log(x / s)) <= 0.12] or list(SCALES)


def punches(
    proxy: Path,
    rows: Sequence[dict[str, Any]],
    bands: Sequence[Band],
    fps: float,
    cuts: Sequence[float],
) -> list[tuple[int, mo.ZoomEvent]]:
    """One-frame zooms that registration couldn't fit: rows where a band jumped (no clean similarity, or
    a step over PUNCH_MIN) while another band still registered (so not a hard cut)."""
    cands: list[tuple[int, int]] = []  # (band, frame index of the later frame)
    for r in rows:
        bs: list[Any] = r.get("b") or []
        if not bs or all(h is None for h in bs):
            continue
        t = float(r["t"])
        for b, h in enumerate(bs):
            if b >= len(bands) or b == 0:
                continue  # the whole frame: a punch on the whole frame shows in the thirds too
            lz = mo.step(r, b)
            if (h is not None and lz is None) or (lz is not None and abs(lz) >= math.log(mo.PUNCH_MIN)):
                cands.append((b, round(t * fps)))
    if not cands or not proxy.exists():
        return []
    cands = cands[:MAX_CHECKS]
    fr = frames_at(proxy, [i for _, n in cands for i in (n - 1, n)])
    found: list[tuple[int, mo.ZoomEvent]] = []
    for b, n in cands:
        if n - 1 not in fr or n not in fr:
            continue
        f, m, base = fit(crop(fr[n - 1], bands[b]), crop(fr[n], bands[b]))
        if passes(f, m, base) and abs(math.log(f)) >= math.log(mo.PUNCH_MIN):
            found.append((b, mo.ZoomEvent(round((n - 1) / fps, 3), round(n / fps, 3), round(f, 3), 1)))
    return found


def merge(events: Sequence[tuple[int, mo.ZoomEvent]], fps: float) -> list[tuple[int, mo.ZoomEvent]]:
    """One zoom per moment: overlapping same-kind events (bands, or a punch both found) keep the strongest."""
    merged: list[tuple[int, mo.ZoomEvent]] = []
    for b, e in sorted(events, key=lambda be: be[1].start):
        if merged:
            _, pe = merged[-1]
            if pe.kind == e.kind and e.start < pe.end + 1.5 / fps:
                if abs(math.log(e.factor)) > abs(math.log(pe.factor)):
                    merged[-1] = (b, e)
                continue
        merged.append((b, e))
    return merged
