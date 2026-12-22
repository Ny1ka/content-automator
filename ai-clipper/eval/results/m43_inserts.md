# Finding inserted media (ADR 0024)

## c0_shorts_9x16_v1_inserts.mp4 (9:16)

Indexed and measured in 146.4 s.

- Inserts: 5/5 found, 0 false.
- With the inserts left out: layout facecam_top (split 0.381), cuts at [8.833] s, 3 zoom-ins. Effect at insert starts: {'share': 0.4, 'asset': 'whoosh', 'asset_score': 0.538}.
- Kind right: 5/5; placement right: 5/5; effect at start right: 4/5.

| True insert | Found | Kind | Placement | Effect | Line before |
|---|---|---|---|---|---|
| 10.6–11.8 s text_card, full | 10.6–11.8 s | text_card | full | none | i think in my opinion i've seen more nick than her obviously |
| 20.5–22.5 s photo, band | 20.533–22.533 s | photo | band | none | i'm gonna lie i'm gonna take a nap let me |
| 25.8–27.3 s screenshot, full | 25.8–27.333 s | screenshot | full | whoosh | guy is |
| 31.0–33.5 s clip, band | 31.0–33.533 s | clip | band | none | it's like so funny this is high bro |
| 44.0–45.5 s meme, full | 44.0–45.533 s | meme | full | whoosh | my god bro los polos |

Rules:

```json
[
 {
  "trigger": "reaction",
  "media": "photo",
  "share": 1.0,
  "count": 1
 },
 {
  "trigger": "pause",
  "media": "screenshot",
  "share": 0.33,
  "count": 1
 },
 {
  "trigger": "pause",
  "media": "clip",
  "share": 0.33,
  "count": 1
 },
 {
  "trigger": "pause",
  "media": "meme",
  "share": 0.33,
  "count": 1
 },
 {
  "trigger": "line",
  "media": "text_card",
  "share": 1.0,
  "count": 1
 }
]
```

## c0_shorts_1x1_v1_inserts.mp4 (1:1)

Indexed and measured in 130.3 s.

- Inserts: 5/5 found, 0 false.
- With the inserts left out: layout pip (split None), cuts at [8.833] s, 3 zoom-ins. Effect at insert starts: {'share': 0.0, 'asset': None, 'asset_score': None}.
- Kind right: 5/5; placement right: 5/5; effect at start right: 2/5.

| True insert | Found | Kind | Placement | Effect | Line before |
|---|---|---|---|---|---|
| 10.6–12.1 s meme, full | 10.6–12.133 s | meme | full | none | i think in my opinion i've seen more nick than her obviously |
| 21.0–23.0 s photo, full | 21.0–23.0 s | photo | full | none | lie i'm gonna take a nap let me know |
| 27.0–29.5 s clip, full | 27.0–29.533 s | clip | full | none | guy is like |
| 33.0–34.2 s text_card, box | 33.0–34.2 s | text_card | box | none | is high bro this is like oh it's it's near |
| 44.0–45.6 s screenshot, full | 44.0–45.6 s | screenshot | full | none | my god bro Los Polos |

Rules:

```json
[
 {
  "trigger": "names",
  "media": "screenshot",
  "share": 1.0,
  "count": 1
 },
 {
  "trigger": "reaction",
  "media": "photo",
  "share": 1.0,
  "count": 1
 },
 {
  "trigger": "pause",
  "media": "screenshot",
  "share": 1.0,
  "count": 1
 },
 {
  "trigger": "line",
  "media": "meme",
  "share": 0.33,
  "count": 1
 },
 {
  "trigger": "line",
  "media": "clip",
  "share": 0.33,
  "count": 1
 },
 {
  "trigger": "line",
  "media": "text_card",
  "share": 0.33,
  "count": 1
 }
]
```
