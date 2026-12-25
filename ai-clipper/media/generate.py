"""Media the app makes itself (the starter pack, external-media plan §3.2): rights-clean, no download.

- **Text card:** a line of big text over a dimmed frame ("3 hours later"). Transparent PNG at the
  timeline's size: the A-roll shows through the dim layer, so it's never a black frame.
- **Chat card:** a chat message in a rounded bubble (Twitch chat is indexed with the VOD, M3.1).
- **Sticker:** an emoji, drawn from Apple Color Emoji at its largest bitmap size.
- **Slot placeholder:** what a Resolve slot shows when you enable it by hand. It never renders by
  itself (the item is disabled).

Files are named by a hash of what's drawn, so a rebuild reuses them.
"""

from __future__ import annotations

import hashlib
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

EMOJI_FONT = "/System/Library/Fonts/Apple Color Emoji.ttc"
EMOJI_PX = 160  # the font's largest bitmap strike
UI_FONT = "/System/Library/Fonts/SFNS.ttf"
DIM = (12, 12, 16, 150)  # the text card's dim layer: about 60% over the A-roll


def _is_emoji(ch: str) -> bool:
    o = ord(ch)
    return o >= 0x1F000 or 0x2600 <= o <= 0x27BF or o in (0x200D, 0xFE0F) or 0x1F1E6 <= o <= 0x1F1FF


def _runs(text: str) -> list[tuple[str, bool]]:
    out: list[tuple[str, bool]] = []
    for ch in text:
        e = _is_emoji(ch)
        if out and out[-1][1] == e:
            out[-1] = (out[-1][0] + ch, e)
        else:
            out.append((ch, e))
    return out


def _emoji_img(run: str, px: int) -> Image.Image:
    f = ImageFont.truetype(EMOJI_FONT, EMOJI_PX)
    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    w = int(probe.textlength(run, font=f)) + 8
    img = Image.new("RGBA", (w, int(EMOJI_PX * 1.25)), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((4, EMOJI_PX * 0.62), run, font=f, embedded_color=True, anchor="lm")
    if img.getbbox() is None:  # flags need text shaping (libraqm), which this Pillow lacks: skip them
        return Image.new("RGBA", (1, 1), (0, 0, 0, 0))
    return img.resize(
        (max(1, int(w * px / EMOJI_PX)), max(1, int(img.height * px / EMOJI_PX))), Image.Resampling.LANCZOS
    )


def _length(d: ImageDraw.ImageDraw, text: str, font: ImageFont.FreeTypeFont) -> float:
    total = 0.0
    for run, emoji in _runs(text):
        total += _emoji_img(run, int(font.size)).width if emoji else d.textlength(run, font=font)
    return total


def _draw(
    img: Image.Image, x: float, y: float, text: str, font: ImageFont.FreeTypeFont, fill: tuple[int, ...]
) -> float:
    """Draw text with emoji from the emoji font, top-left at (x, y). Returns the x after it."""
    d = ImageDraw.Draw(img)
    for run, emoji in _runs(text):
        if emoji:
            e = _emoji_img(run, int(font.size))
            img.alpha_composite(e, (int(x), int(y + font.size * 0.55 - e.height / 2)))
            x += e.width
        else:
            d.text((x, y), run, font=font, fill=fill)
            x += d.textlength(run, font=font)
    return x


def _key(*parts: object) -> str:
    return hashlib.sha256("\x1f".join(map(str, parts)).encode()).hexdigest()[:16]


def _rgba(hex_color: str) -> tuple[int, int, int, int]:
    h = hex_color.lstrip("#")
    return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16), int(h[6:8], 16) if len(h) == 8 else 255


def _font(path: str, size: int) -> ImageFont.FreeTypeFont:
    try:
        return ImageFont.truetype(path, size)
    except OSError:
        return ImageFont.truetype(UI_FONT, size)


def _fit_lines(
    d: ImageDraw.ImageDraw, text: str, font_path: str, size: int, max_w: float, max_lines: int
) -> tuple[ImageFont.FreeTypeFont, list[str]]:
    """Wrap `text` and shrink until every line fits `max_w` in at most `max_lines` lines."""
    while True:
        font = _font(font_path, size)
        avg = max(1.0, d.textlength("x", font=font))
        cols = max(4, int(max_w / avg))
        lines = textwrap.wrap(text, width=cols) or [text]
        if (len(lines) <= max_lines and all(_length(d, ln, font) <= max_w for ln in lines)) or size <= 18:
            return font, lines
        size = int(size * 0.9)


def text_card(
    text: str,
    width: int,
    height: int,
    out_dir: Path,
    *,
    font: str = UI_FONT,
    size_px: int = 0,  # 0: an eighth of the width
    fill: str = "#FFFFFF",
    stroke: str = "#000000",
    stroke_px: int = 6,
    uppercase: bool = False,
) -> Path:
    text = text.upper() if uppercase else text
    out = out_dir / f"card_{_key('text', text, width, height, font, size_px, fill, stroke, stroke_px)}.png"
    if out.exists():
        return out
    img = Image.new("RGBA", (width, height), DIM)
    d = ImageDraw.Draw(img)
    f, lines = _fit_lines(d, text, font, size_px or width // 8, width * 0.84, 4)
    line_h = int(f.size * 1.2)
    y = (height - line_h * len(lines)) // 2 + line_h // 2
    for ln in lines:
        d.text((width / 2, y), ln, font=f, fill=_rgba(fill), anchor="mm", stroke_width=stroke_px,
               stroke_fill=_rgba(stroke))  # fmt: skip
        y += line_h
    return _save(img, out)


def chat_card(user: str, message: str, width: int, out_dir: Path, *, color: str = "#9146FF") -> Path:
    """A chat message bubble, `width` wide (the planner places it as a box)."""
    out = out_dir / f"chat_{_key('chat', user, message, width, color)}.png"
    if out.exists():
        return out
    pad = max(12, width // 24)
    probe = ImageDraw.Draw(Image.new("RGBA", (8, 8)))
    size = max(20, width // 16)
    f, lines = _fit_lines(probe, f"{user}: {message}", UI_FONT, size, width - 2 * pad, 4)
    line_h = int(f.size * 1.3)
    h = line_h * len(lines) + 2 * pad
    img = Image.new("RGBA", (width, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((0, 0, width - 1, h - 1), radius=pad, fill=(24, 24, 27, 235))
    y = pad
    for n, ln in enumerate(lines):
        x = float(pad)
        if n == 0 and ln.startswith(f"{user}:"):
            name = f"{user}:"
            x = _draw(img, x, y, name, f, _rgba(color)) + d.textlength(" ", font=f)
            ln = ln[len(name) :].lstrip()
        _draw(img, x, y, ln, f, (239, 239, 241, 255))
        y += line_h
    return _save(img, out)


def sticker(emoji: str, out_dir: Path, *, size: int = 512) -> Path:
    out = out_dir / f"sticker_{_key('emoji', emoji, size)}.png"
    if out.exists():
        return out
    f = ImageFont.truetype(EMOJI_FONT, EMOJI_PX)
    img = Image.new("RGBA", (EMOJI_PX * 2, EMOJI_PX * 2), (0, 0, 0, 0))
    ImageDraw.Draw(img).text((EMOJI_PX, EMOJI_PX), emoji, font=f, embedded_color=True, anchor="mm")
    box = img.getbbox()
    if box:
        img = img.crop(box)
    img = img.resize((size, int(size * img.height / max(1, img.width))), Image.Resampling.LANCZOS)
    return _save(img, out)


def slot_placeholder(query: str, line: str, width: int, height: int, out_dir: Path) -> Path:
    out = out_dir / f"slot_{_key('slot', query, line, width, height)}.png"
    if out.exists():
        return out
    img = Image.new("RGBA", (width, height), (60, 60, 68, 255))
    d = ImageDraw.Draw(img)
    step = max(24, width // 18)
    for x in range(-height, width, step):
        d.line((x, 0, x + height, height), fill=(72, 72, 82, 255), width=step // 3)
    f, lines = _fit_lines(d, f"Fill this slot: {query}", UI_FONT, max(28, width // 14), width * 0.84, 3)
    small, sub = _fit_lines(d, f"“{line}”", UI_FONT, max(20, width // 26), width * 0.84, 3)
    y = height * 0.42
    for ln in lines:
        d.text((width / 2, y), ln, font=f, fill=(255, 255, 255, 255), anchor="mm")
        y += f.size * 1.25
    y += f.size * 0.4
    for ln in sub:
        d.text((width / 2, y), ln, font=small, fill=(210, 210, 220, 255), anchor="mm")
        y += small.size * 1.3
    return _save(img, out)


def _save(img: Image.Image, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp.png")
    img.save(tmp, "PNG")
    tmp.replace(out)
    return out
