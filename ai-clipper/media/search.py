"""Library search (§7.6, M5.1): a query against names, tags, OCR text, Vision labels and, with the
MobileCLIP model installed, the pictures themselves.

Two scores per file, each 0–1:
- **text**: the share of the query's words found in the file's name/tags (weight 1), its OCR text (0.9)
  or its Vision labels (0.7 × confidence). The whole query appearing in the name or OCR scores 1.
- **clip**: the text–image cosine, mapped from CLIP_FLOOR (unrelated) to CLIP_FULL (a clear match).
The combined score rewards agreement: 0.75 × the higher + 0.25 × the lower. A file with no picture
vector (audio, or no model) scores by its text alone.

Constants: eval/results/m51_library.md (43 macOS sample pictures, renamed to random ids for CLIP).
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field

from .clip import Clip
from .library import Asset, Library, words

# The 43-picture eval: the right picture's cosine had a median of 0.28 and the best wrong one's 0.18.
# Mapping 0.18→0 and 0.28→1 gave 97.7% top-1 combined (0.17/0.27: 95.3%). The label weight (0.3–0.7)
# made no difference there.
CLIP_FLOOR = 0.18
CLIP_FULL = 0.28
W_TAG, W_OCR, W_LABEL = 1.0, 0.9, 0.7


@dataclass
class Match:
    asset: Asset
    score: float
    text: float
    clip: float  # mapped to 0–1; -1 when there was no embedding
    why: list[str] = field(default_factory=lambda: list[str]())

    def to_json(self) -> dict[str, object]:
        return {"asset": self.asset.to_json(), "score": round(self.score, 3), "text": round(self.text, 3),
                "clip": round(self.clip, 3), "why": self.why}  # fmt: skip


def _norm_phrase(s: str) -> str:
    return " ".join(re.findall(r"[0-9a-z]+", s.lower()))


def text_score(query: str, a: Asset) -> tuple[float, list[str]]:
    q = words(query)
    if not q:
        return 0.0, []
    phrase = _norm_phrase(query)
    name = _norm_phrase(" ".join([*a.tags, a.path.rsplit("/", 1)[-1].rsplit(".", 1)[0]]))
    ocr = _norm_phrase(a.ocr)
    if len(phrase) >= 3 and (f" {phrase} " in f" {name} " or f" {phrase} " in f" {ocr} "):
        return 1.0, [f"“{query}” in the {'name' if f' {phrase} ' in f' {name} ' else 'text'}"]
    pool: dict[str, tuple[float, str]] = {}

    def add(token: str, w: float, where: str) -> None:
        if w > pool.get(token, (0.0, ""))[0]:
            pool[token] = (w, where)

    for t in a.tags:
        add(t, W_TAG, "name")
    for t in words(a.ocr):
        add(t, W_OCR, "text")
    for lab, conf in a.labels:
        for t in words(lab.replace("_", " ")):
            add(t, W_LABEL * min(1.0, conf + 0.3), "label")
    got = 0.0
    why: list[str] = []
    for w in q:
        hit = pool.get(w)
        if hit is None and len(w) >= 4:  # 'shock' ~ 'shocked'
            pre = [(v, k) for k, v in pool.items() if len(k) >= 4 and (k.startswith(w) or w.startswith(k))]
            if pre:
                hit = (max(pre)[0][0] * 0.8, max(pre)[0][1])
        if hit:
            got += hit[0]
            why.append(f"{w} ({hit[1]})")
    return got / len(q), why


def clip_scale(cos: float) -> float:
    return float(min(1.0, max(0.0, (cos - CLIP_FLOOR) / (CLIP_FULL - CLIP_FLOOR))))


def search(
    lib: Library,
    query: str,
    *,
    kinds: Iterable[str] | None = None,
    categories: Iterable[str] | None = None,
    k: int = 6,
    model: Clip | None = None,
    use_clip: bool = True,
) -> list[Match]:
    """The best `k` files for `query`, best first. Only files with some evidence are returned."""
    assets = lib.assets(kinds=kinds)
    if categories is not None:
        cats = set(categories)
        assets = [a for a in assets if a.category in cats]
    if not assets:
        return []
    sims: dict[str, float] = {}
    if use_clip:
        model = model or Clip.load(lib.root)
        ids, mat = lib.embeddings()
        if model is not None and len(ids):
            qv = model.texts([query])[0]
            cos = mat @ qv
            sims = {i: float(c) for i, c in zip(ids, cos, strict=True)}
    out: list[Match] = []
    for a in assets:
        t, why = text_score(query, a)
        c = clip_scale(sims[a.id]) if a.id in sims else -1.0
        hi, lo = max(t, c), max(0.0, min(t, c))
        score = 0.75 * hi + 0.25 * lo if c >= 0 else t
        if score <= 0:
            continue
        if c > 0:
            why = [*why, f"looks like it ({sims[a.id]:.2f})"]
        out.append(Match(a, score, t, c, why))
    out.sort(key=lambda m: (-m.score, m.asset.path))
    return out[:k]


__all__ = ["CLIP_FLOOR", "CLIP_FULL", "Match", "clip_scale", "search", "text_score"]
