"""Segment summaries (≤ 3k tokens, never a raw transcript dump) and labels, then merging into activities."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Protocol

from ai.task import Result, estimate_tokens
from ai.tasks import ACTIVITIES, SEGMENT_LABEL, SegmentLabel, sanitize_segment_label

from .segments import tokens

SUMMARY_TOKENS = 2400  # leaves room for the prompt text and the system line under the task's 3k cap
SAMPLE_CHARS = 200


class RouterLike(Protocol):
    def run(self, task: Any, inputs: Mapping[str, Any], **kw: Any) -> Result[Any]: ...


def clock(t: float) -> str:
    s = int(t)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def keywords(rows: Sequence[Mapping[str, Any]], df: Counter[str], n_windows: int, k: int = 12) -> list[str]:
    """Words frequent here and rare elsewhere (tf-idf over windows)."""
    tf: Counter[str] = Counter()
    for r in rows:
        tf.update(tokens(str(r["text"])))
    scored = {w: c * math.log((1 + n_windows) / (1 + df[w])) for w, c in tf.items() if c >= 2}
    return [w for w, _ in sorted(scored.items(), key=lambda kv: (-kv[1], kv[0]))[:k]]


def segment_inputs(
    rows: Sequence[Mapping[str, Any]],
    *,
    index: int,
    count: int,
    df: Counter[str],
    n_windows: int,
    previous: str,
) -> dict[str, Any]:
    start, end = float(rows[0]["start"]), float(rows[-1]["end"])
    lay: Counter[str] = Counter(str(r.get("layout", "screen")) for r in rows)
    labels: Counter[str] = Counter(x for r in rows for x in r.get("labels", []))
    ocr: Counter[str] = Counter(x for r in rows for x in r.get("ocr", []))
    speech = sum(1 for r in rows if int(r.get("words", 0)) > 3) / len(rows)
    share = {k: round(v / len(rows), 2) for k, v in lay.items()}
    screen = ", ".join(f"{k} {round(v * 100)}%" for k, v in sorted(share.items(), key=lambda kv: -kv[1]))
    if labels:
        screen += "; scene labels: " + ", ".join(s for s, _ in labels.most_common(5))
    kw = keywords(rows, df, n_windows)
    chat_rows = [r["chat"] for r in rows if "chat" in r]
    if chat_rows:
        mix: Counter[str] = Counter()
        for c in chat_rows:
            mix.update(c.get("mix", {}))
        peak = max(chat_rows, key=lambda c: float(c["z"]))
        chat = f"{sum(float(c['rate']) for c in chat_rows) / len(chat_rows):.1f} msg/s, peak z {float(peak['z']):.1f}"
        if mix:
            chat += "; reactions: " + ", ".join(f"{k} {v}" for k, v in mix.most_common(4))
    else:
        chat = "no chat replay"
    markers = [m for r in rows for m in r.get("markers", [])]
    base: dict[str, Any] = {
        "activities": ", ".join(ACTIVITIES),
        "previous": previous or "none (this is the first segment)",
        "index": index + 1,
        "count": count,
        "start": clock(start),
        "end": clock(end),
        "minutes": round((end - start) / 60, 1),
        "screen": screen,
        "keywords": ", ".join(kw) or "none",
        "ocr": "; ".join(s for s, _ in ocr.most_common(8)) or "none",
        "chat": chat,
        "markers": "; ".join(markers) or "none",
        "transcript": "",
        # for the fallback and checks, not the prompt
        "layout_share": share,
        "speech_share": speech,
        "keyword_list": kw,
    }
    budget = SUMMARY_TOKENS - estimate_tokens(SEGMENT_LABEL.render(base))
    spoken = [r for r in rows if str(r["text"]).strip()]
    lines: list[str] = []
    if spoken and budget > 0:
        per = estimate_tokens("x" * SAMPLE_CHARS) + 4
        k = max(1, min(len(spoken), budget // per))
        step = len(spoken) / k
        for j in range(k):
            r = spoken[int(j * step)]
            lines.append(f"[{clock(float(r['start']))}] {str(r['text'])[:SAMPLE_CHARS]}")
    base["transcript"] = "\n".join(lines) or "(no speech)"
    return base


def _norm(s: str) -> str:
    return "".join(ch for ch in s.lower() if ch.isalnum())


def label_segments(
    timeline: Mapping[str, Any],
    bounds: Sequence[tuple[float, float]],
    router: RouterLike | None,
    *,
    progress: Callable[[float], None] = lambda f: None,
) -> dict[str, Any]:
    rows: list[dict[str, Any]] = list(timeline["windows"])
    n = len(rows)
    df: Counter[str] = Counter()
    for r in rows:
        df.update(set(tokens(str(r["text"]))))
    segs: list[dict[str, Any]] = []
    previous = ""
    for i, (a, b) in enumerate(bounds):
        members = [r for r in rows if r["start"] < b and r["end"] > a] or rows[-1:]
        inputs = segment_inputs(members, index=i, count=len(bounds), df=df, n_windows=n, previous=previous)
        if router is None:
            res = Result(SEGMENT_LABEL.fallback(inputs), "tier0", "heuristic", fallback_reason="AI off")
        else:
            res = router.run(SEGMENT_LABEL, inputs)
        lab: SegmentLabel = sanitize_segment_label(res.value, inputs)
        game = lab.game.strip() if lab.activity == "gameplay" else ""  # only gameplay has a game
        segs.append(
            {
                "id": i,
                "start": a,
                "end": b,
                "windows": [int(members[0]["i"]), int(members[-1]["i"])],
                "activity": lab.activity,
                "game": game,
                "title": lab.title.strip(),
                "summary": lab.summary.strip(),
                "keywords": inputs["keyword_list"],
                "tier": res.tier,
                "model": res.model,
            }
        )
        previous = f"{lab.activity}" + (f", {game}" if game else "") + f": {lab.title}"
        progress((i + 1) / max(1, len(bounds)))
    return {"segments": segs, "activities": merge_activities(segs)}


def merge_activities(segs: Sequence[Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Adjacent segments with the same activity and game become one activity (a game switch splits them).

    Tier 0 labels can't name a game, so they merge only on matching activity when it's chatting or a break.
    """
    out: list[dict[str, Any]] = []
    for s in segs:
        key = (s["activity"], _norm(str(s["game"])))
        mergeable = bool(key[1]) or s["activity"] in ("just_chatting", "break", "setup")
        if out and mergeable and out[-1]["key"] == key:
            out[-1]["end"] = s["end"]
            out[-1]["segments"].append(s["id"])
            continue
        out.append(
            {
                "key": key,
                "start": s["start"],
                "end": s["end"],
                "activity": s["activity"],
                "game": s["game"],
                "segments": [s["id"]],
            }
        )
    for a in out:
        del a["key"]
    return out
