# ADR 0024: Finding inserted media in references

- Status: accepted (2026-12-21).
- Code: `ai-clipper/styles/measure/inserts.py`, used by `measure.measure_view` and `reference.index_reference`.
  Schema: `InsertSpec` / `InsertRule` in `styles/pack.py` (style schema 1.2). AI task: `ai.tasks.INSERT_LABEL`,
  prompt `config/prompts/insert_label_v1.md`.
  Eval: `uv run python -m eval.m43_inserts_eval AROLL […]`, results in `eval/results/m43_inserts.md`.

## Context

Spec §7.3 step 3: find the media a creator cuts in over their own footage, label each, and turn what
called for it into trigger→media-type rules with frequencies. Pass 6 (Phase 5) uses those rules to
choose which lines get an insert.

The spec suggests embedding outliers against the creator's A-roll. On short references that doesn't hold
up. Gameplay keeps changing, so each new screen is an outlier too. The index's feature prints are
whole-frame, so they can't tell an insert over the gameplay band from a page turn.

## Decision

**An insert is an excursion.** Part of the frame changes in one go, shows something unlike the footage,
then changes back to what was there. This is measured on 64 px RGB thumbnails at 15 samples a second:
- **Boundaries.** At least 12% of the frame changes by 30 levels in one sample, and 4× more than in the
  second around it. The changed pixels give the region.
- **Excursions.** Two boundaries over the same region (IoU ≥ 0.5), 0.4–10 s apart:
  - Inside, the region differs from both sides by at least 20 levels.
  - The two sides differ by at most half that.
  - A page turn or scene change never returns. A punch zoom does, so an excursion that starts and ends
    within 0.3 s of a confirmed zoom is left out.
- **Placement.** An insert can be full-frame, a layout band, or a box. A region touching three frame
  edges over most of the frame counts as full: where the insert's colours match what it covers, the
  change stops short of its edge.

**Inserts are taken out of everything else.**
- `index_reference` finds the insert spans before measuring layout. A screenshot full of faces moved
  "the face" and lost the 9:16 split. Excluded samples are NaN, so the split search takes no change
  across them.
- After zooms are confirmed, `measure_view` drops the cuts at insert edges and the zooms inside inserts.
  They belong to the insert, not to the creator's pacing.

**Labels: code first, the VLM only if asked.** The kinds are text card, screenshot, meme, photo and clip.
Each insert gets one keyframe, cropped to its region (`inserts/<n>.jpg` in the index). Tier 0 names the
kind in this order:
- moving inside → clip
- 5+ OCR lines in the region → screenshot
- text on a flat background → text card
- text only at the top and bottom → meme
- else → photo, using the Vision labels it adds over the A-roll

`INSERT_LABEL` sends the keyframe to the local VLM (Tier 2) only when AI tiers are on. The reference
defaults keep them off, so nothing is sent anywhere.

**Triggers and rules.**
- **The line before.** It's the transcript in the 4 s before an insert, from the last pause over 0.5 s.
- **Its triggers** (one or more):
  - `says_what_it_shows`: a 4+ letter word shared with the insert's OCR or labels
  - `names`: a capitalized word after the first
  - `reaction`: a laugh or scream within 1 s
  - `loud`: an audio spike within 0.5 s
  - `pause`: a voice pause at the start
  - `line`: none of these
- **The rules.** For each trigger, which media it led to, as a share and a count.
- **Across references, inserts pool.** The rules count every insert from every reference.

**The effect at insert starts** uses the repeat test from ADR 0023 (`repeats.py`) over the insert starts,
then the matched filter names the effect.

**Patch.** `inserts.enabled` turns on at a median of 0.5 or more inserts a minute. It also writes:
- `per_min`
- `min_s` / `max_s` (from the middle half of durations)
- `placement` (the most common)
- `rules`
- `sfx`, when at least 30% of inserts start on the same effect

**Many references (Nyika, 2026-12-21).** A preset can come from one or two similar videos, or from many
clips of one creator: a creator preset. The reference cap goes from 10 to 50 (engine and panel). The
aggregate now records, for each field, how closely the references agree:
- for numbers, the middle half's spread as a share of the median
- for choices, the winning share

Fields within 25%, or chosen by 60% of references, are the style's `signature`. M4.4 shows signature
against variable fields in the style report, and M4.5 widens tolerances for the variable ones.

## Results (eval/results/m43_inserts.md)

Five inserts over each M4.2 truth short (`m42truth2`), made from files on this Mac only:
- a Pillow text card
- a meme (a user picture with Impact captions)
- a desktop picture of a place
- a design mockup screenshot
- a moving clip (a push-in across a picture)

Some cover the whole frame, some the gameplay band or a box. Three start on the builtin whoosh at −6 dB.

| | Vertical short + inserts | Square short + inserts |
|---|---|---|
| Inserts found | 5/5, 0 false | 5/5, 0 false |
| Start and end | within one sample (0.067 s) | within one sample |
| Kind right (Tier 0) | 5/5 | 5/5 |
| Placement right | 5/5 (two band inserts) | 5/5 (one box) |
| Effect at start right | 4/5 (whoosh at 2 of 3) | 2/5 (whoosh at 0 of 3) |
| Layout, cuts, zooms with inserts left out | facecam_top 0.381, cut 8.83 s, 3 zoom-ins: the same as without inserts | pip, cut 8.83 s, 3 zoom-ins: the same |

The M4.2 eval is unchanged with the insert step in place: no inserts are found in the plain renders, and
zooms and cuts stay 3/3 and 1/1.

## Limits

- The ground truth is synthetic. Real inserts slide in, fade, or sit in a frame with a border and a
  drop shadow.
  - A slide or a fade over more than a sample or two has no one-sample boundary, so it's missed.
  - A bordered insert's region includes the border.
  - Real references are the human test.
- An insert that is cut into the middle of a scene change (it doesn't return to the same look) is missed.
- An insert over 10 s, or one that is most of the video, is footage, not an insert.
- The kinds are coarse. Reaction GIFs and movie clips are both `clip` unless the VLM labels them. A photo
  with a caption only at the top reads as a meme.
- Triggers come from the words, the sound events and the pauses. Meaning (an insert that illustrates a
  joke) needs the model and is for Pass 6.
- A whoosh mixed under speech is still mostly missed (ADR 0023).
