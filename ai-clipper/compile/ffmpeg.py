"""FFmpeg compiler (§6.1): render an Edit IR directly to a finished short, headless.

One filtergraph: each V1 clip becomes a segment (its V2 layer composited on top, zooms applied to the
zoomed layer with zoompan d=1, ADR 0004), segments are concatenated, then color effects, caption
cards (Pillow PNGs, ADR 0005), SFX mixed over the source audio, the music bed (A3, faded, ducked
under the voice with a sidechain compressor), and loudness normalization.

Long edits (more than `CHUNK_CLIPS` V1 clips, i.e. long-form) render in chunks cut where no item spans
the boundary, without loudness normalization; the chunks are concatenated (video copied) and a last pass
mixes the music and normalizes loudness once over the whole edit.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from fractions import Fraction
from pathlib import Path

from edit_ir import (
    BwParams,
    Caption,
    Clip,
    DuckParams,
    EditIR,
    Effect,
    Item,
    LutParams,
    MediaInsert,
    Music,
    Range,
    SaturationParams,
    Sfx,
    Zoom,
    frames_to_seconds,
    rescale,
)

from .cards import pop_filter, render_card

CHUNK_CLIPS = 40
# One-pass loudnorm lands 0.7–0.9 LU loud on 50 s shorts (ADR 0023's eval measured −13.1 for a −14 target),
# so the finished file is measured and its audio gain trimmed when it's off by more than this.
LOUDNESS_TOL_LU = 0.3
TRUE_PEAK_DB = -1.0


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


def _render_graph(
    ir: EditIR,
    out: Path,
    *,
    work_dir: Path,
    video_bitrate: str = "12M",
    encoder: str = "h264_videotoolbox",
    dry_run: bool = False,
    final_audio: bool = True,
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
                f"asetpts=PTS-STARTPTS,apad=whole_dur={dur_s}"
                + (f",volume={_f(c.gain_db)}dB" if c.gain_db else "")
                + f"[{aseg}]"
            )
        else:
            g.add(f"anullsrc=r=48000:cl=stereo,atrim=duration={dur_s}[{aseg}]")
        seg_labels += [cur, aseg]
    g.add("".join(f"[{s}]" for s in seg_labels) + f"concat=n={len(v1)}:v=1:a=1[vcat][acat]")
    vcur = "vcat"
    total = ir.duration
    for e in (i for i in ir.items if isinstance(i, Effect)):
        p = e.params
        nxt = g.label("fx")
        when = ""
        if e.record.start > 0 or e.record.end < total:  # a range effect (polish): only between its frames
            t0 = _f(frames_to_seconds(e.record.start, fps))
            t1 = _f(frames_to_seconds(e.record.end, fps) - Fraction(1, 1000))
            when = f":enable='between(t,{t0},{t1})'"
        if isinstance(p, SaturationParams):
            g.add(f"[{vcur}]eq=saturation={_f(p.amount)}{when}[{nxt}]")
        elif isinstance(p, BwParams):
            g.add(f"[{vcur}]hue=s={_f(1.0 - p.strength)}{when}[{nxt}]")
        elif isinstance(p, LutParams):
            g.add(f"[{vcur}]lut3d=file='{p.path}'{when}[{nxt}]")
        else:
            continue
        vcur = nxt
    vcur = insert_layers(g, ir, vcur)
    cards_dir = work_dir / "cards"
    cards_dir.mkdir(exist_ok=True)
    for cap in sorted((i for i in ir.items if isinstance(i, Caption)), key=lambda c: c.record.start):
        png, band_h = render_card(cap, W, cards_dir)
        a = _f(frames_to_seconds(cap.record.start, fps))
        b = _f(frames_to_seconds(cap.record.end, fps) - Fraction(1, 1000))
        y = _even(cap.style.position_y * H - band_h / 2)
        nxt = g.label("cap")
        if cap.style.animation == "pop":
            # the PNG as a stream of the card's length, popped in, then moved to the card's start
            dur = _f(frames_to_seconds(cap.record.duration, fps))
            idx = g.input("-loop", "1", "-framerate", f"{fps.numerator}/{fps.denominator}", "-t", dur, "-i", str(png))
            card = g.label("pop")
            g.add(f"[{idx}:v]{pop_filter(W, band_h)},setpts=PTS-STARTPTS+{a}/TB[{card}]")
            g.add(f"[{vcur}][{card}]overlay=x=0:y={y}:eof_action=pass:enable='between(t,{a},{b})'[{nxt}]")
        else:
            idx = g.input("-i", str(png))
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
    loud = f"loudnorm=I={_f(ir.loudness_lufs)}:TP=-1:LRA=11,aresample=48000" if final_audio else "anull"
    if final_audio:
        amix = music_mix(g, ir, amix)
    if len(amix) > 1:
        g.add("".join(f"[{a}]" for a in amix) + f"amix=inputs={len(amix)}:normalize=0:duration=first,{loud}[aout]")
    else:
        g.add(f"[{amix[0]}]{loud}[aout]")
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
    if final_audio:
        cmd += ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(tmp)]
    else:  # a chunk of a long edit: lossless audio, so the concatenation has no AAC priming gaps
        cmd += ["-c:a", "pcm_s16le", str(tmp)]
    total = v1[-1].record.end
    if dry_run:
        return RenderResult(out, float(frames_to_seconds(total, fps)), total, 0.0, cmd)
    t0 = time.perf_counter()
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        (work_dir / "ffmpeg.log").write_text(proc.stderr)
        raise RuntimeError(f"ffmpeg failed ({proc.returncode}): {proc.stderr.strip()[-800:]}")
    tmp.replace(out)
    fix = trim_loudness(out, ir.loudness_lufs) if final_audio else 0.0
    dt = time.perf_counter() - t0
    stats = {"render_s": round(dt, 2), "frames": total, "loudness_fix_db": fix}
    (work_dir / "render.json").write_text(json.dumps(stats))
    return RenderResult(out, float(frames_to_seconds(total, fps)), total, round(dt, 2), cmd)


STILL_EXT = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff", ".heic")


def insert_layers(g: _Graph, ir: EditIR, vcur: str) -> str:
    """Media inserts (V3) over the edit, under the captions. An open slot with no asset renders nothing
    (external-media plan §3.6). `contain` fits the media inside its box over a blurred, darkened copy of
    itself, never over black, or over the footage itself for a card (`background: none`)."""
    tl = ir.timeline
    fps, W, H = tl.fps, tl.width, tl.height  # noqa: N806
    rate = f"{fps.numerator}/{fps.denominator}"
    for m in sorted((i for i in ir.items if isinstance(i, MediaInsert) and i.asset), key=lambda i: i.record.start):
        a = frames_to_seconds(m.record.start, fps)
        d = frames_to_seconds(m.record.duration, fps)
        path = m.asset.lower()
        if path.endswith(STILL_EXT):
            idx = g.input("-loop", "1", "-framerate", rate, "-t", _f(d), "-i", m.asset)
        elif path.endswith(".gif"):
            idx = g.input("-ignore_loop", "0", "-t", _f(d), "-i", m.asset)
        else:
            idx = g.input("-ss", _f(frames_to_seconds(m.source_in, fps)), "-t", _f(d), "-i", m.asset)
        pl = m.placement
        bw, bh = _even(W * pl.w), _even(H * pl.h)
        src = g.label("ins")
        crop = ""
        if m.crop is not None:  # a VOD replay shows only the gameplay part of the frame
            c = m.crop
            crop = f",crop=trunc(iw*{c.w:.6f}/2)*2:trunc(ih*{c.h:.6f}/2)*2:trunc(iw*{c.x:.6f}):trunc(ih*{c.y:.6f})"
        g.add(f"[{idx}:v]fps={rate},format=rgba{crop},setsar=1[{src}]")
        lay = g.label("insl")
        if m.fit == "contain" and m.background == "none":  # a card or sticker: the footage shows around it
            g.add(f"[{src}]scale={bw}:{bh}:force_original_aspect_ratio=decrease,"
                  f"pad={bw}:{bh}:(ow-iw)/2:(oh-ih)/2:color=0x00000000,setsar=1[{lay}]")  # fmt: skip
        elif m.fit == "contain":
            bg, fg, bgb, fgs = g.label("ibg"), g.label("ifg"), g.label("ibgb"), g.label("ifgs")
            g.add(f"[{src}]split=2[{bg}][{fg}]")
            g.add(f"[{bg}]scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh},gblur=sigma=30,"
                  f"eq=brightness=-0.15[{bgb}]")  # fmt: skip
            g.add(f"[{fg}]scale={bw}:{bh}:force_original_aspect_ratio=decrease[{fgs}]")
            g.add(f"[{bgb}][{fgs}]overlay=x=(W-w)/2:y=(H-h)/2,setsar=1[{lay}]")
        else:
            g.add(f"[{src}]scale={bw}:{bh}:force_original_aspect_ratio=increase,crop={bw}:{bh},setsar=1[{lay}]")
        shifted = g.label("inss")
        g.add(f"[{lay}]setpts=PTS-STARTPTS+{_f(a)}/TB[{shifted}]")
        nxt = g.label("insc")
        b = _f(a + d - Fraction(1, 1000))
        g.add(
            f"[{vcur}][{shifted}]overlay=x={_even(W * pl.x)}:y={_even(H * pl.y)}:eof_action=pass:"
            f"enable='between(t,{_f(a)},{b})'[{nxt}]"
        )
        vcur = nxt
    return vcur


def music_mix(g: _Graph, ir: EditIR, amix: list[str]) -> list[str]:
    """Add the A3 music bed to the mix: trimmed, faded, at its gain, ducked under the voice (amix[0])."""
    fps = ir.timeline.fps
    beds = sorted((i for i in ir.items if isinstance(i, Music)), key=lambda m: m.record.start)
    if not beds:
        return amix
    labs: list[str] = []
    for m in beds:
        idx = g.input("-i", m.asset)
        lab = g.label("mus")
        a = _f(frames_to_seconds(m.source_in, fps))
        d = frames_to_seconds(m.record.duration, fps)
        chain = f"[{idx}:a]aresample=48000,aformat=channel_layouts=stereo,atrim=start={a}:duration={_f(d)}"
        chain += ",asetpts=PTS-STARTPTS"
        if m.fade.in_frames:
            chain += f",afade=t=in:d={_f(frames_to_seconds(m.fade.in_frames, fps))}"
        if m.fade.out_frames:
            fo = frames_to_seconds(m.fade.out_frames, fps)
            chain += f",afade=t=out:st={_f(max(Fraction(0), d - fo))}:d={_f(fo)}"
        ms = int(round(float(frames_to_seconds(m.record.start, fps)) * 1000))
        chain += f",volume={_f(m.gain_db)}dB,adelay={ms}|{ms}"
        g.add(f"{chain}[{lab}]")
        labs.append(lab)
    bed = labs[0]
    if len(labs) > 1:
        bed = g.label("bed")
        g.add("".join(f"[{x}]" for x in labs) + f"amix=inputs={len(labs)}:normalize=0:duration=longest[{bed}]")
    duck = next((e.params for e in ir.items if isinstance(e, Effect) and isinstance(e.params, DuckParams)), None)
    voice = amix[0]
    if duck is not None:
        v2, sc, ducked = g.label("voice"), g.label("sc"), g.label("duck")
        ratio = max(2.0, min(20.0, -duck.depth_db))
        g.add(f"[{voice}]asplit=2[{v2}][{sc}]")
        g.add(
            f"[{bed}][{sc}]sidechaincompress=threshold=0.02:ratio={_f(ratio)}:"
            f"attack={duck.attack_ms}:release={duck.release_ms}[{ducked}]"
        )
        return [v2, *amix[1:], ducked]
    return [*amix, bed]


def _sub_ir(ir: EditIR, a: int, b: int, *, name: str) -> EditIR:
    """Items in record [a, b) shifted to start at 0, without music (the final pass mixes it)."""
    items: list[Item] = []
    for it in ir.items:
        if isinstance(it, Music) or (isinstance(it, Effect) and isinstance(it.params, DuckParams)):
            continue
        r = it.record
        if isinstance(it, Effect) and r.start < b and a < r.end:  # range effects (color) apply per chunk
            s, e = max(r.start, a), min(r.end, b)
            items.append(it.model_copy(update={"record": Range(start=s - a, duration=e - s)}))
        elif a <= r.start < b:
            items.append(it.model_copy(update={"record": Range(start=r.start - a, duration=r.duration)}))
    data = {k: getattr(ir, k) for k in type(ir).model_fields}
    data["items"] = items
    data["timeline"] = ir.timeline.model_copy(update={"name": name})
    return EditIR.model_validate(data)


def chunk_bounds(ir: EditIR, per: int = CHUNK_CLIPS) -> list[int]:
    """Record frames to cut at: V1 clip boundaries every ~`per` clips where no other item spans the cut."""
    v1 = sorted((i for i in ir.items if isinstance(i, Clip) and i.track == "V1"), key=lambda c: c.record.start)
    spanning = [
        i.record
        for i in ir.items
        if not (isinstance(i, Clip) and i.track == "V1") and not isinstance(i, Music | Effect)
    ]
    cuts: list[int] = []
    k = per
    while k < len(v1):
        t = v1[k].record.start
        if any(r.start < t < r.end for r in spanning):
            k += 1  # try the next boundary
            continue
        cuts.append(t)
        k += per
    return cuts


def compile_ffmpeg(
    ir: EditIR,
    out: Path,
    *,
    work_dir: Path,
    video_bitrate: str = "12M",
    encoder: str = "h264_videotoolbox",
    dry_run: bool = False,
    chunk_clips: int = CHUNK_CLIPS,
) -> RenderResult:
    v1 = [i for i in ir.items if isinstance(i, Clip) and i.track == "V1"]
    cuts = chunk_bounds(ir, chunk_clips) if len(v1) > chunk_clips else []
    if not cuts:
        return _render_graph(ir, out, work_dir=work_dir, video_bitrate=video_bitrate, encoder=encoder, dry_run=dry_run)
    t0 = time.perf_counter()
    edges = [0, *cuts, ir.duration]
    parts: list[Path] = []
    for n, (a, b) in enumerate(zip(edges, edges[1:], strict=False)):
        sub = _sub_ir(ir, a, b, name=f"{ir.timeline.name}_part{n:03d}")
        part = work_dir / "parts" / f"part{n:03d}.mov"
        _render_graph(
            sub, part, work_dir=work_dir / "parts" / f"w{n:03d}", video_bitrate=video_bitrate, encoder=encoder,
            dry_run=dry_run, final_audio=False,
        )  # fmt: skip
        parts.append(part)
    listing = work_dir / "parts" / "concat.txt"
    listing.parent.mkdir(parents=True, exist_ok=True)
    listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts))
    g = _Graph()
    g.input("-f", "concat", "-safe", "0", "-i", str(listing))
    mix = music_mix(g, ir, ["0:a"])
    loud = f"loudnorm=I={_f(ir.loudness_lufs)}:TP=-1:LRA=11,aresample=48000"
    if len(mix) > 1:
        g.add("".join(f"[{x}]" for x in mix) + f"amix=inputs={len(mix)}:normalize=0:duration=first,{loud}[aout]")
    else:
        g.add(f"[0:a]{loud}[aout]")
    script = work_dir / "final_graph.txt"
    script.write_text(";\n".join(g.chains))
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp" + out.suffix)
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v", "error"]
    for inp in g.inputs:
        cmd += inp
    cmd += ["-/filter_complex", str(script), "-map", "0:v", "-map", "[aout]", "-c:v", "copy"]
    cmd += ["-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(tmp)]
    fps = ir.timeline.fps
    total = ir.duration
    if dry_run:
        return RenderResult(out, float(frames_to_seconds(total, fps)), total, 0.0, cmd)
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        (work_dir / "ffmpeg_final.log").write_text(proc.stderr)
        raise RuntimeError(f"ffmpeg (final mix) failed ({proc.returncode}): {proc.stderr.strip()[-800:]}")
    tmp.replace(out)
    fix = trim_loudness(out, ir.loudness_lufs)
    dt = round(time.perf_counter() - t0, 2)
    meta = {"render_s": dt, "frames": total, "parts": len(parts), "loudness_fix_db": fix}
    (work_dir / "render.json").write_text(json.dumps(meta))
    return RenderResult(out, float(frames_to_seconds(total, fps)), total, dt, cmd)


def measure_loudness(path: Path) -> tuple[float | None, float | None]:
    """(integrated LUFS, true peak dBFS) of a file's audio, by FFmpeg's EBU R128 meter."""
    log = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostdin", "-nostats", "-i", str(path), "-map", "0:a:0",
         "-af", "ebur128=peak=true", "-f", "null", "-"],
        capture_output=True, text=True, check=False,
    ).stderr  # fmt: skip
    i = re.findall(r"I:\s*(-?[\d.]+) LUFS", log)
    tp = re.findall(r"Peak:\s*(-?[\d.]+) dBFS", log)
    return (float(i[-1]) if i else None), (float(tp[-1]) if tp else None)


def trim_loudness(path: Path, target: float) -> float:
    """Bring a finished file to `target` LUFS with a plain gain change (video copied), never past the
    true-peak ceiling. Returns the gain applied in dB (0 when it was within LOUDNESS_TOL_LU)."""
    lufs, peak = measure_loudness(path)
    if lufs is None:
        return 0.0
    gain = target - lufs
    if gain > 0 and peak is not None:
        gain = min(gain, TRUE_PEAK_DB - peak)
    if abs(gain) <= LOUDNESS_TOL_LU or (gain > 0 and gain < 0.05):
        return 0.0
    tmp = path.with_suffix(".gain" + path.suffix)
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostdin", "-y", "-v", "error", "-i", str(path), "-map", "0", "-c:v", "copy",
         "-af", f"volume={gain:.2f}dB", "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart", str(tmp)],
        capture_output=True, text=True,
    )  # fmt: skip
    if proc.returncode != 0:
        tmp.unlink(missing_ok=True)
        return 0.0  # keep the render as it was; the style check reports the loudness
    tmp.replace(path)
    return round(gain, 2)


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


__all__ = [
    "RenderResult", "compile_ffmpeg", "have_ffmpeg", "measure_loudness", "probe_output", "rescale",
    "trim_loudness", "zoom_expr",
]  # fmt: skip
