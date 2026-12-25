"""M5.1 eval: library scan speed and search quality on the macOS sample pictures.

    uv run python -m eval.m51_library_eval [--out eval/results/m51_library.json]

The 43 pictures in /Library/User Pictures (converted from HEIC) are copied twice into a scratch library:
- `named/`: under their real names ("Red Rose.jpg"): name search must find each one;
- `anon/`: under random ids: only Vision labels and CLIP can find them.
Each name is then a query. Reported: top-1 and top-3 for text only, CLIP only and combined, the
cosine of the right picture and of the best wrong one (which set CLIP_FLOOR/CLIP_FULL), and timings.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import shutil
import statistics
import subprocess
import tempfile
import time
from pathlib import Path

from media.clip import Clip
from media.library import Library, clip_embedder, vision_rows
from media.search import search

PICS = Path("/Library/User Pictures")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=Path("eval/results/m51_library.json"))
    args = ap.parse_args()
    model = Clip.load()
    if model is None:
        raise SystemExit("MobileCLIP isn't installed: engine models get clip")
    work = Path(tempfile.mkdtemp(prefix="m51_"))
    lib_dir = work / "Library"
    names: list[str] = []
    for f in sorted(PICS.glob("*/*.heic")):
        name = f.stem
        names.append(name)
        for sub, stem in (("images", name), ("other_anon", "x" + hashlib.sha1(name.encode()).hexdigest()[:8])):
            dest = lib_dir / sub / f"{stem}.jpg"
            dest.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                ["sips", "-s", "format", "jpeg", str(f), "--out", str(dest)], capture_output=True, check=True
            )
    lib = Library(lib_dir, work / "lib.sqlite", root=work)
    t0 = time.perf_counter()
    res = lib.scan(analyze=vision_rows, embed=clip_embedder())
    scan_s = time.perf_counter() - t0
    anon = {a.id: a for a in lib.assets() if a.category == "other"}
    anon_by_name = {
        n: next(a for a in anon.values() if hashlib.sha1(n.encode()).hexdigest()[:8] in a.path) for n in names
    }
    ids, mat = lib.embeddings()
    row = {i: k for k, i in enumerate(ids)}
    stats: dict[str, list[int]] = {"text_named": [], "clip_anon": [], "labels_anon": [], "combined_anon": []}
    right: list[float] = []
    wrong: list[float] = []
    t_search: list[float] = []
    for n in names:
        q = n.lower()
        target = anon_by_name[n]
        qv = model.texts([q])[0]
        cos = {a: float(mat[row[a]] @ qv) for a in anon}
        right.append(cos[target.id])
        wrong.append(max(v for a, v in cos.items() if a != target.id))
        ranked = sorted(anon, key=lambda a: -cos[a])
        stats["clip_anon"].append(ranked.index(target.id))
        t1 = time.perf_counter()
        named = search(lib, q, categories=["images"], k=3, model=model, use_clip=False)
        t_search.append(time.perf_counter() - t1)
        stats["text_named"].append(next((i for i, m in enumerate(named) if Path(m.asset.path).stem == n), 99))
        lab = search(lib, q, categories=["other"], k=3, model=model, use_clip=False)
        stats["labels_anon"].append(next((i for i, m in enumerate(lab) if m.asset.id == target.id), 99))
        comb = search(lib, q, categories=["other"], k=3, model=model)
        stats["combined_anon"].append(next((i for i, m in enumerate(comb) if m.asset.id == target.id), 99))
    report = {
        "pictures": len(names),
        "scan": {**res.to_json(), "wall_s": round(scan_s, 2), "per_file_ms": round(1000 * scan_s / max(1, res.files))},
        "search_ms_median": round(1000 * statistics.median(t_search), 1),
        "top1": {k: round(sum(r == 0 for r in v) / len(v), 3) for k, v in stats.items()},
        "top3": {k: round(sum(r < 3 for r in v) / len(v), 3) for k, v in stats.items()},
        "cos_right": {
            "min": round(min(right), 3),
            "median": round(statistics.median(right), 3),
            "max": round(max(right), 3),
        },
        "cos_best_wrong": {
            "min": round(min(wrong), 3),
            "median": round(statistics.median(wrong), 3),
            "max": round(max(wrong), 3),
        },
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    lib.close()
    shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    main()
