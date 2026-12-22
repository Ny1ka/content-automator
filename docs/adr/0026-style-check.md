# ADR 0026: Style check and auto-retry

- Status: accepted (2026-12-22).
- Code: `ai-clipper/styles/check.py` (targets, readings, score, retry adjustments, technical QC),
  `engine/build.py` (`plan_with_retries`, the output check, `record_score`),
  `PresetStore.set_score`. CLI: `engine check <video> --preset …`; `engine build --no-check`.
  Schema: style 1.3 (`check`, `pacing.min_pause_s`, zoom triggers `reaction` and `emphasis_word`).
  Eval: `ai-clipper/eval/results/m45_check.md`.

## Context

Spec §7.9: run the Learn Style analyzers on the output, compare with the preset's references per metric,
give an overall score, and run technical QC. §7.5 step 10: re-run the passes whose metrics fall out of
tolerance, at most twice. Goal 3 of the spec says the output's measured statistics must match the
references "within tolerance". Two facts shaped the design:
- Measuring a 50 s output takes about 3 minutes (Vision about 65 s, motion about 80 s, analyzers about
  45 s). Three render-and-measure rounds would add about 9 minutes per short.
- Most metrics follow the preset exactly: zoom size, caption template and loudness. If they miss, the
  render is wrong, and re-planning won't fix that. The ones that come from the content are the cut rate,
  the shot length and the zoom rate. Those depend on how many pauses and loud moments the clip has, and
  those are what a retry can move.

## Decision

**Two readings of one set of metrics.**
- **Plan** (instant): counted from the IR. The retry loop uses it.
- **Output** (minutes): `measure_reference` on the render, exactly as on a reference, so the analyzers'
  biases are the same on both sides. Its score is the preset's style score.

Metrics: cuts per minute, shot length, zooms per minute, zoom size, words per caption, caption height,
caption size (a share of the frame height, so references and output at different sizes compare),
sound effects per minute, inserts per minute, loudness.

**Tolerance is the references' spread, with a floor.**
- The band is the references' min–max (from `aggregate`), never narrower than a floor per metric. The
  floors are in `METRICS`, for example ±25% for rates or ±0.05× for zoom size.
- Rates get one more allowance: a band is never narrower than one event over the output's length. A
  40 s short can't show 0.4 of a zoom.
- `check.tolerance` scales every band.
- A preset with no references is checked against its own values: zoom size, the caption template, the
  zoom cap and loudness.
- Inserts are "not measured" until pass 6 exists (Phase 5).

Score: a metric in its band counts 1, falling to 0 one half-band outside it. Cut and zoom rates weigh
double. The score is the weighted mean, times 100.

**The retry re-plans, and it's cheap.** If the plan fails a rate, `adjust` returns a copy of the pack
with the pass behind it re-tuned, and the plan runs again, at most `check.retries` (2) times. The best
plan is kept.
- **Cuts too many or too few:** `pacing.min_pause_s` moves (the shortest pause that gets tightened,
  default 0.4 s). Plus 0.2 s means fewer cuts; minus 0.1 s means more.
- **Too few zooms:** first add the `reaction` and `emphasis_word` triggers, then bring zooms closer
  together (`min_gap_s` × 0.7, not under 1.5 s), and raise the cap to the band.
- **Too many zooms:** lower the cap to the band.
- A value with provenance "hand" is never touched.
- The preset itself never changes. What was tried goes into `v{n}.check.json`.

The render is measured once, after the retries. If the output fails where the plan passed, that's a
render problem (a caption that didn't pop, a zoom drawn wrong). It's flagged for Polish, not retried.

**Two zoom triggers and the pause length now reach the passes.**
- `reaction` uses the sounds index (laugh, scream, gasp, cheer, ADR 0022). Style patches add it when
  references zoom on reactions.
- `emphasis_word` picks words said 4 LU or more over the 3 s around them, down-weighted so loud spikes
  still win. The schema had this trigger, but no pass used it.
- `pacing.max_dead_air_s` (Learn Style's "longest pause", and the panel's "Longest pause kept") was never
  applied. The trim now scales the dead-air padding to fit it. This happens only when the value was
  measured or set by hand, so built-in presets keep the tuned `keep_ranges` padding. No constant in
  `keep_ranges.py` changed.

**Technical QC.**
- From the plan:
  - gaps on V1;
  - captions running off the frame;
  - clips placed past the frame;
  - capitalised caption words the transcriber was less than 50% sure of (names are where captions go
    wrong).
- From the render:
  - black frames over 0.1 s (a dip transition is allowed its length);
  - frozen picture over 2 s (a warning, since a menu screen can be still);
  - true peak over −1 dBTP.

**Where it shows.**
- Build job results carry `style` (score, what's out of range, problems), and the Jobs row says
  "style 87 · zooms per minute out of range".
- The preset's style score is its latest output check. Presets shows the StyleScore with its
  MetricRows under it, failures first, then the problems.

## Eval (`ai-clipper/eval/results/m45_check.md`)

The Truth preset (learned in M4.4) and an "Off" variant (smooth 1.1× zooms, small mid-frame 2-word
captions), each measured against the same references:

| Build | Output score |
|---|---|
| Truth, the references' own window | 100 |
| Truth, new footage | 73 (one zoom retry; the footage cuts about 22 times a minute by itself) |
| Off, same window | 20 |

Two changes came from the eval:
- **Layout hint.** The engine's own renders give the analyzer the IR's facecam box when it finds no
  face. A face box it does find wins: the PiP window's edges move with a punch zoom, which reads as a cut.
- **Plan cuts.** The plan counts only the edit's cuts. The VOD's scene detector disagreed with the
  analyzer both ways. Instead the footage's scene changes stop futile pause retries and add a note.

## Consequences

- A rendered build takes about 3 minutes longer for the check. `engine build --no-check`, or
  `check.enabled: false` in a preset, turns it off. The plan check and retries take about a second.
- Resolve builds that don't render get the plan check only.
- Tolerance floors are judgement, not tuned on an eval: nobody has scored outputs yet. CHECKPOINT 4
  (Nyika judges output against style scores) is the first calibration.
- Zooms of about 1.1× or less are near the analyzer's floor and can measure as none.
- Content can be out of style when the edit isn't. A clip whose footage cuts constantly can't match
  calm references. The check says so ("busy footage"). Choosing calmer moments is Detect Clips' job.
