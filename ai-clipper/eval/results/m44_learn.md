# M4.4 Learn Style on two references (2026-12-21)

Preset "Truth", made from Square short, with two engine renders in the same style. They are the same short
without and with five inserts (`m42truth2/c0_shorts_1x1_v1.mp4`, `m43/truth/c0_shorts_1x1_v1_inserts.mp4`).
Truth: punch zooms ×1.25 with the pop effect at 3 zooms, Impact captions, −14 LUFS, a pip facecam.

`uv run python -m engine learn truth --dir … --work …`

| | Result |
|---|---|
| References measured | 2 of 2, 404.7 s uncached; 4.6 s re-learn from cache |
| Pooled zoom effects | 6 events, share 1.0, named `pop` (score 0.49) |
| Pack | 1:1 pip, punch 1.25, hold 1.2 s, Impact 72 px, uppercase, pop on zoom, −14 LUFS |
| Signature | zoom, caption and loudness fields all "Always"; inserts "Varies" (0 vs 6 a minute) |
| style.md | 181 words; template kept (Tier 1 rewrite changed symbols, rejected by the check) |
| report.html | 15 frames: zooms, captions, cuts, 3 insert keyframes |
| Repeat runs | identical `style.md` (md5) over 4 runs, with and without AI |
