"""Mechanics tests for the pause-tightening mode and the Layer 2/3 merge.

    python eval/smoke_test_cutting.py

No API key, no VOD, no ffmpeg — every audio pass is injected as a fixture, so
this runs in under a second and is safe to run on every change. It covers the
parts that are easy to break silently:

  - the three word-gap bands in tighten mode, at their exact boundaries
  - the voice guard (the thing that stops a laugh being cut in half)
  - that silence mode still produces what it always produced
  - word-edge snapping, range subtraction, source->timeline mapping
  - that a cut below the confidence bar can't reach the timeline

Exits non-zero on the first failure.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cutting.decision import TimelineMap, build_decision, snap_to_word_edges, subtract  # noqa: E402
from cutting.keep_ranges import build_keep_ranges  # noqa: E402

FAILURES = []


def check(label, got, want):
    ok = got == want
    print(f"  [{'OK  ' if ok else 'FAIL'}] {label}")
    if not ok:
        print(f"           got:  {got}")
        print(f"           want: {want}")
        FAILURES.append(label)


def words_from_gaps(gaps, word_len=0.5):
    """Build a word list whose consecutive gaps are exactly `gaps`."""
    words, t = [], 0.0
    for g in list(gaps) + [0.0]:
        words.append({"start": round(t, 6), "end": round(t + word_len, 6), "word": "w", "confidence": 1.0})
        t += word_len + g
    return words


def segs(words):
    return [{"start": words[0]["start"], "end": words[-1]["end"], "text": "x", "words": words}]


def tighten(words, end=None, **kw):
    end = end if end is not None else words[-1]["end"]
    kw.setdefault("voice_guard", False)
    return build_keep_ranges(segs(words), "/fake.mp4", 0.0, end, fps=60, pause_mode="tighten", **kw)


print("\n--- gap bands (0.4s floor, 2.5s beat ceiling, 0.2s target) ---")

# Exactly at the boundaries: 0.4 compresses (>= min_gap), 2.5 does not (>= max_gap).
for gap, should_trim in [(0.39, False), (0.4, True), (2.49, True), (2.5, False), (10.0, False)]:
    r = tighten(words_from_gaps([gap]))
    check(f"gap {gap}s -> {'trimmed' if should_trim else 'left alone'}",
          r["_diagnostics"]["pause_trims"], 1 if should_trim else 0)

w = words_from_gaps([1.0])          # words [0,0.5] and [1.5,2.0]; gap 0.5-1.5
r = tighten(w)
kept_after = round(r["keep_ranges"][0]["end"] - w[0]["end"], 6)
kept_before = round(w[1]["start"] - r["keep_ranges"][1]["start"], 6)
check("0.1s kept after the last word", kept_after, 0.1)
check("0.1s kept before the next word", kept_before, 0.1)
check("so the pause becomes 0.2s total", round(kept_after + kept_before, 6), 0.2)
check("compressed 1.0s gap removes 0.8s", r["_diagnostics"]["removed_sec"], 0.8)

r = tighten(words_from_gaps([3.0]))
check("2.5s+ gap recorded as a beat, not a trim",
      (r["_diagnostics"]["pause_trims"], len(r["_diagnostics"]["beats_kept"])), (0, 1))
check("beat gap is left whole in the timeline", len(r["keep_ranges"]), 1)

# Mixed stream: 0.2 keep, 0.5 trim, 1.4 trim, 3.0 beat, 2.0 trim
r = tighten(words_from_gaps([0.2, 0.5, 1.4, 3.0, 2.0]))
check("mixed gaps: 3 trims, 1 beat",
      (r["_diagnostics"]["pause_trims"], len(r["_diagnostics"]["beats_kept"])), (3, 1))


print("\n--- floors are low enough that trims survive ---")

# The silence-mode floors (min_cut 1.5 / min_keep 1.0) would merge all of
# this away. This asserts the mode isn't a no-op, which is the failure that
# would otherwise pass every other test here.
r = tighten(words_from_gaps([0.5] * 8))
check("eight 0.5s gaps all trimmed (not merged away by min_keep)", r["_diagnostics"]["pause_trims"], 8)
check("...and produce 9 keep ranges", len(r["keep_ranges"]), 9)

r = build_keep_ranges(segs(words_from_gaps([0.5] * 8)), "/fake.mp4", 0.0,
                      words_from_gaps([0.5] * 8)[-1]["end"], fps=60,
                      pause_mode="tighten", voice_guard=False, min_cut=1.5, min_keep=1.0)
check("forcing silence-mode floors does suppress them (control)", r["_diagnostics"]["pause_trims"], 0)


print("\n--- voice guard: laughter in a word gap ---")

w = words_from_gaps([1.0, 1.0])
# w = [0,0.5] [1.5,2.0] [3.0,3.5]; gaps are 0.5-1.5 and 2.0-3.0.
# Mark everything silent EXCEPT the first gap -> that gap holds sound.
quiet = [{"start": 0.0, "end": 0.5}, {"start": 1.5, "end": 3.5}]
r = build_keep_ranges(segs(w), "/fake.mp4", 0.0, 3.5, fps=60, pause_mode="tighten", voice_silences=quiet)
check("gap with sustained sound is not compressed", r["_diagnostics"]["pause_trims"], 1)
check("...and is reported as blocked", len(r["_diagnostics"]["blocked_by_voice"]), 1)
check("...with the measured sound run", r["_diagnostics"]["blocked_by_voice"][0]["sound_run"], 1.0)

# A brief tick of sound is measurement noise, not a person: 0.1s < 0.25s run.
tick = [{"start": 0.0, "end": 0.9}, {"start": 1.0, "end": 3.5}]
r = build_keep_ranges(segs(w), "/fake.mp4", 0.0, 3.5, fps=60, pause_mode="tighten", voice_silences=tick)
check("brief 0.1s blip does not block compression", r["_diagnostics"]["pause_trims"], 2)

r = build_keep_ranges(segs(w), "/fake.mp4", 0.0, 3.5, fps=60, pause_mode="tighten", voice_silences=quiet,
                      voice_guard=False)
check("--no-voice-guard compresses it anyway", r["_diagnostics"]["pause_trims"], 2)


print("\n--- dead-air escape hatch (off by default) ---")

r = tighten(words_from_gaps([12.0]))
check("12s gap kept as a beat by default", len(r["_diagnostics"]["beats_kept"]), 1)
r = tighten(words_from_gaps([12.0]), dead_air_gap=10.0)
check("--dead-air-gap 10 cuts it instead", len(r["_diagnostics"]["dead_air_cuts"]), 1)
check("...and it is not counted as a pause trim", r["_diagnostics"]["pause_trims"], 0)
r = build_keep_ranges(segs(words_from_gaps([12.0])), "/fake.mp4", 0.0, 13.0, fps=60,
                      pause_mode="tighten", dead_air_gap=10.0,
                      voice_silences=[{"start": 0.0, "end": 0.5}])
check("voice guard still protects a long gap someone is laughing through",
      len(r["_diagnostics"]["dead_air_cuts"]), 0)


print("\n--- silence mode is untouched by all of the above ---")

# words: [0,0.5] [1.0,1.5] [4.5,5.0] -> gaps of 0.5 then 3.0 (the third word
# of words_from_gaps falls outside the 7.0s window and is filtered out).
w = words_from_gaps([0.5, 3.0, 2.0])
base = build_keep_ranges(segs(w), "/fake.mp4", 0.0, 7.0, fps=60, energy_silences=[])
check("default pause_mode is silence (no mode tag in output)", "pause_mode" in base, False)
check("silence mode output keys", sorted(base.keys()),
      ["_diagnostics", "flagged_for_review", "fps", "keep_ranges", "source_file"])
# 0.5s gap is below GAP_THRESHOLD (2.0). The 3.0s gap (1.5 -> 4.5) pads to
# 1.5+TRAILING_PAD=2.5 and 4.5-LEADING_PAD=4.1, a 1.6s cut that clears MIN_CUT.
check("only the 3.0s gap clears the 2.0s threshold and 1.5s min_cut",
      base["_diagnostics"]["cuts_applied"], 1)
check("silence-mode keep ranges", base["keep_ranges"],
      [{"start": 0.0, "end": 2.5}, {"start": 4.1, "end": 7.0}])


print("\n--- word-edge snapping ---")

words = [{"start": 0.0, "end": 1.0}, {"start": 1.5, "end": 2.5}, {"start": 3.0, "end": 4.0},
         {"start": 6.0, "end": 7.0}, {"start": 7.2, "end": 8.0}, {"start": 10.0, "end": 11.0}]
rng = [{"start": 1.8, "end": 6.5, "action": "cut", "category": "thanks", "confidence": 0.9, "reason": "r"}]
got = snap_to_word_edges(rng, words)[0]
# 1.8 is inside [1.5,2.5] -> expand to 1.5, then back to prev word end 1.0 + 0.1 pad.
# 6.5 is inside [6.0,7.0] -> expand to 7.0, then to next word start 7.2 - 0.1 pad.
check("mid-word boundaries expand outward then take the join pad", (got["start"], got["end"]), (1.1, 7.1))
check("original boundaries recorded", got["snapped_from"], {"start": 1.8, "end": 6.5})

rng = [{"start": 2.9, "end": 4.5, "action": "cut", "category": "thanks", "confidence": 0.9, "reason": "r"}]
got = snap_to_word_edges(rng, words)[0]
check("in-gap boundaries pull to join pad off the neighbours", (got["start"], got["end"]), (2.6, 5.9))

# 8.5 sits in the long 8.0 -> 10.0 gap. Snapping out to 10.0-0.1 would travel
# 1.4s, past max_snap, so it only takes the 0.1 pad instead of swallowing a
# 2s pause the model never looked at.
rng = [{"start": 7.5, "end": 8.5, "action": "cut", "category": "thanks", "confidence": 0.9, "reason": "r"}]
got = snap_to_word_edges(rng, words, max_snap=0.5)[0]
check("a boundary further than max_snap from a word only takes the pad",
      (got["start"], got["end"]), (7.1, 8.6))
got = snap_to_word_edges(rng, words, max_snap=2.0)[0]
check("...but within max_snap it does snap to the word edge",
      (got["start"], got["end"]), (7.1, 9.9))


print("\n--- subtraction and timeline mapping ---")

check("subtract splits, trims and drops ranges",
      subtract([{"start": 0, "end": 10}, {"start": 12, "end": 20}], [(3, 5), (9, 13), (19, 25)]),
      [{"start": 0, "end": 3}, {"start": 5, "end": 9}, {"start": 13, "end": 19}])
check("subtracting a superset leaves nothing",
      subtract([{"start": 5, "end": 8}], [(0, 100)]), [])

tm = TimelineMap([{"start": 0, "end": 10}, {"start": 20, "end": 30}])
check("timeline map: inside first range", tm(5), 5.0)
check("timeline map: inside a removed stretch collapses to the join", tm(15), 10.0)
check("timeline map: after the gap is offset by what was removed", tm(25), 15.0)
check("timeline total", tm.total, 20.0)


print("\n--- the cut bar is enforced at merge time, not just in the prompt ---")

# 0.6s gaps are inside the compressible band, so the pause pass takes some of
# the seconds the off-topic ranges span — which is the whole reason the report
# has to separate "runtime removed" from "source span".
w = words_from_gaps([0.6] * 40, word_len=1.0)
keep = tighten(w)
keep["diagnostics"] = keep.pop("_diagnostics")
offtopic = [
    {"start": 5.0, "end": 9.0, "category": "thanks", "confidence": 0.90, "action": "cut", "reason": "sub thanks"},
    {"start": 15.0, "end": 19.0, "category": "promo", "confidence": 0.60, "action": "cut", "reason": "follow plug"},
    {"start": 25.0, "end": 29.0, "category": "tangent", "confidence": 0.99, "action": "cut", "reason": "funny detour"},
]
d = build_decision(keep, offtopic, segs(w), duration=w[-1]["end"])
check("0.90 thanks is cut", [c["category"] for c in d["offtopic_cuts"]], ["thanks"])
check("0.60 promo is downgraded to review",
      [r["category"] for r in d["flagged_for_review"] if r["category"] == "promo"], ["promo"])
check("tangent at 0.99 is STILL only review",
      [r["category"] for r in d["flagged_for_review"] if r["category"] == "tangent"], ["tangent"])
check("markers: one red per cut, one yellow per review",
      sorted(m["color"] for m in d["markers"]), ["Red", "Yellow", "Yellow"])

cut = d["offtopic_cuts"][0]
overlapping = [k for k in d["keep_ranges"] if k["start"] < cut["end"] and cut["start"] < k["end"]]
check("no keep range survives inside a cut range", overlapping, [])
check("keep ranges stay ordered and non-overlapping",
      all(d["keep_ranges"][i]["end"] <= d["keep_ranges"][i + 1]["start"] for i in range(len(d["keep_ranges"]) - 1)),
      True)
check("report distinguishes runtime removed from source span",
      d["report"]["offtopic_removed_sec"] < d["report"]["offtopic_source_span_sec"], True)


print()
if FAILURES:
    print(f"FAILED: {len(FAILURES)} check(s): {', '.join(FAILURES)}")
    sys.exit(1)
print("All cutting smoke tests passed.")
