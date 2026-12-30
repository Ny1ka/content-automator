# pyright: basic
# Runs in the Tier 2 venv, not this project's: mlx_vlm is untyped and not installed here.
"""Tier 2 worker: runs inside the optional MLX venv (`python -I tier2_worker.py <model_id>`).

Protocol (JSON lines): prints {"ready": true, "load_s": ...} once loaded, then answers each request
{"prompt", "images", "max_tokens"} with {"text", "s"} or {"error"}. Exits when stdin closes.
Standalone on purpose: it may import only the stdlib and the venv's mlx_vlm.
"""

import json
import sys
import time


def main() -> int:
    model_id = sys.argv[1]
    t0 = time.perf_counter()
    try:
        from mlx_vlm import generate, load  # type: ignore[import-not-found]
        from mlx_vlm.prompt_utils import apply_chat_template  # type: ignore[import-not-found]
        from mlx_vlm.utils import load_config  # type: ignore[import-not-found]

        model, processor = load(model_id)  # type: ignore[misc]
        config = load_config(model_id)  # type: ignore[misc]
    except Exception as e:  # report, don't crash silently
        print(json.dumps({"ready": False, "error": f"{type(e).__name__}: {e}"}), flush=True)
        return 1
    print(json.dumps({"ready": True, "load_s": round(time.perf_counter() - t0, 2)}), flush=True)
    for line in sys.stdin:
        try:
            req = json.loads(line)
            images = req.get("images") or []
            # no thinking first: the bigger models do it unless told not to, and run out of room before the answer
            prompt = apply_chat_template(  # type: ignore[misc]
                processor, config, req["prompt"], num_images=len(images), enable_thinking=False
            )
            t1 = time.perf_counter()
            out = generate(  # type: ignore[misc]
                model, processor, prompt, images or None, max_tokens=int(req.get("max_tokens", 256)),
                temperature=0.0, verbose=False,
            )  # fmt: skip
            text = getattr(out, "text", out)  # type: ignore[misc]
            print(json.dumps({"text": str(text), "s": round(time.perf_counter() - t1, 3)}), flush=True)
        except Exception as e:
            print(json.dumps({"error": f"{type(e).__name__}: {e}"}), flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
