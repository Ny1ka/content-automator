"""ADR 0024: find inserted media in references whose inserts are known.

    uv run python -m eval.m43_inserts_eval AROLL [AROLL ...] [--work DIR]

Each AROLL is a short with no inserts (the M4.2 truth renders, `m42truth2`). The script lays five inserts
over each, from files already on this Mac (no downloads): a text card and a meme drawn with Pillow, a
macOS desktop picture of a place, a design mockup screenshot, and a moving clip (a fast push-in and pan
across a macOS picture; the VOD has no footage unlike its own A-roll). Some cover the whole frame, some only the gameplay band or a box, and some
start on the builtin whoosh. Then it indexes each as a reference, runs the insert detector and compares.

The ground truth is synthetic: real references are the human test (docs/HUMAN_TEST_PLAN.md).
"""

from __future__ import annotations

import json
import subprocess
import sys
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

HERE = Path(__file__).parent
REPO = HERE.parent.parent
MATCH_S = 0.25  # a found insert whose start and end are within this of a true one is that insert

PICTURES = {
    "photo": Path("/System/Library/Desktop Pictures/Sonoma.heic"),
    "meme": Path("/Library/User Pictures/Animals/Penguin.heic"),
    "screenshot": REPO / "design" / "proposals" / "mockups" / "screens" / "Segments.png",
    "clip": Path("/Library/User Pictures/Nature/Lightning.heic"),
}


@dataclass(frozen=True)
class Insert:
    start: float
    end: float
    kind: str  # text_card | photo | meme | screenshot | clip
    placement: str  # full | band | box
    sfx: str | None = None


PLANS: dict[str, list[Insert]] = {
    "9:16": [
        Insert(10.6, 11.8, "text_card", "full", "whoosh"),
        Insert(20.5, 22.5, "photo", "band"),
        Insert(25.8, 27.3, "screenshot", "full", "whoosh"),
        Insert(31.0, 33.5, "clip", "band"),
        Insert(44.0, 45.5, "meme", "full", "whoosh"),
    ],
    "1:1": [
        Insert(10.6, 12.1, "meme", "full", "whoosh"),
        Insert(21.0, 23.0, "photo", "full"),
        Insert(27.0, 29.5, "clip", "full", "whoosh"),
        Insert(33.0, 34.2, "text_card", "box"),
        Insert(44.0, 45.6, "screenshot", "full", "whoosh"),
    ],
}


def _size(video: Path) -> tuple[int, int]:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
         "-of", "csv=p=0", str(video)],
        capture_output=True, text=True, check=True,
    ).stdout.strip()  # fmt: skip
    w, h = out.split(",")[:2]
    return int(w), int(h)


def _picture(kind: str, out: Path) -> Path:
    from PIL import Image, ImageDraw, ImageFont

    png = out / f"{kind}.png"
    if png.exists():
        return png
    if kind == "text_card":
        im = Image.new("RGB", (1080, 1080), (24, 24, 32))
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Arial Black.ttf", 110)
        ImageDraw.Draw(im).text((540, 540), "3 HOURS\nLATER", font=font, fill="white", anchor="mm", align="center")
        im.save(png)
        return png
    src = PICTURES[kind]
    if src.suffix == ".heic":
        subprocess.run(["sips", "-s", "format", "png", str(src), "--out", str(png)], capture_output=True, check=True)
    else:
        Image.open(src).convert("RGB").save(png)
    if kind == "meme":
        im = Image.open(png).convert("RGB")
        font = ImageFont.truetype("/System/Library/Fonts/Supplemental/Impact.ttf", max(24, im.height // 9))
        d = ImageDraw.Draw(im)
        for text, y in (("WHEN THE ROUND LOADS", 0.1), ("AND IT'S AUSTRALIA", 0.88)):
            d.text((im.width // 2, int(y * im.height)), text, font=font, fill="white", anchor="mm",
                   stroke_width=max(2, im.height // 120), stroke_fill="black")  # fmt: skip
        im.save(png)
    return png


def _box(ins: Insert, w: int, h: int, split: float) -> tuple[int, int, int, int]:
    """(x, y, width, height) the insert covers."""
    if ins.placement == "full":
        return 0, 0, w, h
    if ins.placement == "band":
        y = int(split * h) // 2 * 2
        return 0, y, w, h - y
    bw, bh = int(0.8 * w) // 2 * 2, int(0.6 * h) // 2 * 2
    return (w - bw) // 2, (h - bh) // 2, bw, bh


def build_truth(aroll: Path, aspect: str, out: Path, split: float = 0.381) -> tuple[Path, list[Insert]]:
    """The A-roll with its plan's inserts laid over it (and the whoosh under some starts)."""
    from passes.context import builtin_sfx

    out.mkdir(parents=True, exist_ok=True)
    video = out / f"{aroll.stem}_inserts.mp4"
    plan = PLANS[aspect]
    if video.exists():
        return video, plan
    w, h = _size(aroll)
    args: list[str] = ["-i", str(aroll)]
    chain: list[str] = []
    last = "0:v"
    for n, ins in enumerate(plan, start=1):
        dur = ins.end - ins.start
        args += ["-loop", "1", "-framerate", "30", "-t", f"{dur:.3f}", "-i", str(_picture(ins.kind, out))]
        x, y, bw, bh = _box(ins, w, h, split)
        move = (
            f"scale={2 * bw}:{2 * bh}:force_original_aspect_ratio=increase,"
            f"zoompan=z='1+0.01*on':x='on*4':y='on*2':d=1:s={bw}x{bh}:fps=30,"
            if ins.kind == "clip"
            else ""
        )
        chain.append(
            f"[{n}:v]{move}scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh},setsar=1,"
            f"setpts=PTS-STARTPTS+{ins.start}/TB[i{n}]"
        )
        chain.append(f"[{last}][i{n}]overlay={x}:{y}:eof_action=pass:enable='between(t,{ins.start},{ins.end})'[v{n}]")
        last = f"v{n}"
    whoosh = [ins for ins in plan if ins.sfx]
    audio = "0:a"
    if whoosh:
        k = len(plan) + 1
        args += ["-i", str(builtin_sfx("whoosh"))]
        chain.append(f"[{k}:a]asplit={len(whoosh)}" + "".join(f"[w{j}]" for j in range(len(whoosh))))
        for j, ins in enumerate(whoosh):
            ms = int(ins.start * 1000)
            chain.append(f"[w{j}]adelay={ms}|{ms},volume=-6dB[d{j}]")
        chain.append("[0:a]" + "".join(f"[d{j}]" for j in range(len(whoosh))) + f"amix=inputs={len(whoosh) + 1}:normalize=0:duration=first[a]")
        audio = "[a]"
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", *args, "-filter_complex", ";".join(chain), "-map", f"[{last}]",
         "-map", audio, "-c:v", "libx264", "-crf", "18", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
         str(video)],
        check=True,
    )  # fmt: skip
    (out / f"{video.stem}.truth.json").write_text(json.dumps([asdict(i) for i in plan], indent=1))
    return video, plan


def score(found: list[dict[str, Any]], plan: list[Insert]) -> dict[str, Any]:
    left = list(found)
    rows: list[dict[str, Any]] = []
    for ins in plan:
        hit = next(
            (f for f in left if abs(f["start"] - ins.start) <= MATCH_S and abs(f["end"] - ins.end) <= MATCH_S), None
        )
        if hit is not None:
            left.remove(hit)
        rows.append({"truth": asdict(ins), "found": hit})
    return {
        "found": sum(r["found"] is not None for r in rows),
        "of": len(plan),
        "false": len(left),
        "false_found": left,
        "kind_right": sum(1 for r in rows if r["found"] and r["found"].get("kind") == r["truth"]["kind"]),
        "placement_right": sum(
            1 for r in rows if r["found"] and r["found"].get("placement") == r["truth"]["placement"]
        ),
        "sfx_right": sum(
            1 for r in rows if r["found"] and (r["found"].get("sfx") is not None) == (r["truth"]["sfx"] is not None)
        ),
        "rows": rows,
    }


def main(argv: list[str]) -> int:
    from styles.measure.measure import measure_view
    from styles.measure.reference import index_reference

    work = Path(argv[argv.index("--work") + 1]) if "--work" in argv else HERE / "work" / "m43"
    arolls = [Path(a) for a in argv if a.endswith(".mp4")]
    results: list[dict[str, Any]] = []
    for aroll in arolls:
        w, h = _size(aroll)
        aspect = "9:16" if h > w * 1.5 else "1:1"
        video, plan = build_truth(aroll, aspect, work / "truth")
        t0 = time.monotonic()
        view = index_reference(video, work / "refs")
        m = measure_view(view)
        ins = m["inserts"]
        r = {"video": video.name, "aspect": aspect, "seconds": round(time.monotonic() - t0, 1), **score(ins["items"], plan)}
        r["rules"] = ins.get("rules")
        r["layout"] = {k: m["layout"].get(k) for k in ("layout", "split")}
        r["cuts"] = m["pacing"]["times"]
        r["zoom_ins"] = m["zoom"].get("count")
        r["insert_sfx"] = {k: ins["sfx"].get(k) for k in ("share", "asset", "asset_score")}
        results.append(r)
        print(f"{video.name}: {r['found']}/{r['of']} found, {r['false']} false, kind {r['kind_right']}, "
              f"placement {r['placement_right']}, sfx {r['sfx_right']}", file=sys.stderr)  # fmt: skip
    out = HERE / "results"
    out.mkdir(exist_ok=True)
    (out / "m43_inserts.json").write_text(json.dumps(results, indent=1))
    (out / "m43_inserts.md").write_text(report(results))
    print(report(results))
    return 0


def report(results: list[dict[str, Any]]) -> str:
    lines = ["# Finding inserted media (ADR 0024)", ""]
    for r in results:
        lines += [
            f"## {r['video']} ({r['aspect']})",
            "",
            f"Indexed and measured in {r['seconds']} s.",
            "",
            f"- Inserts: {r['found']}/{r['of']} found, {r['false']} false.",
            f"- With the inserts left out: layout {r['layout']['layout']} (split {r['layout']['split']}), "
            f"cuts at {r['cuts']} s, {r['zoom_ins']} zoom-ins. Effect at insert starts: {r['insert_sfx']}.",
            f"- Kind right: {r['kind_right']}/{r['found']}; placement right: {r['placement_right']}/{r['found']}; "
            f"effect at start right: {r['sfx_right']}/{r['found']}.",
            "",
            "| True insert | Found | Kind | Placement | Effect | Line before |",
            "|---|---|---|---|---|---|",
        ]
        for row in r["rows"]:
            t, f = row["truth"], row["found"]
            if f is None:
                lines.append(f"| {t['start']}–{t['end']} s {t['kind']}, {t['placement']} | missed | | | | |")
                continue
            lines.append(
                f"| {t['start']}–{t['end']} s {t['kind']}, {t['placement']} | {f['start']}–{f['end']} s | "
                f"{f.get('kind')} | {f.get('placement')} | {f.get('sfx') or 'none'} | {f.get('line', '')[:60]} |"
            )
        for f in r["false_found"]:
            lines.append(f"| (none) | {f['start']}–{f['end']} s | {f.get('kind')} | {f.get('placement')} | | |")
        lines += ["", "Rules:", "", "```json", json.dumps(r.get("rules"), indent=1), "```", ""]
    return "\n".join(lines)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
