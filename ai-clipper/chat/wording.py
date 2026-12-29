"""Everyday words for a change → the words the change grammar knows: "chunkier subs" → "bigger captions".

Only wording. What can be changed, and by how much, stays in `polish/`. `tests/test_chat_split.py` holds this to the
change grammar's own cases: none of them may read differently after this.
"""

# ruff: noqa: E501  (one pattern per line reads better than wrapped ones)
from __future__ import annotations

import re

from polish.grammar import _target as noun_of  # pyright: ignore[reportPrivateUsage]
from polish.grammar import parse

_CAPS = r"(?:captions?|subtitles?|subs|text|font)"
_LOUD = r"(?:music|voice|sfx|sounds?|audio)"
_OFF = r"(?:ditch|scrap|bin|lose|yank|nuke|axe|chuck|toss|strip|drop|cut|remove|delete|kill)"
_THING = r"(?:captions?|subtitles?|zooms?|music|sounds?|sfx|memes?|pictures?|inserts?|photos?|overlays?)"

_NOUNS: tuple[tuple[str, str], ...] = (
    (r"\b(?:the |my |those |these )?(?:on-?screen |auto |opening |intro |outro )*(?:words|captiosn|captoins|captons|subtiles|subtitels|lyrics|lettering|letters|writing|subtitle text|caption (?:text|overlay)|(?:word|text) captions)\b(?! (?:i|you|he|she|they) )(?<!between words)(?<!few words)", "the captions"),
    (r"\b(?:auto|on-?screen) (?=captions?|text)", ""),
    (r"\b(?:punch|push|pushes|pushing|creep|zoom)(?:es|ing)?[- ]?in(?:to (?:my|the) face)?\bs?\b(?=.*\b(?:go|off|out|less|too|slow|sudden|disappear|softer|back|gone|shallower|gentler|smoother|longer|shorter)\b)", "zoom"),
    (r"\b(?:gimme|give me|add|want|need|do) an? (?:\w+ )?(?:punch|push)[- ]in\b", "add a zoom"),
    (r"\b(?:punch|push)[- ]ins\b", "zooms"),
    (r"\b(?:little |slow |tiny )*(?:camera|cam) (?:push|creep|move|movement|punch|zoom|slide|pan)(?:[- ]?in)?\b|\bpush in(?:to)? (?:on )?my face\b|\bpush into my face\b", "zoom"),
    (r"\b(?:backing track|backing music|background music|(?:the |that |my )?(?:bg |background )?tune|(?:music|piano|synth|backing) bed|(?<!in )(?:the )?bed(?= (?:up|down|louder|quieter|out)\b)|the track|soundtrack|instrumental|the beat|the bgm)\b", "the music"),
    (r"\b(?:my |the )?(?:mic|microphone|yell(?:ing)?|scream(?:ing)?|shout(?:ing)?|talking|commentary|narration|dialog|vocals|speaking)\b(?! (?:peaks|drop))", "my voice"),
    (r"\b(?:end |tiny |little |lil |dry |crunchy |cartoon |squeaky toy |airhorn |outro |victory |alert |lobby |crowd |camera |notification )*(?:sound ?effects?|sfx|fx|sounds?|sting|stinger|squeak|chime|jingle|(?:door)?bell|beep|ping|buzzer|boing|bonk|thud|thunk|clank|bass hit|gunshot|cheer|applause|clap|gasp|trumpet|horn|siren|shutter|cha ching|ka-?ching|(?<=the )click|(?<=that )click|(?<=dry )click|(?<=that )pop|(?<=cartoon )pop)\b(?: (?:sound|effect|fx)\b)?", "sound"),
    (r"\b(?:reaction |scoreboard |insert )?(?:screenshot|jpe?g|png|pic|still|graphic)\b(?! footage)", "picture"),
    (r"\b(?:leave|keep) (?:the |my )?(?:cam(?:era)?|shot|frame) (?:wide|still|as is)\b", "no zoom"),
    (r"\bhow (?:far|close) (?:it|we|you|that) (?:go(?:es)?|push(?:es)?|zooms?|gets?)(?: in)?\b", "the zoom"),
    (r"\b(the|that|this) inserts?\b", r"\1 picture"),
)  # fmt: skip

_DOES: tuple[tuple[str, str], ...] = (
    # asks put another way round
    (r"\b(?:shorten|trim down) (?=(?:the |that )?(?:zoom|picture)\b)", "shorter "),
    (r"\b(?:lift|raise|move|bring|nudge|push|put|slide) (?=(?:(?:the|my|those|these) )?captions?\b(?! (?:down|lower)))(?!.*\b(?:in|down|lower|size|bigger|smaller|to) )", "higher "),
    (r"\b(captions?)\b(.*?)\b(?:come|move|go|bring|slide) down\b", r"\1\2lower"),
    (r"\bupper third\b", "higher"),
    (r"\blower third\b", "lower"),
    (r"\b(?:yeet|clear|wipe|chop) (?=(?:the |that |those )?" + _THING + r"\b)", "remove "),
    (r"\b(?:another|extra|one more|more|half a|a) (?:\w+ )?sec(?:ond)?s? (?:of footage )?before\b.*", "start earlier"),
    (r"\b(?:footage|clip|video|it|this)\b.*\brun (?:a (?:bit|little) |\w+ )?longer\b.*", "end later"),
    (r"^(?:an?|some) (.+?) would (?:sell|be|help|go|work|slap|hit|fit)\b.*", r"add a \1"),
    (r"\buse (.+?) (?:for|as) the picture\b", r"swap the picture for \1"),
    (r"\b(?:drop|pop|throw|stick|slap) in (?=(?:an?|some)\b)", "add "),
    (r"\bput (?=(?:em|them|it|(?:the |my )?captions?)\b)", "make "),
    (r"\b(?:do|get|pop in|grab|want|have|use|throw|stick|chuck|slap|put|gimme|give me)(?: in)? (?=(?:an?|some) (?:\w+ ){0,2}(?:picture|sound|zoom)\b)", "add "),
    (rf"\btake (?=(?:\w+ ){{0,4}}{_THING}(?: \w+)? (?:off|out)\b)", "remove "),
    (r"\ba bunch\b", "a lot"),
    # size and place of captions
    (r"\b(?:go )?up a font size\b|\bbigger font\b", "bigger captions"),
    (r"\b(?:chunkier|beefier|fatter|(?:some )?more size|sized? up|scale up|too (?:small|tiny)|(?:is|are|so|really) tiny)\b", "bigger"),
    (r"\b(?:shrink|size (?:it|them|em) down|sized? down|scale down|too (?:big|huge|large)|(?:is|are|so|way) hu+ge|half my screen)\b", "smaller"),
    (r"\b(?:all caps|all in capital letters|(?:in )?capital letters|in capitals|in caps|in uppercase|yell in)\b", "uppercase"),
    (r"\b(?:above it|up top|(?:up )?in(?:to)? the top(?: third)?|top third|further up|more up)\b", "higher"),
    (r"\b(?:closer to the bottom|down closer|sit lower|further down|lower down)\b", "lower"),
    # color
    (r"\bdrain (?:all|every bit of|all of) (?:the )?colou?rs?(?: out)?\b", "black and white"),
    (r"\b(?:monochrome|gr[ae]yscale|black (?:and|&|n) white)\b", "black and white"),
    (r"\b(?:less intense|drain (?:all )?(?:the )?colou?rs?(?: out)?|(?:a )?(?:little |bit )*less saturat\w+|saturation (?:way |right )?down|(?:pull|take|dial|bring|drop|lower|turn) (?:back |down )?(?:the |some |a bit of )?(?:colou?r )?saturation(?: (?:out|down|back))?|tone(?: down)? the colou?rs?)\b", "desaturate"),
    (r"\b(?:more saturation|give (?:it|the \w+) (?:some |more )?saturation|(?:some|more) saturation|washed (?:\w+ )?out)\b", "saturate"),
    (r"\b(?:lime|bright green)\b", "green"),
    (r"\b(?:lilac|violet|lavender)\b", "purple"),
    (r"\b(?:boost|bump|up|raise|crank) (?:the )?(?:picture |colou?r )?saturation\b", "saturate"),
    (r"\b(?:original|normal|regular|real) colou?rs?(?: back)?\b|\bshouldn'?t be (?:gr[ae]yscale|black and white)\b", "back to color"),
    # sound
    (r"\b(?:barely (?:there|audible)|basically whispering|so+ low|too low|actually audible|buried(?: in the mix)?|turn me up)\b", "too quiet"),
    (r"\b(?:way up front|stepping on(?!.*\b(?:later|earlier|sooner)\b)|blowing my ears(?: out)?|eating my \w+|peaks?(?: all the way)?|drown\w* (?:me |my \w+ )?out|too much in the mix|(?:a (?:little|bit) )?less loud|turn me down|tuck|drowning (?:me|my \w+|everything) out|take the edge off|lower (?=(?:my |the )?(?:voice|music|sound)))\b", "quieter"),
    (r"\b(?:all the way to zero|to zero|to nothing|completely silent)\b", "mute"),
    (r"\b(voice|music|sound)\b (?:needs|wants|could use|up) (?:another |a )?(?:couple |few |\d+ ?)(?:of )?dbs?\b", r"\1 louder"),
    (rf"\b(?:bump|crank|nudge|push|raise|lift)(?=(?: \w+){{0,3}} {_LOUD}\b)", "louder"),
    (rf"\b(?<={_LOUD[3:8]} )(?:a )?(?:little |small )?bump\b", "louder"),
    (r"\b(?:bump (?:it|that|them)?(?: up)?|a (?:little |small )?bump|turn(?:ed)? up|a notch up)\b", "louder"),
    (r"\b(?:knock|bring|dial|pull|drop|come|take)s? (?:it |that |the volume |them )?(?:back |way )?down\b(?! (?:\d+ )?(?:captions|the captions))", "quieter"),
    (r"\bdrop the volume(?: of)?\b", "quieter"),
    # zoom
    (r"\b(?:ease into|ease in|ramp in gently|ramp in|glide(?: in)?|drift in|ease)\b(?! (?:back|off))", "smooth"),
    (r"\b(?:snap in|snaps?|sudden|punch in hard)\b", "snap"),
    (r"\b(?:back (?:it )?off|ease back(?: on)?|dial back|too tight|shallower|cutting off (?:half )?my \w+|cutting off)\b", "less"),
    (r"\b(?:punch|push|go|get|zoom) in (?:even |a bit |much )?(?:closer|tighter)(?: on my face)?\b", "more zoom"),
    (r"\b(?:go in tighter|even closer|in closer|tighter in|closer on my face)\b", "more"),
    (r"\bholds? ((?:the |that )?zoom )?(?:for )?(?:like |about )?(?:a (?:bit|little) )?less\b", r"\1shorter"),
    (r"\bholds?(?: the zoom)? (?:for )?(?:like |about |maybe )?((?:\w+ ){1,4})(?:more|longer)\b", r"longer \1"),
    # when
    (r"\b(?:bring|move|slide|slip|nudge) ((?:the |that )?(?:sound|zoom|picture)) (?:forward|up)\b", r"\1 earlier"),
    (r"\b(?:a (?:hair|beat|touch|bit) sooner|kick in sooner|come in sooner|come in earlier)\b", "earlier"),
    (r"\b(?:a (?:hair|beat|touch|bit) later|land later|come in later)\b", "later"),
    # taking out
    (r"\b(?:can|could|should|needs? to|has to|gotta) (?:just )?(?:go|disappear|vanish|be gone|come off|leave)\b(?! \w)", "remove"),
    (rf"\b{_OFF} (?=(?:\w+ ){{0,4}}{_THING}\b(?!.*\b(?:down|volume)\b))", "remove "),
    (rf"\b{_OFF} (?:that |the |this )?(?:bit|part|section|footage|stretch|chunk|everything|all)\b.*", "cut the footage"),
    (r"\b(?:cut|trim|take|tighten)(?: out| up)? (?:the |those |these |all the |any )?(?:\w+ )?(?:gaps?|spots|breath gaps?|breaths?|space)\b.*", "cut the pauses"),
    (r"\b(?:so )?much space between my sentences\b", "cut the pauses"),
    # pictures
    (r"\b(?:edges? .* missing|(?:ears?|head|edges?|sides?|top|bottom) (?:are|is|getting) cut off|fit the (?:whole|entire) .*|(?:the )?(?:whole|full) (?:thing|picture|image|screen\w*)|inside the screen|cutting the sides off|in (?:the )?frame|can'?t see the (?:bottom|top|side)\w*(?: \w+)?)\b", "show the whole picture"),
    (r"\bin place of (?:the )?picture\b", "swap the picture"),
    # captions again
    (r"\b(?:re-?transcribe|run (?:them|it|those) again|redo|got .* wrong)\b", "redo"),
)  # fmt: skip


# A reason after the ask: "a little lower so my facecam isn't covered".
_WHY = re.compile(
    r"\b(?:so (?:that )?(?:my|i|you|we|it|the|people|ppl|chat)|because|cuz|cause|i need|it ruins|it feels|it looks)\b.*$"
)


def without_reason(clause: str) -> str:
    return _WHY.sub("", clause).strip() or clause


def named(clause: str) -> str | None:
    """What the clause is about, by any of its names: "the lettering" → captions."""
    t = clause
    for rx, word in _NOUNS:
        t = re.sub(rx, word, t)
    return noun_of(t)


def in_plain_words(clause: str) -> str:
    t = without_reason(clause)
    for rx, word in (*_NOUNS, *_DOES):
        t = re.sub(rx, word, t)
    return _tidy(t)


def plainly(clause: str) -> str:
    """The clause in the grammar's words, when those can be read; else as it was said."""
    t = in_plain_words(clause)
    was, now = parse(clause), parse(t)
    if now is None or was and [(i.action, i.target) for i in was] == [(i.action, i.target) for i in now]:
        return clause
    return t


def _tidy(t: str) -> str:
    return re.sub(r"\b(the|my|a) (?:the|my) ", r"\1 ", re.sub(r"\s+", " ", t)).strip()
