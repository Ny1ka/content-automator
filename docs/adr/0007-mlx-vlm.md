# ADR 0007: Tier 2 model: small VLM via MLX (spike f)

- Status: **accepted** (measured 2026-12-19; download approved by Nyika)
- Probe: `ai-clipper/spikes/f_mlx_vlm/probe.py`. Result: `spikes/results/mlx_vlm_qwen35_2b.json`

## Candidates (Hugging Face metadata, 2026-12-19)

| Model (MLX 4-bit) | Weights | License |
|---|---|---|
| **`mlx-community/Qwen3.5-2B-4bit`** | 1.60 GiB | Apache-2.0 |
| `mlx-community/Qwen3-VL-4B-Instruct-4bit` | 2.88 GiB | Apache-2.0 (not measured) |
| `mlx-community/gemma-4-e2b-it-4bit` | 3.31 GiB | Gemma terms: rejected |

## Measured: Qwen3.5-2B-4bit on real frames from the ranking VOD (M3 Pro)

| Metric | Value |
|---|---|
| First load (incl. 1.6 GB download) / warm load | 42.8 s / 1.5 s |
| Latency per frame (160 max tokens) | 2.6–2.7 s median |
| Generation speed | 63–91 tok/s |
| Peak RSS | 1.8–2.2 GB |
| JSON valid without repair | 9/9 (wrapped in ```json fences; code strips them) |
| Accuracy (human check, t=300 s) | scene `facecam` ✓; on-screen text exact ("Followers: 33") ✓; description ✓; **insert_type `meme_image` ✗** (wall posters) |

## Decision

- Default Tier 2 = **Qwen3.5-2B-4bit** via `mlx-vlm` (MIT). Qwen3-VL-4B stays a possible "better" option,
  pending an eval.
- Use it for **scene labels, OCR-ish reading and short captions** of keyframes. Ask "is this an inserted
  media clip, and what kind" **only for shots code has already flagged as visual outliers** (§7.3-3). Asked
  cold, it hallucinates inserts.
- **Footprint:** the `mlx-vlm` env is **~774 MB** (mlx 250 MB, pyarrow, pandas, scipy, opencv,
  transformers; **no PyTorch**). That breaks the ≤ 300 MB base-install budget, so Tier 2 ships as an
  **optional component** (its own venv, downloaded with the model on user consent), never in the base
  install. A later ADR can trim it with direct `mlx` + `mlx-lm` loading.
