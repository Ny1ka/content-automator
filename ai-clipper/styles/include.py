"""What edits include (Settings): captions, zooms, sounds, pictures and music, on or off for every edit made without
a style of the user's own. Their own styles have the same five switches inside them, so those are left alone."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any

from .pack import StylePack

if TYPE_CHECKING:
    from edit_ir import EditIR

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


# "a short of the part where the music stops", "the bit with the memes": what to look for, not what to put in
_PARTS = (
    re.compile(r"\b(?:the|that) (?:part|bit|moment|scene|clip|one|time|section) with\b[^,;.]*"),
    re.compile(r"(?<!lots )(?<!lot )(?<!bunch )(?<!couple )\b(?:of|where|when|about)\b.*?(?=\bwith\b|[,;.]|$)"),
)
_ASKING = r"put|add|use|include|with|have|give|me|it|some|a|an|few|lots|the|my|in|on|to|and|please|background"


def only_asks(clause: str) -> set[str]:
    """The kinds "put memes in it" asks for. Nothing when it also says how they should be ("big captions")."""
    words = "|".join(w for _, w in KINDS.values())
    said = re.fullmatch(rf"(?:\b(?:{words}|{_ASKING}|of)\b\W*)+", clause.lower())
    return asked_for(clause) if said else set()


def without_asks(text: str) -> str:
    """What to look for, without what to put in: "my raid with some memes on it" is about the raid."""
    kinds = "|".join(w for _, w in KINDS.values())
    many = rf"(?:(?:some|a few|lots of|a lot of|a couple of|more) )?(?:{kinds})"
    asks = rf"\bwith {many}(?:(?:,| and| &) {many})*(?: (?:on|in|over) it)?\b"
    return re.sub(rf"(?<!part )(?<!bit )(?<!moment )(?<!scene ){asks}", " ", text)


def in_edit(ir: EditIR) -> set[str]:
    """The kinds an edit really has: music can be asked for with none to play."""
    there = {str(i.kind) for i in ir.items if not (i.kind == "media" and i.slot)}
    named = {"captions": "caption", "zooms": "zoom", "sounds": "sfx", "pictures": "media", "music": "music"}
    return {kind for kind, item in named.items() if item in there}


def asked_for(guidance: str) -> set[str]:
    """The kinds the user names without turning them down: "big captions" wins over captions being off."""
    t = guidance.lower().replace("’", "'")
    for part in _PARTS:
        t = part.sub(" ", t)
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
    data: dict[str, Any] = style.model_dump()
    for kind, (part, _) in KINDS.items():
        want = include.get(kind, AUTO)
        if kind in wanted:  # the words win over Settings and over the style
            now: dict[str, Any] = data.get(part) or {}
            want = AUTO if now.get("enabled") else ON
        if want != AUTO:
            data[part] = {**(data.get(part) or {}), **switch(part, want == ON, data)[part]}
    return StylePack.model_validate(data)
