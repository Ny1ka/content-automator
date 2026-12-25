"""Cue phrases streamers say around clip-worthy moments (used by Find and the emphasis passes)."""

from __future__ import annotations

import re
from collections.abc import Sequence

CUE_PHRASES: dict[str, float] = {
    "no way": 2.0,
    "oh my god": 2.0,
    "oh my gosh": 1.5,
    "what the": 1.5,
    "are you serious": 1.5,
    "let's go": 1.5,
    "lets go": 1.5,
    "bro": 0.5,
    "dude": 0.5,
    "yo": 0.5,
    "wait": 0.7,
    "insane": 1.0,
    "crazy": 1.0,
    "lmao": 1.0,
    "lol": 0.7,
    "haha": 1.0,
    "hahaha": 1.5,
    "clip that": 3.0,
    "clip it": 3.0,
    "that's a clip": 3.0,
    "chat": 0.3,
}


def norm(text: str) -> str:
    return re.sub(r"[^a-z0-9' ]+", " ", text.lower()).strip()


def match_cues(texts: Sequence[str]) -> list[tuple[int, str, float]]:
    """(index of the first word, phrase, weight) for every cue phrase starting at a word."""
    normed = [norm(t) for t in texts]
    hits: list[tuple[int, str, float]] = []
    for i in range(len(normed)):
        window = " ".join(normed[i : i + 4])
        for phrase, wt in CUE_PHRASES.items():
            if window == phrase or window.startswith(phrase + " "):
                hits.append((i, phrase, wt))
    return hits
