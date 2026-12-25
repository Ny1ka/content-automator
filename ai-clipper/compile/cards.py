"""Caption cards as transparent PNG bands, drawn with Pillow (ADR 0005: ffmpeg here has no libass)."""

from __future__ import annotations

import hashlib
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from edit_ir import Caption


def _rgba(hex_color: str) -> tuple[int, int, int, int]:
    h = hex_color.lstrip("#")
    r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    a = int(h[6:8], 16) if len(h) == 8 else 255
    return r, g, b, a


POP_S = 0.12  # a "pop" card grows to full size over this long
POP_FROM = 0.8  # from this share of its size, easing out


def pop_filter(width: int, band_h: int) -> str:
    """FFmpeg filters that make a looped card PNG pop in: scale about its centre, padded back to its band
    with transparency so its placement doesn't move. Time is the card stream's own (0 at the card's start)."""
    s = f"if(lt(t,{POP_S}),{POP_FROM}+{1 - POP_FROM:.3f}*sin(PI/2*t/{POP_S}),1)"
    return (
        f"format=rgba,scale=w='trunc(iw*({s})/2)*2':h='trunc(ih*({s})/2)*2':eval=frame,"
        f"pad={width}:{band_h}:'(ow-iw)/2':'(oh-ih)/2':color=black@0:eval=frame"
    )


def render_card(cap: Caption, width: int, out_dir: Path) -> tuple[Path, int]:
    """Render one card. Returns (png path, band height). Text shrinks to fit 90% of the width."""
    st = cap.style
    key = hashlib.sha256((cap.model_dump_json(include={"words", "style"}) + str(width)).encode()).hexdigest()[:16]
    out = out_dir / f"{cap.id}_{key}.png"
    size = st.size_px
    font = ImageFont.truetype(st.font, size)
    words = [w.text for w in cap.words] or [cap.text]
    space = 0.0
    widths: list[float] = []
    for _ in range(6):
        font = ImageFont.truetype(st.font, size)
        probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
        space = probe.textlength(" ", font=font)
        widths = [probe.textlength(t, font=font) for t in words]
        total = sum(widths) + space * (len(words) - 1) + 2 * st.stroke_px
        if total <= width * 0.9:
            break
        size = int(size * width * 0.9 / total)
    band_h = int(size * 1.6 + 2 * st.stroke_px)
    if out.exists():
        return out, band_h
    img = Image.new("RGBA", (width, band_h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    total = sum(widths) + space * (len(words) - 1)
    y = band_h // 2
    stroke = _rgba(st.stroke_color)
    # Two passes (all strokes, then all fills) so a word's stroke never covers its neighbour's fill.
    for pass_ in ("stroke", "fill"):
        x = (width - total) / 2
        for i, t in enumerate(words):
            emph = cap.words[i].emphasis if i < len(cap.words) else False
            fill = _rgba(st.emphasis_fill if emph else st.fill)
            if pass_ == "stroke" and st.stroke_px > 0:
                d.text((x, y), t, font=font, fill=stroke, anchor="lm", stroke_width=st.stroke_px, stroke_fill=stroke)
            elif pass_ == "fill":
                d.text((x, y), t, font=font, fill=fill, anchor="lm")
            x += widths[i] + space
    tmp = out.with_suffix(".tmp.png")
    img.save(tmp, "PNG")
    tmp.replace(out)
    return out, band_h
