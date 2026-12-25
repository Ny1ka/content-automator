"""Layout of a reference (M4.2): aspect, a stacked split (facecam over gameplay), and where faces sit.

A stacked short changes at different rates above and below its seam (a moving streamer over a still
browser, say), so the seam is the row just below the face where the average frame-to-frame change jumps.
Seams can be low contrast, so edges alone miss them. `SPLIT_SCORE` (|log| ratio of the change above and
below) and `SPLIT_OVER_MEDIAN` were checked on renders with a known split (eval/m42_measure_eval.py): the
true seam at 0.38 scored 2.63 against a median row of 0.12, and a picture-in-picture square short 0.18.
"""

# pyright: reportUnknownMemberType=false
from __future__ import annotations

import subprocess
from collections.abc import Sequence
from fractions import Fraction
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

from index.view import IndexView

from .media import frame_size

SAMPLES = 120
SAMPLE_W = 90
SPLIT_SCORE = 1.0
SPLIT_OVER_MEDIAN = 5.0
SPLIT_SEARCH = 0.2  # how far below the face's bottom edge to look
ROWS = 4  # rows averaged on each side


def gray_frames(
    proxy: Path,
    duration_s: float,
    n: int = SAMPLES,
    width: int = SAMPLE_W,
    exclude: Sequence[tuple[float, float]] = (),
) -> npt.NDArray[np.float32]:
    """[n, h, w] grayscale samples spread over the video (decoded once, at a low rate). Samples inside
    `exclude` spans (s) are NaN, so no frame-to-frame change is taken across them."""
    rate = max(n / max(duration_s, 0.1), 0.05)
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-i", str(proxy)]
    cmd += ["-vf", f"fps={rate:.4f},scale={width}:-2", "-pix_fmt", "gray", "-f", "rawvideo", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    size = frame_size(proxy)
    if size is None:
        raise RuntimeError(f"can't read the frame size of {proxy}")
    w0, h0 = size
    h = round(h0 * width / w0 / 2) * 2
    frames = np.frombuffer(raw, dtype=np.uint8)
    count = len(frames) // (width * h)
    out = frames[: count * width * h].reshape(count, h, width).astype(np.float32)
    for k in range(count):
        if any(a - 0.2 <= k / rate <= b + 0.2 for a, b in exclude):
            out[k] = np.nan
    return out


def find_split(frames: npt.NDArray[np.float32], face_bottom: float | None) -> float | None:
    """The seam's height as a fraction from the top, or None for a single-picture layout."""
    if len(frames) < 3 or face_bottom is None:
        return None
    diffs = np.abs(np.diff(frames, axis=0))
    pairs = diffs[~np.isnan(diffs).any(axis=(1, 2))]  # changes between neighbouring samples both kept
    if len(pairs) < 2:
        return None
    act = pairs.mean(axis=(0, 2)) + 0.05  # per-row average change
    h = len(act)
    score = np.zeros(h)
    for r in range(ROWS, h - ROWS):
        score[r] = abs(np.log(act[r - ROWS : r].mean() / act[r : r + ROWS].mean()))
    lo, hi = int(face_bottom * h), int(min(0.85, face_bottom + SPLIT_SEARCH) * h)
    if hi <= lo:
        return None
    i = lo + int(np.argmax(score[lo:hi]))
    med = float(np.median(score[ROWS : h - ROWS])) + 1e-6
    if score[i] < SPLIT_SCORE or score[i] < SPLIT_OVER_MEDIAN * med:
        return None
    return round(i / h, 3)


def measure_layout(view: IndexView, exclude: Sequence[tuple[float, float]] = ()) -> dict[str, Any]:
    """`exclude`: spans (s) of inserted media, left out of the faces and the split."""
    w, h = int(view.manifest["vod"]["width"]), int(view.manifest["vod"]["height"])
    faces = _faces(view, exclude)
    bottom = faces.get("bottom") if faces.get("top_share", 0) >= 0.8 else None
    split = (
        find_split(gray_frames(view.dir / "proxy.mp4", view.duration, exclude=exclude), bottom)
        if view.has("proxy.mp4")
        else None
    )
    ratio = w / h
    aspect = min(("9:16", 9 / 16), ("1:1", 1.0), ("4:5", 0.8), ("16:9", 16 / 9), key=lambda a: abs(a[1] - ratio))[0]
    layout = "full"
    if split is not None:
        layout = "facecam_top" if faces.get("top_share", 0) >= 0.5 else "stacked"
    elif _is_pip(faces):
        layout = "pip"
    return {
        "width": w,
        "height": h,
        "aspect": aspect,
        "fps": round(float(Fraction(str(view.manifest["vod"].get("fps") or 30))), 3),
        "duration_s": round(view.duration, 2),
        "split": split,
        "layout": layout,
        "faces": faces,
        "excluded": [[round(a, 3), round(b, 3)] for a, b in exclude],
    }


BANDS: list[tuple[float, ...]] = [(0.0, 1.0), (0.0, 1 / 3), (1 / 3, 2 / 3), (2 / 3, 1.0)]
FACE_BOX = 2.5  # the face box is this many face heights across: inside a PiP window, so it holds only zoomed pixels
FACE_BOX_SHARE = 0.2  # only when a face shows on this share of samples
PIP_FACE_H = 0.15  # a PiP facecam's face is at most this share of the frame height
PIP_OFF_CENTER = 0.15  # and its centre at least this far from the frame's centre


def bands(layout: dict[str, Any]) -> list[tuple[float, ...]]:
    """Bands for the motion helper: the whole frame and thirds, each side of a split if found, else a box
    around the face (a picture-in-picture facecam). A zoom on one part shows in the band that holds it,
    whatever the exact seam."""
    s = layout.get("split")
    if s:
        return [*BANDS, (0.0, float(s)), (float(s), 1.0)]
    box = face_box(layout)
    if box is None and layout.get("box"):
        # no face found often enough (a busy game): the style check passes where the IR put the facecam.
        # A found face box wins: it holds only zoomed pixels (eval m45: 3/3 zooms vs 2/3 with the window)
        return [*BANDS, tuple(float(v) for v in layout["box"])]
    return [*BANDS, box] if box else list(BANDS)


def face_box(layout: dict[str, Any]) -> tuple[float, float, float, float] | None:
    """A box `FACE_BOX` face-heights wide and tall around the usual face, in frame fractions."""
    f: dict[str, Any] = layout.get("faces") or {}
    if float(f.get("share") or 0) < FACE_BOX_SHARE or f.get("center_x") is None:
        return None
    w, h = float(layout["width"]), float(layout["height"])
    half_px = FACE_BOX / 2 * float(f["height"]) * h
    cx, cy = float(f["center_x"]), float(f["center_y"])
    return (
        round(max(0.0, cx - half_px / w), 3),
        round(max(0.0, cy - half_px / h), 3),
        round(min(1.0, cx + half_px / w), 3),
        round(min(1.0, cy + half_px / h), 3),
    )


def _is_pip(faces: dict[str, Any]) -> bool:
    """A small face off to a side on much of the video: a picture-in-picture facecam over gameplay."""
    if float(faces.get("share") or 0) < FACE_BOX_SHARE or faces.get("center_x") is None:
        return False
    off = max(abs(float(faces["center_x"]) - 0.5), abs(float(faces["center_y"]) - 0.5))
    return float(faces.get("height") or 1) <= PIP_FACE_H and off >= PIP_OFF_CENTER


def facecam_band(layout: dict[str, Any]) -> int | None:
    """Index in `bands(layout)` of the facecam: the split side that holds the face, else the face box."""
    s: float | None = layout.get("split")
    faces: dict[str, Any] = layout.get("faces") or {}
    cy: float | None = faces.get("center_y")
    if not s:
        return len(BANDS) if face_box(layout) else None
    if cy is None or float(faces.get("share") or 0) < 0.5:
        return None
    return len(BANDS) if float(cy) < float(s) else len(BANDS) + 1


def face_bands(layout: dict[str, Any]) -> list[int] | None:
    """Indices in `bands(layout)` of the bands that lie inside the facecam; None when there's no facecam."""
    cam = facecam_band(layout)
    if cam is None:
        return None
    bs = bands(layout)
    x0, y0, x1, y1 = _rect(bs[cam])
    return [i for i, b in enumerate(bs) if i and _inside(_rect(b), (x0, y0, x1, y1))]


def _rect(b: tuple[float, ...]) -> tuple[float, float, float, float]:
    return (0.0, b[0], 1.0, b[1]) if len(b) == 2 else (b[0], b[1], b[2], b[3])


def _inside(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
    eps = 0.01
    return a[0] >= b[0] - eps and a[1] >= b[1] - eps and a[2] <= b[2] + eps and a[3] <= b[3] + eps


def _faces(view: IndexView, exclude: Sequence[tuple[float, float]] = ()) -> dict[str, Any]:
    rows = [r for r in view.vision_rows if "faces" in r and not any(a <= r["t"] <= b for a, b in exclude)]
    if not rows:
        return {}
    with_face = [r for r in rows if r["faces"]]
    if not with_face:
        return {"share": 0.0}
    big = [max(r["faces"], key=lambda f: f[2] * f[3]) for r in with_face]
    cy = [f[1] + f[3] / 2 for f in big]
    cx = [f[0] + f[2] / 2 for f in big]
    return {
        "share": round(len(with_face) / len(rows), 2),
        "center_y": round(float(np.median(cy)), 3),
        "center_x": round(float(np.median(cx)), 3),
        "height": round(float(np.median([f[3] for f in big])), 3),
        "top_share": round(float(np.mean([c < 0.5 for c in cy])), 2),
        "bottom": round(float(np.median([f[1] + f[3] for f in big])), 3),
    }
