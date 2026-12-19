"""Merge the mechanical pause pass (Layer 3) with Mode D off-topic ranges
(Layer 2) into one decision.json covering the whole VOD.

The two passes answer different questions and are deliberately kept apart
until here:

    build_keep_ranges(pause_mode="tighten")  ->  pacing. Where is there slack
        between words? Mechanical, deterministic, no model involved.

    run_mode_d(...)                          ->  subject. Which stretches
        aren't what the video is about? Model judgment, with confidence.

This module is the only place they meet, and the meeting is a plain set
subtraction: keep_ranges minus the `cut` ranges. Everything the model marked
`review` stays in the timeline and comes out as a yellow marker and a line in
the report instead — nothing is ever silently removed on a `review`.

ORDER MATTERS, and this is the reason for the direction chosen. Pause
tightening runs first, on the raw word gaps, and off-topic cuts are subtracted
from its output. Doing it the other way (cut first, then tighten the result)
would hand the tightener gaps that are artifacts of its own joins rather than
real pauses in the speech, and the pad arithmetic would compound. Subtracting
afterward can only ever remove more, never re-introduce a pause, so the
tightened pacing survives intact.
"""
import bisect

# Single source of truth for the cut bar, shared with the analysis layer that
# first applies it. Re-checked here rather than trusted: this module is also
# the entry point for a hand-edited off-topic file or one cached from an
# earlier threshold, and an unreviewed cut below the bar should not reach the
# timeline just because it arrived by a different route.
from analysis.schemas import CUT_CONFIDENCE_MIN, REVIEW_ONLY_CATEGORIES

# Air left on each side of an off-topic join, matching the pause-tightening
# pad so a content removal lands with the same pacing as a trimmed pause
# rather than announcing itself as a jump cut.
JOIN_PAD = 0.1

# How far a model-supplied boundary is allowed to travel when it gets snapped
# out to the enclosing word edges. Beyond this the boundary is treated as
# roughly right but not trustworthy to the second, and only JOIN_PAD of slack
# is taken — rather than swallowing a multi-second pause the model never
# actually looked at.
MAX_SNAP = 2.0


def _flatten_words(transcript_segments: list[dict]) -> list[dict]:
    words = [w for seg in transcript_segments for w in seg.get("words", [])]
    words.sort(key=lambda w: w["start"])
    return words


def snap_to_word_edges(
    ranges: list[dict],
    words: list[dict],
    join_pad: float = JOIN_PAD,
    max_snap: float = MAX_SNAP,
) -> list[dict]:
    """Move each range's boundaries onto word edges, outward.

    Two steps per range:

      1. Expand to whole words. A boundary that lands mid-word moves to that
         word's outer edge, so a cut never leaves half of a shoutout audible.
         Outward, not inward: the model was asked to cover the whole detour,
         so an imprecise boundary is far more likely to be clipping the detour
         short than to be overreaching into content.

      2. Pull the cut point into the surrounding silence, stopping `join_pad`
         away from the neighbouring on-topic word. This consumes the dead air
         on both sides of the removal, so the join reads as a 0.2s beat
         instead of the leading and trailing pauses stacking up back to back.

    `snapped_from` is recorded on each range so the report can show how far a
    boundary moved and the editor can spot a model that's boundary-blind.
    """
    starts = [w["start"] for w in words]
    # Separate sorted copy: `words` is ordered by start, and whisper can emit a
    # word whose end runs past the next word's end, so the parallel end list
    # isn't reliably sorted and can't be bisected.
    sorted_ends = sorted(w["end"] for w in words)
    out = []

    for r in ranges:
        r = dict(r)
        s, e = r["start"], r["end"]

        # --- step 1: expand to whole words (indexes by start only, which is sorted) ---
        i = bisect.bisect_right(starts, s) - 1
        if i >= 0 and words[i]["end"] > s:
            s = words[i]["start"]               # boundary sat inside word i
        j = bisect.bisect_right(starts, e) - 1
        if j >= 0 and words[j]["end"] > e:
            e = words[j]["end"]                 # boundary sat inside word j

        # --- step 2: take the surrounding air, leaving join_pad ---
        prev_end = _prev_word_end(sorted_ends, s)
        next_start = _next_word_start(starts, e)

        if prev_end is not None:
            cand = prev_end + join_pad
            s = cand if (s - cand) <= max_snap else s - join_pad
        if next_start is not None:
            cand = next_start - join_pad
            e = cand if (cand - e) <= max_snap else e + join_pad

        if e <= s:
            continue
        r["snapped_from"] = {"start": round(r["start"], 3), "end": round(r["end"], 3)}
        r["start"], r["end"] = round(s, 3), round(e, 3)
        out.append(r)

    return sorted(out, key=lambda r: r["start"])


def _prev_word_end(ends: list[float], t: float) -> float | None:
    i = bisect.bisect_right(ends, t) - 1
    return ends[i] if i >= 0 else None


def _next_word_start(starts: list[float], t: float) -> float | None:
    i = bisect.bisect_left(starts, t)
    return starts[i] if i < len(starts) else None


def merge_overlapping(ranges: list[tuple[float, float]]) -> list[tuple[float, float]]:
    merged: list[tuple[float, float]] = []
    for s, e in sorted(ranges):
        if merged and s <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return merged


def subtract(keep_ranges: list[dict], cut_ranges: list[tuple[float, float]]) -> list[dict]:
    """keep_ranges minus cut_ranges, preserving order and dropping empties."""
    cuts = merge_overlapping(cut_ranges)
    out: list[dict] = []
    for kr in keep_ranges:
        pieces = [(kr["start"], kr["end"])]
        for cs, ce in cuts:
            nxt = []
            for ps, pe in pieces:
                if ce <= ps or cs >= pe:
                    nxt.append((ps, pe))
                    continue
                if ps < cs:
                    nxt.append((ps, cs))
                if ce < pe:
                    nxt.append((ce, pe))
            pieces = nxt
        for ps, pe in pieces:
            if pe - ps > 1e-6:
                out.append({"start": round(ps, 3), "end": round(pe, 3)})
    return out


class TimelineMap:
    """Maps source-file seconds to position on the cut timeline.

    Needed because markers have to land on the new timeline, where everything
    that was removed is gone — a marker placed at its source timestamp would
    be off by the total duration cut before it, drifting further out the
    longer the video runs.
    """

    def __init__(self, keep_ranges: list[dict]):
        self.ranges = sorted(keep_ranges, key=lambda r: r["start"])
        self.starts = [r["start"] for r in self.ranges]
        self.cum: list[float] = []
        acc = 0.0
        for r in self.ranges:
            self.cum.append(acc)
            acc += r["end"] - r["start"]
        self.total = acc

    def __call__(self, t: float) -> float:
        if not self.ranges:
            return 0.0
        i = bisect.bisect_right(self.starts, t) - 1
        if i < 0:
            return 0.0
        r = self.ranges[i]
        if t <= r["end"]:
            return self.cum[i] + (t - r["start"])
        return self.cum[i] + (r["end"] - r["start"])  # inside a removed stretch: the join


def build_decision(
    keep_result: dict,
    offtopic_ranges: list[dict],
    transcript_segments: list[dict],
    duration: float,
    join_pad: float = JOIN_PAD,
    max_snap: float = MAX_SNAP,
    markers: bool = True,
    cut_confidence_min: float = CUT_CONFIDENCE_MIN,
    offtopic_ran: bool = True,
) -> dict:
    """Produce the final decision dict consumed by 01_cut_segments.py.

    `keep_result` is build_keep_ranges()'s return value (with _diagnostics
    still attached); `offtopic_ranges` is run_mode_d()'s `ranges`.
    """
    words = _flatten_words(transcript_segments)
    snapped = snap_to_word_edges(offtopic_ranges, words, join_pad=join_pad, max_snap=max_snap)

    review_only = {c.value for c in REVIEW_ONLY_CATEGORIES}
    cuts, reviews = [], []
    for r in snapped:
        is_cut = (
            r["action"] == "cut"
            and r["category"] not in review_only
            and float(r["confidence"]) >= cut_confidence_min
        )
        (cuts if is_cut else reviews).append(r)

    tightened = keep_result["keep_ranges"]
    final = subtract(tightened, [(r["start"], r["end"]) for r in cuts])

    tmap = TimelineMap(final)

    # A review range overlapping someone else's cut range loses the overlapping
    # part — surface the surviving pieces so a yellow marker never points at
    # footage that isn't there any more.
    review_markers = []
    for r in reviews:
        for piece in subtract([{"start": r["start"], "end": r["end"]}], [(c["start"], c["end"]) for c in cuts]):
            review_markers.append((r, piece))

    marker_list = []
    if markers:
        for r in cuts:
            marker_list.append({
                "timeline_sec": round(tmap(r["start"]), 3),
                "duration_sec": 0.0,
                "color": "Red",
                "name": f"CUT {r['category']}",
                "note": (
                    f"{r['reason']} | source {_hms(r['start'])}-{_hms(r['end'])} "
                    f"({r['end'] - r['start']:.1f}s removed, confidence {r['confidence']:.2f})"
                ),
            })
        for r, piece in review_markers:
            marker_list.append({
                "timeline_sec": round(tmap(piece["start"]), 3),
                "duration_sec": round(tmap(piece["end"]) - tmap(piece["start"]), 3),
                "color": "Yellow",
                "name": f"REVIEW {r['category']}",
                "note": (
                    f"{r['reason']} | source {_hms(piece['start'])}-{_hms(piece['end'])} "
                    f"(confidence {r['confidence']:.2f})"
                ),
            })
        marker_list.sort(key=lambda m: m["timeline_sec"])

    # "_diagnostics" when called in-process straight off build_keep_ranges;
    # "diagnostics" when read back from a keep_ranges JSON on disk.
    diagnostics = keep_result.get("_diagnostics") or keep_result.get("diagnostics") or {}

    # Two different numbers per category, because they answer different
    # questions and are not the same once pause tightening has run:
    #   source_span  — how much of the original VOD this category covered
    #   removed      — how much *runtime* cutting it actually saved, i.e. only
    #                  the part that the pause pass hadn't already removed
    # Quoting source_span as "seconds cut" overstates the saving, sometimes by
    # 2x on a gappy stretch, so the report leads with `removed`.
    cut_by_category: dict[str, dict] = {}
    for r in cuts:
        entry = cut_by_category.setdefault(r["category"], {"source_span_sec": 0.0, "removed_sec": 0.0, "ranges": 0})
        entry["source_span_sec"] += r["end"] - r["start"]
        entry["removed_sec"] += _overlap_sec(r["start"], r["end"], tightened)
        entry["ranges"] += 1
    for entry in cut_by_category.values():
        entry["source_span_sec"] = round(entry["source_span_sec"], 3)
        entry["removed_sec"] = round(entry["removed_sec"], 3)

    return {
        "source_file": keep_result["source_file"],
        "fps": keep_result["fps"],
        "pause_mode": keep_result.get("pause_mode", "silence"),
        "keep_ranges": final,
        "flagged_for_review": [
            {
                "start": piece["start"],
                "end": piece["end"],
                "category": r["category"],
                "confidence": r["confidence"],
                "reason": r["reason"],
            }
            for r, piece in review_markers
        ],
        "offtopic_cuts": cuts,
        "markers": marker_list,
        "report": {
            "source_duration_sec": round(duration, 3),
            "after_pause_tightening_sec": round(sum(r["end"] - r["start"] for r in tightened), 3),
            "final_duration_sec": round(tmap.total, 3),
            "pause_trims": diagnostics.get("pause_trims", diagnostics.get("cuts_applied", 0)),
            "pause_removed_sec": round(duration - sum(r["end"] - r["start"] for r in tightened), 3),
            "pauses_kept_as_beats": len(diagnostics.get("beats_kept", [])),
            "dead_air_cuts": len(diagnostics.get("dead_air_cuts", [])),
            "pauses_blocked_by_voice": len(diagnostics.get("blocked_by_voice", [])),
            # Distinguishes "Mode D ran and found nothing" from "Mode D never
            # ran" — they produce the same empty cut list but mean opposite
            # things to whoever reads the report.
            "offtopic_ran": offtopic_ran,
            "offtopic_cut_count": len(cuts),
            # max(0,...) guards against a -0.0 / tiny-negative float when nothing was cut
            "offtopic_removed_sec": max(0.0, round(sum(r["end"] - r["start"] for r in tightened) - tmap.total, 3)),
            "offtopic_source_span_sec": round(sum(r["end"] - r["start"] for r in cuts), 3),
            "cut_by_category": cut_by_category,
            "review_count": len(review_markers),
            "keep_range_count": len(final),
        },
    }


def _overlap_sec(start: float, end: float, ranges: list[dict]) -> float:
    return sum(max(0.0, min(end, r["end"]) - max(start, r["start"])) for r in ranges)


def _hms(t: float) -> str:
    h, rem = divmod(int(t), 3600)
    m, s = divmod(rem, 60)
    frac = t - int(t)
    return f"{h:d}:{m:02d}:{s:02d}.{int(frac * 10)}"


def format_report(decision: dict) -> str:
    rep = decision["report"]
    src, tight, final = rep["source_duration_sec"], rep["after_pause_tightening_sec"], rep["final_duration_sec"]

    lines = [
        f"# Edit report — {decision['source_file'].rsplit('/', 1)[-1]}",
        "",
        "## Runtime",
        "",
        f"| | runtime | change |",
        f"|---|---|---|",
        f"| source VOD | {_hms(src)} | — |",
        f"| after pause tightening | {_hms(tight)} | −{_hms(src - tight)} ({(src - tight) / src:.1%}) |",
    ] + ([
        f"| after off-topic cuts | {_hms(final)} | −{_hms(tight - final)} ({(tight - final) / src:.1%}) |",
    ] if rep.get("offtopic_ran", True) else []) + [
        f"| **final** | **{_hms(final)}** | **−{_hms(src - final)} ({(src - final) / src:.1%})** |",
        "",
        "## Pause tightening",
        "",
        f"- {rep['pause_trims']} pauses trimmed, {rep['pause_removed_sec']:.1f}s removed",
        f"- {rep['pauses_kept_as_beats']} long gaps left in full as intentional beats",
    ] + ([f"- {rep['dead_air_cuts']} dead-air stretches cut out (--dead-air-gap was set)"] if rep.get("dead_air_cuts") else []) + [
        f"- {rep['pauses_blocked_by_voice']} gaps left alone because the voice track had sound in them "
        f"(laughter/reactions the transcript doesn't see)",
        f"- {rep['keep_range_count']} keep ranges on the final timeline",
        "",
        "## Off-topic cuts",
        "",
        (
            "**Mode D has not been run for this decision** — no off-topic file was merged in, so "
            "nothing here was judged on content at all. This is pacing only. Re-run "
            "`build_decision_cli` with `--offtopic-json` once you have a Mode D result."
            if not rep.get("offtopic_ran", True)
            else f"{rep['offtopic_cut_count']} ranges cut, {rep['offtopic_removed_sec']:.0f}s of runtime removed "
                 f"(they span {rep['offtopic_source_span_sec']:.0f}s of the source — the difference is pauses "
                 f"inside them that the tightening pass had already taken)."
            if rep["offtopic_cut_count"]
            else "Mode D ran and found nothing that met the cut bar, so nothing was removed on content grounds."
        ),
        "",
    ]

    if rep["cut_by_category"]:
        lines += ["| category | runtime removed | source span | ranges |", "|---|---|---|---|"]
        for cat, e in sorted(rep["cut_by_category"].items(), key=lambda kv: -kv[1]["removed_sec"]):
            lines.append(f"| {cat} | {e['removed_sec']:.0f}s | {e['source_span_sec']:.0f}s | {e['ranges']} |")
        lines.append("")

    lines += [
        "## Review ranges — kept in the timeline, yellow markers",
        "",
        f"{rep['review_count']} ranges. These are in the edit; scrub each and decide."
        if rep.get("offtopic_ran", True)
        else "None — Mode D has not been run for this decision.",
        "",
    ]
    if decision["flagged_for_review"]:
        lines += ["| source in | source out | len | category | conf | why |", "|---|---|---|---|---|---|"]
        for r in decision["flagged_for_review"]:
            lines.append(
                f"| {_hms(r['start'])} | {_hms(r['end'])} | {r['end'] - r['start']:.0f}s "
                f"| {r['category']} | {r['confidence']:.2f} | {r['reason']} |"
            )
        lines.append("")
    elif rep.get("offtopic_ran", True):
        lines += ["_None._", ""]

    return "\n".join(lines)
