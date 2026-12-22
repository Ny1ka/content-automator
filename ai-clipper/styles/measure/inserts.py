"""Inserted media in a reference (M4.3, ADR 0024): where it goes, what it is, and what calls for it.

An insert (a meme, a screenshot, a clip, a photo, a text card) is an excursion. Part of the frame (or
all of it) changes in one go, shows something unlike the creator's own footage for a few seconds, and
then changes back to what was there before. That is what's looked for, on small thumbnails of the proxy:

1. **Boundaries.** A sample where at least `BOUND_SHARE` of the frame changes by `CHANGE_LEVEL`, and
   `BOUND_RATIO` times more than usual around it. The changed pixels give the region.
2. **Excursions.** A boundary and a later one over the same region, `MIN_S` to `MAX_S` apart. Inside,
   the region differs from both sides by at least `AWAY`; the two sides differ by at most `RETURN` of
   that. A page turn or a scene change doesn't come back; a zoom does, so an excursion that starts and
  ends with a confirmed zoom (within `ZOOM_NEAR_S`) is left out.
3. **Labels.** Each insert gets one keyframe (`inserts/<n>.jpg` in the index). Tier 0 names its kind
   from motion inside it, the OCR lines inside its region, how flat its background is and the Vision
   labels it adds over the A-roll. With AI tiers on, the local VLM labels the keyframe instead
   (`ai.tasks.INSERT_LABEL`). Nothing else is ever sent to a model.
4. **Triggers.** The transcript line before each insert, and what about it could have called for the
   insert: the line says what the insert shows, names something, a reaction or a loud moment, or a
   pause. Code counts which media each trigger led to: the trigger→media rules.

Constants (eval/m43_inserts_eval.py, five synthetic inserts over each of two truth shorts):
- `THUMB_W`, `SAMPLE_FPS`: thumbnails this wide, this often.
- `CHANGE_LEVEL`, `BOUND_SHARE`, `BOUND_RATIO`: a boundary, as above.
- `MIN_S`, `MAX_S`, `AWAY`, `RETURN`, `PAIR_IOU`: an excursion, as above; both boundaries' regions
  overlap by `PAIR_IOU`.
- `FULL_SHARE`, `BAND_IOU`: an insert covering this much of the frame is full-frame; one that matches a
  layout band this well fills the band; otherwise it is a box. `FULL_EDGES_SHARE`, `EDGE_TOUCH`: one
  covering this much and within this of three edges is full too (see `placement`).
- `MOTION`: mean level change between samples inside an insert that makes it a clip, not a still.
- `SCREEN_LINES`, `FLAT_SHARE`, `EDGE_BAND`, `LABEL_LIFT`: the Tier 0 label rules (`_label`).
- `LINE_S`: how far back the line before an insert reaches.
"""

# pyright: reportUnknownMemberType=false
from __future__ import annotations

import json
import re
import subprocess
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

from index.view import IndexView

from .media import frame_size

THUMB_W = 64
SAMPLE_FPS = 15.0
CHANGE_LEVEL = 30
BOUND_SHARE = 0.12
BOUND_RATIO = 4.0
MIN_S = 0.4
MAX_S = 10.0
AWAY = 20.0
RETURN = 0.5
PAIR_IOU = 0.5
ZOOM_NEAR_S = 0.3  # an excursion that starts and ends this close to a confirmed zoom's is that zoom
FULL_SHARE = 0.85
FULL_EDGES_SHARE = 0.6
EDGE_TOUCH = 0.03
BAND_IOU = 0.7
MOTION = 4.0
SCREEN_LINES = 5
FLAT_SHARE = 0.5
EDGE_BAND = 0.3
LABEL_LIFT = 0.3
LINE_S = 4.0
REACT_S = 1.0
LOUD_S = 0.5
PAUSE_NEAR_S = 0.15

KINDS = ("text_card", "screenshot", "meme", "photo", "clip")
TRIGGERS = ("says_what_it_shows", "names", "reaction", "loud", "pause", "line")

U8 = npt.NDArray[np.uint8]
F64 = npt.NDArray[np.float64]
Box = tuple[float, float, float, float]  # x0, y0, x1, y1, as shares of the frame


def thumbnails(proxy: Path) -> U8:
    """(n, h, w, 3) RGB thumbnails, THUMB_W wide, SAMPLE_FPS a second."""
    size = frame_size(proxy)
    if size is None:
        return np.zeros((0, 1, THUMB_W, 3), dtype=np.uint8)
    w, h = size
    th = max(2, round(THUMB_W * h / w / 2) * 2)
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(proxy), "-vf", f"fps={SAMPLE_FPS},scale={THUMB_W}:{th}:flags=area",
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True, check=False,
    ).stdout  # fmt: skip
    n = len(raw) // (THUMB_W * th * 3)
    return np.frombuffer(raw[: n * THUMB_W * th * 3], dtype=np.uint8).reshape(n, th, THUMB_W, 3)


def boundaries(thumbs: U8) -> list[tuple[int, Box]]:
    """(first sample showing the new content, region that changed) for each abrupt change."""
    if len(thumbs) < 3:
        return []
    f = thumbs.astype(np.int16)
    changed = np.abs(np.diff(f, axis=0)).max(axis=3) > CHANGE_LEVEL  # row k: sample k+1 against k
    share = changed.mean(axis=(1, 2))
    k_ctx = round(SAMPLE_FPS)
    out: list[tuple[int, Box]] = []
    for k in range(len(share)):
        if share[k] < BOUND_SHARE:
            continue
        ctx = np.concatenate([share[max(0, k - k_ctx) : max(0, k - 1)], share[k + 2 : k + k_ctx + 1]])
        if len(ctx) and share[k] < BOUND_RATIO * max(float(np.median(ctx)), 0.01):
            continue
        box = _region(changed[k])
        if box is not None:
            out.append((k + 1, box))
    return out


def _region(mask: npt.NDArray[np.bool_]) -> Box | None:
    h, w = mask.shape
    rows = np.flatnonzero(mask.mean(axis=1) >= 0.3)
    if not len(rows):
        return None
    y0, y1 = int(rows[0]), int(rows[-1]) + 1
    cols = np.flatnonzero(mask[y0:y1].mean(axis=0) >= 0.3)
    if not len(cols):
        return None
    return (int(cols[0]) / w, y0 / h, (int(cols[-1]) + 1) / w, y1 / h)


def iou(a: Box, b: Box) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def _crop(thumbs: U8, box: Box) -> U8:
    h, w = thumbs.shape[1:3]
    y0, y1 = int(box[1] * h), max(int(box[1] * h) + 1, round(box[3] * h))
    x0, x1 = int(box[0] * w), max(int(box[0] * w) + 1, round(box[2] * w))
    return thumbs[:, y0:y1, x0:x1]


def _dist(a: F64, b: F64) -> float:
    return float(np.abs(a - b).mean())


def excursions(
    thumbs: U8, bounds: Sequence[tuple[int, Box]], skip: Sequence[tuple[float, float]] = ()
) -> list[dict[str, Any]]:
    """Pairs of boundaries that leave the footage and come back to it (see the module doc)."""
    n = len(thumbs)
    used: set[int] = set()
    out: list[dict[str, Any]] = []
    for i, (s, box_s) in enumerate(bounds):
        if i in used or s < 3:
            continue
        for j in range(i + 1, len(bounds)):
            e, box_e = bounds[j]
            dur = (e - s) / SAMPLE_FPS
            if dur < MIN_S:
                continue
            if dur > MAX_S or e + 3 > n:
                break
            if iou(box_s, box_e) < PAIR_IOU:
                continue
            box = (min(box_s[0], box_e[0]), min(box_s[1], box_e[1]), max(box_s[2], box_e[2]), max(box_s[3], box_e[3]))
            reg = _crop(thumbs, box).astype(np.float64)
            before, after = np.median(reg[s - 3 : s], axis=0), np.median(reg[e : e + 3], axis=0)
            inside = np.median(reg[s:e], axis=0)
            away = min(_dist(inside, before), _dist(inside, after))
            if away < AWAY or _dist(before, after) > RETURN * away:
                continue
            t0, t1 = s / SAMPLE_FPS, e / SAMPLE_FPS
            if any(abs(a - t0) <= ZOOM_NEAR_S and abs(b - t1) <= ZOOM_NEAR_S for a, b in skip):
                break  # a zoom in and out, not an insert
            steps = np.abs(np.diff(reg[s + 1 : e - 1], axis=0)).mean(axis=(1, 2, 3)) if e - s > 3 else np.zeros(1)
            out.append({
                "start": round(t0, 3), "end": round(t1, 3), "duration": round(t1 - t0, 3),
                "region": [round(v, 3) for v in box], "motion": round(float(np.median(steps)), 2),
                "away": round(away, 1),
            })  # fmt: skip
            used.update({i, j})
            break
    return out


def insert_spans(proxy: Path) -> list[tuple[float, float]]:
    """Where inserts are, before anything else is measured (zooms aren't known yet, so a punch zoom
    may be among these: leaving it out of the layout costs nothing)."""
    if not proxy.exists():
        return []
    thumbs = thumbnails(proxy)
    return [(float(e["start"]), float(e["end"])) for e in excursions(thumbs, boundaries(thumbs))]


def placement(box: Box, bands: Sequence[tuple[float, float]]) -> str:
    """full, band or box. Where the insert's colours match what it covers, the change (and so the
    region) stops short of its edge, so a region over most of the frame touching three edges is full."""
    area = (box[2] - box[0]) * (box[3] - box[1])
    if any(iou(box, (0.0, a, 1.0, b)) >= BAND_IOU for a, b in bands if b - a < 0.95):
        return "band"
    edges = sum((box[0] <= EDGE_TOUCH, box[1] <= EDGE_TOUCH, box[2] >= 1 - EDGE_TOUCH, box[3] >= 1 - EDGE_TOUCH))
    if area >= FULL_SHARE or (area >= FULL_EDGES_SHARE and edges >= 3):
        return "full"
    return "box"


# ------------------------------------------------------------------ what it is


def _rows_between(view: IndexView, a: float, b: float) -> list[dict[str, Any]]:
    return [r for r in _vision(view) if a <= float(r["t"]) <= b]


def _vision(view: IndexView) -> list[dict[str, Any]]:
    cache = getattr(view, "_vision_rows", None)
    if cache is None:
        path = view.dir / "vision.jsonl"
        cache = [json.loads(ln) for ln in path.read_text().splitlines() if ln.strip()] if path.exists() else []
        view._vision_rows = cache  # type: ignore[attr-defined]  # pyright: ignore[reportAttributeAccessIssue]
    rows: list[dict[str, Any]] = cache
    return rows


def ocr_lines(rows: Sequence[dict[str, Any]], box: Box) -> list[dict[str, Any]]:
    """The text inside `box`, as the most common reading per line position (y within the box)."""
    seen: dict[int, Counter[str]] = {}
    heights: dict[int, list[float]] = {}
    for r in rows:
        entries: list[list[Any]] = r.get("text") or []
        for text, conf, x, y, w, h in entries:
            cx, cy = float(x) + float(w) / 2, float(y) + float(h) / 2
            if float(conf) < 0.5 or not (box[0] <= cx <= box[2] and box[1] <= cy <= box[3]):
                continue
            rel = (cy - box[1]) / max(1e-6, box[3] - box[1])
            key = round(rel * 20)
            seen.setdefault(key, Counter())[str(text)] += 1
            heights.setdefault(key, []).append(float(h) / max(1e-6, box[3] - box[1]))
    return [
        {"text": c.most_common(1)[0][0], "y": k / 20, "h": round(float(np.median(heights[k])), 3)}
        for k, c in sorted(seen.items())
    ]


def label_lift(
    view: IndexView, inside: Sequence[dict[str, Any]], spans: Sequence[tuple[float, float]]
) -> dict[str, float]:
    """Vision labels the insert adds over the rest of the video (its A-roll)."""
    outside = [r for r in _vision(view) if r.get("labels") and not any(a <= r["t"] <= b for a, b in spans)]

    def mean(rows: Sequence[dict[str, Any]]) -> dict[str, float]:
        tot: dict[str, float] = {}
        rs = [r for r in rows if r.get("labels")]
        for r in rs:
            for name, conf in r["labels"]:
                tot[str(name)] = tot.get(str(name), 0.0) + float(conf)
        return {k: v / max(1, len(rs)) for k, v in tot.items()}

    a, b = mean(inside), mean(outside)
    lift = {k: v - b.get(k, 0.0) for k, v in a.items()}
    return {k: round(v, 2) for k, v in sorted(lift.items(), key=lambda kv: -kv[1]) if v >= LABEL_LIFT}


def flat_share(img: F64) -> float:
    """Share of the region in its most common colour (coarse bins): a text card's plain background."""
    q = (img // 32).astype(np.int64).reshape(-1, 3)
    keys = q[:, 0] * 64 + q[:, 1] * 8 + q[:, 2]
    return float(np.bincount(keys).max() / len(keys)) if len(keys) else 0.0


def label_fallback(f: dict[str, Any]) -> str:
    """Tier 0 kind from features (see the module doc)."""
    lines: list[dict[str, Any]] = f.get("lines", [])
    if float(f.get("motion", 0.0)) >= MOTION:
        return "clip"
    if len(lines) >= SCREEN_LINES:
        return "screenshot"
    if lines and float(f.get("flat", 0.0)) >= FLAT_SHARE:
        return "text_card"
    if lines and all(ln["y"] <= EDGE_BAND or ln["y"] >= 1 - EDGE_BAND for ln in lines):
        return "meme"
    labels: dict[str, float] = f.get("labels", {})
    if {"screenshot", "document"} & set(labels):
        return "screenshot"
    return "photo"


# ------------------------------------------------------------------ what called for it


_WORD = re.compile(r"[a-z0-9']+")


def line_before(view: IndexView, t: float) -> str:
    """What was said in the LINE_S before `t`, from the last long pause."""
    if not view.has("transcript.json"):
        return ""
    ws = [w for w in view.words if t - LINE_S <= w.start and w.end <= t + 0.3]
    for k in range(len(ws) - 1, 0, -1):
        if ws[k].start - ws[k - 1].end > 0.5:
            ws = ws[k:]
            break
    return " ".join(w.text.strip() for w in ws).strip()


def triggers(view: IndexView, ins: dict[str, Any], line: str, shown: str) -> list[str]:
    t = float(ins["start"])
    out: list[str] = []
    said = {w for w in _WORD.findall(line.lower()) if len(w) >= 4}
    if said & {w for w in _WORD.findall(shown.lower()) if len(w) >= 4}:
        out.append("says_what_it_shows")
    words = line.split()
    if any(w[:1].isupper() and w.strip(".,!?") not in ("I", "I'm", "I'll") for w in words[1:]):
        out.append("names")
    if any(abs(float(e["start"]) - t) <= REACT_S for e in view.sound_events):
        out.append("reaction")
    if view.has("audio_events.json") and any(abs(float(e["start"]) - t) <= LOUD_S for e in view.audio_events):
        out.append("loud")
    sil: dict[str, Any] = view.read_json("silences.json") if view.has("silences.json") else {}
    voice: list[dict[str, Any]] = sil.get("voice") or []
    if any(float(p["start"]) - PAUSE_NEAR_S <= t <= float(p["end"]) + PAUSE_NEAR_S for p in voice):
        out.append("pause")
    return out or ["line"]


def rules(items: Sequence[dict[str, Any]]) -> list[dict[str, Any]]:
    """For each trigger: which media it led to, and how often (share of the inserts with that trigger)."""
    out: list[dict[str, Any]] = []
    for trig in TRIGGERS:
        kinds = Counter(str(i["kind"]) for i in items if trig in i["triggers"])
        n = sum(kinds.values())
        for kind, c in kinds.most_common():
            out.append({"trigger": trig, "media": kind, "share": round(c / n, 2), "count": c})
    return out


# ------------------------------------------------------------------ all of it


def measure_inserts(
    view: IndexView,
    zooms: Sequence[tuple[float, float]] = (),
    bands: Sequence[tuple[float, float]] = (),
    router: Any = None,
) -> dict[str, Any]:
    proxy = view.dir / "proxy.mp4"
    if not proxy.exists():
        return {"count": 0, "items": [], "available": False}
    thumbs = thumbnails(proxy)
    found = excursions(thumbs, boundaries(thumbs), zooms)
    spans = [(float(i["start"]), float(i["end"])) for i in found]
    kdir = view.dir / "inserts"
    kdir.mkdir(exist_ok=True)
    for n, ins in enumerate(found):
        box: Box = tuple(ins["region"])  # type: ignore[assignment]
        rows = _rows_between(view, ins["start"] + 0.1, ins["end"] - 0.1)
        mid = round((ins["start"] + ins["end"]) / 2 * SAMPLE_FPS)
        still = _crop(thumbs[mid : mid + 1], box)[0].astype(np.float64) if mid < len(thumbs) else np.zeros((1, 1, 3))
        feats: dict[str, Any] = {
            "motion": ins["motion"],
            "lines": ocr_lines(rows, box),
            "flat": round(flat_share(still), 2),
            "labels": label_lift(view, rows, spans),
        }
        key = kdir / f"{n}.jpg"
        _keyframe(proxy, (ins["start"] + ins["end"]) / 2, box, key)
        kind = _kind(feats, key, router)
        shown = " ".join([*(ln["text"] for ln in feats["lines"]), *feats["labels"]])
        line = line_before(view, ins["start"])
        ins.update(
            kind=kind,
            placement=placement(box, bands),
            line=line,
            triggers=triggers(view, ins, line, shown),
            keyframe=str(key.relative_to(view.dir)),
            features=feats,
        )
    minutes = max(view.duration / 60, 1e-6)
    durs = [float(i["duration"]) for i in found]
    return {
        "available": True,
        "count": len(found),
        "per_min": round(len(found) / minutes, 2),
        "duration_s": {
            "p25": round(float(np.percentile(durs, 25)), 2) if durs else None,
            "median": round(float(np.median(durs)), 2) if durs else None,
            "p75": round(float(np.percentile(durs, 75)), 2) if durs else None,
        },
        "kinds": dict(Counter(str(i["kind"]) for i in found)),
        "placement": Counter(str(i["placement"]) for i in found).most_common(1)[0][0] if found else None,
        "rules": rules(found),
        "items": found,
    }


def _kind(feats: dict[str, Any], keyframe: Path, router: Any) -> str:
    if router is None or not keyframe.exists():
        return label_fallback(feats)
    from ai.tasks import INSERT_LABEL

    res = router.run(INSERT_LABEL, {"kinds": ", ".join(KINDS), "features": feats}, images=[keyframe])
    return str(res.output.kind)


def _keyframe(proxy: Path, t: float, box: Box, out: Path) -> None:
    size = frame_size(proxy)
    if size is None or out.exists():
        return
    w, h = size
    x0, y0 = int(box[0] * w) // 2 * 2, int(box[1] * h) // 2 * 2
    cw, ch = max(2, int((box[2] - box[0]) * w) // 2 * 2), max(2, int((box[3] - box[1]) * h) // 2 * 2)
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", "-ss", f"{t:.3f}", "-i", str(proxy), "-frames:v", "1",
         "-vf", f"crop={cw}:{ch}:{x0}:{y0}", "-q:v", "3", str(out)],
        capture_output=True, check=False,
    )  # fmt: skip
