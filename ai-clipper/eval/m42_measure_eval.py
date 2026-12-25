"""ADR 0023: measure renders whose edit is known, and compare with the IR and preset that made them.

    uv run python -m eval.m42_measure_eval RENDER IR [RENDER IR ...] [--work DIR]

Each RENDER is an mp4 the engine built from IR (an `.ir.json`); the preset is the IR's `style`. The
renders used for ADR 0023 are a 50 s window (4150–4200 s) of the ranking VOD built as `shorts_9x16` and
`shorts_1x1` (job m42truth). That checks the analyzers against ground truth; it is not a reference
from the wild, and the presets were not tuned on them (docs/HUMAN_TEST_PLAN.md has the real check).
"""

from __future__ import annotations

import json
import sys
import time
from fractions import Fraction
from pathlib import Path
from typing import Any

from styles.measure.measure import aggregate, measure_view, style_patch
from styles.measure.reference import index_reference
from styles.pack import load_pack

HERE = Path(__file__).parent
MATCH_S = 0.2  # a measured event within this of a true one is the same event


def truth(ir: dict[str, Any]) -> dict[str, Any]:
    fps = float(Fraction(str(ir["timeline"]["fps"])))
    items: list[dict[str, Any]] = ir["items"]
    zooms = [i for i in items if i["kind"] == "zoom"]
    v1 = sorted({i["record"]["start"] for i in items if i["kind"] == "clip" and i.get("track") == "V1"})
    caps = [i for i in items if i["kind"] == "caption"]
    return {
        "zoom_in_s": [round(z["record"]["start"] / fps, 3) for z in zooms],
        "zoom_scale": [float(z.get("scale") or 0) for z in zooms],
        "cuts_s": [round(s / fps, 3) for s in v1 if s > 0],
        "caption_style": caps[0]["style"] if caps else None,
        "caption_words": [len(c["words"]) for c in caps],
    }


def matched(found: list[float], want: list[float]) -> tuple[int, int, int]:
    """(true positives, misses, false alarms) with one-to-one matching within MATCH_S."""
    left = list(found)
    tp = 0
    for w in want:
        best = min(left, key=lambda f: abs(f - w), default=None)
        if best is not None and abs(best - w) <= MATCH_S:
            tp += 1
            left.remove(best)
    return tp, len(want) - tp, len(left)


def compare(patch: dict[str, Any], pack: dict[str, Any]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for sec, vals in patch.items():
        for k, v in vals.items():
            t = pack.get(sec, {}).get(k) if isinstance(pack.get(sec), dict) else None
            rows.append({"field": f"{sec}.{k}", "measured": v, "preset": t, "same": v == t})
    return rows


def main(argv: list[str]) -> int:
    work = Path(argv[argv.index("--work") + 1]) if "--work" in argv else HERE / "cache" / "m42"
    args = [a for i, a in enumerate(argv) if a != "--work" and (i == 0 or argv[i - 1] != "--work")]
    if len(args) < 2 or len(args) % 2:
        print(__doc__, file=sys.stderr)
        return 2
    out: list[dict[str, Any]] = []
    lines = ["# Measuring known edits (ADR 0023)", ""]
    for render, ir_path in zip(args[::2], args[1::2], strict=True):
        ir = json.loads(Path(ir_path).read_text())
        t0 = time.monotonic()
        view = index_reference(Path(render), work)
        m = measure_view(view)
        secs = round(time.monotonic() - t0, 1)
        tr = truth(ir)
        ins = [e["start"] for e in m["zoom"]["events"] if e["kind"] == "in"]
        # a zoom item starts when the move starts; measured events start one frame before the first step
        zt = matched([x + 1 / 30 for x in ins], tr["zoom_in_s"])
        ct = matched(m["pacing"]["times"], tr["cuts_s"])
        pack = load_pack(str(ir["style"]), None)[0].model_dump()
        patch = style_patch(aggregate([m]), int(m["layout"]["height"]))
        rows = compare(patch, pack)
        out.append({"render": Path(render).name, "preset": ir["style"], "seconds": secs, "truth": tr,
                    "zooms": dict(zip(("hit", "missed", "false"), zt, strict=True)),
                    "cuts": dict(zip(("hit", "missed", "false"), ct, strict=True)),
                    "zoom_scale": m["zoom"].get("scale") or m["zoom"].get("punch_scale"),
                    "patch": rows, "measurements": m})  # fmt: skip
        same = sum(r["same"] for r in rows)
        lines += [
            f"## {Path(render).name} ({ir['style']})",
            "",
            f"Indexed and measured in {secs} s (a cached index skips straight to measuring).",
            "",
            f"- Zoom-ins: {zt[0]}/{len(tr['zoom_in_s'])} found, {zt[2]} false; "
            f"scale {m['zoom'].get('scale') or m['zoom'].get('punch_scale')} (true {sorted(set(tr['zoom_scale']))}).",
            f"- Cuts: {ct[0]}/{len(tr['cuts_s'])} found, {ct[2]} false.",
            f"- Pack fields equal to the preset: {same}/{len(rows)}.",
            "",
            "| Field | Measured | Preset |",
            "|---|---|---|",
            *[f"| {r['field']} | {r['measured']} | {r['preset']} |" for r in rows if not r["same"]],
            "",
        ]
    res = HERE / "results"
    res.mkdir(exist_ok=True)
    (res / "m42_measure.json").write_text(json.dumps(out, indent=2, default=str) + "\n")
    (res / "m42_measure.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
