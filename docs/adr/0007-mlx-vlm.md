# ADR 0007: Tier 2 model: small VLM via MLX (spike f)

- Status: **proposed; download awaits approval** (master prompt §10.1: ask before adding a model)
- Date: 2026-12-19 · Probe: `ai-clipper/spikes/f_mlx_vlm/probe.py`

## Candidates (Hugging Face metadata checked 2026-12-19)

| Model (MLX 4-bit) | Weights | License | Notes |
|---|---|---|---|
| `mlx-community/Qwen3.5-2B-4bit` | 1.60 GiB | Apache-2.0 | natively multimodal; Roboflow's Dec 2026 small-VLM pick (OCRBench 84.5 for the 2B) |
| `mlx-community/Qwen3-VL-4B-Instruct-4bit` | 2.88 GiB | Apache-2.0 | stronger visual reasoning, nearly 2× the size |
| `mlx-community/Qwen3-VL-2B-Instruct-4bit` | 1.66 GiB | Apache-2.0 | older sibling of Qwen3.5-2B |
| `mlx-community/gemma-4-e2b-it-4bit` | 3.31 GiB | **Gemma terms** | rejected: not a permissive OSI license |
| `mlx-community/SmolVLM2-2.2B-Instruct-mlx` | 4.19 GiB (unquantized) | Apache-2.0 | larger on disk, weaker |

All fit the ≤ 4 GB optional-download budget.

## Decision (proposed)

Default Tier 2: **Qwen3.5-2B-4bit** (smallest, permissive, strong OCR). Offer **Qwen3-VL-4B** as a
"better" option in Settings if the eval shows a gain. Use `mlx-vlm` (MIT) for inference. The probe
measures load time, latency, tokens/s, peak RSS, and JSON validity without repair on a keyframe-labeling
task (scene kind + media-insert type), which is the real Tier 2 workload. Record the measurements here
and add the model to `THIRD_PARTY.md` once chosen.

## Ask Nyika

Approve a one-time ~1.6 GB download (`mlx-community/Qwen3.5-2B-4bit`, plus optionally the 2.9 GB 4B)
into the Hugging Face cache, and installing `mlx-vlm` in a throwaway env to run the probe.
