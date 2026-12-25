"""The middle layer between words and ops: what the user wants, on what, where.

The phrase grammar parses requests into intents with no AI. When it can't, one model call fills in one
intent with guided generation, so it can only pick from these enums and the range's item ids. Code
(`polish.plan`) turns intents into ops, so the model never writes an op itself.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Action = Literal[
    "remove",
    "cut",
    "cut_pauses",
    "extend_start",
    "extend_end",
    "bigger",
    "smaller",
    "more",
    "less",
    "color",
    "uppercase",
    "lowercase",
    "higher",
    "lower",
    "add",
    "swap",
    "bw",
    "restore_color",
    "saturate",
    "desaturate",
    "louder",
    "quieter",
    "mute",
    "regenerate",
    "earlier",
    "later",
    "longer",
    "shorter",
    "punch",
    "smooth",
    "fit_whole",
    "ask",
    "none",
]
ACTIONS: tuple[str, ...] = Action.__args__  # pyright: ignore[reportAttributeAccessIssue]

Target = Literal["zoom", "captions", "media", "sfx", "music", "voice", "footage", "picture", "any"]
TARGETS: tuple[str, ...] = Target.__args__  # pyright: ignore[reportAttributeAccessIssue]

KIND_OF: dict[str, str] = {"zoom": "zoom", "captions": "caption", "media": "media", "sfx": "sfx", "music": "music"}


class Intent(BaseModel):
    model_config = ConfigDict(extra="forbid")

    action: Action
    target: Target = "any"
    item: str = Field(default="", max_length=24)  # one id from the range, when the request names one
    word: str = Field(default="", max_length=40)  # where: a word said in the range
    value: str = Field(default="", max_length=60)  # colour, size, scale, seconds, a sound's name, search words
    question: str = Field(default="", max_length=160)  # action "ask": one clarifying question
    many: bool = False  # the request is plural ("all the pauses", "the zooms")
