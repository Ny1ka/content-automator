"""`python -m index <vod> [--transcript PATH] [--only a,b] [--force a,b]`: index a VOD, JSONL progress."""

from __future__ import annotations

import argparse
import json
import sys
import time

from .pipeline import index_vod


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="python -m index")
    ap.add_argument("vod")
    ap.add_argument("--transcript", help="existing legacy transcript JSON to reuse")
    ap.add_argument("--only", help="comma-separated stages (plus their deps)")
    ap.add_argument("--force", help="comma-separated stages to recompute")
    ap.add_argument("--jobs", type=int, default=4)
    a = ap.parse_args(argv)
    t0 = time.time()

    def progress(stage: str, frac: float, msg: str) -> None:
        print(
            json.dumps({"t": round(time.time() - t0, 1), "stage": stage, "p": round(frac, 3), "msg": msg}), flush=True
        )

    params = {"jobs": a.jobs, **({"transcript_path": a.transcript} if a.transcript else {})}
    vod, out, recs = index_vod(
        a.vod,
        params=params,
        only=set(a.only.split(",")) if a.only else None,
        force=set(a.force.split(",")) if a.force else None,
        progress=progress,
    )
    summary = {
        "vod": vod.hash,
        "dir": str(out),
        "elapsed_s": round(time.time() - t0, 1),
        "stages": {
            k: {"status": r.status, "s": round(r.finished - r.started, 1), **r.summary} for k, r in recs.items()
        },
    }
    print(json.dumps(summary, indent=2))
    return 0 if all(r.status != "failed" for r in recs.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
