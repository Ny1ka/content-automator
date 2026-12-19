# ADR 0018: Detect Clips and the Clips tab (M3.3)

- Status: accepted (2026-12-19)
- Code: `ai-clipper/engine/{detect,preview,panel_api,build,cli}.py`, `resolve_api/objects.py`
  (`set_playhead`), `panel/src/clips/`, `panel/src/jobs`

## Decisions

- **Pipeline (§7.4):**
  - Tier 0 scoring and NMS come from `find_candidates`: loudness, loud spikes, cue phrases, speech,
    cuts, and M3.1's chat and viewer clips.
  - Then one `clip_label` call per candidate (k = 15 by default). This reuses M1's task: the model
    picks among code-made boundary options and hook lines and writes the type and title. It is
    never asked for a time.
  - Then dedupe: two clips sharing more than half of the shorter one keep the higher-ranked.
  - Then scores are normalised to 0–1 against the top clip.
  - OCR game events aren't scored yet: the OCR we have is overlay-heavy (ADR 0017), and game events
    need per-game rules. That waits for the eval.
- **Evidence is relative.** Chips like "Chat ×4.8", "Loud reactions ×2.0", "3 viewer clips",
  "Marker: …" and "Cue: “wait”" compare the clip with the whole VOD. The ranking VOD has a loud
  spike every ~6.5 s, so "10 loud reactions" sounded special and wasn't. Every clip gets at least
  one chip.
- **Each clip also carries:**
  - A **thumbnail:** a 240 px JPEG from the proxy at the clip's peak second, as a data URL (6–11 KB).
    The panel needs no file access.
  - **Its segment:** the M3.2 segment it falls in.
  - **A preset by type:** this is `None` until Phase 4's packs. `None` means the user's default
    preset; trend edits get 9:16.
- **Persistence:**
  - `<index>/clips/detect.json` holds the results.
  - `<index>/clips/review.json` holds approvals and rejections.
  - A clip's id is its window in tenths of a second, so re-detecting keeps the reviews of moments
    that didn't move.
- **Building:** `build.submit {vod, clip}` builds the clip's own window with its model title and
  hook, deliverable `c{rank}_…`. "Build N" submits one job per approved clip.
- **Preview in Resolve:** this is `clips.preview`.
  - It only runs when Resolve is already open; there's no headless preview.
  - The VOD is imported once into a `Content Automator/VODs` bin, and a `CA review · <VOD>` timeline
    is reused.
  - It sets In/Out to the clip and moves the playhead with `SetCurrentTimecode`, using non-drop
    timecode because OBS records whole-number rates.
  - This writes to the open project. Previewing is a user action in their own project, like an
    attended build.
- **Clips tab** (per `ScreenClips`):
  - A summary banner says where the scores came from and that it ran on this Mac.
  - Filter, and "Build N", which is disabled at 0.
  - The list is score-sorted and doesn't reflow while reviewing; the filter applies when it changes.
  - Keys: J/K move with a roving focus; A and R toggle approve and reject; Space previews.
  - Clicking a card previews it.
  - A detect job shows its progress at the top.
  - With nothing detected, the tab lists indexed VODs with "Detect clips".
  - Jobs gets "Detect clips" on indexed VODs and "Review clips" on finished detects.
- **Clip titles have no grounding check yet.** On the ranking VOD, 14 of 15 names in titles were in
  the transcript, and the 15th ("Technoblade") is likely a transcription spelling. A check like
  M3.2's would have rejected good titles. M3.5's eval decides.

## Verified

- **Unit tests:**
  - Labels and explanations with a fake router; rules-only detect.
  - Relative evidence and the never-empty rule.
  - Dedupe; review round trip and validation; picking the latest results.
  - Clip builds validated; the thumbnail.
  - Preview on the fake Resolve: In/Out, playhead, timeline reuse.
  - Vitest: keys, filter, build, preview error, empty state.
  - Playwright: screenshots at 360 and 560 px, axe, focus moves.
- **Live:**
  - Tier 1 on the 2.4 h ranking VOD: 15 clips, 14 labelled by Tier 1 and 1 by Tier 2, in 16 s cold
    and 1.5 s from the AI cache.
  - The preview in real Resolve Studio 21.0.3 (spike project): In/Out 120–270 at 30 fps, the
    playhead at 01:00:04:00, and the timeline reused.
  - The built panel in Chrome on a real daemon: detect, then J and A on clip 2, Space gave a
    plain-words error with Resolve closed, then Build 1 rendered a 1080×1920 60 fps short (26.7 s
    after Pass 1 trimmed the 32 s window).
