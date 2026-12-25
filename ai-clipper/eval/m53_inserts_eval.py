"""M5.3 eval: pass 6 (external media) on the ranking VOD, with a scratch library.

    uv run python -m eval.m53_inserts_eval [--commons] [--ai] [--render N] [--out eval/results/m53_inserts.json]

A commentary-style preset (inserts on: names → photos, lines → text cards, loud reactions → memes) is
built over the top Tier 0 candidates and three windows where names are said often. The library is
the 43 macOS sample pictures under their names (images/) plus three Pillow reaction stickers
(reactions/), so it holds a few things the streamer says and mostly things they don't: the point is
what pass 6 does when the media isn't there.

Reported per short: the budget, what was placed (role, confidence, source, the line), the open slots,
the drops, and the lookups. `--commons` turns on Wikidata/Commons (live, rate-limited and cached on disk
under the work folder). Each placed insert is written to a contact sheet so a person can judge it; the
judgements live in eval/results/m53_inserts.md.
"""

from __future__ import annotations

import argparse
import json
import shutil
import subprocess
import time
from pathlib import Path
from typing import Any

from engine.build import build
from engine.find import find_candidates
from index.paths import index_root
from index.view import IndexView
from media.finder import Finder
from media.generate import sticker
from media.library import Library, clip_embedder, vision_rows

VOD = "0fdd7eeef912d0cd"
NAMED_WINDOWS = [(3350.0, 3395.0), (7300.0, 7345.0), (450.0, 495.0)]
PICS = Path("/Library/User Pictures")
BUILTIN = Path(__file__).parent.parent / "styles" / "builtin" / "shorts_9x16"
INSERTS: dict[str, Any] = {
    "enabled": True,
    "per_min": 5.0,
    "min_s": 1.0,
    "max_s": 2.2,
    "placement": "band",
    "sfx": "whoosh",
    "rules": [
        {"trigger": "names", "media": "photo", "share": 0.7, "count": 7},
        {"trigger": "names", "media": "text_card", "share": 0.3, "count": 3},
        {"trigger": "says_what_it_shows", "media": "photo", "share": 0.6, "count": 3},
        {"trigger": "reaction", "media": "meme", "share": 0.8, "count": 4},
        {"trigger": "loud", "media": "meme", "share": 0.5, "count": 2},
        {"trigger": "line", "media": "text_card", "share": 0.4, "count": 2},
    ],
}


def make_library(work: Path) -> Library:
    lib_dir = work / "Library"
    for f in sorted(PICS.glob("*/*.heic")):
        dest = lib_dir / "images" / f"{f.stem}.jpg"
        if not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            subprocess.run(
                ["sips", "-s", "format", "jpeg", str(f), "--out", str(dest)], capture_output=True, check=True
            )
    for name, text in (("shocked", "😱"), ("laughing", "😂"), ("skull", "💀")):
        dest = lib_dir / "reactions" / f"{name}.png"
        if not dest.exists():
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(sticker(text, work / "stickers"), dest)
    lib = Library(lib_dir, work / "lib.sqlite", root=work)
    lib.scan(analyze=vision_rows, embed=clip_embedder())
    return lib


def make_preset(work: Path) -> Path:
    styles = work / "Styles"
    dest = styles / "m53_commentary"
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(BUILTIN, dest)
    style = json.loads((dest / "style.json").read_text())
    style.update({"schema_version": "1.3", "slug": "m53_commentary", "name": "M5.3 commentary", "inserts": INSERTS})
    (dest / "style.json").write_text(json.dumps(style, indent=1))
    return styles


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--work", type=Path, default=Path("eval/cache/m53"))
    ap.add_argument("--commons", action="store_true")
    ap.add_argument("--ai", action="store_true")
    ap.add_argument("--top", type=int, default=4)
    ap.add_argument("--render", type=int, default=0, help="render the first N shorts")
    ap.add_argument("--out", type=Path, default=Path("eval/results/m53_inserts.json"))
    a = ap.parse_args()
    work: Path = a.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    lib = make_library(work)
    styles = make_preset(work)
    view = IndexView(index_root() / VOD)
    windows = [(c.start, c.end) for c in find_candidates(view, k=a.top)[: a.top]] + NAMED_WINDOWS
    finder = Finder(lib, sources={"commons": a.commons}, cache=work / "media_cache")
    rows: list[dict[str, Any]] = []
    for n, win in enumerate(windows):
        t0 = time.perf_counter()
        res = build(
            view, presets=["m53_commentary"], window=win, rank=n + 1, styles_dir=styles, use_ai=a.ai,
            edits_root=work / "edits", renders_root=work / "renders", job="m53", render=n < a.render,
            media=lambda: finder,
        )[0]  # fmt: skip
        ir = json.loads(res.ir_path.read_text())
        items = [i for i in ir["items"] if i.get("kind") == "media"]
        num, _, den = str(ir["timeline"]["fps"]).partition("/")
        fr = float(num) / float(den or 1)
        rows.append(
            {
                "window": [round(win[0], 1), round(win[1], 1)],
                "seconds": round(time.perf_counter() - t0, 1),
                "video": str(res.video) if res.video else None,
                "summary": res.summary.get("inserts"),
                "inserts": [
                    {
                        "at_s": round(i["record"]["start"] / fr, 2),
                        "role": i.get("role"),
                        "asset": Path(i["asset"]).name if i.get("asset") else "",
                        "slot": i.get("slot", False),
                        "confidence": i.get("confidence"),
                        "source": i.get("source"),
                        "line": i.get("line"),
                        "query": i.get("query"),
                        "fit": i.get("fit"),
                        "score": i["provenance"]["inputs"].get("score"),
                    }
                    for i in sorted(items, key=lambda i: i["record"]["start"])
                ],
            }
        )
        print(json.dumps(rows[-1], ensure_ascii=False)[:600])
    out = {"commons": a.commons, "ai": a.ai, "lookups": finder.lookups, "errors": finder.errors[:10], "shorts": rows}
    a.out.parent.mkdir(parents=True, exist_ok=True)
    a.out.write_text(json.dumps(out, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
