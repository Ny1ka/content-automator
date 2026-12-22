# M5.3 eval: pass 6 on the ranking VOD

`uv run python -m eval.m53_inserts_eval --commons --render 7` (2026-12-22), raw results in
`m53_inserts.json`. ADR 0029.

## Setup

- **VOD:** the ranking stream (index `0fdd7eeef912d0cd`). 7 windows:
  - the top 4 Tier 0 candidates;
  - 3 windows where names come up a lot: 3350–3395 s (Neymar, Counter-Strike, Neon, Fousey),
    7300–7345 s (Archie, Tim), 450–495 s.
- **Preset:** a commentary preset copied from `shorts_9x16`. Inserts are on at 5 a minute, in the gameplay
  band, with these rules:
  - names → photo 70% / text card 30%;
  - reaction → meme 80%;
  - loud → meme 50%;
  - line → text card 40%.
- **Library:** the 43 macOS sample pictures under their names, plus three emoji reaction stickers
  ("laughing", "shocked", "skull"), indexed with Vision and MobileCLIP.
  - It holds almost nothing the streamer talks about. The point is what pass 6 does when the media
    isn't there.
- **Online:** Wikimedia Commons on, through Wikidata. 6 lookups for the whole run (answers cached on
  disk), no errors.
- **Judging:** a frame from each placed insert, judged by Claude. Your judgement is a human test
  (docs/HUMAN_TEST_PLAN.md).

## Results (final run, with every fix below)

| Short | Budget | Placed | Slots | Dropped | What was placed |
|---|---|---|---|---|---|
| 4223–4253 | 3 | 1 | 0 | 0 | laughing sticker after a laugh |
| 4827–4860 | 3 | 1 | 0 | 1 | shocked sticker after a gasp. The second gasp was dropped: "already shown in this short" |
| 5978–6015 | 3 | 0 | 0 | 0 | none: no names, reactions or time phrases |
| 4159–4194 | 3 | 2 | 0 | 0 | shocked sticker after a scream, laughing sticker after a laugh |
| 3350–3395 | 4 | 1 | 0 | 6 | **Neymar** from Commons (Q142794, CC BY-SA 4.0, credit written to `.credits.txt`). The later Neymar mentions were "already shown". Counter-Strike, Neon and Fousey were under the bar |
| 7300–7345 | 4 | 0 | 0 | 3 | none. Archie (0.52) and Tim (0.55) are friends' names; both dropped |
| 450–495 | 4 | 0 | 0 | 0 | none |

**Totals:** 5 placed out of a budget of 24. No wrong picture and no repeats. No gaps: each dropped
insert just leaves the footage playing. No slots, because no line pointed at a name ("this is…").

- **All 5 placements were right:**
  - Neymar is the right person;
  - each sticker follows the reaction sound it answers;
  - stickers are shown whole at 60% of the band, with the gameplay around them.
- **Friends' names never got a picture.** Each one landed on a family-name item or a small place, and
  stayed under the bar.

## What the eval found, and fixed (each with a test)

| Run | Problem | Fix |
|---|---|---|
| 1 | "shocked.png" on random loud lines (line score 0.05), 3× in one short | memes only on a real reaction (a sound event or a reaction word); no file twice in a short |
| 1 | "Neon's" searched with the `'s` | possessives stripped from names |
| 2 | Neymar found (0.85) but the download was refused | Commons' `thumb.wikimedia.org` host allowed (16cfd67) |
| 3 | the same Neymar picture 3× | repeats checked by `source:id` *and* by file (cf415b9) |
| 3 | "screaming shocked" scored 0.5 against `shocked.png` | a reaction query lists alternatives, so one exact name is enough (cf415b9) |
| 4 | Neymar 2×: once downloaded, it's also found in the library by its path | repeats are checked after download, and a repeat is dropped, never a slot (e1179e2) |
| 4 | emoji stickers cropped to fill the band | see-through stills are contained at 60%, with no blurred backing (b9a797e) |
| 5 | "Counter Strike" vs the label "Counter-Strike" (0.52); "Neon" the streamer scored 0.68 as the chemical element, close to the 0.7 bar | names compared letters-only; lower-case Wikidata labels (common nouns) never match a name (bc9c72d) |

Fix 5 came after the final run. It was checked against the run's cached Wikidata answers:
- "Counter Strike" → the Counter-Strike logo at 0.81 (it would be placed);
- "Neon" → 0.40;
- "Fousey" → 0.55 (the right person, but a partial match: "FouseyTube");
- "Neymar" → 0.85, unchanged.

## Limits

- **Under budget on purpose:** 5 of 24. A real library (your memes and reactions) and Pexels would fill
  more, and so would a Tier 1 plan. The style check reports the low insert rate rather than forcing
  weak picks (plan §3.6).
- **No lines pointed at a name, so no slots were tested on the VOD.** Slots are covered by unit tests
  and a Resolve test on the fake.
- **The confidence bars** (referential 0.7, others 0.6) and the fame cut-offs are judgement from this
  one VOD. Calibrate them on your own streams.
- **A build takes 95–240 s a short here:** render plus a style check with retries. Pass 6 itself takes
  under 1 s with a warm cache.
