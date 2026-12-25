# ADR 0025: Learn Style

- Status: accepted (2026-12-21).
- Code: `ai-clipper/styles/learn.py` (the run), `styles/notes.py` (`style.md` and `report.html`),
  `PresetStore.set_learned`. CLI: `engine learn <preset>`. RPC: `presets.learn` (a job, kind `learn`,
  one at a time per preset). AI task: `ai.tasks.STYLE_MD`, prompt `config/prompts/style_md_v1.md`.
  Eval: `ai-clipper/eval/results/m44_learn.md`. Panel design: `design/proposals/LearnStyle.md`.

## Context

Spec §7.3, steps 4 and 5: turn a preset's references into its values, a `style.md` of at most 400 words for
the planner, and a report of what was learned. M4.2 measures one reference and M4.3 finds its inserts.
Nyika's rule (2026-12-21): a preset can come from one or two similar videos or from many clips of one
creator. With many, find what is consistent and copy that.

## Decision

**One run per preset.** `learn` measures every reference file. Measurements are cached per video, so
re-learning after adding one clip only measures the new one. It then combines the measurements, applies
the patch with provenance "measured", and writes `style.md` and `report.html` in the preset folder. Each
reference gets a status:
- `measured`, with a short summary;
- `missing`: the file moved;
- `failed`, with the error. One bad reference doesn't stop the rest;
- `needs_download`: a link. The downloader waits for Nyika's OK on yt-dlp.

**Effects are pooled across references.** A creator reuses one sample in every video. Three zooms per
clip are too few for the coherent method (ADR 0023), but three clips give nine. `pooled_effects` keeps
only what pooling needs from each reference: 1.5 s around each event plus random filler away from them,
so memory stays flat at 50 references. It runs `repeats.repeated_across` on that. When there are enough
events, the pooled share replaces each reference's own reading, and the nearest built-in asset is named.

**Signature vs varies.** `aggregate` marks a field as the creator's signature when the middle half of
its values spans at most 25% of the median, or when 60% of references make the same choice. File facts
(the video height) never count. Ties between choices go to the first reference, so learning twice gives
the same preset. (Before, tie-breaks went through `set` order, which changes between runs.)

**`style.md` comes from a template.** It is written from the learned values and tags each rule "Always"
or "Varies". With AI tiers on, the local model may rewrite it, but the rewrite is kept only if:
- it stays under 400 words;
- it keeps every value (numbers and hex colours, both ways);
- it adds no symbol the template didn't have.

On the eval, Tier 1 (Apple Foundation Models) turned "1.25×" into "1.25°" and "33%" into "33°", so the
template was kept. The template is the dependable path. The model is optional polish.

**The report is self-contained.** Frames are inlined as base64 JPEGs:
- before and during a zoom;
- caption cards;
- either side of a cut;
- the insert keyframes.

It also holds the notes and a table of every value with its range and tag. It is never exported in the
preset `.zip`, because its frames come from other people's videos.

## Consequences

- Learning two uncached references took 6¾ min, almost all of it indexing. A re-learn from cache took 5 s.
- The panel shows statuses, "Always the same" and "Changes from video to video" rows, the insert rules,
  and Open style report (M4.4 panel). The style check (M4.5) uses `agreement` to widen tolerances for
  values that vary.
- Not done: links (downloader), the M4.5 retry loop, real-world creator clips (no permission to fetch any).
