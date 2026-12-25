"""Captions of a reference (M4.2): on-screen text that says what's being said.

OCR rows (`vision.jsonl`, every third proxy frame) hold text boxes. A box is a caption when most of its
words are spoken within `MATCH_S` of it (the transcript). Boxes on one sample form one card. Consecutive
samples with the same words are one card's life. From the cards come words per card, position, size,
case, timing against the words, pop-in, colours and the nearest installed font.

Constants (checked on renders with known captions, eval/m42_measure_eval.py):
- `MATCH_S`, `MATCH_SHARE`: how near in time, and what share of a box's words, must be spoken.
- `POP_RATIO`: a card whose first sample is this much smaller than its median size popped in. OCR every
  fifth frame rarely sees a pop that lasts four frames, so `pop_pixels` measures it from the pixels:
- `POP_TAIL`, `POP_CARDS`: a card that cuts in changes its band in one frame; one that grows in keeps
  changing it for the next two frames, each by at least `POP_TAIL` of the first change (and well over
  the band's own motion). Checked on up to `POP_CARDS` cards.
- `SIZE_PCT`: the size is this percentile over cards (long cards are shrunk to fit the width).
- `BRIGHT_Y`, `DARK_Y`, `STROKE_REACH`: fill pixels are brighter than this and lie near stroke pixels
  darker than that; `ACCENT_SAT`, `ACCENT_SHARE`: saturated fill on this share of a line is emphasis.
- `PX_PER_BOX`: font px per px of OCR box height, used only when no glyphs could be read.
- `STATIC_S`, `BAND`: text that stays put longer than a card is on-screen UI; captions sit in one band.
"""

# pyright: reportUnknownMemberType=false
from __future__ import annotations

import re
import subprocess
from collections import Counter
from collections.abc import Sequence
from difflib import SequenceMatcher
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
import numpy.typing as npt

from index.view import IndexView

from .media import frame_size

MATCH_S = 2.0
MATCH_SHARE = 0.6
POP_RATIO = 0.9
POP_TAIL = 0.25
POP_QUIET = 4.0  # the first change is this many times the band's usual frame change
POP_CARDS = 12
PX_PER_BOX = 1.1  # fallback only, when no glyphs were readable
SIZE_PCT = 75  # long cards are shrunk to fit: the upper quartile is the style's size
BRIGHT_Y = 140.0
DARK_Y = 70.0
STROKE_REACH = 0.15  # of the line box height: fill pixels lie this close to the stroke
PLATE_DIFF = 40.0  # a pixel within this of the background plate (every channel) is background
ROW_DENSITY = 0.2  # rows of text hold at least this share of the densest row's fill
COL_DENSITY = 0.1
SNAP = 8  # colours this close to pure white or black are pure (H.264 doesn't keep them exact)
ACCENT_SAT = 90.0
ACCENT_SHARE = 0.1  # an emphasized word is a good part of its line; a few vivid pixels are background
STATIC_S = 5.0  # text at one spot this long (OCR misses under STATIC_GAP_S apart allowed) is UI, not a caption
STATIC_GAP_S = 1.0
BAND = 0.1  # caption lines lie within this of the captions' median height
SAME_CARD = 0.8  # letter similarity for two samples to be one card
MIN_CONF = 0.3
COLOR_CARDS = 12
FONTS = (
    "/System/Library/Fonts/Supplemental/Arial Black.ttf",
    "/System/Library/Fonts/Supplemental/Impact.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
    "/System/Library/Fonts/Supplemental/Futura.ttc",
    "/System/Library/Fonts/Supplemental/Comic Sans MS Bold.ttf",
    "/System/Library/Fonts/Supplemental/Verdana Bold.ttf",
    "/System/Library/Fonts/Avenir Next.ttc",
    "/System/Library/Fonts/Helvetica.ttc",
)

_WORD = re.compile(r"[a-z0-9']+")


def words(s: str) -> list[str]:
    return _WORD.findall(s.lower().replace("’", "'"))


def caption_samples(view: IndexView) -> list[dict[str, Any]]:
    """One entry per OCR sample that shows a caption: time, text, union box and line boxes."""
    spoken = [(w.start, w.end, words(w.text)) for w in view.words] if view.has("transcript.json") else []
    starts = np.asarray([s for s, _, _ in spoken]) if spoken else np.zeros(0)
    rows = [r for r in view.vision_rows if "text" in r]
    static = _static_keys(rows)
    out: list[dict[str, Any]] = []
    for r in rows:
        boxes = r.get("text")
        if not boxes:
            continue
        t = float(r["t"])
        a, b = int(np.searchsorted(starts, t - MATCH_S)), int(np.searchsorted(starts, t + MATCH_S))
        near = {x for _, _, ws in spoken[a:b] for x in ws}
        lines: list[dict[str, Any]] = []
        for text, conf, x, y, w, h in boxes:
            ws = words(str(text))
            if float(conf) < MIN_CONF or not ws or not near or _key(ws, float(y)) in static:
                continue
            if sum(1 for x_ in ws if x_ in near) / len(ws) >= MATCH_SHARE:
                lines.append({"text": str(text), "box": [float(x), float(y), float(w), float(h)]})
        if not lines:
            continue
        out.append({"t": t, "lines": lines})
    band = _band(out)
    shares = [u for x in out for ln in x["lines"] if (u := _upper(ln["text"])) is not None]
    upper_style = bool(shares) and float(np.median(shares)) >= 0.9
    for x in out:
        x["lines"] = [ln for ln in x["lines"] if _case_fits(ln["text"], upper_style)]
    return [smp for smp in (_sample(x, band) for x in out) if smp is not None]


def _key(ws: Sequence[str], y: float) -> tuple[tuple[str, ...], int]:
    return tuple(ws), round(y * 50)


def _static_keys(rows: Sequence[dict[str, Any]]) -> set[tuple[tuple[str, ...], int]]:
    """Text that stays at one spot longer than a caption card does: on-screen UI (a label, a score)."""
    seen: dict[tuple[tuple[str, ...], int], list[float]] = {}
    for r in rows:
        boxes: list[Any] = r.get("text") or []
        for k in {_key(words(str(b[0])), float(b[3])) for b in boxes}:
            seen.setdefault(k, []).append(float(r["t"]))
    out: set[tuple[tuple[str, ...], int]] = set()
    for k, ts in seen.items():
        start = prev = ts[0]
        for t in ts[1:]:
            if t - prev > STATIC_GAP_S:
                start = t
            prev = t
            if prev - start >= STATIC_S:
                out.add(k)
                break
    return out


def _upper(text: str) -> float | None:
    letters = [ch for ch in text if ch.isalpha()]
    return sum(ch.isupper() for ch in letters) / len(letters) if letters else None


def _case_fits(text: str, upper_style: bool) -> bool:
    """In all-caps captions, a mixed-case line is on-screen UI that happens to match a spoken word."""
    u = _upper(text)
    return not upper_style or u is None or u >= 0.5


def _band(samples: Sequence[dict[str, Any]]) -> float | None:
    ys = [ln["box"][1] + ln["box"][3] / 2 for s in samples for ln in s["lines"]]
    return float(np.median(ys)) if ys else None


def _sample(raw: dict[str, Any], band: float | None) -> dict[str, Any] | None:
    lines = [ln for ln in raw["lines"] if band is None or abs(ln["box"][1] + ln["box"][3] / 2 - band) <= BAND]
    t = raw["t"]
    if not lines:
        return None
    if True:
        lines.sort(key=lambda ln: (round(ln["box"][1], 2), ln["box"][0]))
        x0 = min(ln["box"][0] for ln in lines)
        y0 = min(ln["box"][1] for ln in lines)
        x1 = max(ln["box"][0] + ln["box"][2] for ln in lines)
        y1 = max(ln["box"][1] + ln["box"][3] for ln in lines)
        text = " ".join(ln["text"] for ln in lines)
    return {"t": t, "text": text, "words": words(text), "box": [x0, y0, x1 - x0, y1 - y0], "lines": lines}


def cards(samples: Sequence[dict[str, Any]], gap_s: float = 0.5) -> list[dict[str, Any]]:
    """Consecutive samples showing the same text are one card. Its text is its most common reading."""
    out: list[dict[str, Any]] = []
    for s in samples:
        cur = out[-1] if out else None
        if cur is not None and s["t"] - cur["end"] <= gap_s and _similar(cur["samples"][-1]["text"], s["text"]):
            cur["end"] = s["t"]
            cur["samples"].append(s)
            continue
        out.append({"start": s["t"], "end": s["t"], "samples": [s]})
    for c in out:
        text = _mode([x["text"] for x in c["samples"]])
        c["text"], c["words"] = text, words(text)
    return out


def _similar(a: str, b: str) -> bool:
    """Same card, read twice: OCR drops and merges spaces ("NOT AS" / "NOTAS"), so compare letters."""
    la, lb = (re.sub(r"[^a-z0-9]", "", x.lower()) for x in (a, b))
    return SequenceMatcher(None, la, lb).ratio() >= SAME_CARD


def measure_captions(view: IndexView, width_px: int, height_px: int) -> dict[str, Any]:
    cs = cards(caption_samples(view))
    if len(cs) < 3:
        return {"present": False, "cards": len(cs)}
    line_h = [ln["box"][3] for c in cs for s in c["samples"] for ln in s["lines"]]
    centers = [s["box"][1] + s["box"][3] / 2 for c in cs for s in c["samples"]]
    raw = "".join(ln["text"] for c in cs for s in c["samples"] for ln in s["lines"])
    letters = [ch for ch in raw if ch.isalpha()]
    upper = sum(ch.isupper() for ch in letters) / max(1, len(letters))
    popped = [c for c in cs if len(c["samples"]) >= 3]
    pop_share = (
        sum(
            1
            for c in popped
            if c["samples"][0]["box"][3] < POP_RATIO * float(np.median([s["box"][3] for s in c["samples"]]))
        )
        / len(popped)
        if popped
        else None
    )
    by_px = pop_pixels(view.dir / "proxy.mp4", popped)
    if by_px is not None:
        pop_share = by_px
    lead = _leads(view, cs)
    top_h = float(np.percentile(line_h, SIZE_PCT))
    look = glyphs(view, cs, height_px)
    return {
        "present": True,
        "cards": len(cs),
        "per_min": round(len(cs) / max(view.duration / 60, 1e-6), 1),
        # the style's words per card is a cap (cards end early at a pause): the most common count, not the median
        "words_per_card": float(_top_mode([word_count(c["words"], _spoken_near(view, c)) for c in cs])),
        "max_chars": max(len(c["text"]) for c in cs),  # a cap, like words per card
        "lines": float(np.median([len(c["samples"][0]["lines"]) for c in cs])),
        "position_y": round(float(np.median(centers)), 3),
        "line_height": round(top_h, 4),
        "size_px": round(top_h * height_px * PX_PER_BOX),
        "uppercase": upper >= 0.9,
        "uppercase_share": round(upper, 2),
        "pop_share": None if pop_share is None else round(pop_share, 2),
        "animation": "pop" if (pop_share or 0) >= 0.3 else "none",
        "card_s": round(float(np.median([c["end"] - c["start"] for c in cs])), 2),
        "lead_s": lead,
        "example_t": [
            round(float(c["samples"][len(c["samples"]) // 2]["t"]), 3) for c in cs[:: max(1, len(cs) // 3)][:3]
        ],
        **look,
    }


def _spoken_near(view: IndexView, c: dict[str, Any]) -> set[str]:
    ws = view.words if view.has("transcript.json") else []
    return {x for w in ws if c["start"] - MATCH_S <= w.start <= c["end"] + MATCH_S for x in words(w.text)}


def word_count(tokens: Sequence[str], spoken: set[str]) -> int:
    """Words on a card. OCR merges tightly spaced words ("SHE'SLIKE"): a token that splits into spoken
    words counts as that many."""
    return sum(len(_split(t, spoken)) for t in tokens)


def _split(token: str, spoken: set[str]) -> list[str]:
    if token in spoken or not spoken:
        return [token]
    n = len(token)
    best: list[list[str] | None] = [None] * (n + 1)
    best[0] = []
    for i in range(1, n + 1):
        for j in range(max(0, i - 20), i):
            head = best[j]
            if head is not None and token[j:i] in spoken and (best[i] is None or len(head) + 1 < len(best[i] or [])):
                best[i] = [*head, token[j:i]]
    return best[n] or [token]


def _leads(view: IndexView, cs: Sequence[dict[str, Any]]) -> float | None:
    """Median of (first matching word's start − card appearance): positive means the card comes early."""
    ws = view.words if view.has("transcript.json") else []
    leads: list[float] = []
    for c in cs:
        first = c["words"][0]
        cand = [w.start for w in ws if abs(w.start - c["start"]) <= MATCH_S and first in words(w.text)]
        if cand:
            leads.append(min(cand, key=lambda s: abs(s - c["start"])) - c["start"])
    return round(float(np.median(leads)), 3) if leads else None


def pop_pixels(proxy: Path, cs: Sequence[dict[str, Any]]) -> float | None:
    """Share of cards that grow in, from the frames around each card's start (see `POP_PX`)."""
    size = frame_size(proxy) if proxy.exists() else None
    if size is None or not cs:
        return None
    w, h = size
    fps = _fps(proxy)
    grew: list[bool] = []
    for c in list(cs)[:: max(1, len(cs) // POP_CARDS)][:POP_CARDS]:
        boxes = [ln["box"] for s in c["samples"] for ln in s["lines"]]
        top = min(b[1] for b in boxes)
        bh = float(np.median([b[3] for b in boxes]))
        bottom = max(b[1] + b[3] for b in boxes)
        y0, y1 = max(0, int((top - 0.6 * bh) * h)), min(h, int((bottom + 0.6 * bh) * h) + 1)
        t0 = max(0.0, float(c["start"]) - 0.3)
        frames = _band_frames(proxy, t0, 0.8, w, y0, y1)
        if len(frames) < 12:
            continue
        luma = frames @ np.asarray([0.299, 0.587, 0.114], dtype=np.float32)
        change = np.abs(np.diff(luma, axis=0)).mean(axis=(1, 2))
        k = int(np.argmax(change[: max(1, int(0.45 * fps))]))  # the change the card appears in
        if k + 3 > len(change):
            continue
        rest = np.delete(change, range(max(0, k - 1), min(len(change), k + 8)))
        if len(rest) < 3 or change[k] < POP_QUIET * max(float(np.median(rest)), 0.1):
            continue  # the band moves too much on its own to tell
        grew.append(bool(min(change[k + 1], change[k + 2]) >= POP_TAIL * change[k]))
    return round(sum(grew) / len(grew), 2) if len(grew) >= 3 else None


def _fps(video: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate",
         "-of", "csv=p=0", str(video)],
        capture_output=True, text=True, check=False,
    ).stdout.strip()  # fmt: skip
    num, _, den = out.partition("/")
    try:
        return float(num) / float(den or 1)
    except ValueError:
        return 30.0


def _band_frames(video: Path, t: float, dur: float, w: int, y0: int, y1: int) -> npt.NDArray[np.float32]:
    y0 -= y0 % 2  # 4:2:0 crops snap to even rows; ask for what FFmpeg will give
    y1 = y0 + max(2, (y1 - y0) // 2 * 2)
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(video), "-t", f"{dur:.3f}",
         "-vf", f"crop={w}:{y1 - y0}:0:{y0}", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True, check=False,
    ).stdout  # fmt: skip
    n = len(raw) // (w * (y1 - y0) * 3)
    return np.frombuffer(raw[: n * w * (y1 - y0) * 3], dtype=np.uint8).reshape(n, y1 - y0, w, 3).astype(np.float32)


def glyphs(view: IndexView, cs: Sequence[dict[str, Any]], height_px: int) -> dict[str, Any]:
    """Font, size and colours from the caption pixels of a few cards.

    The fill is the bright pixels next to the dark stroke, which leaves out bright background. Each
    installed font draws the OCR'd text at the fill's ink height; the best overlap names the font, and
    its ink height per px of font size turns the fill's height into `size_px`.
    """
    proxy = view.dir / "proxy.mp4"
    if not proxy.exists():
        return {}
    picks = list(cs)[:: max(1, len(cs) // COLOR_CARDS)][:COLOR_CARDS]
    fonts = [f for f in FONTS if Path(f).exists()]
    fills: list[Vote] = []
    strokes: list[Vote] = []
    accents: list[Vote] = []
    scores: dict[str, list[float]] = {f: [] for f in fonts}
    inks: list[tuple[str, float]] = []  # (text, ink height in output px)
    shots: list[tuple[dict[str, Any], npt.NDArray[np.uint8]]] = []
    for c in picks:
        s = c["samples"][len(c["samples"]) // 2]
        img = grab(proxy, float(s["t"]))
        if img is not None:
            shots.append((s, img))
    # what stays put across the picks (a UI panel, a frame) is background; captions change card to card
    plate = np.median(np.stack([im for _, im in shots]), axis=0).astype(np.float32) if len(shots) >= 5 else None
    for s, img in shots:
        scale = height_px / img.shape[0]
        for ln in s["lines"]:
            g = _line_pixels(img, ln["box"], plate)
            if g is None:
                continue
            fill_px, stroke_px, mask = g
            sat = fill_px.max(axis=1) - fill_px.min(axis=1)
            plain = fill_px[sat < ACCENT_SAT]
            if len(plain) >= 0.2 * len(fill_px):
                fills.append(_common(plain))
            vivid = fill_px[sat >= ACCENT_SAT]
            if len(vivid) >= ACCENT_SHARE * len(fill_px):
                # the purest half: edges blend the accent with the white letters beside it
                vs = sat[sat >= ACCENT_SAT]
                accents.append(_common(vivid[vs >= np.median(vs)]))
            if len(stroke_px):
                strokes.append(_common(stroke_px))
            text = str(ln["text"]).strip()
            if _CLEAN.fullmatch(text) and len(text) >= 3:
                inks.append((text, mask.shape[0] * scale))
                for f in fonts:
                    scores[f].append(_overlap(mask, f, text))
    out: dict[str, Any] = {}
    if fills:
        out["fill"] = _pick(fills)
    if strokes:
        out["stroke_color"] = _pick(strokes)
    if len(accents) >= max(2, 0.15 * max(1, len(fills))):
        out["emphasis_fill"] = _pick(accents)
    ranked = sorted(((float(np.median(v)), f) for f, v in scores.items() if v), reverse=True)
    if ranked:
        best = ranked[0][1]
        out["font"] = best
        out["font_score"] = round(ranked[0][0], 3)
        sizes = [h * 100 / _ink(best, t).shape[0] for t, h in inks]
        out["size_px"] = round(float(np.percentile(sizes, SIZE_PCT)))
    return out


_CLEAN = re.compile(r"[A-Za-z0-9' ]+")


def _line_pixels(
    img: npt.NDArray[np.uint8], box: Sequence[float], plate: npt.NDArray[np.float32] | None = None
) -> tuple[npt.NDArray[np.float32], npt.NDArray[np.float32], npt.NDArray[np.bool_]] | None:
    """(fill pixels, stroke pixels, fill mask cropped to its ink) for one OCR line box."""
    from PIL import Image, ImageFilter

    h, w = img.shape[:2]
    x, y, bw, bh = box
    pad_y, pad_x = 0.25 * bh, 0.03 * bw
    y0, y1 = max(0, int((y - pad_y) * h)), min(h, int((y + bh + pad_y) * h) + 1)
    x0, x1 = max(0, int((x - pad_x) * w)), min(w, int((x + bw + pad_x) * w) + 1)
    crop = img[y0:y1, x0:x1].astype(np.float32)
    if crop.shape[0] < 8 or crop.shape[1] < 8:
        return None
    luma = crop @ np.asarray([0.299, 0.587, 0.114], dtype=np.float32)
    dark = luma < DARK_Y
    r = max(1, round(STROKE_REACH * bh * h))
    near = np.asarray(Image.fromarray((dark * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(2 * r + 1))) > 0
    fill = (luma >= BRIGHT_Y) & near
    if plate is not None:
        fill &= np.abs(crop - plate[y0:y1, x0:x1]).max(axis=2) > PLATE_DIFF
    if int(fill.sum()) < 30:
        return None
    # the text is the longest run of dense rows; stray bright background above or below is sparse
    per_row = fill.sum(axis=1)
    r0, r1 = _longest_run(per_row >= ROW_DENSITY * per_row.max())
    if r1 - r0 < 4:
        return None
    band = fill[r0:r1]
    cols = np.flatnonzero(band.sum(axis=0) >= max(1, COL_DENSITY * (r1 - r0)))
    if len(cols) < 4:
        return None
    c0, c1 = int(cols[0]), int(cols[-1]) + 1
    mask = band[:, c0:c1]
    ring = np.asarray(Image.fromarray((fill * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(2 * r + 1))) > 0
    text = crop[r0:r1, c0:c1]
    return text[mask], text[(ring & dark)[r0:r1, c0:c1]], mask


def _longest_run(on: npt.NDArray[np.bool_]) -> tuple[int, int]:
    best, start = (0, 0), None
    for i, v in enumerate([*on.tolist(), False]):
        if v and start is None:
            start = i
        elif not v and start is not None:
            if i - start > best[1] - best[0]:
                best = (start, i)
            start = None
    return best


@cache
def _ink(font: str, text: str) -> npt.NDArray[np.bool_]:
    """The text's glyph mask at 100 px, cropped to its ink."""
    from PIL import Image, ImageDraw, ImageFont

    fnt = ImageFont.truetype(font, 100)
    x0, y0, x1, y1 = fnt.getbbox(text)
    im = Image.new("L", (int(x1 - x0) + 4, int(y1 - y0) + 4), 0)
    ImageDraw.Draw(im).text((2 - x0, 2 - y0), text, font=fnt, fill=255)
    a = np.asarray(im) > 127
    rows, cols = np.flatnonzero(a.any(axis=1)), np.flatnonzero(a.any(axis=0))
    if not len(rows):
        return a
    return a[rows[0] : rows[-1] + 1, cols[0] : cols[-1] + 1]


def _overlap(mask: npt.NDArray[np.bool_], font: str, text: str) -> float:
    """IoU of the seen fill and the font's glyphs drawn at the same ink height (width follows the font)."""
    from PIL import Image

    ref = _ink(font, text)
    hh = mask.shape[0]
    ww = max(1, round(ref.shape[1] * hh / ref.shape[0]))
    drawn = np.asarray(Image.fromarray(ref.astype(np.uint8) * 255).resize((ww, hh), Image.Resampling.BILINEAR)) > 127
    W = max(ww, mask.shape[1])
    a = np.zeros((hh, W), dtype=bool)
    b = np.zeros((hh, W), dtype=bool)
    a[:, : mask.shape[1]] = mask
    b[:, :ww] = drawn
    union = int((a | b).sum())
    return float((a & b).sum()) / union if union else 0.0


def grab(video: Path, t: float) -> npt.NDArray[np.uint8] | None:
    size = frame_size(video)
    if size is None:
        return None
    w, h = size
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(video), "-frames:v", "1",
         "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
        capture_output=True, check=False,
    ).stdout  # fmt: skip
    if len(raw) != w * h * 3:
        return None
    return np.frombuffer(raw, dtype=np.uint8).reshape(h, w, 3)


def _hex(rgb: Any) -> str:
    """Quantized to steps of 32 so near-identical colours vote together."""
    r, g, b = (min(255, round(float(v) / 32) * 32) for v in rgb)
    return f"#{r:02X}{g:02X}{b:02X}"


Vote = tuple[str, npt.NDArray[np.float32]]  # (coarse bin, mean colour of the pixels in it)


def _common(px: npt.NDArray[np.float32]) -> Vote:
    """The most common colour: vote in coarse bins (a median would blend text with edges and background),
    then the mean of the winning bin's pixels."""
    sample = px[:: max(1, len(px) // 4000)]
    bins = [_hex(p) for p in sample]
    top = _mode(bins)
    keep = np.asarray([b == top for b in bins], dtype=np.bool_)
    mean: npt.NDArray[np.float32] = sample[keep].mean(axis=0)
    return top, mean


def _pick(votes: Sequence[Vote]) -> str:
    """Across lines: the most common bin, then the mean colour of the votes in it."""
    top = _mode([b for b, _ in votes])
    rgb = [min(255, round(float(v))) for v in np.mean([c for k, c in votes if k == top], axis=0)]
    if all(v >= 255 - SNAP for v in rgb) or all(v <= SNAP for v in rgb):  # compression greys pure white/black
        rgb = [255 if rgb[0] > 127 else 0] * 3
    r, g, b = rgb
    return f"#{r:02X}{g:02X}{b:02X}"


def _top_mode(xs: Sequence[int]) -> int:
    counts = Counter(xs)
    return max(counts, key=lambda k: (counts[k], k))


def _mode(xs: Sequence[str]) -> str:
    return Counter(xs).most_common(1)[0][0]
