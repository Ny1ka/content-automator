# ADR 0029: Pass 6, external media in an edit

- Status: accepted (2026-12-22). This builds the external-media plan Nyika approved on 2026-12-22
  (`docs/research/external-media-plan.md` §3).
- Code: `ai-clipper/passes/inserts.py`, `media/finder.py`, `ai/tasks.py` (`INSERT_PLAN`,
  `config/prompts/insert_plan_v1.md`), `compile/ffmpeg.py` (`insert_layers`), `compile/resolve.py`
  (`_place_inserts`), `styles/check.py`, `engine/build.py` (`insert_summary`).
- Eval: `ai-clipper/eval/m53_inserts_eval.py` → `eval/results/m53_inserts.md`.

## Decision

**Pass 6 runs after captions and before SFX** in a preset with `inserts.enabled`. The budget is
`per_min` × the short's length. The rest of pass 6 works like this:

1. **Lines.** The transcript in the window is split into lines, ending at pauses of 0.5 s or more or at
   14 words. Each line gets triggers, the same ones the reference detector uses (ADR 0024):
   - `names`: capitalised words in the middle of a sentence. Words the transcript also has in lower
     case don't count, and neither do low-confidence words or possessive `'s` endings.
   - `says_what_it_shows`: names plus a pointing phrase ("this is", "look at").
   - `reaction`: a laugh, scream, gasp or cheer sound within 1 s.
   - `loud`: 6 dB over the VOD's median.
   - `pause` and `line`.
2. **Scores come from the preset's rules.** A rule's weight is the trigger's share of the reference's
   inserts × the media's share for that trigger. Some lines are skipped for some media:
   - a text card needs a time phrase ("3 hours later");
   - a meme needs a reaction (a sound or a reaction word).

   Pointing at a name adds 0.2. The hook and the last second are scaled down to 30%.
3. **Choosing lines.** At Tier 1–3 the on-device model picks lines and queries from the top 3× budget
   (`INSERT_PLAN`, prompt v1), and the rest follow by score. At Tier 0 the lines go by score alone.
   Inserts are spaced at least 1.5 s apart, and each insert in the budget gets 3 tries.
4. **Finding media** (`media/finder.py`). The role decides where to look:
   - **referential** (the thing named): the library by name or by text in the picture, then the
     Wikidata item's own picture, flag, logo or map on Commons.
   - **illustrative:** the library by meaning, then Commons and Pexels search. Their previews are
     ranked by CLIP.
   - **reaction:** only the library's reactions and memes.
5. **The safe fallback** (§3.6). An insert is an overlay, so leaving one out never leaves a gap:
   - **Clears its bar** (referential 0.7, the rest 0.6): placed. The confidence, source, licence,
     credit and line are kept in the IR (schema 1.1), with up to 5 alternates.
   - **Essential** (referential *and* the line points at it) **but under the bar:** an open slot.
     - If the preset uses text cards, the slot shows a self-made card with the name.
     - Otherwise it shows nothing in the render. In Resolve it's a disabled placeholder on V3 with a
       red "Slot to fill" marker.
   - **Anything else under the bar:** dropped, and the next line is tried. The report gives the reason.

## How sure "a name" has to be

What a single word means is the hard case. With the library alone, nothing beats an exact file name or
on-screen text (0.9). A picture that only *looks* like the name (CLIP alone) is capped at 0.5, under
the referential bar: a look-alike is worse than nothing.

For Wikidata, an exact label or alias match starts at 0.85, then:
- **The item has to be famous enough** for a bare name to mean it, counted in Wikipedias that cover it
  (sitelinks).
  - **One-word names:** 60 or more sitelinks keep 0.85, 20–59 give 0.6, and fewer give 0.4.
    "Neymar" has 160 and "Lisbon" 267. A friend called "Ross" lands on a family-name item (10) or
    Ross-on-Wye (28): both are under the bar.
  - **Names of two or more words** need 5.
- **Some items are dropped outright:** given names, family names, disambiguation pages and Wikimedia
  lists.
- **Multipliers:** the role (image 1, logo/flag 0.95, map 0.9) and the item's rank in the search
  (1, 0.9, 0.8).

## Rate limits

Wikimedia sends HTTP 429 after about a dozen fast calls. To stay under that:
- answers are cached on disk for 30 days, under `media_cache/answers`, keyed without any key;
- live calls are 1 s apart;
- one build makes at most 16 live calls.

An error is "nothing found", never a failed build.

## Compilers

- **FFmpeg:** each insert is a looped still or GIF, or a video seeked to its in-point, overlaid inside
  its box for its window. `cover` scales and crops. `contain` shows the media inside a blurred, darkened
  copy of itself. Inserts go under the captions.
- **Resolve:** inserts go on V3, with layer properties for the box. Stills are pre-encoded to
  ProRes 4444, capped at 2× the timeline. Each insert gets a marker with its credit, licence and line.
  A slot placeholder is disabled. If that fails, it's removed and a warning is logged.
- **Credits:** a `<render>.credits.txt` file sits next to every render with non-own media. Links the
  user pasted add a rights line.

## Smaller rules from the eval (M5.3)

- **No repeats:** a short never shows the same file twice; it uses the next alternate.
- **Zooms make way:** zooms under a big insert (half the frame or more) are removed.
- **Unspent budget is fine:** a short with fewer good lines gets fewer inserts. This is checked against
  the preset's rate by the style check, which counts open slots as planned.

## Not built yet (left for after CHECKPOINT 5)

- **`says_what_it_shows` at plan time:** it means names plus pointing. The reference detector measures
  it from the frames; the plan can't see frames that don't exist yet.
- **Punch-zoom substitutes for dropped reactions:** not built. A dropped reaction leaves the A-roll as
  it is.
- **Reaction stickers:** made by `media.generate.sticker` but never chosen automatically, because the
  reference rules have no sticker media type.
