# Third-party components

Every library, model and asset the product uses or downloads, with its license. Models are never
bundled; each is a one-time, user-consented download (master prompt §5).

## Runtime (Python engine)

| Component | License | Use |
|---|---|---|
| faster-whisper | MIT | transcription |
| CTranslate2 (via faster-whisper) | MIT | whisper inference |
| PyAV (`av`, pinned 18.0.0) | BSD-3-Clause | audio decode for faster-whisper |
| pydantic | MIT | schemas and validation |
| python-dotenv | BSD-3-Clause | dev `.env` loading |
| anthropic | MIT | Tier 3 cloud backend (opt-in, off by default) |
| google-genai | Apache-2.0 | Tier 3 cloud backend (opt-in, off by default) |
| FFmpeg (system, Homebrew) | LGPL/GPL (build-dependent) | decode, analysis, render; invoked as a separate process, not linked |

## Proposed (pending decisions in docs/adr)

| Component | License | ADR |
|---|---|---|
| Pillow | HPND (MIT-CMU) | 0005: caption card rendering |
| apple-foundation-models (community binding, interim) | MIT | 0006: Tier 1 |
| apple-fm-sdk (once Xcode 26) | Apache-2.0 | 0006: Tier 1 |
| mlx, mlx-vlm | MIT | 0007: Tier 2 |
| mlx-community/Qwen3.5-9B-MLX-4bit | Apache-2.0 | 0050: Tier 2 model, optional download (6.0 GB) |

## Models downloaded today

| Model | License | Size |
|---|---|---|
| Systran/faster-whisper-{tiny,small,medium} | MIT | 75 MB / 484 MB / 1.5 GB |

## Dev only

pytest (MIT), hypothesis (MPL-2.0), ruff (MIT), pyright (MIT), pre-commit (MIT).
