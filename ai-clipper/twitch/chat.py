"""Chat replay → per-second signals: message rate and emote/reaction categories."""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

# Token → reaction category. Lowercased; matched on whole tokens (emote names and common chat words).
CATEGORIES: dict[str, tuple[str, ...]] = {
    "laugh": (
        "lul", "lol", "lmao", "lmfao", "kekw", "kek", "omegalul", "icant", "xd", "lulw", "pepelaugh",
        "😂", "🤣", "💀", "dead", "haha", "hahaha", "jajaja", "kekl", "lolol",
    ),
    "hype": (
        "pog", "pogchamp", "poggers", "pogu", "pogg", "hype", "letsgo", "w", "ww", "www", "ez", "goat", "🔥", "clip",
    ),
    "shock": ("monkas", "d:", "wutface", "omg", "wtf", "holy", "nahh", "nah", "😳", "😱", "what", "huh", "bruh"),
    "sad": ("sadge", "pepehands", "biblethump", "rip", "f", "😢", "😭"),
    "love": ("<3", "peepohappy", "hearts", "❤️", "wholesome", "aww", "cute"),
}  # fmt: skip
_TOKEN = {tok: cat for cat, toks in CATEGORIES.items() for tok in toks}
_SPLIT = re.compile(r"[\s,.!?]+")


@dataclass(frozen=True)
class ChatMessage:
    t: float  # seconds from the VOD start
    user: str
    text: str
    emotes: tuple[str, ...] = ()


def categorize(msg: ChatMessage) -> set[str]:
    cats: set[str] = set()
    for tok in (*_SPLIT.split(msg.text.lower()), *(e.lower() for e in msg.emotes)):
        if tok in _TOKEN:
            cats.add(_TOKEN[tok])
    return cats


class ChatUnreadable(ValueError):
    """The saved chat isn't one, or part of it is missing."""


def is_chat(path: Path) -> bool:
    """Whether a file looks like a whole saved chat, from its start and its end: it can be a hundred MB."""
    try:
        if not path.is_file():  # a pipe would never answer
            return False
        with path.open("rb") as f:
            head = f.read(20_000).decode(errors="replace").lstrip()
            f.seek(max(0, path.stat().st_size - 20_000))
            tail = f.read().decode(errors="replace").rstrip()
    except OSError:
        return False
    if head.startswith("{") and '"comments"' in head:
        return tail.endswith("}")
    try:
        first: Any = json.loads(head.splitlines()[0])
        json.loads(tail.splitlines()[-1])
    except (IndexError, ValueError):
        return False
    return isinstance(first, dict) and any(k in first for k in ("t", "offset", "content_offset_seconds"))


def read_chat(path: Path) -> list[ChatMessage]:
    """`parse_chat`, with one kind of error for whatever is wrong with the file."""
    if not path.is_file():
        raise ChatUnreadable(f"no chat file at {path}")
    try:
        return parse_chat(path)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as err:
        raise ChatUnreadable(f"{type(err).__name__}: {err}") from err


def parse_chat(path: Path) -> list[ChatMessage]:
    """TwitchDownloader chat JSON (`comments[]`) or JSONL lines of {t|offset, user, text}."""
    raw = path.read_text(errors="replace")
    stripped = raw.lstrip()
    out: list[ChatMessage] = []
    if stripped.startswith("{") and '"comments"' in raw[:20000]:
        data: dict[str, Any] = json.loads(raw)
        for c in data.get("comments") or []:
            msg: dict[str, Any] = c.get("message") or {}
            body = str(msg.get("body") or "")
            emotes = tuple(
                str(f.get("text"))
                for f in msg.get("fragments") or []
                if isinstance(f, dict) and f.get("emoticon")  # pyright: ignore[reportUnknownMemberType]
            )
            user = str((c.get("commenter") or {}).get("display_name") or "")
            out.append(ChatMessage(float(c["content_offset_seconds"]), user, body, emotes))
    else:
        for line in raw.splitlines():
            line = line.strip()
            if not line:
                continue
            d: dict[str, Any] = json.loads(line)
            t = d.get("t", d.get("offset", d.get("content_offset_seconds")))
            if t is None:
                raise ValueError(f"chat line without a time: {line[:80]}")
            out.append(
                ChatMessage(
                    float(t),
                    str(d.get("user", "")),
                    str(d.get("text", d.get("body", ""))),
                    tuple(d.get("emotes") or ()),
                )
            )
    out.sort(key=lambda m: m.t)
    return out


def chat_signals(
    messages: list[ChatMessage], duration: float, *, sample_per_window: int = 3, window_s: float = 10.0
) -> dict[str, Any]:
    """Per-second counts (rate + one series per category) and a few sample messages per window."""
    n = max(1, math.ceil(duration))
    rate = [0] * n
    cats: dict[str, list[int]] = {c: [0] * n for c in CATEGORIES}
    samples: dict[int, list[str]] = {}
    users: set[str] = set()
    for m in messages:
        i = int(m.t)
        if not 0 <= i < n:
            continue
        rate[i] += 1
        users.add(m.user)
        for c in categorize(m):
            cats[c][i] += 1
        w = int(m.t // window_s)
        bucket = samples.setdefault(w, [])
        if len(bucket) < sample_per_window and len(m.text) > 1:
            bucket.append(m.text[:80])
    top = Counter(e.lower() for m in messages for e in m.emotes).most_common(20)
    return {
        "hz": 1,
        "messages": len(messages),
        "chatters": len(users),
        "rate": rate,
        "categories": cats,
        "samples": {str(k): v for k, v in sorted(samples.items())},
        "sample_window_s": window_s,
        "top_emotes": top,
    }
