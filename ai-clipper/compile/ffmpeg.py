"""FFmpeg compiler (§6.1): render an Edit IR directly to a finished short, headless.

One filtergraph: each V1 clip becomes a segment (its V2 layer composited on top, zooms applied to the
zoomed layer with zoompan d=1, ADR 0004), segments are concatenated, then color effects, caption
cards (Pillow PNGs, ADR 0005), SFX mixed over the source audio, and loudness normalization.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

from edit_ir import (
    Caption,
    Clip,
    EditIR,
    Effect,
    LutParams,
    SaturationParams,
    Sfx,
    Zoom,
    frames_to_seconds,
    rescale,
)

from .cards import render_card


@dataclass
class RenderResult:
    out: Path
    seconds: float
    frames: int
    render_s: float
    command: list[str] = field(default_factory=lambda: list[str]())

    def to_json(self) -> dict[str, object]:
        return {"out": str(self.out), "seconds": self.seconds, "frames": self.frames, "render_s": self.render_s}


def _f(x: float | Fraction) -> str:
    return f"{float(x):.6f}".rstrip("0").rstrip(".") or "0"


def _smooth(u: str) -> str:
    return f"({u})*({u})*(3-2*({u}))"


def zoom_expr(zooms: list[Zoom], fps: Fraction, t: str) -> str:
    """Zoom factor at global record time `t` (seconds) as an ffmpeg expression; 1 outside all zooms."""
    expr = "1"
    for z in sorted(zooms, key=lambda z: z.record.start, reverse=True):
        a = float(frames_to_seconds(z.record.start, fps))
        b = float(frames_to_seconds(z.record.end, fps))
        k = z.scale - 1
        if z.style == "punch" or (z.in_frames == 0 and z.out_frames == 0):
            body = _f(z.scale)
        else:
            i = float(frames_to_seconds(max(1, z.in_frames), fps))
            o = float(frames_to_seconds(max(1, z.out_frames), fps))
            up = f"1+{_f(k)}*{_smooth(f'({t}-{_f(a)})/{_f(i)}')}"
            down = f"1+{_f(k)}*{_smooth(f'({_f(b)}-{t})/{_f(o)}')}"
            body = f"if(lt({t},{_f(a + i)}),{up},if(gt({t},{_f(b - o)}),{down},{_f(z.scale)}))"
        expr = f"if(between({t},{_f(a)},{_f(b)}),{body},{expr})"
    return expr


def _even(x: float) -> int:
    return max(2, int(round(x / 2)) * 2)


class _Graph:
    def __init__(self) -> None:
        self.inputs: list[list[str]] = []
        self.chains: list[str] = []
        self._n = 0

    def input(self, *args: str) -> int:
        self.inputs.append(list(args))
        return len(self.inputs) - 1

    def label(self, prefix: str) -> str:
        self._n += 1
        return f"{prefix}{self._n}"

    def add(self, chain: str) -> None:
        self.chains.append(chain)


def compile_ffmpeg(
    ir: EditIR,
    out: Path,
    *,
    work_dir: Path,
    video_bitrate: str = "12M",
    encoder: str = "h264_videotoolbox",
    dry_run: bool = False,
) -> RenderResult:
    tl = ir.timeline
    fps, W, H = tl.fps, tl.width, tl.height  # noqa: N806
    work_dir.mkdir(parents=True, exist_ok=True)
    g = _Graph()
    v1 = sorted((i for i in ir.items if isinstance(i, Clip) and i.track == "V1"), key=lambda c: c.record.start)
    v2 = [i for i in ir.items if isinstance(i, Clip) and i.track == "V2"]
    zooms = [i for i in ir.items if isinstance(i, Zoom)]
    if not v1:
        raise ValueError("IR has no V1 clips")
    seg_labels: list[str] = []
    for c in v1:
        src = ir.sources[c.source_id]
        n = c.record.duration
        t_in = float(frames_to_seconds(c.source_in, src.fps))
        t_len = float(frames_to_seconds(n, fps)) + 0.25
        idx = g.input("-ss", _f(t_in), "-t", _f(t_len), "-i", src.path)
        layers = [c, *[x for x in v2 if x.record.start == c.record.start and x.source_in == c.source_in]]
        base = g.label("base")
        g.add(f"color=c=black:s={W}x{H}:r={fps.numerator}/{fps.denominator},trim=end_frame={n}[{base}]")
        split = [g.label("src") for _ in layers]
        g.add(
            f"[{idx}:v]fps={fps.numerator}/{fps.denominator},trim=end_frame={n},setpts=PTS-STARTPTS,"
            f"format=yuv420p,split={len(layers)}" + "".join(f"[{s}]" for s in split)
        )
        cur = base
        seg_offset = float(frames_to_seconds(c.record.start, fps))
        for layer, s_lab in zip(layers, split, strict=True):
            pl = layer.placement
            bw, bh = _even(W * pl.w), _even(H * pl.h)
            chain = f"[{s_lab}]"
            if layer.crop is not None:
                cr = layer.crop
                chain += f"crop=w=iw*{_f(cr.w)}:h=ih*{_f(cr.h)}:x=iw*{_f(cr.x)}:y=ih*{_f(cr.y)}:exact=1,"
            lab = g.label("lay")
            if layer.fit == "contain":
                bg, fg = g.label("bg"), g.label("fg")
                fill = (
                    f"scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh},gblur=sigma=40,"
                    "eq=brightness=-0.12"
                    if layer.background == "blur"
                    else f"scale={bw}:{bh},drawbox=t=fill:c=black"
                )
                g.add(f"{chain}split=2[{bg}][{fg}]")
                fgs = g.label("fgs")
                g.add(f"[{bg}]{fill}[{bg}b]")
                g.add(f"[{fg}]scale={bw}:{bh}:force_original_aspect_ratio=decrease[{fgs}]")
                g.add(f"[{bg}b][{fgs}]overlay=x=(W-w)/2:y=(H-h)/2,setsar=1[{lab}]")
            else:
                g.add(f"{chain}scale={bw}:{bh},setsar=1[{lab}]")
            mine = [
                z
                for z in zooms
                if z.target == layer.track and z.record.start < c.record.end and c.record.start < z.record.end
            ]
            if mine:
                zl = g.label("zoom")
                t = f"(it+{_f(seg_offset)})"
                ax, ay = mine[0].anchor_x, mine[0].anchor_y
                ze = zoom_expr(mine, fps, t)
                g.add(
                    f"[{lab}]zoompan=z='{ze}':x='(iw-iw/zoom)*{_f(ax)}':y='(ih-ih/zoom)*{_f(ay)}':d=1:"
                    f"s={bw}x{bh}:fps={fps.numerator}/{fps.denominator},setsar=1[{zl}]"
                )
                lab = zl
            nxt = g.label("comp")
            g.add(f"[{cur}][{lab}]overlay=x={_even(W * pl.x)}:y={_even(H * pl.y)}:shortest=1[{nxt}]")
            cur = nxt
        aseg = g.label("aseg")
        dur_s = _f(frames_to_seconds(n, fps))
        if c.audio and src.has_audio:
            g.add(
                f"[{idx}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=duration={dur_s},"
                f"asetpts=PTS-STARTPTS,apad=whole_dur={dur_s}[{aseg}]"
            )
        else:
            g.add(f"anullsrc=r=48000:cl=stereo,atrim=duration={dur_s}[{aseg}]")
        seg_labels += [cur, aseg]
    g.add("".join(f"[{s}]" for s in seg_labels) + f"concat=n={len(v1)}:v=1:a=1[vcat][acat]")
    vcur = "vcat"
    for e in (i for i in ir.items if isinstance(i, Effect)):
        p = e.params
        nxt = g.label("fx")
        if isinstance(p, SaturationParams):
            g.add(f"[{vcur}]eq=saturation={_f(p.amount)}[{nxt}]")
        elif isinstance(p, LutParams):
            g.add(f"[{vcur}]lut3d=file='{p.path}'[{nxt}]")
        else:
            continue
        vcur = nxt
    cards_dir = work_dir / "cards"
    cards_dir.mkdir(exist_ok=True)
    for cap in sorted((i for i in ir.items if isinstance(i, Caption)), key=lambda c: c.record.start):
        png, band_h = render_card(cap, W, cards_dir)
        idx = g.input("-i", str(png))
        a = _f(frames_to_seconds(cap.record.start, fps))
        b = _f(frames_to_seconds(cap.record.end, fps) - Fraction(1, 1000))
        y = _even(cap.style.position_y * H - band_h / 2)
        nxt = g.label("cap")
        g.add(f"[{vcur}][{idx}:v]overlay=x=0:y={y}:enable='between(t,{a},{b})'[{nxt}]")
        vcur = nxt
    g.add(f"[{vcur}]format=yuv420p[vout]")
    amix = ["acat"]
    for s in sorted((i for i in ir.items if isinstance(i, Sfx)), key=lambda s: s.record.start):
        idx = g.input("-i", s.asset)
        lab = g.label("sfx")
        ms = int(round(float(frames_to_seconds(s.record.start, fps)) * 1000))
        g.add(
            f"[{idx}:a]aresample=48000,aformat=channel_layouts=stereo,volume={_f(s.gain_db)}dB,adelay={ms}|{ms}[{lab}]"
        )
        amix.append(lab)
    loud = f"loudnorm=I={_f(ir.loudness_lufs)}:TP=-1:LRA=11,aresample=48000"
    if len(amix) > 1:
        g.add("".join(f"[{a}]" for a in amix) + f"amix=inputs={len(amix)}:normalize=0:duration=first,{loud}[aout]")
    else:
        g.add(f"[acat]{loud}[aout]")
    script = work_dir / "graph.txt"
    script.write_text(";\n".join(g.chains))
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp" + out.suffix)
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v", "error"]
    for inp in g.inputs:
        cmd += inp
    cmd += ["-/filter_complex", str(script), "-map", "[vout]", "-map", "[aout]"]
    cmd += ["-c:v", encoder, "-b:v", video_bitrate, "-profile:v", "high", "-r", f"{fps.numerator}/{fps.denominator}"]
    cmd += ["-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709", "-color_range", "tv"]
    cmd += ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(tmp)]
    total = v1[-1].record.end
    if dry_run:
        return RenderResult(out, float(frames_to_seconds(total, fps)), total, 0.0, cmd)
    t0 = time.perf_counter()
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        (work_dir / "ffmpeg.log").write_text(proc.stderr)
        raise RuntimeError(f"ffmpeg failed ({proc.returncode}): {proc.stderr.strip()[-800:]}")
    tmp.replace(out)
    dt = time.perf_counter() - t0
    (work_dir / "render.json").write_text(json.dumps({"render_s": round(dt, 2), "frames": total}))
    return RenderResult(out, float(frames_to_seconds(total, fps)), total, round(dt, 2), cmd)


def probe_output(path: Path) -> dict[str, object]:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,width,height,r_frame_rate,nb_frames:"
         "format=duration", "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout  # fmt: skip
    data: dict[str, object] = json.loads(out)
    return data


def have_ffmpeg() -> bool:
    return shutil.which("ffmpeg") is not None


__all__ = ["RenderResult", "compile_ffmpeg", "have_ffmpeg", "probe_output", "rescale", "zoom_expr"]
