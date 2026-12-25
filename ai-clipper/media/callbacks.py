"""Callbacks: inserts taken from the VOD itself (external-media plan §3.1, M5.4).

Two kinds, both owned by the streamer, so there's no licence to check and nothing to download:

- **Chat card:** the line reads out or answers a chat message. The message is found in the chat export
  (`chat_messages.jsonl`, kept by the twitch index stage) from the 25 s before the line, and drawn
  as a card (`media.generate.chat_card`).
- **Instant replay:** the line reacts (a scream, gasp, laugh or cheer) to something that just happened
  on screen. The 2–3 s before the reaction sound play again over the gameplay.

Each comes with a confidence, against the callback bar (`media.finder.BAR`). Below it, the line gets no
callback; a callback is never essential, so it's dropped (plan §3.1: "skip the insert").
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

from index.view import IndexView

# Judgement, checked on synthetic chat in tests/test_callbacks.py; calibrate at CHECKPOINT 5 on a real
# chat export.
CHAT_BACK_S = 25.0  # how far back a line can answer a message
CHAT_NAME_READ = 0.9  # says the chatter's name and words from the message
CHAT_READ = 0.75  # reads most of the message out (2+ of its words, 60%+ of them)
CHAT_NAME_ASKED = 0.65  # says the chatter's name, and the message is a question or the line mentions chat
CHAT_NAME_ONLY = 0.55  # says the name, nothing else: under the bar (the message could be anything)
CHAT_REF_BONUS = 0.1  # "chat", "someone said", "who said"
MIN_USER_CHARS = 4

REPLAY_BEFORE_S = 0.3  # the replay ends this long before the reaction sound
REPLAY_BASE = 0.6  # a reaction sound alone
REPLAY_POINTING = 0.15  # "did you see that", "what was that", "look at"
REPLAY_SHOT = 0.1  # the picture changed just before the reaction (a shot boundary in the replay)
REPLAY_KINDS = ("scream", "gasp", "cheer", "laugh")

CHAT_REF = re.compile(
    r"\b(chat|in the chat|someone (said|says|asked|asks)|who said|somebody said|y'?all said|you guys)\b", re.I
)
REPLAY_REF = re.compile(
    r"\b(did you see (that|this)|what was that|look at (that|this)|watch (this|that)|no way|how did (that|he|she|"
    r"they)|bro what|what the)\b",
    re.I,
)
_URL = re.compile(r"https?://|www\.|\.(com|net|org|gg|tv|ly)\b", re.I)
_STOP = frozenset(
    "the and but for you your are was were what that this with have has had not just like its it's i'm "
    "they them she him her his our out get got can cant can't dont don't did does too very really".split()
)


@dataclass
class ChatCallback:
    t: float
    user: str
    text: str
    confidence: float
    why: str


@dataclass
class ReplayCallback:
    src_start: float  # VOD seconds
    src_end: float
    sound: str
    confidence: float
    why: str


def _letters(s: str) -> str:
    return re.sub(r"[^a-z]", "", s.lower())


def content_words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9']+", s.lower()) if len(w) >= 3 and w not in _STOP}


def _user_said(user: str, line: str) -> bool:
    """The streamer said the chatter's name: the whole handle, or its first part ("ninja" for ninja_fan_99)."""
    whole = _letters(user)
    said = _letters(line)
    if len(whole) >= MIN_USER_CHARS and whole in said:
        return True
    parts = [_letters(p) for p in re.split(r"[_\d]+|(?<=[a-z])(?=[A-Z])", user)]
    head = next((p for p in parts if p), "")
    return len(head) >= 5 and re.search(rf"\b{re.escape(head)}\b", line.lower()) is not None


def chat_callback(view: IndexView, line: str, t0: float, t1: float) -> ChatCallback | None:
    """The chat message a line (spoken from VOD second t0 to t1) reads out or answers, if any."""
    msgs = [m for m in view.chat_messages if t0 - CHAT_BACK_S <= float(m["t"]) <= t1 + 0.5]
    if not msgs:
        return None
    said = content_words(line)
    ref = CHAT_REF.search(line) is not None
    best: ChatCallback | None = None
    for m in msgs:
        text, user = str(m.get("text", "")).strip(), str(m.get("user", ""))
        if len(text) < 3 or _URL.search(text):
            continue  # nothing worth a card, and never a link
        words = content_words(text)
        shared = words & said
        named = bool(user) and _user_said(user, line)
        read = len(shared) >= 2 and len(shared) >= 0.6 * max(1, len(words))
        if named and shared:
            conf, why = CHAT_NAME_READ, f"says {user}'s name and “{' '.join(sorted(shared))}”"
        elif read:
            conf, why = CHAT_READ, f"reads out {len(shared)} of the message's {len(words)} words"
        elif named and (text.rstrip().endswith("?") or ref):
            conf, why = CHAT_NAME_ASKED, f"answers {user}" + (" (a question)" if text.endswith("?") else "")
        elif named:
            conf, why = CHAT_NAME_ONLY, f"says {user}'s name"
        else:
            continue
        if ref:
            conf, why = min(0.95, conf + CHAT_REF_BONUS), why + ", mentions chat"
        # the latest message wins a tie: it's the one being answered
        if best is None or conf > best.confidence or (conf == best.confidence and float(m["t"]) > best.t):
            best = ChatCallback(float(m["t"]), user, text, round(conf, 3), why)
    return best


def replay_callback(
    view: IndexView, line: str, t1: float, seconds: float, *, sounds: list[dict[str, Any]] | None = None
) -> ReplayCallback | None:
    """An instant replay of what the reaction at the end of a line (VOD second t1) was to."""
    evs = sounds if sounds is not None else view.sound_events
    near = [e for e in evs if e.get("type") in REPLAY_KINDS and t1 - 1.5 <= float(e["start"]) <= t1 + 1.0]
    if not near:
        return None
    ev = max(near, key=lambda e: float(e.get("confidence", e.get("score", 0.5))))
    te = float(ev["start"])
    end = te - REPLAY_BEFORE_S
    start = end - seconds
    if start < 0:
        return None
    conf, why = REPLAY_BASE, [f"a {ev['type']} at {te:.1f}s"]
    if REPLAY_REF.search(line):
        conf += REPLAY_POINTING
        why.append("the line asks to look again")
    if any(start < s < end for s, _ in view.shots[1:]) if _has_shots(view) else False:
        conf += REPLAY_SHOT
        why.append("the picture changes in it")
    return ReplayCallback(round(start, 3), round(end, 3), str(ev["type"]), round(min(0.9, conf), 3), ", ".join(why))


def _has_shots(view: IndexView) -> bool:
    return view.has("shots.json")
