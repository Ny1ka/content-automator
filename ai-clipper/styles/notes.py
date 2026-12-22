"""`style.md` and the style report for a learned preset (M4.4, ADR 0025).

`style.md` is the plain-language rules the planner reads (§7.3 step 4, at most `MAX_WORDS`). The
template writes it from the numbers. With AI tiers on, the local model condenses the same notes
(`ai.tasks.STYLE_MD`), and the template is kept whenever the model's version breaks a rule (too long,
or a number that isn't in the notes).

`report.html` is self-contained (frames inline), so it opens anywhere and travels with the folder.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

import base64
import html
import re
import subprocess
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from .pack import StylePack

MAX_WORDS = 400
FRAME_W = 180  # px, example frames in the report
TRIGGER_WORDS = {
    "says_what_it_shows": "the line says what's shown",
    "names": "the line names something",
    "reaction": "there's a laugh or scream",
    "loud": "it gets loud",
    "pause": "there's a pause",
    "line": "any other line",
}
MEDIA_WORDS = {"text_card": "a text card", "screenshot": "a screenshot", "meme": "a meme", "photo": "a photo",
               "clip": "a clip"}  # fmt: skip


def _med(agg: dict[str, Any], path: str) -> float | None:
    v = agg.get(path)
    return float(v["median"]) if isinstance(v, dict) and v.get("median") is not None else None


def _range(agg: dict[str, Any], path: str, unit: str = "") -> str:
    v = agg.get(path)
    if not isinstance(v, dict) or v.get("n", 0) < 2 or v["min"] == v["max"]:
        return ""
    return f" ({_n(v['min'])}–{_n(v['max'])}{unit} across references)"


def _n(x: Any) -> str:
    f = float(x)
    return str(int(round(f))) if abs(f - round(f)) < 0.05 and abs(f) >= 3 else f"{f:.2f}".rstrip("0").rstrip(".")


def _tag(agg: dict[str, Any], *paths: str) -> str:
    sig = set(agg.get("signature") or [])
    if agg.get("references", 1) < 2:
        return ""
    return " Always." if any(p in sig for p in paths) else " Varies."


def template_notes(pack: StylePack, agg: dict[str, Any]) -> str:
    """The rules, from the preset's (learned) values and how the references agree."""
    n = int(agg.get("references") or 0)
    f, z, c = pack.format, pack.zoom, pack.captions
    lines = [f"# {pack.name}", ""]
    if n:
        lines += [f"Learned from {n} reference{'s' if n != 1 else ''}. \"Always\" is what every reference does; "
                  "\"Varies\" changes from video to video.", ""]  # fmt: skip
    layout = {"facecam_top": "facecam on top, gameplay below", "square_pip": "picture-in-picture facecam",
              "center_crop": "centre crop", "full": "the full frame"}.get(f.layout, f.layout)  # fmt: skip
    lines += ["## Format", f"- {f.aspect}, {layout}. {_n(f.min_len_s)}–{_n(f.max_len_s)} s.", ""]
    lines += ["## Pacing", f"- Cut pauses longer than {_n(pack.pacing.max_dead_air_s)} s.{_tag(agg, 'pauses.p90_s')}"]
    if (cpm := _med(agg, "pacing.per_min")) is not None:
        lines.append(f"- About {_n(cpm)} cuts a minute{_range(agg, 'pacing.per_min')}.{_tag(agg, 'pacing.per_min')}")
    if pack.transitions.kind != "cut":
        lines.append(f"- {pack.transitions.kind.capitalize()} transitions, {_n(pack.transitions.duration_s)} s.")
    lines.append("")
    if z.enabled:
        if z.style == "punch":
            how = f"Punch zooms to {_n(z.punch_scale)}×, held {_n(z.hold_s)} s"
        else:
            how = f"Smooth zooms to {_n(z.scale)}× ({_n(z.in_s)} s in, {_n(z.out_s)} s out), held {_n(z.hold_s)} s"
        lines += ["## Zooms", f"- {how}.{_tag(agg, 'zoom.punch_scale', 'zoom.scale')}",
                  f"- At most {_n(z.max_per_min)} a minute, at least {_n(z.min_gap_s)} s apart."]  # fmt: skip
        kinds = (("loud moments", "triggers.loud_spike"), ("reactions", "triggers.reaction"),
                 ("sound effects", "triggers.sfx"))  # fmt: skip
        on = [(lab, _med(agg, p)) for lab, p in kinds]
        on_s = ", ".join(f"{lab} {round(100 * v)}%" for lab, v in on if v)
        if on_s:
            lines.append(f"- They land on: {on_s}.")
        lines.append("")
    if c.enabled:
        emph = f", emphasis {c.emphasis_fill}" if c.emphasis_fill else ""
        tag = _tag(agg, "captions.words_per_card", "captions.size_px")
        case = "uppercase" if c.uppercase else "as spoken"
        anim = "pop in" if c.animation == "pop" else "cut in"
        lines += [
            "## Captions",
            f"- {c.words_per_card} words a card, at most {c.max_chars} characters, "
            f"{Path(c.font).stem} {c.size_px} px.{tag}",
            f"- {c.fill} with a {c.stroke_color} stroke{emph}; {case}; {anim}; "
            f"centred {round(100 * c.position_y)}% down.",
            "",
        ]
    if pack.sfx.enabled and pack.sfx.on_zoom:
        lines += ["## Effects", f"- {pack.sfx.on_zoom} on every zoom.", ""]
    ins = pack.inserts
    if ins.enabled:
        where = "full frame" if ins.placement == "full" else f"over the {ins.placement}"
        each = f"{_n(ins.min_s)}–{_n(ins.max_s)} s each"
        tag = _tag(agg, "inserts.per_min")
        lines += ["## Inserted media", f"- About {_n(ins.per_min)} a minute, {each}, {where}.{tag}"]
        best: dict[str, Any] = {}
        for r in ins.rules:
            if r.trigger not in best or r.share > best[r.trigger].share:
                best[r.trigger] = r
        for r in sorted(best.values(), key=lambda r: -r.count)[:5]:
            when = "On any other line" if r.trigger == "line" else f"When {TRIGGER_WORDS[r.trigger]}"
            seen = max(r.count, round(r.count / r.share)) if r.share else r.count
            lines.append(f"- {when}: {MEDIA_WORDS[r.media]} ({r.count} of {seen} times).")
        if ins.sfx:
            lines.append(f"- Each starts on {ins.sfx}.")
        lines.append("")
    lines += ["## Sound", f"- Loudness {_n(pack.audio.loudness_lufs)} LUFS." + (
        f" Music under the voice at {_n(pack.music.gain_db)} dB{', cuts on the beat' if pack.music.beat_sync else ''}."
        if pack.music.enabled else " No music bed.")]  # fmt: skip
    return _cap("\n".join(lines).rstrip() + "\n")


def _cap(text: str) -> str:
    words = text.split()
    if len(words) <= MAX_WORDS:
        return text
    keep, count = [], 0
    for line in text.splitlines():
        w = len(line.split())
        if count + w > MAX_WORDS:
            break
        keep.append(line)
        count += w
    return "\n".join(keep).rstrip() + "\n"


_NUM = re.compile(r"#[0-9A-Fa-f]{6}\b|\d+(?:\.\d+)?")  # hex colours whole, then numbers


def check_notes(text: str, source: str) -> list[str]:
    """Why a model's notes can't replace the template: too long, or numbers the template didn't give."""
    errs: list[str] = []
    if len(text.split()) > MAX_WORDS:
        errs.append(f"keep it under {MAX_WORDS} words")
    odd = sorted({ch for ch in text if not ch.isalnum() and not ch.isspace() and ch not in source})
    if odd:
        errs.append(f"keep the symbols as written; don't add {' '.join(odd[:8])}")
    have, want = set(_NUM.findall(text)), set(_NUM.findall(source))
    if extra := sorted(have - want):
        errs.append(f"these values aren't in the notes: {', '.join(extra[:8])}; use only the notes' values")
    if lost := sorted(want - have):
        errs.append(f"keep every value: {', '.join(lost[:8])} went missing")
    return errs


def style_notes(pack: StylePack, agg: dict[str, Any], router: Any = None) -> str:
    base = template_notes(pack, agg)
    if router is None:
        return base
    from ai.tasks import STYLE_MD

    try:
        res = router.run(STYLE_MD, {"notes": base, "name": pack.name})
    except Exception:  # the template is always a valid answer
        return base
    text = str(res.value.text).strip() + "\n"
    return text if not check_notes(text, base) else base


# ------------------------------------------------------------------ report


def _frame(video: Path, t: float, width: int = FRAME_W) -> str | None:
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-ss", f"{max(0.0, t):.3f}", "-i", str(video), "-frames:v", "1",
         "-vf", f"scale={width}:-2", "-q:v", "5", "-f", "image2", "-c:v", "mjpeg", "-"],
        capture_output=True, check=False,
    ).stdout  # fmt: skip
    return "data:image/jpeg;base64," + base64.b64encode(raw).decode() if raw else None


def _img(src: str | None, label: str) -> str:
    if not src:
        return ""
    return f'<figure><img src="{src}" alt="{html.escape(label)}"><figcaption>{html.escape(label)}</figcaption></figure>'


def _file_img(path: Path, label: str) -> str:
    if not path.exists():
        return ""
    return _img("data:image/jpeg;base64," + base64.b64encode(path.read_bytes()).decode(), label)


def _examples(ms: Sequence[dict[str, Any]]) -> dict[str, list[str]]:
    out: dict[str, list[str]] = {"zooms": [], "captions": [], "cuts": [], "inserts": []}
    for m in ms[:4]:
        proxy = Path(str(m["index"])) / "proxy.mp4"
        name = Path(str(m["video"])).stem
        if not proxy.exists():
            continue
        hold = float(m["zoom"].get("hold_s") or 0.6)
        for a, b in (m["zoom"].get("holds") or [])[:1]:  # the zoom-in; the frame is mid-hold
            out["zooms"] += [_img(_frame(proxy, a - 0.2), f"{name} {a:.1f} s, before"),
                             _img(_frame(proxy, b + hold / 2), f"{name} {a:.1f} s, zoomed")]  # fmt: skip
        for t in (m["captions"].get("example_t") or [])[:2]:
            out["captions"].append(_img(_frame(proxy, float(t)), f"{name} {float(t):.1f} s"))
        for t in (m["pacing"].get("times") or [])[:1]:
            out["cuts"] += [_img(_frame(proxy, float(t) - 0.1), f"{name} {float(t):.1f} s, before the cut"),
                            _img(_frame(proxy, float(t) + 0.1), "after")]  # fmt: skip
        for i in (m["inserts"].get("items") or [])[:3]:
            label = f"{name} {float(i['start']):.1f} s, {i['kind']}, {i['placement']}"
            out["inserts"].append(_file_img(Path(str(m["index"])) / str(i["keyframe"]), label))
    return out


def report_html(pack: StylePack, agg: dict[str, Any], ms: Sequence[dict[str, Any]], notes: str) -> str:
    ex = _examples(ms)
    sig = set(agg.get("signature") or [])
    rows: list[str] = []
    for path, v in agg.items():
        if isinstance(v, dict) and "median" in v:
            tag = "always" if path in sig else ("varies" if v.get("n", 0) >= 2 else "")
            rows.append(f"<tr><td>{html.escape(path)}</td><td>{_n(v['median'])}</td>"
                        f"<td>{_n(v['min'])}–{_n(v['max'])}</td><td>{tag}</td></tr>")  # fmt: skip
        elif isinstance(v, str):
            tag = "always" if path in sig else ""
            rows.append(f"<tr><td>{html.escape(path)}</td><td>{html.escape(v)}</td><td></td><td>{tag}</td></tr>")
    refs = "".join(
        f"<li>{html.escape(Path(str(m['video'])).name)}: {_n(m['layout'].get('duration_s') or 0)} s</li>" for m in ms
    )

    def section(title: str, key: str) -> str:
        imgs = "".join(ex[key])
        return f"<h2>{title}</h2><div class=row>{imgs}</div>" if imgs else ""

    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>{html.escape(pack.name)}: style report</title>
<style>
body {{ background:#16171a; color:#e8e8ea; font:14px/1.5 -apple-system, system-ui, sans-serif;
  margin:32px; max-width:960px }}
h1 {{ font-size:22px }} h2 {{ font-size:16px; margin-top:28px }}
.row {{ display:flex; gap:8px; flex-wrap:wrap }} figure {{ margin:0; width:{FRAME_W}px }}
img {{ width:100%; border-radius:6px; display:block }} figcaption {{ color:#9a9ba1; font-size:12px }}
table {{ border-collapse:collapse; width:100% }}
td {{ border-top:1px solid #2a2b30; padding:4px 8px; font-variant-numeric:tabular-nums }}
pre {{ white-space:pre-wrap; background:#1d1e22; padding:12px; border-radius:6px }}
</style></head><body>
<h1>{html.escape(pack.name)}: style report</h1>
<p>{len(ms)} reference{"s" if len(ms) != 1 else ""} measured. "always" is a value every reference agrees on; "varies"
changes from video to video.</p><ul>{refs}</ul>
{section("Zooms", "zooms")}{section("Captions", "captions")}{section("Cuts", "cuts")}
{section("Inserted media", "inserts")}
<h2>Style notes</h2><pre>{html.escape(notes)}</pre>
<h2>Every measured value</h2><table>{"".join(rows)}</table>
</body></html>
"""
