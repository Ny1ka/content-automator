# M5.1 Media library search (2026-12-22)

`uv run python -m eval.m51_library_eval` (raw numbers: `m51_library.json`).

The 43 pictures in `/Library/User Pictures` (animals, flowers, instruments, sports, nature), converted
from HEIC, went into a scratch library twice: under their real names, and under random ids. Each name
is a query ("red rose", "turntable").

| Search | Top-1 | Top-3 |
|---|---|---|
| By name (real names) | 100% | 100% |
| Vision labels only (random names) | 46.5% | 48.8% |
| MobileCLIP only (random names) | 97.7% | 97.7% |
| Combined, as the app searches (random names) | 95.3% | 95.3% |

- **Cosines:** the right picture's cosine with its query was 0.16–0.33 (median 0.28). The best wrong
  one's was 0.14–0.28 (median 0.18). These two medians set `CLIP_FLOOR` (0.18) and `CLIP_FULL` (0.28) in
  `media/search.py`. The first guess, 0.17/0.27, scored 95.3% top-1 in the tuning run, against 97.7% for
  0.18/0.28.
- **What it misses:** "flower" among nine flowers (a generic query), and a Vision label that outscores
  CLIP (labels like "sport" match several balls).
- **Speed:** a scan with Vision and CLIP took 9.1 s for 86 files (106 ms a file, first time only).
  A search takes 1.1 ms (median).

## Model choice

On the same pictures, zero-shot top-1 against all 43 names:

| MobileCLIP S0 text model | Size | Top-1 | Cosine to fp32 |
|---|---|---|---|
| fp32 | 170 MB | 95.3% | 1 |
| **fp16 (used)** | 85 MB | 95.3% | ≈1 |
| int8 (quantized) | 43 MB | 81.4% | 0.855 |

The fp16 vision model (23 MB) matched fp32 (cosine 0.99999). Total download: 110 MB.
