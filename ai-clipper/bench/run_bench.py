"""Benchmarks for §8 targets. Writes bench/results/<date>_<sha>.json; fails on a >20% regression.

    uv run python bench/run_bench.py                 # synthetic fixture (60 s 1080p60)
    uv run python bench/run_bench.py --real VOD      # also a real VOD (indexed incrementally)
    uv run python bench/run_bench.py --baseline      # save this run as bench/baseline.json

Only metrics present in both this run and the baseline are compared, and only on the same machine.
"""

from __future__ import annotations

import argparse
import json
import os
import platform
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))

TRACKED = ("synth.index_s", "synth.find_s", "synth.passes_s", "synth.render_s", "daemon.idle_rss_mb")
REGRESSION = 0.20


def sh(*args: str) -> str:
    return subprocess.run(args, capture_output=True, text=True, check=True).stdout.strip()


def machine() -> dict[str, Any]:
    return {
        "chip": sh("sysctl", "-n", "machdep.cpu.brand_string"),
        "cores": int(sh("sysctl", "-n", "hw.ncpu")),
        "ram_gb": round(int(sh("sysctl", "-n", "hw.memsize")) / 2**30),
        "macos": platform.mac_ver()[0],
    }


def make_fixture(d: Path) -> tuple[Path, Path]:
    vod = d / "synth.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "testsrc2=s=1920x1080:r=60:d=60",
            "-f",
            "lavfi",
            "-i",
            "sine=f=220:d=60,volume='if(lt(mod(t,7),3),1,0.03)':eval=frame",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-g",
            "28",
            "-pix_fmt",
            "yuv420p",
            "-c:a",
            "aac",
            "-shortest",
            str(vod),
        ],
        check=True,
    )
    words = []
    t = 0.5
    while t < 59:
        if (t % 7) < 3:
            words.append({"word": " word", "start": round(t, 2), "end": round(t + 0.3, 2), "confidence": 0.9})
        t += 0.4
    tr = d / "synth_transcript.json"
    tr.write_text(
        json.dumps(
            {
                "segments": [{"start": 0.5, "end": 59, "text": "", "words": words}],
                "duration": 60.0,
                "model_size": "fixture",
            }
        )
    )
    return vod, tr


def timed(fn: Any) -> tuple[Any, float]:
    t0 = time.perf_counter()
    out = fn()
    return out, round(time.perf_counter() - t0, 3)


def bench_synth(work: Path, results: dict[str, Any]) -> None:
    from compile.ffmpeg import compile_ffmpeg
    from engine.find import find_candidates
    from index.pipeline import index_vod
    from index.view import IndexView
    from passes.build import build_short
    from styles.pack import load_pack

    vod, tr = make_fixture(work)
    (_, out, recs), dt = timed(lambda: index_vod(vod, params={"transcript_path": str(tr)}, root=work / "index"))
    results["synth.index_s"] = dt
    results["synth.index_stages"] = {k: round(r.finished - r.started, 2) for k, r in recs.items()}
    view = IndexView(out)
    _, results["synth.find_s"] = timed(lambda: find_candidates(view, k=5))
    style, folder = load_pack("shorts_9x16")
    ir, results["synth.passes_s"] = timed(
        lambda: build_short(view, style, folder, (1.0, 41.0), job="b", deliverable="b")
    )
    rr, results["synth.render_s"] = timed(lambda: compile_ffmpeg(ir, work / "short.mp4", work_dir=work / "render"))
    results["synth.short_s"] = rr.seconds


def bench_daemon(work: Path, results: dict[str, Any]) -> None:
    env = {**os.environ, "CA_DATA_DIR": str(work / "daemon")}
    proc = subprocess.Popen(
        [sys.executable, "-m", "engine.daemon"], cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    try:
        for _ in range(100):
            if (work / "daemon" / "daemon.json").exists():
                break
            time.sleep(0.1)
        time.sleep(2.0)
        rss_kb = int(sh("ps", "-o", "rss=", "-p", str(proc.pid)))
        results["daemon.idle_rss_mb"] = round(rss_kb / 1024, 1)
    finally:
        proc.terminate()
        proc.wait(10)


def bench_real(vod: str, work: Path, results: dict[str, Any]) -> None:
    from compile.ffmpeg import compile_ffmpeg
    from engine.find import find_candidates
    from index.pipeline import index_vod
    from index.view import IndexView
    from passes.build import build_short
    from styles.pack import load_pack

    info, out, recs = index_vod(vod)  # incremental: cached stages report their original timings
    results["real.vod_s"] = round(info.duration_s, 1)
    results["real.index_stages_s"] = {k: round(r.finished - r.started, 1) for k, r in recs.items()}
    results["real.index_total_s"] = round(sum(r.finished - r.started for r in recs.values()), 1)
    view = IndexView(out)
    cands, results["real.find_s"] = timed(lambda: find_candidates(view, k=15))
    c = cands[0]
    style, folder = load_pack("shorts_9x16")
    ir, results["real.passes_s"] = timed(
        lambda: build_short(view, style, folder, (c.start, c.end), job="b", deliverable="r")
    )
    rr, results["real.render_s"] = timed(lambda: compile_ffmpeg(ir, work / "real.mp4", work_dir=work / "real"))
    results["real.short_s"] = rr.seconds


def compare(results: dict[str, Any], baseline: dict[str, Any]) -> list[str]:
    if baseline.get("machine") != results.get("machine"):
        return []
    bad: list[str] = []
    for k in TRACKED:
        a, b = baseline["metrics"].get(k), results["metrics"].get(k)
        if isinstance(a, int | float) and isinstance(b, int | float) and a > 0 and b > a * (1 + REGRESSION):
            bad.append(f"{k}: {a} -> {b} (+{(b / a - 1) * 100:.0f}%)")
    return bad


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--real", help="also bench a real VOD")
    ap.add_argument("--baseline", action="store_true", help="save this run as the baseline")
    a = ap.parse_args()
    sha = sh("git", "rev-parse", "--short", "HEAD")
    metrics: dict[str, Any] = {}
    with tempfile.TemporaryDirectory(prefix="ca-bench-") as tmp:
        work = Path(tmp)
        os.environ["CA_DATA_DIR"] = str(work / "data")
        bench_synth(work, metrics)
        bench_daemon(work, metrics)
        if a.real:
            os.environ.pop("CA_DATA_DIR")
            bench_real(a.real, work, metrics)
    results = {"date": time.strftime("%Y-%m-%d"), "git": sha, "machine": machine(), "metrics": metrics}
    out = HERE / "results" / f"{results['date']}_{sha}.json"
    out.write_text(json.dumps(results, indent=2))
    print(json.dumps(results, indent=2))
    base = HERE / "baseline.json"
    if a.baseline:
        base.write_text(json.dumps(results, indent=2))
        return 0
    if base.exists():
        bad = compare(results, json.loads(base.read_text()))
        if bad:
            print("REGRESSION (>20%):\n  " + "\n  ".join(bad), file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
