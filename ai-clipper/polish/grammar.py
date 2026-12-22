"""The deterministic phrase grammar: common polish asks to intents with zero AI calls (§7.8).

`parse(text)` returns intents, or None when any part of the request isn't understood (then the model
gets the whole request). A request splits into clauses on "and", commas and "then"; a clause with no
noun keeps the previous clause's target ("captions bigger and yellow").
"""

from __future__ import annotations

import re

from .intent import Intent

COLORS: dict[str, str] = {
    "yellow": "#FFD400",
    "gold": "#FFC300",
    "red": "#FF3B30",
    "white": "#FFFFFF",
    "black": "#000000",
    "green": "#34C759",
    "blue": "#0A84FF",
    "cyan": "#32D2FF",
    "orange": "#FF9500",
    "pink": "#FF2D55",
    "purple": "#AF52DE",
}

SOUNDS = (
    "vine boom",
    "record scratch",
    "air horn",
    "airhorn",
    "boom",
    "whoosh",
    "swoosh",
    "ding",
    "bruh",
    "pop",
    "click",
    "laugh track",
    "drum roll",
    "rimshot",
    "bass drop",
    "explosion",
    "fart",
)

_TARGETS: list[tuple[str, str]] = [
    ("sfx", r"\b(sfx|sound ?effects?|sounds?|" + "|".join(re.escape(s) for s in SOUNDS) + r")\b"),
    ("music", r"\b(music|song|bgm|background track|beat)\b"),
    ("captions", r"\b(captions?|subtitles?|subs|text|font|highlight(?:ed)? words?|highlights?)\b"),
    ("zoom", r"\b(zooms?|zoomed|zoom-?ins?|punch-?ins?|push-?ins?)\b"),
    (
        "media",
        r"\b(memes?|images?|pictures?|pics?|photos?|inserts?|gifs?|stickers?|overlays?|b-?roll|slots?|graphics?)\b",
    ),
    ("voice", r"\b(my voice|voice|mic|vocals?|dialogue|audio|game audio|game sound|speech)\b"),
    ("footage", r"\b(this part|this section|this bit|this clip|this scene|this moment|footage|section|scene)\b"),
]

_NUM = r"(\d+(?:\.\d+)?)"


def _norm(text: str) -> str:
    t = text.lower().strip()
    t = t.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    t = re.sub(r"\b(black\s*(?:and|&|n)\s*white|b\s*&\s*w|b/w|grayscale|greyscale|monochrome|grey ?scale)\b", "bw", t)
    t = re.sub(r"\bcolour", "color", t)
    t = re.sub(r"\binstead of [a-z']+(ing)?\b", " ", t)  # "smooth instead of snapping": the ask is "smooth"
    t = re.sub(r"\bplease\b|\bcan you\b|\bcould you\b|\bi want\b|\bi'd like\b|\blet's\b|\bmaybe\b", " ", t)
    return re.sub(r"\s+", " ", t).strip(" .!?")


def _quoted(t: str) -> str:
    m = re.search(r"[\"']([^\"']{1,40})[\"']", t)
    if m:
        return m.group(1).strip()
    m = re.search(r"\b(?:on|at|when (?:i|he|she|they) says?|after|before) (?:the word )?([a-z0-9']+)$", t)
    return m.group(1) if m and m.group(1) not in {"it", "this", "here", "there", "zoom", "end", "start"} else ""


def _target(t: str) -> str | None:
    for name, rx in _TARGETS:
        if re.search(rx, t):
            return name
    return None


def _sound(t: str) -> str:
    for s in SOUNDS:
        if re.search(rf"\b{re.escape(s)}\b", t):
            return s
    return ""


def _seconds(t: str) -> str:
    m = re.search(_NUM + r" ?(?:s|sec|secs|seconds?)\b", t)
    if m:
        return m.group(1)
    if re.search(r"\bhalf a second\b", t):
        return "0.5"
    if re.search(r"\b(a|one) second\b", t):
        return "1"
    if re.search(r"\b(a lot|way|much)\b", t):
        return "1"
    return ""


def _amount(t: str) -> str:
    m = re.search(_NUM + r" ?(?:x|×)\b", t) or re.search(r"\bto " + _NUM + r"\b", t)
    if m:
        return m.group(1)
    m = re.search(r"\b" + _NUM + r" ?(?:px|pixels?)\b", t)
    if m:
        return m.group(1) + "px"
    m = re.search(r"\b" + _NUM + r" ?db\b", t)
    if m:
        return m.group(1) + "db"
    if re.search(r"\b(a lot|way|much|really|super|huge|massive)\b", t):
        return "much"
    if re.search(r"\b(a bit|a little|slightly|a touch|tad|bit)\b", t):
        return "bit"
    return ""


def _query(t: str) -> str:
    for rx in (
        r"\b(?:with|for|to) (?:a |an |the )?(?:picture|image|photo|pic|meme|gif) of (.+)$",
        r"\b(?:picture|image|photo|pic|meme|gif|sticker) of (.+?)(?: here| instead| on .+)?$",
        r"\bshow (?:a |an |the )?(.+?) instead$",
        r"\b(?:with|for|to) (?:a |an |the |some )?(.+?)(?: instead)?$",
        r"\bfill (?:the |this )?slot with (?:a |an |the )?(.+)$",
    ):
        m = re.search(rx, t)
        if m:
            q = m.group(1).strip(" .")
            if re.fullmatch(r"(something|anything|one)( \w+er| else| different)?", q):
                return ""
            return q
    return ""


def _clause(t: str, prev: str | None) -> Intent | None:  # noqa: C901, PLR0911, PLR0912
    target = _target(t)
    word = _quoted(t)
    tgt = target or prev or "any"
    many = bool(re.search(r"\b(all|every|each|pauses|gaps|silences|zooms|memes|images|sound effects)\b", t))

    def it(action: str, target_: str | None = None, value: str = "", **kw: object) -> Intent:
        return Intent.model_validate(
            {"action": action, "target": target_ or tgt, "word": word, "value": value, "many": many, **kw}
        )

    # colour effects first: "bw" was folded in by _norm
    if re.search(r"\bbw\b", t):
        if re.search(r"\b(no|remove|undo|get rid of|without|take off|drop|kill)\b", t):
            return it("restore_color", "picture")
        return it("bw", "picture")
    if re.search(r"\b(back to|in|full) color\b|\brestore (the )?color\b|\bremove (the )?(filter|effect|grade)\b", t):
        return it("restore_color", "picture")
    if re.search(r"\b(more saturat\w*|saturate|more color(ful)?|punchier colors?|vivid|pop more)\b", t):
        return it("saturate", "picture")
    if re.search(r"\b(desaturat\w*|less saturat\w*|muted colors?|washed out|less color)\b", t):
        return it("desaturate", "picture")

    # pauses and footage length
    if re.search(r"\b(pauses?|silences?|dead air|gaps?|breaths?|awkward silence)\b", t) and re.search(
        r"\b(cut|remove|delete|trim|tighten|shorten|kill|lose|get rid of|skip|drop|no)\b", t
    ):
        return it("cut_pauses", "footage", many=many or "all" in t)
    if re.fullmatch(r"(tighten|speed)( (this|it))?( up)?( a bit)?|make (this|it) (tighter|snappier)", t):
        return it("cut_pauses", "footage", many=True)
    if re.search(
        r"\b(start|begin)s? (it |this )?(a bit |a little |a second |slightly )?(earlier|sooner)\b", t
    ) or re.search(
        r"\b(keep|show|leave|give) (a bit |a little |some |a second )?more (before|at the start)\b|\bmore before\b", t
    ):
        return it("extend_start", "footage", _seconds(t))
    if (
        re.search(r"\b(end|finish|stop)s? (it |this )?(a bit |a little |a second |slightly )?later\b", t)
        or re.search(r"\b(keep|show|leave|give) (a bit |a little |some |a second )?more (after|at the end)\b", t)
        or re.search(r"\bmore after\b|\blet (it|this) (breathe|play|run)\b|\bcut (off )?too (early|soon)\b", t)
        or re.search(r"\bdon'?t cut (it |this )?(off )?(so )?(early|soon)\b", t)
    ):
        return it("extend_end", "footage", _seconds(t))

    # media swaps and slot fills
    if re.search(r"\bfill (the |this )?slot\b", t):
        return it("swap", "media", _query(t))
    if (
        (target in (None, "media"))
        and re.search(r"\b(swap|replace|switch|change|different|another|other|funnier|better one|something else)\b", t)
        and not re.search(r"\b(zooms?|captions?|music|sfx|sounds?)\b", t)
    ):
        if target == "media" or re.search(r"\b(funnier|something else|better one|different one|another one)\b", t):
            return it("swap", "media", _query(t))

    # regenerate a pass
    if re.search(r"\b(redo|re-do|regenerate|re-generate|try again|try different|new set of|rebuild)\b", t) or (
        re.search(r"\bdifferent\b", t) and target in ("zoom", "captions", "sfx") and many
    ):
        if target in ("zoom", "captions", "sfx", "media"):
            return it("regenerate", target)
        return None

    # adding things
    if re.search(r"\b(add|put|throw in|insert|stick|drop in|give (it|this|me) an?|i need an?|needs an?)\b", t):
        if target == "sfx" or _sound(t):
            return it("add", "sfx", _sound(t))
        if target == "zoom":
            return it("add", "zoom", _amount(t))
        if target == "media":
            return it("add", "media", _query(t))
        return None
    if re.search(r"^(zoom|punch|push) in( on .+| here)?$", t) or re.search(r"^zoom( in)? on ", t):
        return it("add", "zoom")

    # removals and cuts
    if re.search(
        r"^(cut|remove|delete|drop|skip|lose|kill|get rid of|take)( out)?"
        r"( this| it| this part| this section| this bit| here)?( out)?$",
        t,
    ):
        return it("cut", "footage")
    if re.search(r"\b(mute|silence)\b", t):
        return it("mute", target if target in ("music", "sfx", "voice") else "voice")
    if re.search(
        r"\b(no|remove|delete|get rid of|kill|drop|lose|take (\w+ ){0,3}out|take off|without|"
        r"don'?t want|dont want|cut|turn off|nix|get (\w+ ){0,3}out|not have|don'?t need|no need for)\b",
        t,
    ):
        if target in ("zoom", "captions", "media", "sfx", "music"):
            return it("remove", target)
        if target in ("footage", None) and re.search(r"\b(cut|remove|delete)\b", t):
            return it("cut", "footage")
        return None

    # volume
    if re.search(r"\bcan'?t hear (myself|me|my voice)\b|\b(hard|barely) (to )?hear\b", t):
        return it("louder", "voice", _amount(t))
    if target in ("music", "sfx", "voice") or re.search(r"\b(louder|quieter|volume|too loud|too quiet)\b", t):
        a = _amount(t)
        if re.search(r"\b(louder|turn (it |this |\w+ \w+ )?up|boost|raise|more volume|up|too quiet)\b", t):
            return it("louder", target or "voice", a)
        if re.search(r"\b(quieter|softer|lower|turn (it |this )?down|reduce|duck|down|less volume|too loud|less)\b", t):
            return it("quieter", target or "voice", a)

    # zoom amount and feel
    zoomish = tgt == "zoom"
    if zoomish and re.search(r"\b(snap|punch|instant|hard|sudden|quick)\w*\b", t):
        return it("punch", "zoom")
    if zoomish and re.search(r"\b(smooth|ease|gradual|slow(er)?|gentle)\w*\b", t):
        return it("smooth", "zoom")
    if zoomish and re.search(
        r"\b(less|subtler|gentler|tone (it )?down|weaker|not as much|too much|zoom out|smaller|softer)\b", t
    ):
        return it("less", "zoom", _amount(t))
    if zoomish and re.search(r"\b(more|stronger|harder|tighter|closer|deeper|bigger|zoom in more|further)\b", t):
        return it("more", "zoom", _amount(t))
    if zoomish and (m := re.search(_NUM + r" ?(?:x|×)", t)):
        return it("more", "zoom", m.group(1))

    # captions look
    color = next((c for c in COLORS if re.search(rf"\b{c}\b", t)), None)
    if color:
        if re.search(r"\bhighlight", t):
            return it("color", "captions", COLORS[color], item="emphasis")
        return it("color", "captions" if tgt in ("any", "captions") else tgt, COLORS[color])
    if re.search(r"\b(all caps|uppercase|upper case|capitals?|capitalized)\b", t):
        return it("uppercase", "captions")
    if re.search(r"\b(lowercase|lower case|no caps|sentence case)\b", t):
        return it("lowercase", "captions")
    if re.search(r"\b(can'?t|cannot|barely|hard to) read\b", t):
        return it("bigger", "captions", _amount(t))
    if re.search(r"\b(bigger|larger|huge|increase|enlarge|blow (it )?up)\b", t):
        return it("bigger", None, _amount(t))
    if re.search(r"\b(smaller|tiny|shrink|decrease)\b", t):
        return it("smaller", None, _amount(t))
    if tgt == "captions" and re.search(r"\b(higher|up|raise|move (them |it )?up|top)\b", t):
        return it("higher", "captions")
    if tgt == "captions" and re.search(r"\b(lower|down|move (them |it )?down|bottom)\b", t):
        return it("lower", "captions")

    # timing of overlays
    if re.search(r"\b(earlier|sooner)\b", t) and tgt in ("zoom", "sfx", "media"):
        return it("earlier", tgt, _seconds(t))
    if re.search(r"\blater\b", t) and tgt in ("zoom", "sfx", "media"):
        return it("later", tgt, _seconds(t))
    if re.search(r"\b(longer|hold (it )?longer|last longer|stay longer)\b", t) and tgt in ("zoom", "media"):
        return it("longer", tgt, _seconds(t))
    if re.search(r"\bshorter\b", t):
        if tgt in ("zoom", "media"):
            return it("shorter", tgt, _seconds(t))
        return it("cut_pauses", "footage", many=True)
    if re.search(
        r"\b(show the whole|whole (picture|image|thing)|don'?t crop|uncrop|fit (it|the)|full (picture|image))\b", t
    ):
        return it("fit_whole", "media")
    return None


_REMARK = re.compile(
    r"^(it'?s|it is|that'?s|that is|this is|this part is|this bit is|it looks|looks) (so |too |kinda |really |a bit )?"
    r"(distracting|boring|annoying|weird|bad|ugly|cringe|awkward|off|wrong|random|pointless|unnecessary|slow)$"
)


def parse(text: str) -> list[Intent] | None:
    """Intents for the whole request, or None if any clause isn't understood."""
    t = _norm(text)
    if not t:
        return None
    clauses = [c.strip(" ,.") for c in re.split(r",|;|\band then\b|\bthen\b|\band also\b|\balso\b|\band\b|\bplus\b", t)]
    clauses = [c for c in clauses if c]
    out: list[Intent] = []
    prev: str | None = None
    for c in clauses:
        if _REMARK.match(c) and len(clauses) > 1:  # a reason, not an ask ("it's distracting")
            continue
        intent = _clause(c, prev)
        if intent is None:
            return None
        out.append(intent)
        if intent.target != "any":
            prev = intent.target
    return out or None
