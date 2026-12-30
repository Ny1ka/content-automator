"""One message and what's on screen → exactly one intent (docs/CHAT_UI_SPEC.md §5). Rules only, no AI.

`route()` returns a confident answer, or an unsure one with its best guess. The service then spends the one
allowed model call (`chat/intent.py`), and asks when that doesn't settle it. The order of the checks is the
design: what the editor just asked or showed is tried first, because the same words mean different things there
("the second one" after clips, after a plan, or while working).
"""

# ruff: noqa: E501  (one pattern per line reads better than wrapped ones)
from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from functools import cache
from typing import Any, Literal, get_args

from .refer import NTH, ONE_OF, match_option, moment, norm, one_of, one_slip, picks, yes_no
from .wording import named

Intent = Literal[
    "edit", "clips", "build", "change", "pick_other", "undo", "ask_stream", "ask_edit", "style", "open", "status",
    "help", "other", "answer", "read", "stop", "apply", "discard", "notes",
]  # fmt: skip
INTENTS: tuple[Intent, ...] = get_args(Intent)
# A wrong guess at one of these costs minutes of work, so an unsure one always asks.
# What can be said about one of several videos made together ("make the second one shorter").
ABOUT_ONE: frozenset[str] = frozenset({"change", "ask_edit", "open", "undo"})
LONG: frozenset[str] = frozenset({"edit", "clips", "build", "pick_other", "style", "read"})


@dataclass(frozen=True)
class Context:
    """What the message can refer to."""

    edit_open: bool = False
    has_range: bool = False
    plan_open: bool = False
    fill_open: bool = False  # the editor just asked something with no choices, like what a picture should show
    clips: int = 0  # clip cards on show
    made: int = 0  # videos that were made together, when there are several
    listed: int = 0  # moments in the last answer, in order
    options: Sequence[str] = ()  # the editor just asked, and these were the choices
    aside: bool = False  # nobody has to answer what it asked: other requests go first
    styles: Sequence[tuple[str, str]] = ()  # (slug, name) of the saved styles
    style_changed: bool = False  # the last thing the editor said was that a style is different now
    offered: bool = False  # the last answer ended with an offer ("Want a short of one of them?")
    working: bool = False
    changing: bool = False  # what's being made is a change to the open edit
    footage_added: bool = False
    refs_added: bool = False


@dataclass(frozen=True)
class Route:
    intent: Intent
    source: str = "rule"  # answer | rule | parser | model
    sure: bool = True
    args: dict[str, Any] = field(default_factory=lambda: dict[str, Any]())


# ------------------------------------------------------------------ words

_WORDS = (
    "captions caption subtitles zooms zoom music pauses louder quieter bigger smaller shorter longer remove cancel "
    "stream streams stream's highlights moments moment resolve timeline davinci finder folder undo revert version "
    "discard changes apply style short shorts video footage clips yesterday tonight monday tuesday wednesday thursday "
    "friday saturday sunday working finished ready funniest"
).split()


# Real words one slip away from one of those: they mean themselves.
_REAL = frozenset(
    (
        "biggest cancels cation caution chance chances chancel changer changers changed charge charges chips claps clops cuts "
        "discard discards discord fender finder finders finisher folded footages funder highlight later lauder linger loader "
        "lodger logger longed lounger louden lower mesic panses parses passes pause paused quieted quieter quit reads reader "
        "reedy remote removed remover removes resole resolved resolver resolves reverb reverts revere scream screams shirt shirts "
        "shoot shooter shoots shore shorted shorten shorts shot shots shout shouts smell smelled snort sorted sorter sorts sport "
        "sports stale steam steams steal stole stole streak streaks stream styles stylish subtitle sunday thundery videos warming "
        "wording worming version versions weekend words world"
    ).split()
)


@cache
def _fix(word: str) -> str:
    """One slip in the words this app turns on: "captons", "cancle". Short and real words are left alone."""
    if len(word) < 5 or word in _WORDS or _plural(word) in _WORDS or word in _REAL:
        return word
    return next((w for w in _WORDS if w[0] == word[0] and one_slip(word, w)), word)


def _plural(w: str) -> str:
    return w[:-1] if w.endswith("s") else w + "s"


def clean(text: str) -> str:
    return re.sub(r"[a-z']+", lambda m: _fix(m.group(0)), norm(text))


_LOOK = re.compile(
    r"\b(captions?|subtitles?|subs|text(?! (?:to|my|me|him|her|them)\b)|font|zooms?|zoomed|punch[- ]?ins?|punchier|music|song|bgm|sfx|sound ?effects?|"
    r"sounds?|memes?|images?|pictures?|photos?|inserts?|gifs?|stickers?|b-?roll|black and white|b ?& ?w|bw|saturat\w*|colou?rs?|"
    r"voice|mic|audio|pauses?|silences?|dead air|volume|face ?cam|webcam|transitions?|fades?|(?:hard|jump) cuts?|freeze frame|slow ?mo\w*|"
    r"hook|intro|outro|pacing|crop|framing|overlay|scoreboard)\b"
)
_CHANGE = re.compile(
    r"\b(shorter|longer|tighter|tighten|trim|shorten|faster|slower|snappier|louder|quieter|bigger|smaller|crank|bump|"
    r"duck|mute|remove|delete|drop|ditch|kill|lose|cut out|get rid of|swap|replace|add|less|more|fewer|redo|fix|"
    r"take (?:that|this|it|them) out|leave .{1,30} out|"
    r"start (?:it )?(?:earlier|later|sooner)|end (?:it )?(?:earlier|later|sooner))\b"
)
# A wish or a complaint about how it plays: "that intro drags", "can't hear myself".
_GRIPE = re.compile(
    r"\b(drags?|dragging|boring|too (?:\w+ )?(?:long|short|slow|fast|loud|quiet|big|small|much|many|busy|dark|bright|early|late)|"
    r"(?:can'?t|cannot|hard to|barely) (?:hear|see|read|tell)|way too|not enough|over(?:kill| ?the top)|distracting|annoying|"
    r"(?:crazy|so|really|super|way) (?:loud|quiet|fast|slow|big|small)|too hot|feels? (?:off|slow|rushed|flat|long|empty)|out of sync|cuts? off|swiped?|scroll(?:ed)? past|sooner|by the time)\b"
)
_MAKE = r"(?:make|give|create|cut|edit|turn|build|do|get|gimme|want|need|render|clip|chop|put together|whip up|throw together)"
_THING = r"(?:shorts?|tik ?toks?|reels?|clips?|edits?|videos?|montages?|compilations?|long[- ]?form|highlight reel|cut|verticals?)"
_NEW_THING = re.compile(
    rf"\b(?:an?|one|another|(?P<n>\d+|two|three|four|five|a few|a couple(?: of)?)) (?:[\w:'-]+ ){{0,4}}?{_THING}\b"
)
_BARE_THING = re.compile(
    r"^(?:[\w:'-]+ ){0,4}?(?:short|tik ?tok|reel|montage|compilation|long[- ]?form|clip|edit|video)\b"
)
_PART = re.compile(
    r"\b(?:the|that|this|my) (?:[\w'-]+ ){0,3}?(?:part|bit|section|moment|scene|game|match|fight|round|win|loss|raid|"
    r"comeback|clutch|rage|jumpscare|story|segment|run|pb)\b|\b(?:bit|part|moment|time) (?:where|when|that)\b|\bwhere (?:i|we|my|the|he|she|they|chat)\b"
)
_BEST = re.compile(
    r"\b(best|funniest|craziest|wildest|top|greatest|biggest|coolest|scariest|hypest) (?:[\w'-]+ )?(?:clip|moment|part|bit|play|kill|short|one)\b"
)
_MANY = re.compile(
    r"\b(clips|highlights?|moments|options|bits|parts|plays|spots|possibles|picks|previews|short ?list|candidates|contenders|snippets|stretches|bangers|clipp?able|clip-?worthy|worth clipping|reactions)\b"
)
_SOME_CLIPS = re.compile(  # "clips where I talk about Riot"
    r"^(?:(?:the|any|some|all|more|my|best|funniest|good|please|a few|few|of) )*(?:clips|moments) (?:where|when|of|about|with|from|that)\b"
)
_CHOOSE = re.compile(
    r"\b(?:before i (?:decide|pick|choose|post|commit)|worth clipping|anything clipp?able|choose|pick (?:from|one|some|a few|out|between)|(?:so|and|then) i(?: can|'ll)? (?:pick|choose|decide)|browse|audition|short ?list|decide (?:after|later|from there)|"
    r"lay (?:them|em) out|previews?|options|look through|to (?:pick|choose) from|let me (?:see|pick|choose|browse|look))\b"
)
_STREAM = re.compile(
    r"\b(streams?|streamed|co-?stream|vods?|broadcast|subathon|on stream|last night|yesterday|tonight|today|midnight|mondays?|tuesdays?|"
    r"wednesdays?|thursdays?|fridays?|saturdays?|sundays?|weekend|chat|raid(?:ed)?|viewers?|twitch|game|lobby|recordings?|replay|scrims?)\b(?!pad)"
)
_WH = r"(?:what|when|who|whom|whose|where|why|how|which)"
_ASKS = re.compile(
    rf"^(?:(?:and|so|ok|okay|wait|hey|yo|um|btw|please|pls|quick question) )*(?:{_WH}(?:'?(?:s|d|re|ll))?|did|does|do i|do you|do we|is|are|am i|was|were|has|have|had|will|any idea|any chance|"
    rf"tell me|let me know|remind me|fill me in|catch me up|recap)\b"
)
_REQUEST = re.compile(
    rf"\b(?:can|could|would|will|wanna|want to) (?:you|u|we|i)\b|^(?:please |pls )?(?:just )?{_MAKE}\b|\blet'?s\b"
)
_NO_START = re.compile(
    r"^(?:no+|nah|nope|wait|actually|hold up|hang on|sorry|oops|not that|wrong \w+|i mean(?:t)?)\b[ ,.!]*"
)

_STOP = re.compile(
    r"^(?:(?:pls|please|ok|okay|no|nah|wait|actually|hold up|hang on|just)[ ,]+)*"
    r"(?:stop|cancel|abort|halt|quit|kill|end|pause|never ?mind|nvm|forget)(?: (?:it|that|this|everything|now|pls|please|all|"
    r"(?:the |this |that |my )?(?:render(?:ing)?|job|edit(?:ing)?|build|work(?:ing)?|short|video|one)))*\b|"
    r"\b(?:stop|cancel|abort|quit|kill|halt|call off|pull the plug on|scrap) (?:the |this |that |my )?(?:current |whole )?(?:render|job|edit|export|build|work|making|working|doing|it)\w*\b|"
    r"\b(?:no need|don'?t (?:need|bother)|you can stop|don'?t want) (?:you )?(?:to )?(?:finish|keep|make|making|it|this|that|continue|go on)\w*\b|\bcall it off\b|\b(?:pack it in|bail(?: out)?|leave it there|no more of (?:this|that|it))\b|"
    r"\b(?:stop|cancel|end|abort|kill|quit) (?:working on |making |doing )?(?:it|this|that|what'?s (?:running|going)|(?:the|this|that|my) (?:job|render|export|edit|video|short))\b"
)
_UNDO = re.compile(
    r"\bctrl[- +]?z\b|\bgive me v ?\d\b|\bv ?\d again\b|\b(?:cut|version|revision|one) from (?:before|pre|immediately before|earlier|yesterday)\b|\b(?:the|that|a) (?:previous |earlier |last )?revision\b|"
    r"\b(?:undo|revert|rewind|restore|roll ?(?:it |that )?back|take (?:it|that) back|go(?:ing)? back to|back (?:to|a|one) (?:the |my )?(?:v ?\d|version|step|first|"
    r"original|previous|last|old)|put (?:it|that|this) back|(?:previous|last|original|old|earlier|first) (?:cut|version|one|edit) bac?k?|"
    r"(?:v ?\d+|version (?:\d+|one|two|three)|the (?:first|original|previous|old|last) (?:one|version|cut)) was (?:better|good|fine)|"
    r"(?:how|the way) it was|(?:what|the one|the version|the cut|like) (?:i|we) had|(?:version|revision|edit|change)s? ago|"
    r"(?:cut|version|edit|one) (?:from )?before (?:we|i|you|that|the)|take back (?:the|that|my))\b"
)
_APPLY = re.compile(
    r"\b(?:apply|make (?:those|these|the|them)(?: changes?)?|do (?:it|that|them|those|all)|go (?:ahead|for it)|go-ahead|lock (?:\w+ ){0,3}in|"
    r"looks? (?:good|great|right|perfect)|sounds good|ship it|send it|perfect|save (?:it|them|those)|sold|commit|as (?:written|is|planned|shown)|"
    r"make it (?:real|happen|so)|applied|make (?:this|that|the) pass|put (?:that|those|these|it) into|happy with|exactly (?:how|what)|(?:use|keep|take) (?:everything|all|them all)|put (?:those|these|them|that) (?:\w+ )?in|approved?|run it)\b"
)
_APPLY_IT = re.compile(r"\bappl(?:y|ied)\b(?! (?:an?|some|more)\b)")  # "apply a zoom" is a new one
_DISCARD = re.compile(
    r"\b(?:drop|lose|leave|forget|kill|ditch) (?:the |this |that |those |these |my )?(?:\w+ )?(?:tweaks|changes|plan|preview|proposals?|suggestions?)\b|\bleave (?:\w+ ){1,4}alone\b|\b(?:pack it in|rather not)\b|"
    r"\b(?:discard|bin|scrap|scratch|toss|trash|throw (?:it|that|those) (?:away|out)|forget|cancel|never ?mind|nvm|"
    r"(?:don'?t|do not|not) (?:do|make|apply|want|change)|leave (?:it|that|this|the (?:cut|edit|video|whole thing))(?: alone| as| how| the way|$)|"
    r"(?:keep|need|want|prefer|like) (?:it|the|my) ?(?:current |old |original |earlier )?(?:cut|edit|version)?(?: as| how| the way| i already| before| instead|$)|"
    r"skip (?:it|that|this|these|those|them)|pass on|good enough|(?:close|dismiss|hide) (?:this|that|it|the)|(?:nothing|none) (?:on|of|in) (?:that|this|those|these)|second thoughts?)\b"
)
_MARKS = r"(?:notes?|markers?|flags?|annotations?|comments?|feedback|sticky (?:bits|notes?)|to-?dos?)"
_NOTES = re.compile(
    rf"\bnotes?\b(?! (?:that|down)\b)|\breview markers?\b|\b{_MARKS}\b.*\b(?:resolve|davinci|timeline|timecodes?|i (?:left|wrote|put|made)|fix(?:es|ing)?|tweak\w*)\b|"
    rf"\b(?:i|my \w+) (?:left|wrote|put|dropped|pinned|made) (?:\w+ ){{0,3}}{_MARKS}\b|\b(?:resolve|davinci|timeline|tweak\w*|fix(?:es)?|written)\b.*\b{_MARKS}\b|"
    r"\bmarked (?:up|down)\b|\bfixes i (?:wrote|left)\b"
)
_HELP = re.compile(
    r"^(?:help|commands?|capabilit\w+|instructions|\?+)[?.!]*$|\bwhat (?:else )?(?:can|could|do) (?:you|u|this|it|i) (?:even |actually |all )?(?:do|ask|say|type|help|make)\b|"
    r"\bhow (?:do|does|can) (?:i|this|you) (?:use|work|start)\b|\bhow does it work\b|\b(?:examples?|starters?|prompts?)\b.*\b(?:type|ask|say|stuff|panel|try|use|prompts?)\b|"
    r"\b(?:kinds?|sorts?|types?) of (?:[\w-]+ )?(?:things|stuff|requests?|questions?|edits?|messages?)\b.*\b(?:ask|type|say|make|do|take|here|chat|box)\b|"
    r"\b(?:sample|example) (?:things|messages?|requests?)\b|\bthe basics\b|\bwhat (?:works|goes) in\b|\bwhat (?:this|the) (?:thing|app|box|panel) (?:does|do|is for)\b|\bwhat (?:are you|is this)(?: app| thing)?(?: for)?\??$|"
    r"\b(?:supposed to|should i) (?:type|say|ask)\b|\b(?:quick )?(?:tour|tutorial|walk-?through)\b|\bnew (?:here|to this)\b|\bget(?:ting)? started\b|\bwhat you (?:handle|do|can do|offer)\b"
)
_PLACE = r"(?:resolve|davinci|da ?vinci|finder|folder|timeline|project|disk|desktop)"
_OPEN = re.compile(
    rf"\b(?:open|show|pop|send|bring|pull|load|import|export|get|put|see|view|find|save|take|over)\b.*\b{_PLACE}\b|^(?:open|reveal|show|play)(?: (?:it|this|that|me|the (?:video|file|short|edit)))*[.!]*$|"
    r"\bwhere(?:'?s|'?d| is| did| are)\b.*\b(?:file|mp4|mov|video|render|export|saved?|land)\b|\b(?:save|export|download|get|give|send|need|want|have|make|import|open|use|edit|finish|continue)\b.*\b(?:(?:an?|the|as|to) (?:xml|otio|aaf)|(?:in|into|for|to) (?:adobe )?(?:premiere|final cut|avid))\b|\b(?:show|take|give|get) (?:me )?(?:to )?(?:the )?(?:file|mp4)\b|\btimeline file\b|"
    r"\b(?:bring|pull) (?:it|this|the \w+) up\b|^(?:(?:let me|i want to|can i|i wanna) )?(?:play|watch) (?:it|this|the (?:video|short|edit))\b|^(?:\w+ ){0,2}(?:finder|davinci|resolve)(?: \w+)?[.?!]*$|\bfolder where\b"
)
_STATUS = re.compile(
    r"\bhow (?:much |long |mch |far |many min\w* )?(?:longer|left|more|till|until|along)\b|\bhow long(?: now| is this| will|'?s it| to go|\?|$)|\beta\b|"
    r"\bstill (?:working|going|looking|there|running|on it|alive|cutting|cooking|rendering|doing|being made|at it|thinking)\b|^still \w+[?.]*$|"
    r"\b(?:freeze|froze|frozen|stuck|crash(?:ed)?|hung)\b|\b(?:almost|nearly|is it|are you|my \w+|be) (?:almost |nearly )?(?:ready|done|finished|there)\b|"
    r"\bwhat(?:'?s| are| is) (?:you|happening|going on|it|the (?:status|progress))\b.*(?:doing|now|$)|"
    r"\b(?:status|progress|any updates?|you good)\b|\bhow(?:'?s| is) it (?:going|coming)\b|\bwhere (?:are|r) (?:we|you|u) (?:at|up to)\b|\bin (?:line|the queue)\b|"
    r"\bdo i have (?:time|\w+ min)|\b(?:minutes?|time) (?:left|to go)\b"
)
_READ = re.compile(
    r"\b(?:read|scan|index|process|analy[sz]e|go through|prep(?:are)?|transcribe|log|catalog(?:ue)?|check out|look (?:at|through|over)|learn|"
    r"ingest|browsable|go over|take in|into memory|dropping|so (?:\w+ )?i can (?:ask|search)|get familiar|familiari[sz]e|searchable|for later|get (?:it|this|that) ready)\b|^here(?:'s| is| are) (?:the|my|a|last)\b"
)
_STYLE_NOUN = re.compile(r"\b(?:style|look|vibe|preset|feel|aesthetic|cuts? and captions?)\b")
_COPY = re.compile(
    r"\b(?:copy|learn|steal|save|clone|match|mimic|replicate|study|remember|grab|borrow|re-?use|reusable|like (?:this|that|these|them|him|her)|"
    r"the way (?:this|that|these|they)|(?:editing )?recipe around|whatever (?:this|they))\b"
)
_USUAL = re.compile(
    r"\b(?:my |the )?(?:usual|default|normal|main|saved) (?:style|preset|look)\b|\bmy (?:[\w'-]+ ){1,3}style\b|\bmy usual \w+\b|\b(?:change|update|edit|tweak|adjust) (?:that|this|the|my) (?:[\w'-]+ ){0,3}style\b"
)
_LASTING = re.compile(
    r"\b(?:from now on|going forward|in (?:the )?future|for future|always|every time (?:you|i ask)|by default|as my (?:usual|default)|permanently|for good|"
    r"never (?:ever )?(?:use|add|put|include|do|give|show|want|have|need)|(?:don'?t|do not) ever)\b|\bever(?: again)?[.! ]*$"
)
_A_PART = re.compile(
    r"\bwhere (?:i|we|he|she|they|chat|my)\b.*|\b(?:part|bit|moment|time|clip|short|one) (?:when|that)\b.*"
)


def lasts(t: str) -> bool:
    """Meant for every edit from here on. "The part where I always lose" isn't."""
    return bool(_LASTING.search(_A_PART.sub("", t)))


_OFF_TOPIC = re.compile(
    r"^(?:(?:can|could|will|would) (?:you|u) |please |pls )?(?:write|draft|order|book|translate|convert|code|remind me to|solve|google|call|email|"
    r"search (?:the )?(?:web|internet)|explain|recommend|buy|reset|install|send (?:an )?(?:email|text))\b|"
    r"\bremind me to\b|\b(?:taxable|taxes|weather|homework|workout|haircut|landlord|discord (?:bot|server)|essay)\b"
)
_EDIT_REF = re.compile(
    r"\b(?:it|this|that|cut|version|edit|short|video|end up|ended up|the one|here|clip|these|captions?|zooms?|music|selection|dimensions?|resolution|aspect|size|format)\b|\b\d{1,2}:\d\d\b"
)
_ALTERNATE = re.compile(
    r"\b(?:the )?(?:other|second|third|2nd|3rd|next|different|middle|earlier|later) (?:one|moment|part|bit|clip|take|choice|pick|suggestion|option)\b|"
    r"\bother (?:moment|one)s?\b|\bthe one (?:at|from|around|where|with|an?)\b|\d:\d\d one\b|\bnot this (?:one|part|moment)\b|\brunner-?up\b|\balternat\w+\b|"
    r"\boption (?:[a-d]|\d|one|two|three)\b|\b(?:your|the) (?:last|other|second|first) (?:suggestion|pick|choice)\b|\byou (?:found|showed|suggested|offered|mentioned)\b|"
    r"\b(?:on|from|in) your (?:list|suggestions?|picks|options)\b|\byour back-?up\b|\b(?:switch|swap|change) (?:it |this )?(?:to|for|with) the [\w' -]+ (?:moment|part|bit|clip|scene)\b|\breplace the (?:footage|clip|moment)\b|\bsecond take\b"
)
_CLIP_REF = re.compile(
    r"\b(?:ones?|these|those|them|it|picked|checked|selected|ticked|starred|chose|opener|closer|cards?|(?:on|from) (?:your|the) list|the rest|both|apiece|each)\b"
)
_NTH_OTHER = re.compile(
    rf"\b(?:{'|'.join(NTH)}|last) (?:[\w'-]+ )?(?:game|match|round|fight|map|set|half|hour|minute|part|bit|section|scene|win|loss|"
    r"raid|comeback|clutch|rage|jumpscare|story|segment|run|pb|time|stream|vod)s?\b"
)
_A_CARD = re.compile(r"\b(?:ones?|clips?|cards?|these|those|ticked|picked|checked|selected|starred)\b")
_FROM_A_DAY = re.compile(
    r"\b(?:last night|yesterday|today|tonight|(?:mon|tues|wednes|thurs|fri|satur|sun)day|(?:my|the) (?:last|latest|newest) (?:stream|vod))\b"
)
_SHIP = re.compile(
    rf"\b(?:{_MAKE}|ship|export|use|send|go with|take|go out|post|file apiece|as (?:actual |real )?(?:videos|files|shorts))\b"
)


# "now a square one", "make it vertical": the open edit's own moment again in another shape.
_SHAPE = re.compile(
    r"^(?:(?:ok|okay|cool|nice|great|and|now|also|then|pls|please|can (?:you|we|i)|could (?:you|we)|do|make|get|give me|gimme|i need|i want|turn|"
    r"the|it|this|that|one|a|an|same|clip|thing|moment|into|in|as|but|for|have|version|of|me|too|with|short|edit|video|tiktok|youtube|insta\w*|"
    r"square|vertical|widescreen|landscape|horizontal|portrait|long-?form|9 ?[:x] ?16|1 ?[:x] ?1|16 ?[:x] ?9)[ ,.?!]*)+$"
)
_SHAPE_WORD = re.compile(
    r"\b(?:square|vertical|widescreen|landscape|horizontal|portrait|long-?form|9 ?[:x] ?16|1 ?[:x] ?1|16 ?[:x] ?9)\b"
)


def asks(t: str) -> bool:
    """A question, not a request put as one ("can you make a short of that?")."""
    if _ASKS.search(t):
        return True
    return t.endswith("?") and not _REQUEST.search(t)


def wants_new(t: str) -> bool:
    """Asks for something to be made: a thing to make, a part to cut, or a best moment."""
    if re.search(rf"\b{_MAKE}\b", t) and (_NEW_THING.search(t) or _BEST.search(t)):
        return True
    return bool(_NEW_THING.search(t) or _BEST.search(t) or _PART.search(t))


def looks_like_change(t: str) -> bool:
    """Something the change grammar reads, or that names a thing to change and how."""
    if _reads(t):
        return True
    return bool(_LOOK.search(t)) or (bool(_CHANGE.search(t)) and not _NEW_THING.search(t))


def _reads(t: str) -> bool:
    from polish.grammar import parse

    from .refer import without_span

    return parse(without_span(t)) is not None


_NEW_LENGTH = re.compile(
    r"^(?:(?:can|could) (?:i|you|we) (?:have|get|do|make)(?: me)? |(?:i )?(?:want|need) |give me |make (?:it|this) |please |pls |just )*(?:a |an |it )?"
    r"(?:(?:vertical|square|wide|horizontal)(?: and|,)? )?(?:about |around |like |under )?\d{1,3}[- ]?(?:s|secs?|seconds?|mins?|minutes?)(?: (?:long|version|one|cut|edit|short|max))*"
    r"(?:(?: and|,)? (?:vertical|square|wide|horizontal))?(?: (?:please|pls|plz|plese|thanks|instead))*[.! ]*$"
)


def _length_only(t: str) -> bool:
    """ "make it 30 seconds", "30 seconds please": the same edit at another length."""
    return bool(_NEW_LENGTH.match(t)) or bool(
        re.search(
            r"\b(?:make|cut|trim|get|keep) (?:it|this|that)(?: down)?(?: to| about| around| under)* ?(?:\d|a min|half a min|one min)",
            t,
        )
    )


_LONGEST_EDIT_S = 600.0  # a later time is one in the stream
_PLAIN_QUESTION = re.compile(
    r"^(?:so |and |ok |wait )*(?:what|how|why|when|where|who|which|did|does|do|is|are|was|were)\b"
)


def _says_a_change(t: str) -> bool:
    """It names a time in the edit and something to change there: "make the zoom kick in sooner at 0:16". Whatever else
    its words look like ("make the…" is close to "make them"), that's what it is."""
    from polish.grammar import parse

    from .split import says_when, split

    if _PLAIN_QUESTION.match(t) or _NEW_THING.search(t):
        return False
    return says_when(t, _LONGEST_EDIT_S) and any(
        a.span is not None and parse(a.text) is not None for a in split(t, _LONGEST_EDIT_S)
    )


_PUT_IN = re.compile(r"\b(?:add|put|insert|use|throw|drop|stick|overlay|show|slap|place)\b")


def _essential(t: str) -> bool:
    """One of the edits people ask for most: "cut out all the ums", "keep only the part where I win"."""
    from polish.essentials import read

    if any(rx.search(t) for rx in (_NEW_THING, _BEST, _FROM_A_DAY, _OFF_TOPIC, _ALTERNATE)):
        return False
    got = read(t, named)
    return bool(got.kept) or any(e.kind != "add" for e in got.asks)


def _likely_a_change(t: str, sure: float) -> bool:
    from .guess import NOTHING, guesses

    best = guesses(t)[0]
    return best.label != NOTHING and best.p >= sure


def route(text: str, ctx: Context) -> Route:
    t = clean(text)
    if ctx.made > 1 and one_of(t, ctx.made) is not None:  # "make the second one shorter": of the videos just made
        r = _route(re.sub(ONE_OF, "it", t), replace(ctx, clips=0, listed=0))
        if r is not None and r.sure and r.intent in ABOUT_ONE:
            return r
    r = _route(t, ctx) or _guess(t, ctx)
    only_how = _NEW_LENGTH.match(t) or len(t.split()) <= 5 and re.search(r"\b(?:wide|vertical|square)\b", t)
    if not r.sure and r.intent == "edit" and ctx.footage_added and only_how:  # "wide please", next to a video
        return replace(r, sure=True)
    return r


def _route(t: str, ctx: Context) -> Route | None:  # noqa: C901, PLR0911, PLR0912
    if not re.search(r"[a-z0-9]", t):
        if ctx.has_range:
            return Route("change")
        if ctx.footage_added:
            return Route("read")
        if ctx.refs_added:
            return Route("style", args={"learn": True})
        return Route("help") if "?" in t else None

    n_words = len(t.split())
    if ctx.edit_open and n_words <= 12 and _SHAPE_WORD.search(t) and _SHAPE.search(t) and not asks(t):
        return Route("edit", args={"same": True})
    question = asks(t)
    makes_new = wants_new(t)

    # 1. answering what the editor just asked
    if ctx.style_changed and n_words <= 8 and _UNDO.search(t) and not re.search(r"\b(?:edit|version|v\d)\b", t):
        return Route("style", args={"undo": True})
    if ctx.aside:
        if (r := _aside(t, ctx, n_words, question)) is not None:
            return r
        ctx = replace(ctx, options=(), fill_open=False)
    if ctx.options:
        if (i := match_option(t, ctx.options)) is not None and n_words <= 12:
            return Route("answer", "answer", args={"option": i})
        loose = re.match(
            r"(?:it'?s|its|it was|the|that|both|either|neither|none|not|no|nah|yea|yeah|yes|sure|\w+ (?:pls|please))\b",
            t,
        )
        off = _STOP.search(t) or _HELP.search(t) or _OFF_TOPIC.search(t) or _NEW_THING.search(t)
        if n_words <= 6 and not question and not off or re.search(r"\bof the (?:options|two|choices)\b", t):
            return Route("answer", "answer", args={"option": None})
        if (
            n_words <= 12
            and not question
            and (loose or picks(t, 9) is not None or re.search(r"\b(?:middle|other) one\b", t))
        ):
            return Route("answer", "answer", args={"option": None})
    if ctx.fill_open and n_words <= 8 and not question and not (_STOP.search(t) or _HELP.search(t)):
        return Route("answer", "answer", args={"option": None})
    if ctx.working and (r := _while_working(t, ctx)) is not None:
        return r
    if _about_styles(t, ctx):
        return Route("style", args={"learn": False})
    if ctx.edit_open and not ctx.has_range and not (ctx.plan_open and _APPLY_IT.search(t)) and _says_a_change(t):
        if ctx.footage_added and not _PUT_IN.search(t):  # "cut from 0:04 to 0:08", with a clip: in that one
            return Route("edit")
        return Route("change", args={"replan": True} if ctx.plan_open else {})
    about_plan = ctx.plan_open and _DISCARD.search(t)  # "toss these tweaks" isn't a cut
    if not question and not about_plan and (ctx.edit_open or ctx.footage_added) and _essential(t):
        if ctx.footage_added:  # a clip or a video came with it: that's what it's about
            return Route("edit")
        return Route("change", args={"replan": True} if ctx.plan_open else {})
    if ctx.plan_open and (r := _on_plan(t)) is not None:
        return r
    if ctx.offered and not ctx.footage_added:
        at, yes = picks(t, ctx.listed), yes_no(t)
        said = n_words <= 6 or re.match(r"(?:y\w*|sure|n|no\w*|nah)\b", t)
        if yes is not None and said or at and n_words <= 9:
            return Route("answer", "answer", args={"yes": yes is not False, "picks": at})

    if _HELP.search(t):
        return Route("help")
    if _OFF_TOPIC.search(t) and not (_STREAM.search(t) or ctx.edit_open and _LOOK.search(t)):
        return Route("other")

    # 2. the clips on show
    if ctx.clips:
        if re.fullmatch(
            r"(?:show |see |any |me |give me |gimme )*(?:some |a few |the )?(?:more|others?|next(?: ones?)?)(?: (?:clips|options|ones|moments))?(?: please| pls)?[?.!]*",
            t,
        ):
            return Route("clips", args={"more": True})
        # "the first game from yesterday" isn't the first card
        chosen = None if _NTH_OTHER.search(t) else picks(t, ctx.clips)
        refers = _CLIP_REF.search(re.sub(r"\bit\b", "", t) if ctx.edit_open else t)  # "it" is the edit, then
        if _FROM_A_DAY.search(t) and not _A_CARD.search(t):
            chosen = refers = None
        if (not question or _REQUEST.search(t)) and (
            _SHIP.search(t)
            and (chosen or refers)
            or chosen
            and n_words <= 6
            or re.search(r"\b(?:ticked|selected|picked|checked|starred|whole row|all of them)\b", t)
            or re.fullmatch(
                r"(?:render|build|make|ship|go|export)(?: (?:it|them|these|those|all|both))?[.! ]*(?:please|pls)?", t
            )
        ):
            return Route("build", args={"picks": chosen})

    # 3. the open edit: going back, notes, another moment, opening it
    if ctx.edit_open:
        if _NOTES.search(t) and not (question and not re.search(r"\b(?:can|could) (?:you|we)\b", t)):
            return Route("notes")
        if _UNDO.search(t):
            return Route("undo")
        named = picks(t, 9) is not None and n_words <= 5
        swaps = re.search(r"\breplace\b", t)
        if (_ALTERNATE.search(t) or named) and not _LOOK.search(t) and (not question or swaps):
            return Route("pick_other")
        if _OPEN.search(t) and not (makes_new and not re.search(r"\b(?:file|folder|resolve|davinci|timeline)\b", t)):
            return Route("open")
    elif _OPEN.search(t) and not (makes_new or question and _STREAM.search(t) or ctx.footage_added):
        return Route("open")

    # 4. styles that last, or one to learn
    if (r := _style(t, ctx, question)) is not None:
        return r

    # a part of the edit is picked: words about it are what to change there
    if ctx.has_range and not question and not (makes_new or _MANY.search(t) or _STREAM.search(t)):
        return Route("change")

    # 5. moments to choose from
    if (
        _CHOOSE.search(t)
        and (_MANY.search(t) or _STREAM.search(t) or re.search(r"\b(?:more|some|few|handful|anything)\b", t))
        and not _LOOK.search(t)
    ):
        return Route("clips")

    # 6. questions
    if question:
        return _question(t, ctx)
    if re.search(r"\bfind (?:me )?(?:where|when) i\b", t):
        return Route("ask_stream")
    if ctx.edit_open and (r := _on_edit(t)) is not None:
        return r

    # 7. clips without a number are for choosing; a number of them is finished work
    m = _NEW_THING.search(t)
    if not m and _SOME_CLIPS.search(t):
        return Route("clips")
    looking = re.search(r"\b(?:show|see|find|pull (?:up|out)|list|any|what are|throw me)\b", t)
    if _MANY.search(t) and not (m and not looking) and (looking or not _PART.search(re.sub(r"\bparts?\b", "", t))):
        return Route("clips")

    # 8. only reading
    if (
        _READ.search(t)
        and not _NEW_THING.search(t)
        and (_STREAM.search(t) or ctx.footage_added or re.search(r"\b(?:video|footage|recording|this|it)\b", t))
    ):
        return Route("read")

    # 9. a new edit: something to make, and of what
    make = re.search(rf"\b{_MAKE}\b", t)
    if m or _BARE_THING.search(t) or make and (_PART.search(t) or _BEST.search(t) or _STREAM.search(t)):
        return Route("edit")
    if _BEST.search(t) or _PART.search(t) and n_words <= 8:
        return Route("edit")
    if not ctx.edit_open and _guidance(t) or ctx.footage_added and make:
        return Route("edit")
    return None


def _guidance(t: str) -> bool:
    """Only words about how it should look ("big captions, no music"): guidance for a new edit."""
    return bool(_LOOK.search(t)) and not asks(t)


def _while_working(t: str, ctx: Context) -> Route | None:
    if _STOP.search(t) and not (_LOOK.search(t) and not re.search(r"\b(?:job|running|render|export|working)\b", t)):
        return Route("stop")
    if _STATUS.search(t):
        return Route("status")
    if (
        asks(t)
        and not _HELP.search(t)
        and re.search(r"\b(?:you|it|the (?:video|short|edit|render)|my (?:video|short|edit)|this)\b", t)
    ):
        if not re.search(
            r"\breason i\b|\b(?:i|we|chat) (?:gave|say|said|did|talk\w*|play\w*|get|got|lose|lost|win|won|die|died)\b",
            t,
        ) and not _REQUEST.search(t):
            return Route("status")
    m = None if ctx.changing else _NO_START.search(t)
    if m and not asks(t[m.end() :]) and len(t[m.end() :].split()) >= 2:
        return Route("edit", args={"correction": True})
    return None


def _on_plan(t: str) -> Route | None:
    # "no zoom at 0:06" isn't a no
    change = _LOOK.search(t) and (_CHANGE.search(t) or re.match(r"(?:and |also )?no \w+", t) and _reads(t))
    drops = re.search(r"\b(?:tweaks|changes|plan|preview|proposals?)\b", t)
    if _DISCARD.search(t) and (not change or drops) and not re.search(r"\bjust\b", t):
        return Route("discard", "answer")
    if change and not re.search(r"\bappl(?:y|ied)\b", t):
        return Route("change", args={"replan": True})
    yes = yes_no(t)
    if yes is None and len(t.split()) > 3 and not _APPLY_IT.search(t) and _likely_a_change(t, 0.5):
        return Route("change", args={"replan": True})
    if yes is False and len(t.split()) <= 8:
        return Route("discard", "answer")
    if (yes or _APPLY.search(t)) and not asks(t) and not _NEW_THING.search(t):
        return Route("apply", "answer")
    return None


_VERB_FIRST = re.compile(r"(?:show|open|read|list|write|give|put|add|leave)\b")  # "notes app screenshot" is a picture
_OWN_ASK = frozenset({"style", "pick_other", "clips", "build", "read", "ask_edit", "ask_stream"})


def _aside(t: str, ctx: Context, n_words: int, question: bool) -> Route | None:
    """An answer to something nobody has to answer. Anything that reads as a request of its own isn't one."""
    if ctx.options:
        if (i := match_option(t, ctx.options)) is not None and n_words <= 6 and not looks_like_change(t):
            return Route("answer", "answer", args={"option": i})
        return None
    if question or n_words > 10 or _STOP.search(t) or _HELP.search(t) or _UNDO.search(t) or _OPEN.search(t):
        return None
    if re.match(rf"(?:make|remove|delete|cut|move|turn|trim|find|when|what|where|why|how|{_MAKE})\b", t) or lasts(t):
        return None
    if _LOOK.search(re.sub(r"\b(?:memes?|images?|pictures?|photos?|gifs?|stickers?|inserts?|overlays?)\b", "", t)):
        return None  # "bigger captions" isn't a picture of something
    r = _route(t, replace(ctx, aside=False, options=(), fill_open=False))
    if (
        r is not None and r.sure and (r.intent in _OWN_ASK or r.intent == "notes" and _VERB_FIRST.match(t))
    ):  # "show my styles", "use the second one"
        return None
    return Route("answer", "answer", args={"option": None})


def _about_styles(t: str, ctx: Context) -> bool:
    """A style as a whole ("delete kitchen", "what styles do I have"), or a lasting change to what's in one."""
    from .style_words import manages, read_changes, style_in

    if ctx.refs_added or ctx.footage_added or ctx.has_range or wants_new(t) and not lasts(t):
        return False
    if ctx.edit_open and asks(t) and re.search(r"\b(?:this|it|you use|did you)\b", t) and not _USUAL.search(t):
        return False  # "which style is this?" is about the edit
    if manages(t, ctx.styles) is not None:
        return True
    named = style_in(t, ctx.styles)[0] is not None and re.search(r"\b(?:style|preset|look)\b", t)
    every = lasts(t) or _USUAL.search(t)
    return bool((named or every) and not says_a_time(t) and read_changes(t)[0])


def says_a_time(t: str) -> bool:
    from .split import says_when

    return says_when(t, _LONGEST_EDIT_S)


def _style(t: str, ctx: Context, question: bool) -> Route | None:
    usual, lasting = _USUAL.search(t), lasts(t)
    if question and not _REQUEST.search(t):
        return None
    thing = _NEW_THING.search(t)
    if (
        (usual or lasting)
        and not (thing and not lasting)
        and (_LOOK.search(t) or _CHANGE.search(t) or re.search(r"\b(?:make|set|use|change)\b", t))
    ):
        return Route("style", args={"learn": False})
    if ctx.refs_added and (_STYLE_NOUN.search(t) or _COPY.search(t)):
        making = re.search(rf"\b{_MAKE}\b", t) and (
            thing or _BEST.search(t) or _STREAM.search(t) or re.search(r"\bwhere i\b", t)
        )
        if not making and not (thing and not _COPY.search(t)):
            return Route("style", args={"learn": True})
    return None


_HAPPENED = re.compile(
    r"\b(?:happen(?:ed|s)?|did (?:i|we|chat|he|she|they|any\w+)|was (?:i|chat|the)|were we|i (?:first |last )?(?:say|said|told|mention|talk|play|start|get|got|die|win|"
    r"lose|raid)\w*|talk(?:ed|ing)? about|said|mention(?:ed)?|saying|what (?:is|was|happens) at|kicked off|reason i|fill me in|catch me up|recap)\b"
)
_ON_STREAM = re.compile(
    r"\b(?:on stream|(?:co-?)?streams?|(?:full )?vods?|markers|last night|yesterday|subathon|midnight|(?:mon|tues|wednes|thurs|fri|satur|sun)day)\b"
)


def _question(t: str, ctx: Context) -> Route | None:
    asks_for = _REQUEST.search(t) or re.search(rf"\band (?:can|could) (?:you|u) {_MAKE}\b", t)
    if asks_for and re.search(rf"\b{_MAKE}\b", t) and wants_new(t):
        return Route("edit")
    past = _HAPPENED.search(t)
    of_this = re.search(r"\b(?:this|that) (?:stretch|clip|cut|moment|part|bit|edit|short|one)\b", t)
    if ctx.edit_open and re.search(
        r"\bwhat (?:did|have|has|all) (?:you |u |we |been )?(?:chang|do|done|edit)\w*|\bwhat(?:'?s| is| was) (?:different|changed|new)\b",
        t,
    ):
        return Route("ask_edit")
    if ctx.edit_open and (of_this or not _ON_STREAM.search(t)):
        if _EDIT_REF.search(t) or re.search(
            r"\b(?:why|how long|how many|which|style|9 ?[x:] ?16|vertical|square|original)\b", t
        ):
            return Route("ask_edit")
    if (
        re.search(r"\b(?:best|funniest|good|any) (?:[\w'-]+ )?(?:clips|moments|highlights|parts|bits)\b", t)
        and not past
    ):
        return Route("clips")
    if _ON_STREAM.search(t) or past or _STREAM.search(t):
        return Route("ask_stream")
    return None


def _on_edit(t: str) -> Route | None:
    look, part = _LOOK.search(t), _PART.search(t)
    if re.search(r"\b(?:now|also|next) (?:do|make|cut|edit)\b", t) and (part or _NEW_THING.search(t)):
        return Route("edit")
    if re.search(r"\banother (?:one|short|clip|edit|video)\b", t):
        return Route("edit", args={"another": True})
    if re.search(r"\b(?:find|tell me|what|when)\b.*\b(?:time|when|where)\b.*\bi\b", t) and _ON_STREAM.search(t):
        return Route("ask_stream")
    if not look and moment(t) and re.search(r"\b(?:use|swap|switch|try|go with|take)\b", t):
        return Route("pick_other")
    if _length_only(t):
        return Route("change", args={"length": True})
    if part and not look and re.search(rf"\b{_MAKE}\b", t) and not _CHANGE.search(t):
        return Route("edit")
    if (
        _NEW_THING.search(t)
        and not re.search(r"\b(?:it|this|that)\b", t)
        and re.search(rf"\b{_MAKE}\b", t)
        and not look
    ):
        return Route("edit")
    if _MANY.search(t) and re.search(r"\b(?:show|find|see|other|any|more|look through)\b", t) and not look:
        return Route("clips")
    if looks_like_change(t) or _GRIPE.search(t):  # only makes a plan, and the plan says what it understood
        return Route("change", "parser")
    return None


def _guess(t: str, ctx: Context) -> Route:
    """No rule was sure. The guess only orders the choices when the editor asks."""
    if ctx.edit_open and not _PLAIN_QUESTION.match(t) and (_likely_a_change(t, 0.3) or not asks(t) and named(t)):
        return Route("change", "parser")  # it only makes a plan, or says what it didn't get
    if asks(t):
        return Route("ask_edit" if ctx.edit_open else "ask_stream" if _STREAM.search(t) else "other", sure=False)
    if ctx.edit_open:
        return Route("change", sure=False)
    if ctx.working:
        return Route("status", sure=False)
    return Route("edit", sure=False)
