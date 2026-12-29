"""What a message about styles means: which style, and what to do with it. No AI.

"bigger captions in my usual style from now on" is a change to one style. "call kitchen Cozy cooking", "delete it",
"what's kitchen like" are about the style itself. Pure functions of the words and the styles' names, like `refer`.
"""

# ruff: noqa: E501  (one pattern per line reads better than wrapped ones)
from __future__ import annotations

import difflib
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from polish.grammar import COLORS
from styles.include import switch

from .refer import norm, one_slip

Known = Sequence[tuple[str, str]]  # (slug, name)
NONE = "none"
_THING = r"(?:styles?|presets?|(?<!to )(?<!can )looks?(?! (?:through|at|for|like|over|into|back|good|better|bad|so|too|around|up|really)\b))"
_USUAL = r"(?:usual|default|normal|main|regular|go[- ]?to|standard)"
_DET = r"(?:the |my |that |this |our |a |all )?(?:(?:saved|editing|edit|current|whole|entire|custom|old) )*"


@dataclass(frozen=True)
class Change:
    label: str  # "bigger captions": a key of PATCHES, or "<color> captions"
    amount: str = ""  # "bit", "" or "much"


@dataclass(frozen=True)
class Want:
    do: str  # change, usual, rename, delete, copy, list, describe
    style: str | None = None  # a slug; None: the one in use; "none": no style at all
    changes: tuple[Change, ...] = ()
    unread: tuple[str, ...] = ()  # asks no style can do, in the user's words
    name: str = ""


# ------------------------------------------------------------------ which style


_VOCAB = (
    "captions caption subtitles zooms zoom music sounds sound effects pictures pictures memes images pauses style styles preset "
    "presets default usual delete remove rename duplicate copy clone describe available enable disable always future videos "
    "louder quieter bigger smaller larger closer tighter higher lower shorter longer smooth smoother snappy often frequent "
    "brighter colors colours saturation silence silences frequently gentle gentler softer vibrant snappier instant "
    "yellow white green lowercase uppercase capitals saturated volume start using make called describe background"
).split()
_FINE = frozenset(  # real words one slip away from one of those
    "close closed loser lover lowers highest start starts stare stark star sing suing maker made take makes image order ofter soften "
    "style stylish while whites write sound sounds round pound found bound second called calls caller recall fellow mellow "
    "smoothed volumes loud louden shorten shorted linger lounger bigger digger tight tighten fighter lighter coup cope cops "
    "zoomed zoomy fixture moves mimes themes model models".split()
)


_SHORT = ("more", "less", "text", "from", "with", "turn", "zoom", "make", "name", "song", "caps", "subs", "meme")


def tidy(text: str) -> str:
    """Lower case, with one slip put right in the words that matter here: "zoms", "deleet", "smoth"."""

    def fix(m: re.Match[str]) -> str:
        w = m.group(0)
        if len(w) == 4 and w not in _FINE and w not in _VOCAB:  # two letters swapped: "mroe", "lses", "form now on"
            if swapped := next(
                (v for v in _SHORT if v != w and len(v) == 4 and one_slip(w, v) and sorted(v) == sorted(w)), None
            ):
                return swapped
        if len(w) < 4 or w in _VOCAB or w in _FINE or w + "s" in _VOCAB or w.endswith("s") and w[:-1] in _VOCAB:
            return {"ues": "use"}.get(w, w)
        if fixed := {"copie": "copy", "dupe": "duplicate", "lemme": "let me"}.get(w):
            return fixed
        return next((v for v in _VOCAB if v[0] == w[0] and len(v) > 3 and one_slip(w, v)), w)

    return re.sub(r"[a-z]+", fix, norm(text).replace("&", " and "))


def style_in(text: str, styles: Known) -> tuple[str | None, str]:
    """(the style a message names, the message without its name). Names are matched whole, longest first; a typo only
    counts right next to the word "style"."""
    t = norm(text)
    for slug, name in sorted(styles, key=lambda s: -len(s[1])):
        rx = re.escape(norm(name)).replace("\\-", "[- ]?")
        if m := re.search(rf"(?<![\w-]){rx}(?:'?s)?(?![\w-])", t):
            return slug, tidy(f"{t[: m.start()]}{_STAND_IN}{t[m.end() :]}")
    t = tidy(t)
    for m in re.finditer(rf"\b([\w-]+(?: [\w-]+)?) {_THING}\b", t):
        said = m.group(1)
        for words in (said, said.split()[-1]):
            if re.fullmatch(rf"{_USUAL}|{_DET.strip()}|\w{{1,3}}", words):
                continue
            names = {norm(n): s for s, n in styles}
            if close := difflib.get_close_matches(words, names, n=1, cutoff=0.8):
                at = m.start() + len(said) - len(words)
                return names[close[0]], f"{t[:at]}{_STAND_IN}{t[m.start() + len(said) :]}"
    return None, t


_STAND_IN = "stylename"
_NAMED = rf"{_DET}(?:{_STAND_IN}(?: {_THING}| one)?|(?:{_USUAL} )?{_THING}|{_USUAL}(?: one)?)"


# ------------------------------------------------------------------ what to do with it


_RENAME = re.compile(
    r"\b(?:re-?nam(?:e|ing)|label|names?|titled?|re-?label|re-?title|call|called|named|go(?:es)? by|show up as|known as)\b"
)
_CALLED = re.compile(r"\b(?:called|named) (?:stylename|again|\?)|\bwhat\b.*\b(?:called|named|name)\b")
_COPY = re.compile(
    r"\b(?:duplicate|duplicated|clone|copy|copies|replicate|another version|second version|based on|same as)\b"
)
_DELETE = re.compile(
    r"\b(?:delete|remove|get rid|trash|bin|throw (?:away|out)|throw .* (?:away|out)|erase|drop|scrap|ditch|dump|toss|lose|nuke|kill|wipe|clear|clean out|gone|can go|needs? to go|should go|take .* (?:off|out)|useless|don'?t (?:need|want)|never use|done with|no longer (?:need|want|use))\b"
)
_LIST = re.compile(
    r"\b(?:what|which|list|show|see|name|every|all|how many|view|give|pull up|options|choices|got|have|saved|available|tell me|remind me)\b|^(?:my )?(?:styles|presets)[?. ]*$"
)
_DESCRIBE = re.compile(
    r"\b(?:describe|explain|tell me|summari[sz]e|summary|details?|break ?down|remind me|walk me through|run me through|what|what'?s|how|show me|look like|do(?:es)? .* do|which|info|recap|rundown|difference|about)\b"
)
_NO_STYLE = re.compile(
    rf"\b(?:no|without|zero|none|any|off|stop|quit|disable|deactivate|remove|clear|unset|drop|don'?t|forget|get rid|cancel|switch off)\b.*\b(?:{_USUAL}\b|{_THING}\b)|\b(?:{_USUAL}|{_THING})\b.*\b(?:off|to (?:none|nothing|no style))\b"
)
_MAKE_USUAL = re.compile(
    rf"\b(?:{_USUAL}|from (?:now|here) on|always|every(?:thing)?|each|all|any|going forward|moving forward|by default|unless|automatically|permanently|whenever|in (?:the )?future|future|new (?:edits?|videos?|clips?)|first choice|instead of|switch(?: me| it)? (?:over )?to|start (?:using|with)|go with|stick with|swap)\b"
)
_LASTS = (
    r"(?:from (?:now|here|this point) on(?:wards?)?|going forward|moving forward|in (?:the )?future|for future (?:videos|edits|ones|clips)|for good|permanently|always|by default|as (?:a|my|the) default|"
    r"(?:for|in|on) (?:all|every|each|any) ?(?:of )?(?:my |the )?(?:new |future )?(?:videos?|edits?|clips?|shorts?|ones?)|every (?:single )?(?:time|video|edit|clip|short)|each time|"
    r"for (?:everything|all of them)|whenever you (?:edit|make)\b(?: \w+){0,3}|(?:when|if) you (?:edit|make)\b(?: \w+){0,3})"
)
_ABOUT = re.compile(
    rf"\b(?:in|for|on|to|with|of|from|inside) {_NAMED}\b|\b(?:make|change|update|edit|tweak|adjust|set|give|want|need|have|let|switch|get) {_NAMED}(?: (?:to|so|have|has|be|with|use|using|up|that|it))*\b|\b{_NAMED}(?: (?:should|needs?|to|has|have|be|is|with|use|uses|could|must|can|gets?|wants?))*\b[:,]?"
)
_FILLER = re.compile(
    r"\b(?:hey|yo|ok(?:ay)?|please|pls|plz|thanks|thx|ty|can (?:you|u|we)|could (?:you|u|we)|would (?:you|u)|will (?:you|u)|i (?:want|need|think|'?d like)(?: you to)?|i'?d (?:like|love|prefer)|just|like|so|also|actually|maybe|btw|lol|bro|dude)\b"
)


def manages(text: str, styles: Known) -> str | None:
    """What a message does with a style as a whole. None: nothing, or a change to what's in it."""
    _, t = style_in(text, styles)
    named = _STAND_IN in t
    if not named and not re.search(rf"\b(?:{_THING}|{_USUAL} one)\b", t):
        return None
    asks = bool(re.match(r"(?:so |ok |hey |and )*(?:what|which|how|whats|do i|does|is|are)\b", t))
    if _RENAME.search(t) and not _CALLED.search(t) and (new_name(text, styles) or re.search(r"\bre-?name\b", t)):
        return "rename"
    inside = bool(read_changes(t)[0])  # it says what should be in the style
    if inside and not asks:
        return None
    if _COPY.search(t):
        return "copy"
    several = re.search(r"\b(?:styles|presets|looks|style (?:options|choices|list|names))\b", t)
    if several and not named and _LIST.search(t) and not _NO_STYLE.search(t):
        return "list"
    if not named and _NO_STYLE.search(t) and not asks:
        return "usual"
    lasting = _MAKE_USUAL.search(t)
    if named and _DELETE.search(t) and not re.search(r"\binstead\b", t):
        return "delete"
    if _DESCRIBE.search(t) and (asks or not lasting):
        return "describe"
    if not named and _DELETE.search(t):
        return "delete"
    return "usual" if named and lasting else None


_NAMING = ("rename", "called", "title", "relabel")


def new_name(text: str, styles: Known = ()) -> str:
    """The new name in "rename kitchen to Cozy cooking", as it was typed."""
    t = " ".join(text.split()).strip()
    for _, name in sorted(styles, key=lambda s: -len(s[1])):  # the first one named is the one to rename
        t, n = re.subn(rf"(?i)(?<![\w-]){re.escape(name)}(?='?s?(?![\w-]))", _STAND_IN, t, count=1)
        if n:
            break
    if m := re.search(
        r"(?<!\w)[\"“‘']([^\"”’']{1,60})[\"”’'](?!\w)",
        t.replace(f"'{_STAND_IN}'", _STAND_IN).replace(f'"{_STAND_IN}"', _STAND_IN),
    ):
        return m.group(1).strip()
    t = re.sub(r"\b[a-z]{5,8}\b", lambda m: next((v for v in _NAMING if one_slip(m.group(0), v)), m.group(0)), t)
    t = (
        re.sub(
            rf"(?i)\b(?:(?:my|the) )?(?:{_USUAL} (?:style|preset|look|one)|{_USUAL}|this style|that style)\b",
            _STAND_IN,
            t,
            count=1,
        )
        if _STAND_IN not in t
        else t
    )
    it = rf"{_STAND_IN}(?:'?s)?(?: (?:style|preset|look|one))?"
    end = r"(?: (?:as|for|to be) (?:the|its|a|my) (?:new )?(?:name|title)\b.*)?$"
    rx = (
        r".*?\b(?:should|to|can|could|will|must|gonna|wanna|let'?s) (?:just |now )?(?:be |have it )?(?:called|named|titled) (.+)$",
        rf".*\b(?:make|use|put|set) (.+?) (?:the|as the|be the|as) (?:new )?(?:name|title) (?:of|for|on) .*{_STAND_IN}.*$",
        r".*?\b(?:give|slap|put) .*?\b(?:name|title)\b(?: of| on it)?[:,]? (?!(?:to|as|on|for|of)\b)(.+)$",
        r".*?\b(?:name|title)\b.*?\b(?:is|to|as|into|be|with|for)\b(?: be| now)? (.+)$",
        rf".*\b(?:re-?name|relabel|retitle|swap|switch|trade|change|call|name)\b.*?{it}[ ,:]*(?:to|as|into|for|with|->|=>|=|→)+(?: be)?[ :]*(.+){end}",
        rf".*\b(?:re-?name|relabel|retitle|call|name|title)\b.*?{it}[ ,:]+(.+){end}",
        r".*?\b(?:called|named|titled) (.+)$",
        rf".*{it}.*? (?:go by|goes by|show up as|appear as|known as) (.+)$",
        r".*\b(?:re-?nam(?:e|ing)|relabel|retitle|label)\b.*? (?:to|as|into) (.+)$",
        r".*\b(?:re-?name|call|name)\b .*?\b(?:style|preset|usual|default|one|it)\b (.+)$",
    )
    for p in rx:
        if m := re.match(p, t, re.IGNORECASE):
            tail = r"(?i)[ ,]*\b(?:please|pls|plz|thanks|thx|ty|instead|from now on|going forward|now|ok(?:ay)?|if you can|for me|btw|lol)[.! ]*$"
            said, was = m.group(1), ""
            while said != was:
                said, was = re.sub(tail, "", said), said
            said = re.sub(r"^(?:so |make |call |change |and )*(?:it'?s?|that|this)(?: (?:to|be|is))? ", "", said)
            if re.fullmatch(rf"(?i)(?:{_DET})?(?:{_THING}|one|it|that|this)?", said.strip()):
                return ""
            return "" if _STAND_IN in said else said.strip(" .,!?:")
    return ""


# ------------------------------------------------------------------ what to change in it

_KINDS: dict[str, str] = {  # how a kind of thing is named here: what people call it
    "captions": r"captions?|subtitles?|subs|text|font|words|lettering",
    "zooms": r"zoom\w*|punch-?ins?|push-?ins?",
    "sounds": r"sounds?|sfx|fx|whoosh\w*|swoosh\w*|booms?|dings?",
    "music": r"music|songs?|background track|bgm|tunes?|beats?|soundtrack",
    "pictures": r"memes?|pictures?|images?|gifs?|pics?|photos?|b-?roll|overlays?|inserts?|clip art|stickers?",
    "pauses": r"pauses?|dead air|silences?|gaps?|breaths?|breathing|breathe|pac(?:e|ing)|quiet (?:bits|parts)",
    "color": r"colou?rs?|saturat\w+|desaturat\w+|vivid|vibrant|washed|muted|grading",
}
_KIND_RX = {k: re.compile(rf"\b(?:{v})\b") for k, v in _KINDS.items()}
_OFF = re.compile(
    r"\b(?:no|zero|without|remove|kill|lose|ditch|stop|never|get rid of|skip|disable|cut out|take out|leave out|leave off|nix|scrap|off|out|none|(?:don'?t|do not) (?:ever )?(?:want|use|add|put|need|do|include|show|have)|strip|hide|axe|ban|mute[ds]?|silenced?(?= (?:the|my|all) )|can go|gone|not have|hate|sick of|done with)\b"
)
_DROP = re.compile(r"\b(?:drop|cut|delete|take away)\b")  # off, unless it's about how loud or how many
_ON = re.compile(
    r"\b(?:add(?:ing)?|enable|turn(?:ed)? on|on|put(?:ting)?|start(?:ing)?|include|including|have|want|bring back|give|show|use|using|throw in|sprinkle|drop in|with|insert)\b"
)
_UP = re.compile(
    r"\b(?:louder|up|boost|bump|raise|crank|higher|increase|stronger|more volume|(?:more )?(?:noticeable|audible|present|prominent)|stand out|come through|amp|too (?:quiet|soft|low))\b"
)
_DOWN = re.compile(
    r"\b(?:quieter|softer|soften|lower|down|low|quiet|reduce|duck|decrease|less|level|volume|background|subtler|gentler|knock|dial|tone[ds]?|tamer|calmer|further back|in the back|behind|buried|under|overpower\w*|drown\w*|too loud|not (?:so|as) loud)\b"
)
_OFTEN = r"often|frequent\w*|frequency|many|amount|number|as much|every (?:few|couple)|per minute|count"
_MORE = re.compile(
    r"\b(?:more|extra|additional|double|twice|tons|loads|lots|plenty|increase|bump|up|not enough|raise)\b"
)
_FEWER = re.compile(
    r"\b(?:fewer|less|too many|too much|too often|not (?:so|as) (?:many|much|often)|half|cut (?:down|back)|cut|reduce|dial back|ease (?:up|off)|scale back|ease back|calm|chill|go(?:ing)? easy|easier|lighter|so (?:much|many|often)|toned? (?:it )?down|overdo\w*|overboard|sparing\w*|keep .* (?:low|minimal)|minimal|tone down|decrease|down|rarely|only (?:a few|some))\b"
)
_CLOSE = r"clos\w+|tight\w*|deep\w*|intens\w+|strong\w*|hard\w*|far|strength|scale|size|big\w*|small\w*|subtl\w+|gentl\w+|aggressive|extreme|wide\w*|push|weak\w*|in (?:your|my) face|pull (?:\w+ )?back|intrusive|dramatic\w*|subtler"
_CLOSER = re.compile(
    r"\b(?:closer|close|tighter|tight|deeper|stronger|harder|more|bigger|further|farther|aggressive|extreme|intense|increase|up)\b"
)
_AWAY = re.compile(
    r"\b(?:in (?:your|my) face|pull (?:\w+ )?back|chill|calm\w*|easy|intrusive|less|not (?:so|as)|too|subtler?|gentler?|weaker|wider|smaller|ease (?:up|off)|tone down|reduce|dial back|softer|back|down|decrease)\b"
)
_SMOOTH = re.compile(
    r"\b(?:smooth\w*|ease in|easing|eased|flow\w*|drift\w*|gradual\w*|slow\w*|gliding|glide|soft|gentle)\b"
)
_SNAPPY = re.compile(
    r"\b(?:snap\w*|punch(?:y|ier)?|instant\w*|sudden|quick\w*|fast\w*|sharp\w*|abrupt\w*|hard cuts?|jump(?:y|ier)?|jolt\w*)\b"
)
_BIGGER = re.compile(
    r"\b(?:bigger|larger|huge|big|large|increase|enlarge|chunk\w+|blow up|scale up|size up|too (?:small|tiny)|(?:more )?readable|legible|easier to (?:read|see)|can'?t (?:read|see)|hard to read)\b"
)
_SMALLER = re.compile(r"\b(?:smaller|tiny|small|shrink|decrease|scale down|size down|too (?:big|large|huge))\b")
_CAPS = re.compile(r"\b(?:all caps|uppercase|upper case|capitals?|capitalized?|caps lock|caps)\b")
_NO_CAPS = re.compile(
    r"\b(?:lowercase|lower case|no caps|sentence case|small letters|(?:not|without|stop|no|shouldn'?t|don'?t|isn'?t|never) (?:\w+ ){0,2}(?:all caps|caps|capitals|uppercase))\b"
)
_HIGHER = re.compile(r"\b(?:higher|up|raise|top|upwards?)\b")
_LOWER = re.compile(r"\b(?:lower|down|bottom|downwards?)\b")
_LONGER = re.compile(
    r"\b(?:longer|breath\w*|breathing|keep|leave|more|slower|relaxed|don'?t (?:cut|trim|remove)|less (?:tight|choppy)|bigger)\b"
)
_SHORTER = re.compile(
    r"\b(?:shorter|tight\w*|trim|cut|less|fewer|no|remove|kill|snappier|faster|quicker|reduce|shorten|close|closer|smaller|zero)\b"
)
_SIZE_UP = re.compile(r"\bsize\b.*\b(?:up|higher)\b|\b(?:up|bump|raise|boost)\b.*\bsize\b")
_SIZE_DOWN = re.compile(r"\bsize\b.*\b(?:down|lower|back)\b|\b(?:down|lower|reduce|cut)\b.*\bsize\b")
_VIVID = re.compile(
    r"\b(?:more|vivid|vibrant|punch\w*|boost\w*|saturate[d]?|pop|brighter|stronger|richer|up|bump|increase|colorful)\b"
)
_PLAIN = re.compile(
    r"\b(?:less|desaturat\w+|muted|washed|duller|softer|down|reduce|toned?|calmer|flatter|too (?:much|saturated|vivid))\b"
)
_WHY = re.compile(
    r"\b(?:since|because|cuz|coz|cause|bc|as (?:my|the|i|it|they)|so (?:that|people|viewers|everyone|i|it|you|they))\b.*$"
)
_JOIN = re.compile(r"[,;.!]+(?=\s|$)|\b(?:and|then|also|plus|but|while|n|as well as|&)\b|\s[&+/]\s")
_COLOR_NAMES = {v: k for k, v in COLORS.items()}


def _amount(t: str) -> str:
    if re.search(r"\b(?:a lot|way|much|really|super|huge|massive|ton)\b", t):
        return "much"
    return "bit" if re.search(r"\b(?:a bit|bit|a little|slightly|a touch|tad)\b", t) else ""


def _off(t: str) -> bool:
    return bool(_OFF.search(t))


def _sense(kind: str, t: str) -> list[str]:  # noqa: C901, PLR0911, PLR0912
    """What a clause wants of one kind of thing, from the words that say which way."""
    if kind == "captions":
        out: list[str] = []
        t = re.sub(
            rf"\b(?:not|instead of|rather than|no more|over) (?:{'|'.join(COLORS)})\b|\bout of the way\b", " ", t
        )
        if _NO_CAPS.search(t):
            out.append("lowercase captions")
        elif _CAPS.search(t):
            out.append("uppercase captions")
        out += [f"{c} captions" for c in COLORS if re.search(rf"\b{c}\b", t)]
        sized = bool(_SIZE_UP.search(t) or _SIZE_DOWN.search(t))
        if re.search(r"\btoo (?:small|tiny|little)\b", t):
            out.append("bigger captions")
        elif _SMALLER.search(t) or _SIZE_DOWN.search(t):
            out.append("smaller captions")
        elif _BIGGER.search(t) or _SIZE_UP.search(t):
            out.append("bigger captions")
        rest = re.sub(
            r"\b(?:lower ?case|upper ?case|scale (?:up|down)|size (?:up|down)|blow up|turn(?:ed)? (?:on|off))\b", " ", t
        )
        if sized:
            return out
        if _LOWER.search(rest):
            out.append("lower captions")
        elif _HIGHER.search(rest):
            out.append("higher captions")
        if out:
            return out
        return ["no captions"] if _off(t) or _DROP.search(t) else ["add captions"] if _ON.search(t) else []
    if kind == "zooms":
        if re.search(rf"\b(?:less|not|no|instead of|rather than|without|never) (?:\w+ )?{_SNAPPY.pattern[2:]}", t):
            return ["smooth zooms"]
        if re.search(rf"\b(?:less|not|no|instead of|rather than|without|never) (?:\w+ )?{_SMOOTH.pattern[2:]}", t):
            return ["snappy zooms"]
        if re.search(rf"\b(?:{_OFTEN})\b", t):
            return ["fewer zooms" if _FEWER.search(t) else "more zooms"]
        if re.search(r"\bzoomy\b", t):
            return ["fewer zooms" if _FEWER.search(t) else "more zooms"]
        if _SMOOTH.search(t):
            return ["smooth zooms"]
        if _SNAPPY.search(t):
            return ["snappy zooms"]
        if re.search(
            rf"\b(?:{_CLOSE})\b|\bzoom(?:ing)? (?:in )?(?:more|less)\b|\bzoom(?:ing)? in\b.*\b(?:more|less)\b", t
        ):
            return ["less zoom" if _AWAY.search(t) else "more zoom"] if _AWAY.search(t) or _CLOSER.search(t) else []
        many = bool(re.search(r"\b(?:zooms|zoom-?ins|punch-?ins|push-?ins|zooming)\b", t))
        if not re.search(r"\bcut (?:down|back)\b", t) and (_off(t) or _DROP.search(t)):
            return ["no zooms"]
        if _FEWER.search(t):
            return ["fewer zooms" if many else "less zoom"]
        if _MORE.search(t):
            return ["more zooms" if many else "more zoom"]
        return ["add zooms"] if _ON.search(t) else []
    if kind in ("sounds", "music"):
        volume = re.search(r"\b(?:level|volume|loud\w*|quiet\w*)\b", t)
        if _UP.search(t) and not re.search(r"\b(?:down|too loud)\b", t):
            return [f"louder {kind}"]
        if not volume and not re.search(r"\bdown\b", t) and (_off(t) or _DROP.search(t)):
            return [f"no {kind}"]
        if _DOWN.search(re.sub(r"\bbackground (?:track|music)\b", "", t)):
            return [f"quieter {kind}"]
        return [f"add {kind}"] if _ON.search(t) or _MORE.search(t) else []
    if kind == "pictures":
        if re.search(r"\bcut (?:down|back)\b", t) or _FEWER.search(re.sub(r"\bcut\b", "", t)):
            return ["fewer pictures"]
        if _off(t) or _DROP.search(t):
            return ["no pictures"]
        return ["more pictures"] if _MORE.search(t) else ["add pictures"] if _ON.search(t) else []
    if kind == "pauses":
        if _LONGER.search(t) and not re.search(r"\b(?:shorter|too long|no longer)\b", t):
            return ["longer pauses"]
        return ["shorter pauses"] if _SHORTER.search(t) or _off(t) or _DROP.search(t) else []
    if _PLAIN.search(t):
        return ["less color"]
    return ["more color"] if _VIVID.search(t) else []


def _kinds(t: str) -> list[str]:
    found = [k for k, rx in _KIND_RX.items() if rx.search(t)]
    if "captions" in found and "color" in found:
        found.remove("color")  # "the color of the captions"
    if "captions" in found and len(found) > 1 and not re.search(r"\b(?:captions?|subtitles?|subs|text)\b", t):
        found.remove("captions")
    return found


def _bare(t: str) -> str:
    """The message without the style it's about and without "from now on": what's left is the change."""
    t = re.sub(
        r"\bout of the way\b", " ", re.sub(r"\bso (?=much|many|often|hard|big|loud|close|small|tight)", "too ", t)
    )
    t = _ABOUT.sub(" ", _FILLER.sub(" ", re.sub(rf"\b{_LASTS}\b", " ", t)))
    t = re.sub(r"\s+([,.;])", r"\1", re.sub(r"\s+", " ", t))
    return t.strip(" ,.;:!?-")


_HAS_SWITCH = ("captions", "zooms", "sounds", "music", "pictures")
_ONLY_NAMED = re.compile(
    rf"(?:(?:some|the|a|an|my|good|nice|more|background|in|to|of|effects?|{'|'.join(_KINDS[k] for k in _HAS_SWITCH)}) ?)+"
)


def _no_why(t: str) -> str:
    """Without the reason, once something was asked for: "captions higher since my chat sits there"."""
    m = _WHY.search(t)
    return t[: m.start()] if m and _kinds(_bare(t[: m.start()])) else t


def _each(kinds: Sequence[str], t: str) -> list[tuple[str, str]]:
    """A clause about several things, cut into one piece for each: "quieter music with louder sound effects". The
    words that say which way come before their noun, or after it when nothing comes before the first."""
    found = sorted((m.start(), m.end(), k) for k in kinds for m in _KIND_RX[k].finditer(t))
    spots = [x for i, x in enumerate(found) if i == 0 or x[2] != found[i - 1][2]]
    if len(spots) < 2:
        return [(k, t) for k in kinds]
    ends = [max(e for a, e, k in found if k == kind and a >= at) if n + 1 == len(spots) else end
            for n, (at, end, kind) in enumerate(spots)]  # fmt: skip
    before = t[: spots[0][0]].strip()
    if re.sub(r"\b(?:the|my|a|an|some|all|keep|make|have)\b", "", before).strip():
        cuts = [0, *ends[:-1], len(t)]
    else:
        cuts = [0, *(a for a, _, _ in spots[1:]), len(t)]
    return [(kind, t[cuts[n] : cuts[n + 1]]) for n, (_, _, kind) in enumerate(spots)]


# "never use zooms when I laugh": a style can't hold a condition, so it isn't half done either
_ONLY_IF = re.compile(
    r"\b(?:when(?:ever)?|while|whilst|if|(?:every|each|any) ?time|until|unless|during|after|before) (?!i (?:ask|say|make|edit|upload|post)\b)"
    r"(?:i|i'm|we|he|she|they|it|it's|chat|someone|somebody|anyone|there|there's|the|my|a|an)\b"
)


def _conditional(text: str) -> tuple[str, list[str]]:
    """(the message without what only counts sometimes, what that was)."""
    if not _ONLY_IF.search(norm(text)):
        return text, []
    rest: list[str] = []
    out: list[str] = []
    clauses = [c.strip() for c in re.split(r"[,;.!]+(?=\s|$)|\b(?:and|but|also|then)\b", norm(text)) if c.strip()]
    joins = False
    for c in clauses:
        m = _ONLY_IF.search(c)
        if m or joins:
            out.append(c)
            joins = m is not None and not _kinds(c)  # "every time I laugh, zoom in"
        else:
            rest.append(c)
    return ", ".join(rest), [", ".join(out)]


def read_changes(text: str) -> tuple[tuple[Change, ...], tuple[str, ...]]:
    """(the changes, what couldn't be read)."""
    found: dict[str, Change] = {}
    text, unread = _conditional(text)
    clauses = [c for c in (x.strip(" ,.;:!?-") for x in _JOIN.split(_bare(_no_why(text)))) if c]
    before: str | None = None
    kind: str | None = None
    for n, c in enumerate(clauses):
        kinds = _kinds(c)
        if not kinds:  # "bigger and yellow captions": what it's about can come after
            ahead = next((k for x in clauses[n + 1 :] for k in _kinds(x)), None)
            kinds = [k for k in (kind or ahead,) if k]
        got = [(k, x) for k, piece in (_each(kinds, c) if _kinds(c) else [(k, c) for k in kinds])
               for x in _sense(k, piece) or (_sense(k, c) if len(kinds) > 1 else [])]  # fmt: skip
        if not _kinds(c) and not re.search(r"\b(?:them|those|these|em)\b", c):
            got = [(k, x) for k, x in got if not x.startswith("add ")]  # "add a lens flare": not more captions
        if not got and before is None and _ONLY_NAMED.fullmatch(c):
            got = [(k, f"add {k}") for k in kinds if k in _HAS_SWITCH]  # "background music in every video"
        if not got and kinds and before and len(c.split()) <= 4 and _kinds(c):  # "quieter music and sounds"
            got = [(k, x) for k in kinds for x in _sense(k, before)]
        for _, x in got:
            found.setdefault(x, Change(x, _amount(c)))
        if got:
            before, kind = c, got[-1][0]
        elif len(c.split()) > 1 or kinds:
            unread.append(c)
    # "add captions and make them yellow" says the same twice only when the second can't be without the first
    return tuple(found.values()), tuple(unread)


def _first_named(text: str, styles: Known) -> str | None:
    """Of two styles in "rename kitchen to Funny short 2", the one said first."""
    at = {slug: norm(text).find(norm(name)) for slug, name in styles}
    return min((s for s, i in at.items() if i >= 0), key=lambda s: at[s], default=None)


def read(text: str, styles: Known) -> Want:
    slug, t = style_in(text, styles)
    do = manages(text, styles)
    if do == "rename":
        return Want("rename", _first_named(text, styles) or slug, name=new_name(text, styles))
    if do == "usual":
        return Want("usual", slug or NONE)
    if do is not None:
        return Want(do, slug)
    changes, unread = read_changes(t)
    return Want("change", slug, changes, unread)


# ------------------------------------------------------------------ the change itself


def _clamp(x: float, lo: float, hi: float, digits: int = 2) -> float:
    return round(min(hi, max(lo, x)), digits)


_TIMES = {"bit": 1.1, "": 1.25, "much": 1.5}
_PUSH = {"bit": 1.25, "": 1.5, "much": 2.0}
_DB = {"bit": 2.0, "": 4.0, "much": 8.0}


def patch(style: Mapping[str, Any], c: Change) -> dict[str, Any]:
    """The change to a style's values. The steps are the ones a change to a finished edit takes (`polish.plan`)."""
    caps, zoom, sfx = style["captions"], style["zoom"], style["sfx"]
    music, media, color, pace = style["music"], style["inserts"], style["color"], style["pacing"]
    up, push, db = _TIMES[c.amount], _PUSH[c.amount], _DB[c.amount]
    what, _, kind = c.label.partition(" ")
    if kind == "captions" and what not in ("no", "add"):
        new: dict[str, Any]
        if what in ("bigger", "smaller"):
            new = {"size_px": int(_clamp(caps["size_px"] * (up if what == "bigger" else 1 / up), 24, 220, 0))}
        elif what in ("uppercase", "lowercase"):
            new = {"uppercase": what == "uppercase"}
        elif what in ("higher", "lower"):
            step = {"bit": 0.05, "": 0.1, "much": 0.2}[c.amount]
            new = {"position_y": _clamp(caps["position_y"] + (step if what == "lower" else -step), 0.08, 0.92)}
        else:
            new = {"fill": COLORS[what]}
        return {"captions": {**new, **({} if caps["enabled"] else {"enabled": True})}}
    if what in ("no", "add"):
        part = {"captions": "captions", "zooms": "zoom", "sounds": "sfx", "pictures": "inserts", "music": "music"}[kind]
        return switch(part, what == "add", style)
    on = {"enabled": True}
    if kind == "zoom":  # how close it goes
        k = push if what == "more" else 1 / push
        new = {key: _clamp(1 + (zoom[key] - 1) * k, 1.03, 2.0) for key in ("scale", "punch_scale")}
        return {"zoom": {**new, **(on if what == "more" and not zoom["enabled"] else {})}}
    if c.label in ("more zooms", "fewer zooms"):
        k = push if what == "more" else 1 / push
        new = {
            "max_per_min": _clamp(zoom["max_per_min"] * k, 0.5, 30),
            "min_gap_s": _clamp(zoom["min_gap_s"] / k, 1, 60),
        }
        return {"zoom": {**new, **(on if what == "more" and not zoom["enabled"] else {})}}
    if c.label == "smooth zooms":
        slow = {} if zoom["in_s"] and zoom["out_s"] else {"in_s": 0.15, "out_s": 0.25}
        return {"zoom": {"style": "smooth", **slow}}
    if c.label == "snappy zooms":
        return {"zoom": {"style": "punch"}}
    if kind == "sounds":
        return {"sfx": {"gain_db": _clamp(sfx["gain_db"] + (db if what == "louder" else -db), -40, 0, 1)}}
    if kind == "music":
        louder = what == "louder"
        return {"music": {"gain_db": _clamp(music["gain_db"] + (db if louder else -db), -50, 0, 1),
                          **(on if louder and not music["enabled"] else {})}}  # fmt: skip
    if kind == "pictures":
        if not media["enabled"] or not media["per_min"]:
            return switch("inserts", True, style) if what == "more" else {}
        return {"inserts": {"per_min": _clamp(media["per_min"] * (push if what == "more" else 1 / push), 0.2, 20)}}
    if kind == "pauses":
        k = push if what == "longer" else 1 / push
        return {"pacing": {"max_dead_air_s": _clamp(pace["max_dead_air_s"] * k, 0.2, 5)}}
    if c.label in ("more color", "less color"):
        step = {"bit": 0.08, "": 0.15, "much": 0.3}[c.amount]
        return {"color": {"saturation": _clamp(color["saturation"] + (step if what == "more" else -step), 0, 2)}}
    return {"color": {"saturation": 0.0 if c.label == "black and white" else 1.0}}


def differs(style: Mapping[str, Any], change: Mapping[str, Any]) -> bool:
    """Whether a change would change anything: captions can already be off, or as big as they go."""
    return any(
        differs(style[k], v) if isinstance(v, Mapping) else style.get(k) != v  # pyright: ignore[reportUnknownArgumentType]
        for k, v in change.items()
    )


def says(c: Change) -> str:
    """The change inside a sentence: "bigger captions", "zooms that go in closer"."""
    return {
        "add captions": "captions on", "add zooms": "zooms on", "add sounds": "sound effects on",
        "add pictures": "pictures on", "add music": "music on", "no sounds": "no sound effects",
        "more zoom": "zooms that go in closer", "less zoom": "gentler zooms", "more zooms": "zooms more often",
        "fewer zooms": "zooms less often", "louder sounds": "louder sound effects",
        "quieter sounds": "quieter sound effects", "uppercase captions": "captions in capitals",
        "lowercase captions": "captions without all the capitals", "higher captions": "captions higher up",
        "lower captions": "captions lower down", "more color": "stronger color", "less color": "softer color",
    }.get(c.label, c.label)  # fmt: skip
