"""What edits include (Settings): captions, zooms, sounds, pictures and music, on or off for every edit made without
a style of the user's own. Their own styles have the same five switches inside them, so those are left alone."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from .pack import StylePack

AUTO, ON, OFF = "auto", "on", "off"  # auto: whatever the built-in style does
KINDS: dict[str, tuple[str, str]] = {  # the setting: (the part of a style, what people call it)
    "captions": ("captions", r"captions?|subtitles?|subs"),
    "zooms": ("zoom", r"zooms?|zoom[- ]?ins?|punch[- ]?ins?"),
    "sounds": ("sfx", r"sounds?|sound effects?|sfx"),
    "pictures": ("inserts", r"memes?|pictures?|images?|gifs?|b-?roll|overlays?"),
    "music": ("music", r"music|songs?"),
}
_NOT = r"no|without|remove|drop|kill|lose|skip|less|fewer|don'?t (?:want|add|need)|turn off"
PICTURES_PER_MIN = 3.0  # turned on for a style that has no rate of its own


def switch(part: str, on: bool, style: Mapping[str, Any]) -> dict[str, Any]:
    """The change to a style that turns one part on or off."""
    out: dict[str, Any] = {"enabled": on}
    now: dict[str, Any] = style.get(part) or {}
    if part == "inserts" and on and not now.get("per_min"):
        out["per_min"] = PICTURES_PER_MIN
    return {part: out}


def asked_for(guidance: str) -> set[str]:
    """The kinds the user names without turning them down: "big captions" wins over captions being off."""
    t = guidance.lower()
    out: set[str] = set()
    for kind, (_, words) in KINDS.items():
        for m in re.finditer(rf"\b(?:{words})\b", t):
            before, after = t[: m.start()], t[m.end() :]
            no = re.search(rf"\b(?:{_NOT})(?: \w+){{0,2}} ?$", before)
            if not no and not re.match(r" (?:off|out)\b", after):
                out.add(kind)
    return out


def with_include(style: StylePack, include: Mapping[str, str], guidance: str = "") -> StylePack:
    wanted = asked_for(guidance)
    data = style.model_dump()
    for kind, (part, _) in KINDS.items():
        want = include.get(kind, AUTO)
        if want == AUTO or want == OFF and kind in wanted:
            continue
        data[part] = {**(data.get(part) or {}), **switch(part, want == ON, data)[part]}
    return StylePack.model_validate(data)
