# M4.5 Style check on three builds (2026-12-22)

Preset "Truth": learned (M4.4) from two 1:1 engine renders of the ranking VOD, 4150–4200 s. The style is
punch zooms 1.25× at about 3.6 a minute, Impact 4-word captions 82% down, −14 LUFS and a PiP facecam.
"Off" has the same references, but smooth 1.1× zooms and 2-word captions at mid-height, 48 px.

`engine build 0fdd7eeef912d0cd --window … --preset <folder>`, then `engine check <render> --preset … --ir …`
(the final layout code).

| Build | Plan check (tries) | Output score | Out of range |
|---|---|---|---|
| Truth, 4150–4200 s (the references' own window) | 90 → kept (1) | **100** | none |
| Truth, 2600–2650 s (new footage) | 63 → 67 (2: "at most 3 zooms in this clip") | **73** | cuts 21.8/min (band 0–2.5), shot length 1.6 s: the footage's own scene changes |
| Off, 4150–4200 s | 33 (no retry: values, not rates) | **20** | captions (words, height, size), zooms, cuts |

- The check took 111–180 s per 50 s render (the Vision pass dominates; it's cached per file).
- **Layout hint.** The engine's own renders get the IR's facecam position when the analyzer finds no face
  (on the new window only 3% of samples showed one, so the facecam zooms went unmeasured).
  - The whole PiP window as a band read 2 of 3 punch zooms as cuts, because the window's edges move too.
    An inset box did no better than the face box.
  - The fix: a found face box wins, and the IR box is only the fallback. With it, the same window
    scored 100 (3/3 zooms) and the new window found 3/3.
- **Off's smooth 1.1× zooms weren't detected** (zooms 0). Zooms that small are near the analyzer's
  floor; the zoom size wasn't measured either.
- **Plan cuts are the edit's own.** Counting the VOD's scene changes inside kept clips was tried. It
  overcounted on the same window (3.6 against 1.2 measured) and undercounted on the new one (12.8
  against 22). The footage's scene changes now only stop pause retries that can't help, and add a
  "busy footage" note.
