# ADR 0040: New edit, one screen from references to a finished edit

- Status: accepted (2026-12-26). Nyika's target workflow, after the spec was done.
- Code: `ai-clipper/engine/edit.py` (the `edit` and `edit.resolve` jobs, `understand`, `footage_info`),
  RPCs in `engine/panel_api.py`, `panel/src/edit/EditScreen.tsx`, `panel/src/ui/DropZone.tsx`.
- Design: `design/proposals/NewEdit.md`, `design/proposals/DropZone.md`,
  `design/proposals/mockups/NewEdit.html`.

## Context

Every part of the editor existed by the end of phase 7, but using it took five tabs: index the VOD in
Jobs, learn a style in Presets, find a moment in Clips or Segments, build, then fix things in Polish.
Nyika's goal is simpler: "drop in my reference videos, give it my footage, give it a bit of guidance
with words of how I want to edit the video, and then it edits my video in the style."

## Decision

1. **One job chains what exists.** The `edit` job takes a footage path, a style (a saved slug, or new
   references plus a name) and a sentence of guidance. It runs, in order:
   - Learn Style, when references were given;
   - the index;
   - finding the part;
   - build;
   - the guidance's style changes, applied through polish;
   - render and the style check.

   Nothing new decides how an edit looks. The job only connects the steps.
2. **The guidance is read with no AI, before anything runs.** `understand()` pulls out:
   - the format, length and count;
   - which part to edit;
   - style changes, using the polish grammar (ADR 0032).

   It's instant, so the panel shows the reading back as chips while you type. A wrong reading gets fixed
   by rewording, not after a 20-minute index. Words it can't place are said back as "not sure what … means".
3. **Finding the part** uses what already finds parts:
   - long-form uses segment search;
   - shorts use the best Tier 0 candidate inside the found part;
   - with no part named, it's the best candidate overall.

   The next two matches come back as "Use 0:48:12 instead" buttons. Each one resubmits with an explicit
   window.
4. **The style's aspect wins over the words.** If the guidance says "long-form" but the picked style is
   9:16, it edits 9:16 and says so in a note. Format belongs to the style, not to a sentence.
5. **A style change polish can't make doesn't fail the edit.** It's reported back ("Didn't do 'no music':
   there's no music in this range") and the edit renders as built.
6. **Open in Resolve never launches Resolve headless.** It's for watching the edit, so it needs Resolve
   open, and it builds into the open project. A timeline that's already there gets switched to, not
   built twice.
7. **Drops work in both shells.** Resolve's Electron plugin asks `webUtils.getPathForFile`. The Tauri
   window reports drops with a position, and the zone under that point takes them. That needs one
   plugin permission (`core:event:allow-listen`/`unlisten`). The zone's button or link field is the
   keyboard way in, and the fallback where dropping gives no path.

8. **Footage can be a folder (added the same day).** `edit.footage` on a folder lists its videos, and
   those one level down, newest first, at most 50. It never lists the app's own folders.
   - **A light read for new videos:** silences, sounds, chat and context, plus what they need (audio,
     transcript, loudness). That skips the proxy and vision stages, about 80% of an index by
     `INDEX_STAGE_WEIGHTS`.
   - **One scale across videos:** the part is found with `segments.find_many`, using one vocabulary and
     one idf over every video's windows, so hits in different streams compare fairly. With one video
     the result is exactly `find` (tested).
   - **Candidates across videos:** without a described part, candidates are ranked by score. Each score
     is a sum of z-scores within its own stream, so "how much it stands out there".
   - **Only the picked video gets a full index** (the context stage re-runs once vision exists). A file
     that can't be read is skipped and named in the editor's message.

## Consequences

- New edit is the first tab of the panel and the window, and the popover's main button. The other tabs
  stay as they were for finer work. Index a VOD stays in the popover.
- `TRIM_ALLOWANCE` (1.15) and `SHORT_DEFAULT_S` (15–60 s) are starting values, not fitted to an eval. They
  live in `engine/edit.py`.
- Not verified on this Mac (in `docs/HUMAN_TEST_PLAN.md`):
  - dragging from Finder into the Resolve plugin and into the menu-bar window;
  - Open in Resolve with Resolve open.
