"""Segments mode (§7.4, long-form): where each long-form video starts and ends, and what it's about.

Four sources, one shape (`{id, start, end, title, activity, source}`):
- detected: the merged activities from the context layer (ADR 0017), titled from their segments.
- markers:  Twitch stream markers, each running to the next marker (or the end).
- timestamps: pasted chapter lines ("0:00 Intro", "2:17 - Fortnite with friends", "1:05:12 R6").
- find: a description ("the part where we talk about Riot internships") matched against the timeline
  windows by word overlap, grown to the surrounding context segment. Code only: no model call.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

from index.view import IndexView

MIN_SEGMENT_S = 60.0
_TS = re.compile(r"^\s*(?:\[)?((?:\d{1,2}:)?\d{1,2}:\d{2})(?:\])?\s*(?:[-–—:|.)]\s*)?(.*)$")


def parse_clock(text: str) -> float:
    parts = [int(p) for p in text.split(":")]
    s = 0
    for p in parts:
        s = s * 60 + p
    return float(s)


def _seg(i: int, a: float, b: float, title: str, activity: str, source: str) -> dict[str, Any]:
    return {
        "id": f"{source}-{i}",
        "start": round(a, 2),
        "end": round(b, 2),
        "title": title,
        "activity": activity,
        "source": source,
    }


def from_timestamps(text: str, duration: float) -> list[dict[str, Any]]:
    """Chapter lines in any order; lines without a time are ignored. Each runs to the next one."""
    marks: list[tuple[float, str]] = []
    for line in text.splitlines():
        m = _TS.match(line)
        if m:
            t = parse_clock(m.group(1))
            if t < duration:
                marks.append((t, m.group(2).strip() or f"Part at {m.group(1)}"))
    if not marks:
        raise ValueError("no timestamps found; write one per line, like “1:02:15 Ranked games”")
    marks.sort()
    out: list[dict[str, Any]] = []
    for i, (t, title) in enumerate(marks):
        end = marks[i + 1][0] if i + 1 < len(marks) else duration
        if end > t:
            out.append(_seg(i, t, end, title[:80], "", "timestamps"))
    return out


def from_markers(view: IndexView) -> list[dict[str, Any]]:
    if not view.has("twitch.json"):
        return []
    raw: list[dict[str, Any]] = view.read_json("twitch.json").get("markers") or []
    marks = sorted((float(m["t"]), str(m.get("text") or "")) for m in raw)
    out: list[dict[str, Any]] = []
    for i, (t, text) in enumerate(marks):
        end = marks[i + 1][0] if i + 1 < len(marks) else view.duration
        if end - t >= MIN_SEGMENT_S:
            out.append(_seg(i, t, end, text[:80] or f"From marker {i + 1}", "", "markers"))
    return out


def detected(view: IndexView) -> list[dict[str, Any]]:
    if not view.has("context/segments.json"):
        return []
    data = view.read_json("context/segments.json")
    segs = {int(s["id"]): s for s in data.get("segments", [])}
    out: list[dict[str, Any]] = []
    for i, a in enumerate(data.get("activities", [])):
        parts = [segs[k] for k in a.get("segments", []) if k in segs]
        longest = max(parts, key=lambda s: float(s["end"]) - float(s["start"]), default=None)
        title = (
            (a.get("game") or "") or (str(longest["title"]) if longest else "") or str(a["activity"]).replace("_", " ")
        )
        out.append(_seg(i, float(a["start"]), float(a["end"]), title[:80], str(a["activity"]), "detected"))
    return out


_WORD = re.compile(r"[a-z][a-z']{2,}")


def stem(w: str) -> str:
    """A light English stemmer: enough that "internships" meets "interns" and "skins" meets "skin"."""
    w = w.lower().removesuffix("'s").strip("'")
    for suf, rep, keep in (
        ("ies", "y", 4),
        ("sses", "ss", 4),
        ("ing", "", 5),
        ("ed", "", 5),
        ("es", "", 5),
        ("s", "", 4),
    ):
        if w.endswith(suf) and len(w) - len(suf) >= keep - 1 and not w.endswith("ss"):
            return w[: len(w) - len(suf)] + rep
    return w


def _related(q: str, vocab: set[str]) -> set[str]:
    """Terms sharing a stem of 4+ letters with the query term: "operagx" -> "opera", "internship" -> "intern"."""
    if len(q) < 4:
        return {q} & vocab
    return {t for t in vocab if len(t) >= 4 and (t.startswith(q) or q.startswith(t))}


def find(view: IndexView, text: str, *, limit: int = 3) -> list[dict[str, Any]]:
    """Rank timeline windows by tf-idf overlap with the description; grow the best hits to their segment.

    Windows are scored on their full transcript (the timeline keeps only an excerpt) plus on-screen text."""
    return [{k: v for k, v in h.items() if k != "view"} for h in find_many([view], text, limit=limit)]


def _search_docs(view: IndexView) -> tuple[list[dict[str, Any]], list[list[str]], list[Counter[str]]]:
    """A VOD's timeline windows, the words spoken in each, and each window's stemmed bag of words."""
    rows: list[dict[str, Any]] = view.read_json("context/timeline.json")["windows"]
    words = view.words if view.has("transcript.json") else []
    spoken: list[list[str]] = [[] for _ in rows]
    j = 0
    for i, r in enumerate(rows):
        a, b = float(r["start"]), float(r["end"])
        while j < len(words) and words[j].start < a:
            j += 1
        k = j
        while k < len(words) and words[k].start < b:
            spoken[i].append(words[k].text)
            k += 1
    docs: list[Counter[str]] = []
    for i, r in enumerate(rows):
        body = " ".join(spoken[i]) if words else str(r["text"])
        docs.append(Counter(stem(w) for w in _WORD.findall((body + " " + " ".join(r.get("ocr", []))).lower())))
    if not words:
        spoken = [[str(r["text"])] for r in rows]
    return rows, spoken, docs


MOSTLY = 0.6  # a strict match holds this share of what was asked, rare words counting for more


def find_many(views: list[IndexView], text: str, *, limit: int = 3, strict: bool = False) -> list[dict[str, Any]]:
    """`find` across several VODs at once (New edit on a folder): one vocabulary and one idf over every
    VOD's windows, so a hit in one VOD and a hit in another are scored on the same scale. Each hit says
    which VOD it's in (`view`, an index into `views`). With one VOD this is exactly `find`. `strict`: only
    places that hold most of what was asked, for an answer that must not claim more than what's there."""
    from context.segments import STOP

    usable = [vi for vi, v in enumerate(views) if v.has("context/timeline.json")]
    if not usable:
        raise FileNotFoundError("this VOD has no context timeline yet; index it again to search by description")
    q = [stem(w) for w in _WORD.findall(text.lower()) if w not in STOP]
    if not q:
        raise ValueError("describe the part with a few words, like “talking about Riot internships”")
    per = {vi: _search_docs(views[vi]) for vi in usable}
    all_docs = [d for vi in usable for d in per[vi][2]]
    df = Counter(w for d in all_docs for w in set(d))
    n = len(all_docs)
    groups = [_related(t, set(df)) for t in q]

    def score(d: Counter[str]) -> float:
        total = 0.0
        for g in groups:
            if g:  # a query term counts once per window, through its best related term
                total += max(min(d[t], 3) * math.log((1 + n) / (1 + df[t])) for t in g)
        return total

    # what each term is worth; one that's never said counts as the rarest word there could be
    worth = [max((math.log((1 + n) / (1 + df[t])) for t in g), default=math.log(1 + n)) for g in groups]

    def holds(vi: int, i: int) -> bool:
        near: set[str] = set()
        for d in per[vi][2][max(0, i - 2) : i + 3]:
            near |= set(d)
        return sum(w for g, w in zip(groups, worth, strict=True) if g & near) >= MOSTLY * sum(worth)

    ranked: list[tuple[float, int, int]] = []
    for vi in usable:
        scores = [score(d) for d in per[vi][2]]
        m = len(scores)
        # smooth over neighbours: a topic spans several windows (never across VODs)
        ranked += [(sum(scores[max(0, i - 2) : i + 3]), vi, i) for i in range(m)]
    ranked.sort(key=lambda r: -r[0])  # stable: ties keep VOD order, then time order
    segs: dict[int, list[dict[str, Any]]] = {}
    for vi in usable:
        has = views[vi].has("context/segments.json")
        segs[vi] = views[vi].read_json("context/segments.json").get("segments", []) if has else []
    out: list[dict[str, Any]] = []
    for smooth, vi, i in ranked:
        if smooth <= 0 or len(out) >= limit:
            break
        if strict and not holds(vi, i):
            continue
        rows, spoken, _ = per[vi]
        view = views[vi]
        t = float(rows[i]["start"])
        if any(o["view"] == vi and o["start"] <= t < o["end"] for o in out):
            continue
        host = next((s for s in segs[vi] if float(s["start"]) <= t < float(s["end"])), None)
        a, b = (float(host["start"]), float(host["end"])) if host else (max(0.0, t - 300), min(view.duration, t + 300))
        title = str(host["title"]) if host else text[:80]
        seg = _seg(len(out), a, b, title[:80], str(host["activity"]) if host else "", "find")
        seg["hit"] = round(t, 2)
        seg["score"] = round(smooth, 2)
        seg["snippet"] = " ".join(spoken[i])[:120]
        seg["view"] = vi
        out.append(seg)
    return out


def where_said(view: IndexView, hit: float, text: str) -> int | None:
    """The word (its place in the transcript) nearest to `hit` that `text` is about. The rarest one in the stream
    decides: "riot" says more than "internship program" does. None: nobody says any of it around there."""
    if not view.has("transcript.json"):
        return None
    q = [stem(w) for w in _WORD.findall(text.lower())]
    every = view.words
    stems = [stem(re.sub(r"[^a-z0-9']", "", w.text.lower())) for w in every]

    def same(a: str, b: str) -> bool:
        return a == b or len(a) >= 4 and len(b) >= 4 and (a.startswith(b) or b.startswith(a))

    near = [i for i, w in enumerate(every) if hit - 60 <= w.start <= hit + 90]
    counts = {x: sum(1 for s in stems if same(s, x)) for x in q}
    for x in sorted((x for x in counts if counts[x]), key=lambda x: counts[x]):
        if at := [i for i in near if same(stems[i], x)]:
            return min(at, key=lambda i: abs(every[i].start - hit))
    return None


def list_segments(view: IndexView, source: str, text: str = "") -> list[dict[str, Any]]:
    if source == "detected":
        return detected(view)
    if source == "markers":
        return from_markers(view)
    if source == "timestamps":
        return from_timestamps(text, view.duration)
    if source == "find":
        return find(view, text)
    raise ValueError("source must be detected, markers, timestamps or find")
