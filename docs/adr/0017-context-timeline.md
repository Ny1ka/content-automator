# ADR 0017: Context timeline and segment labels (M3.2)

- Status: accepted (2026-12-19)
- Code: `ai-clipper/context/{timeline,segments,label}.py`, `index/stages.py` (`stage_context`),
  `index/runner.py` (`Stage.after`), `ai/tasks.py` (`SEGMENT_LABEL`), `config/prompts/segment_label_v1.md`

## Decisions

- **`context/timeline.json`** holds 20 s windows, all measured by code. Each window has:
  - a transcript excerpt (≤ 240 characters) and a word count
  - loudness and its z-score
  - chat rate, z-score and reaction mix
  - audio-event counts
  - OCR highlights
  - the top Apple Vision labels
  - the layout
  - a visual scene cluster
  - Twitch markers and viewer-clip overlap

  The 2.4 h ranking VOD builds 425 windows (183 KB) in 0.1 s.
- **Two kinds of noise are removed by code, not by the model:**
  - **OCR overlays.** A text position (on a 5% grid) seen in more than 15% of OCR'd frames is an
    overlay: follower counts, the channel handle, sub goals.
  - **Scenes.** These are leader clusters of per-window mean frame embeddings, joined at cosine
    ≥ 0.85, with at most 12. The 0.85 threshold is calibrated on the ranking VOD: adjacent windows
    sit at a median of 0.98, and its full-cam vs. corner-cam frames split cleanly at 0.85. The
    embeddings aren't text-aligned, so a scene is an id plus its labels and layout. The model names
    what's going on when it labels segments.
- **Segment boundaries are code:**
  - TextTiling (lexical cohesion of 6-window blocks either side of each gap), plus 0.5 × the same
    depth score on visual cohesion.
  - Boundaries go where the depth clears mean + 1 SD, strongest first, keeping segments ≥ 5 min.
  - Stream markers are hard boundaries.
  - Each boundary snaps to the longest speech gap within ±30 s.
  - Layout flips are *not* boundaries: streamers toggle full cam every minute or two (77 of 425
    windows on the ranking VOD).

  The constants come from a sweep on the gold-labelled VOD's cached transcript, text only:
  - At block 6 / 1.0 SD, both true activity switches are found, at +77 s and +53 s (gold 2942 s and
    3911 s), among 11 topic cuts in 2 h.
  - Larger blocks moved the cuts further off. Lower thresholds tripled the cuts.

  M3.5 reports this properly.
- **Labels:** one `segment_label` call per segment, through the router.
  - The input is a summary that stays ≤ 2.4k estimated tokens however long the segment is: screen
    share and labels, tf-idf standout words, OCR, chat stats, markers, and evenly spaced transcript
    samples. It is never the raw transcript.
  - The previous segment's label is included, so game spelling stays consistent.
  - Output: `activity` (gameplay, just_chatting, reacting, creative, irl, setup, break, other),
    `game`, `title` and `summary`.
- **Grounding checks.** The on-device model invented streamer names and games on the first live run.
  A failed check uses the router's one repair, then the Tier 0 fallback. The checks:
  - A game must be named in OCR, markers or the standout words.
  - A capitalised word in the title or summary that doesn't occur in the summary is rejected.
    Sentence-initial words are skipped; they're usually ordinary words, so a name that opens a
    sentence can slip through.
  - Code keeps `game` only for gameplay.
- **Activities.** Adjacent segments with the same activity and the same game merge into one
  activity. Chatting, setup and break merge with no game. That gives two levels: topic segments,
  and the activity changes that long-form edits care about.
- **Index stage `context`:**
  - Optional, with hard deps on the transcript and loudness, and soft `after` deps on vision,
    layout, twitch and shots.
  - New in the runner: a soft dep orders stages and invalidates the cache when it re-ran, but isn't
    required. Hard deps don't invalidate on re-run: a rebuilt proxy is identical, and re-running
    vision would cost most of an index.
  - `ai_tiers` comes from the Settings model switches at submit time, so toggling a model
    re-labels. The AI cache makes that cheap.
- **Not done here (deferred to M3.3):** VLM captions of candidate keyframes. That needs Tier 2 and
  runs only on candidates.

## Verified

- Unit tests:
  - windows
  - overlays
  - every timeline field
  - depth and boundary picking
  - a vocabulary-switch fixture split within 20 s
  - forced markers
  - the token budget on a 3 h segment
  - labels and merges with a fake router
  - grounding checks
  - soft-dep invalidation
- **Live, Tier 1 on the ranking VOD:**
  - 18 segments → 6 activities in 47 s cold (22 s with the AI cache)
  - 3 invalid outputs repaired, then 0 after the checks
  - Read as a whole: tier-list chatting with reaction stretches, which is right
