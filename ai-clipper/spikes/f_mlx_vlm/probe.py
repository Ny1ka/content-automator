"""Spike (f): small VLM via MLX with JSON output (Tier 2 candidate).

Task mirrors the real Tier 2 jobs: label a keyframe (scene kind + media-
insert type) into a fixed JSON shape, then validate with pydantic. Reports
load time, per-call latency, generation tokens/s, peak memory, and how many
outputs validated without repair.

Not a project dependency; needs a ~1.6-2.9 GB one-time model download, so it
runs only after Nyika approves (master prompt §10.1 "ask before adding a model").

    uv venv /tmp/vlm -p 3.13
    uv pip install -p /tmp/vlm/bin/python mlx-vlm pydantic pillow
    /tmp/vlm/bin/python -I spikes/f_mlx_vlm/probe.py IMAGE.png [MODEL_ID] [RUNS]

Candidates (both Apache-2.0, see docs/adr/0007-mlx-vlm.md):
    mlx-community/Qwen3.5-2B-4bit          (1.6 GiB)
    mlx-community/Qwen3-VL-4B-Instruct-4bit (2.9 GiB)
"""

from __future__ import annotations

import json
import re
import resource
import statistics
import sys
import time
from typing import Literal

from pydantic import BaseModel, ValidationError

DEFAULT_MODEL = "mlx-community/Qwen3.5-2B-4bit"


class FrameLabel(BaseModel):
    scene: Literal["gameplay", "facecam", "browser", "desktop", "menu", "other"]
    insert_type: Literal["none", "meme_image", "reaction_gif", "movie_clip", "screenshot", "place_photo", "text_card"]
    on_screen_text: str
    description: str


PROMPT = (
    "Label this video frame from a livestream edit. Reply with ONLY a JSON object with keys: "
    '"scene" (one of gameplay, facecam, browser, desktop, menu, other), '
    '"insert_type" (one of none, meme_image, reaction_gif, movie_clip, screenshot, place_photo, text_card), '
    '"on_screen_text" (short, may be empty), "description" (under 15 words).'
)


def extract_json(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise ValueError("no JSON object in output")
    return json.loads(m.group(0))


def main() -> int:
    image = sys.argv[1]
    model_id = sys.argv[2] if len(sys.argv) > 2 else DEFAULT_MODEL
    runs = int(sys.argv[3]) if len(sys.argv) > 3 else 5

    from mlx_vlm import generate, load  # type: ignore[import-not-found]
    from mlx_vlm.prompt_utils import apply_chat_template  # type: ignore[import-not-found]
    from mlx_vlm.utils import load_config  # type: ignore[import-not-found]

    t0 = time.perf_counter()
    model, processor = load(model_id)
    config = load_config(model_id)
    load_s = time.perf_counter() - t0
    prompt = apply_chat_template(processor, config, PROMPT, num_images=1)

    lat, tps, valid, samples = [], [], 0, []
    for _ in range(runs):
        t1 = time.perf_counter()
        out = generate(model, processor, prompt, [image], max_tokens=160, temperature=0.0, verbose=False)
        lat.append(time.perf_counter() - t1)
        text = getattr(out, "text", out)
        if hasattr(out, "generation_tps"):
            tps.append(out.generation_tps)
        try:
            FrameLabel.model_validate(extract_json(text))
            valid += 1
        except (ValueError, ValidationError) as e:
            samples.append({"invalid": text[:300], "error": str(e)[:200]})
        if len(samples) < 2:
            samples.append({"output": text[:300]})

    peak_gb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 2**30  # bytes on macOS
    print(
        json.dumps(
            {
                "model": model_id,
                "load_s": round(load_s, 2),
                "runs": runs,
                "latency_s": {"median": round(statistics.median(lat), 2), "max": round(max(lat), 2)},
                "gen_tokens_per_s": round(statistics.median(tps), 1) if tps else None,
                "valid_without_repair": valid,
                "peak_rss_gb": round(peak_gb, 2),
                "samples": samples[:3],
            },
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
