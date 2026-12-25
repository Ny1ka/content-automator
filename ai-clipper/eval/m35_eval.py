"""M3.5 eval: Detect Clips, Find and context segments vs the hand labels, and vs the old Modes A/B.

The labelled VOD (`stream_vod_2026-07-18.mp4`) is no longer on disk; its medium transcript is cached. So this
builds a *transcript-only* index: no loudness, spikes, shots, vision, OCR or chat. That is the same input the old
Gemini Mode A/B runs had, so the comparison is fair, but Tier 0 runs on two of its seven signals (speech
density and cue phrases).

The labels list four topics the streamer named from memory, with wide windows. They measure recall, not
precision. Precision here comes from a judgement file (`eval/judgements/`): Claude read every returned clip's
transcript. Nyika's review at the final test replaces it.

Usage (from ai-clipper/):  uv run python -m eval.m35_eval [--tiers tier1] [--k 15]
Writes eval/results/m35_<vod>.json and .md.
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from typing import Any

import numpy as np

from context.label import label_segments
from context.segments import segment_bounds, window_means
from context.timeline import build_timeline
from engine.detect import detect_clips
from engine.find import find_candidates
from engine.segments import detected, find
from index.view import IndexView

HERE = Path(__file__).parent
VOD = "stream_vod_2026-07-18"


def transcript_index(transcript: dict[str, Any], out: Path) -> IndexView:
    """An index dir holding only what the cached transcript gives: words, sentences, voice ranges."""
    out.mkdir(parents=True, exist_ok=True)
    manifest = {
        "vod": {
            "path": transcript["vod_path"],
            "hash": "e" * 16,
            "fps": "60/1",
            "width": 1920,
            "height": 1080,
            "duration_s": transcript["duration"],
            "has_audio": True,
        },
        "stages": {},
    }
    (out / "manifest.json").write_text(json.dumps(manifest))
    words = [
        [w["word"].strip(), w["start"], w["end"], w["confidence"]] for s in transcript["segments"] for w in s["words"]
    ]
    segs = [[s["start"], s["end"], s["text"].strip()] for s in transcript["segments"]]
    (out / "transcript.json").write_text(json.dumps({"words": words, "segments": segs}))
    (out / "silences.json").write_text(json.dumps({"voice": transcript["silences"], "energy": []}))
    # no audio: flat loudness (z = 0 everywhere, so it neither adds nor removes signal) and no events
    np.save(out / "loudness_m.npy", np.full(int(float(transcript["duration"]) * 10), -23.0, dtype=np.float32))
    (out / "audio_events.json").write_text(json.dumps({"events": [], "onsets": []}))
    return IndexView(out)


def overlaps(a: tuple[float, float], w: dict[str, Any]) -> bool:
    return max(a[0], float(w["approx_start"])) < min(a[1], float(w["approx_end"]))


def coverage(spans: list[tuple[float, float]], topics: list[dict[str, Any]]) -> dict[str, Any]:
    """For each named topic, the 1-based rank of the first returned span that overlaps its window."""
    first = {t["topic"]: next((i + 1 for i, s in enumerate(spans) if overlaps(s, t)), None) for t in topics}
    on_topic = sum(1 for s in spans if any(overlaps(s, t) for t in topics))
    found = sum(1 for r in first.values() if r is not None)
    return {"found": found, "of": len(topics), "first_rank": first, "returned": len(spans), "on_topic": on_topic}


def boundary_errors(starts: list[float], gold: list[float]) -> list[float]:
    return [round(min((abs(s - g) for s in starts), default=float("inf")), 1) for g in gold]


GOLD_ACTIVITY = {"Fortnite": "gameplay", "Talking": "just_chatting", "Rainbow": "gameplay"}  # by label prefix


def _mode_a_activity(label: str) -> str:
    low = label.lower()
    if any(w in low for w in ("fortnite", "rainbow", "siege", "valorant")):
        return "gameplay"
    return "just_chatting" if "talk" in low or "chat" in low else "other"


def activity_agreement(pred: list[tuple[float, float, str]], gold: list[dict[str, Any]]) -> float:
    """Share of the labelled time where the predicted activity matches the gold segment's."""
    agree = total = 0.0
    for g in gold:
        want = next(v for k, v in GOLD_ACTIVITY.items() if str(g["label"]).startswith(k))
        a, b = float(g["start"]), float(g["end"])
        total += b - a
        agree += sum(max(0.0, min(b, e) - max(a, s)) for s, e, act in pred if act == want)
    return round(agree / total, 2) if total else 0.0


def _router(tiers: list[str]) -> Any:
    if not tiers:
        return None
    from ai.router import AIConfig, Router
    from ai.task import Tier

    order: list[Tier] = [t for t in ("tier1", "tier2", "tier3") if t in tiers]  # type: ignore[misc]
    # its own cache, so eval answers never mix with the user's
    return Router(AIConfig(order=(*order, "tier0"), cache_path=HERE / "cache" / "m35_ai.sqlite"))


def judged(clips: list[dict[str, Any]], path: Path) -> dict[str, Any] | None:
    """Precision from a judgement file keyed by "start-end" (rounded seconds)."""
    if not path.exists():
        return None
    marks: dict[str, Any] = json.loads(path.read_text())["clips"]
    keys = [f"{round(c['start'])}-{round(c['end'])}" for c in clips]
    seen = [marks[k] for k in keys if k in marks]
    good = sum(1 for m in seen if m["worthy"])
    return {
        "judged": len(seen),
        "of": len(keys),
        "worthy": good,
        "precision": round(good / len(seen), 2) if seen else None,
    }


def run(k: int, tiers: list[str]) -> dict[str, Any]:
    transcript = json.loads((HERE / "cache" / f"{VOD}_transcript.json").read_text())
    expected = json.loads((HERE / "expected" / f"{VOD}.json").read_text())
    topics: list[dict[str, Any]] = expected["clips"]
    view = transcript_index(transcript, HERE / "cache" / "m35_index")
    router = _router(tiers)
    out: dict[str, Any] = {"vod": VOD, "input": "transcript only (medium)", "k": k, "tiers": tiers or ["tier0"]}

    # --- context: timeline, segments, activities -----------------------------------------------------
    t0 = time.perf_counter()
    timeline = build_timeline(view)
    bounds = segment_bounds(view, timeline, window_means(view, 20.0))
    labelled = label_segments(timeline, bounds, router)
    ctx = view.dir / "context"
    ctx.mkdir(exist_ok=True)
    (ctx / "timeline.json").write_text(json.dumps(timeline))
    (ctx / "segments.json").write_text(json.dumps(labelled))
    acts = detected(view)
    gold = [float(s["start"]) for s in expected["segments"][1:]]  # the two activity changes (2942, 3911)
    mode_a = json.loads((HERE / "cache" / "stream_vod_mode_a_gemini.json").read_text())["segments"]
    out["segments"] = {
        "seconds": round(time.perf_counter() - t0, 1),
        "gold_changes": gold,
        "segments": len(labelled["segments"]),
        "segment_change_error_s": boundary_errors([b[0] for b in bounds[1:]], gold),
        "activities": [{k2: a[k2] for k2 in ("start", "end", "title", "activity")} for a in acts],
        "activity_change_error_s": boundary_errors([float(a["start"]) for a in acts[1:]], gold),
        "mode_a_change_error_s": boundary_errors([float(s["start"]) for s in mode_a[1:]], gold),
        "activity_agreement": activity_agreement(
            [(float(a["start"]), float(a["end"]), str(a["activity"])) for a in acts], expected["segments"]
        ),
        "mode_a_activity_agreement": activity_agreement(
            [(float(m["start"]), float(m["end"]), _mode_a_activity(str(m["label"]))) for m in mode_a],
            expected["segments"],
        ),
    }

    # --- Detect Clips (Tier 0 candidates, then the per-candidate label) --------------------------------
    t0 = time.perf_counter()
    res = detect_clips(view, k=k, router=router, thumbs=False)
    clips: list[dict[str, Any]] = res["clips"]
    spans = [(float(c["start"]), float(c["end"])) for c in clips]
    mode_b: list[dict[str, Any]] = json.loads((HERE / "cache" / "stream_vod_mode_b_gemini.json").read_text())["clips"]
    mb_sorted = sorted(mode_b, key=lambda c: -float(c["confidence"]))
    out["detect"] = {
        "seconds": round(time.perf_counter() - t0, 1),
        "tiers_used": res["tiers"],
        "coverage": coverage(spans, topics),
        "recall_at_k": {
            str(kk): coverage([(c.start, c.end) for c in find_candidates(view, k=kk)], topics)["found"]
            for kk in (5, 10, 15, 25, 50)
        },
        "judged": judged(clips, HERE / "judgements" / f"m35_{VOD}_detect.json"),
        "clips": [{key: c[key] for key in ("start", "end", "type", "title", "score", "snippet")} for c in clips],
    }
    out["mode_b"] = {
        "coverage": coverage([(float(c["start"]), float(c["end"])) for c in mb_sorted], topics),
        "judged": judged(mb_sorted, HERE / "judgements" / f"m35_{VOD}_mode_b.json"),
        "clips": [{key: c[key] for key in ("start", "end", "type", "confidence", "reason")} for c in mb_sorted],
    }

    # --- Find by description, with the topic as the streamer named it ----------------------------------
    rows: list[dict[str, Any]] = []
    for t in topics:
        hits = find(view, str(t["topic"]), limit=3)
        ranks = [i + 1 for i, h in enumerate(hits) if t["approx_start"] <= h["hit"] <= t["approx_end"]]
        rows.append({"topic": t["topic"], "hit_rank": ranks[0] if ranks else None, "hits": [h["hit"] for h in hits]})
    out["find"] = {
        "at_1": sum(1 for r in rows if r["hit_rank"] == 1),
        "at_3": sum(1 for r in rows if r["hit_rank"]),
        "of": len(rows),
        "rows": rows,
    }
    return out


def report(r: dict[str, Any]) -> str:
    d, mb, f, s = r["detect"], r["mode_b"], r["find"], r["segments"]

    def cov(c: dict[str, Any]) -> str:
        return f"{c['found']}/{c['of']} topics; {c['on_topic']}/{c['returned']} returned clips on a named topic"

    def jud(j: dict[str, Any] | None) -> str:
        return f"{j['worthy']}/{j['judged']} = {j['precision']:.0%}" if j and j["judged"] else "not judged"

    lines = [
        f"# M3.5 eval: {r['vod']} ({r['input']})",
        "",
        "| | Detect Clips (K={k}, {t}) | Old Mode B (Gemini) |".format(k=r["k"], t="+".join(r["tiers"])),
        "|---|---|---|",
        f"| Recall (named topics) | {cov(d['coverage'])} | {cov(mb['coverage'])} |",
        f"| Precision (judged) | {jud(d['judged'])} | {jud(mb['judged'])} |",
        f"| Runtime | {d['seconds']} s | n/a (cloud) |",
        "",
        "First rank per topic (Detect / Mode B):",
        "",
    ]
    for t in d["coverage"]["first_rank"]:
        lines.append(f"- {t}: {d['coverage']['first_rank'][t]} / {mb['coverage']['first_rank'][t]}")
    lines += [
        "",
        f"Tier 0 recall vs K: {', '.join(f'K={kk}: {v}' for kk, v in d['recall_at_k'].items())}",
        "",
        f"Find by description: {f['at_1']}/{f['of']} at rank 1, {f['at_3']}/{f['of']} in the top 3.",
    ]
    for row in f["rows"]:
        lines.append(f"- {row['topic']}: rank {row['hit_rank']} (hits at {row['hits']})")
    lines += [
        "",
        f"Segments: {s['segments']} segments, {len(s['activities'])} activities in {s['seconds']} s.",
        f"Activity-change error at gold changes {s['gold_changes']}: activities {s['activity_change_error_s']} s,"
        f" raw segments {s['segment_change_error_s']} s, old Mode A {s['mode_a_change_error_s']} s.",
        f"Activity type agrees with the labels for {s['activity_agreement']:.0%} of the time"
        f" (old Mode A: {s['mode_a_activity_agreement']:.0%}).",
        "",
    ]
    lines += [f"- {a['start']:.0f}-{a['end']:.0f} {a['activity']}: {a['title']}" for a in s["activities"]]
    return "\n".join(lines) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=15)
    ap.add_argument("--tiers", nargs="*", default=["tier1"])
    a = ap.parse_args()
    r = run(a.k, a.tiers)
    res = HERE / "results"
    res.mkdir(exist_ok=True)
    (res / f"m35_{VOD}.json").write_text(json.dumps(r, indent=2))
    md = report(r)
    (res / f"m35_{VOD}.md").write_text(md)
    print(md)


if __name__ == "__main__":
    main()
