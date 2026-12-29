"""The one model call that may route a message (spec §5, step 4). It picks one intent from a fixed list with
guided generation and nothing else: it never writes the reply, a time or a file name."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from pydantic import BaseModel

from ai.router import Budget
from ai.task import Task

from .route import LONG, Context, Intent, Route


class Picked(BaseModel):
    intent: str = "unsure"


# What each choice means, in the prompt. Only the ones possible in this chat are offered.
MEANS: dict[str, str] = {
    "edit": "make a new video from a stream",
    "clips": "show a list of good moments to choose from",
    "build": "make the clips on show into videos",
    "change": "change the open edit: its captions, zooms, music, sound, length or cuts",
    "pick_other": "use a different moment for the open edit",
    "undo": "take back a change, or go back to an earlier version",
    "ask_stream": "a question about what happened or was said on a stream",
    "ask_edit": "a question about the open edit",
    "style": "learn, copy or change how edits look from now on",
    "open": "open the edit in Resolve, or show its file",
    "status": "ask how the work is going",
    "help": "ask what this app can do",
    "other": "nothing to do with streams or video edits",
    "answer": "answers the question the editor just asked",
    "stop": "stop the work that is running",
    "apply": "yes, make the planned changes",
    "discard": "no, drop the planned changes",
    "read": "only read a stream so it is ready for later",
    "notes": "work through the notes they left on markers in Resolve",
    "unsure": "it could be two of these",
}


def choices(ctx: Context) -> list[Intent]:
    out: list[Intent] = ["edit", "clips", "ask_stream", "style", "read", "help", "other"]
    if ctx.edit_open:
        out.extend(("change", "pick_other", "undo", "ask_edit", "open", "notes"))
    if ctx.plan_open:
        out.extend(("apply", "discard"))
    if ctx.clips:
        out.extend(("build",))
    if ctx.options or ctx.offered:
        out.extend(("answer",))
    if ctx.working:
        out.extend(("status", "stop"))
    return out


def on_screen(ctx: Context) -> str:
    said: list[str] = []
    if ctx.plan_open:
        said.append("planned changes are waiting for a yes or no")
    if ctx.options:
        said.append(f"the editor asked them to choose: {', '.join(ctx.options)}")
    if ctx.clips:
        said.append(f"{ctx.clips} clips to choose from")
    if ctx.offered:
        said.append("the editor listed moments and offered to make a short of one")
    if ctx.edit_open:
        said.append("a finished edit")
    if ctx.working:
        said.append("an edit is being made right now")
    if ctx.footage_added:
        said.append("they attached a video")
    if ctx.refs_added:
        said.append("they attached a video whose style they like")
    return "; ".join(said) or "nothing yet"


CHAT_INTENT: Task[Picked] = Task(
    name="chat_intent",
    prompt="chat_intent_v2",  # v1: one trial on the dev2 cases (33 of 70 unsure messages right)
    output=Picked,
    fallback=lambda inputs: Picked(),
    tiers=("tier1", "tier2", "tier3"),
    max_input_tokens=1200,
    max_output_tokens=24,
    dynamic_enums={"intent": "intents"},
)


def settle(text: str, ctx: Context, guess: Route, router: Any) -> Route:
    """`guess`, made sure by one model call when it can be. Still unsure: the editor asks."""
    if router is None:
        return guess
    can: list[str] = [*choices(ctx), "unsure"]
    inputs: Mapping[str, Any] = {
        "intents": can,
        "choices": "\n".join(f"- {x}: {MEANS[x]}" for x in can),
        "screen": on_screen(ctx),
        "message": text[:500],
    }
    try:
        got = router.run(CHAT_INTENT, inputs, budget=Budget(max_calls=1))
    except Exception:  # noqa: BLE001 - a broken model must not break the chat: ask instead
        return guess
    picked = str(got.value.intent)
    if got.is_fallback or picked == "unsure" or picked not in can:
        return guess
    route = Route(picked, "model", True, guess.args if picked == guess.intent else {})  # type: ignore[arg-type]
    if picked in LONG and picked != guess.intent:
        return Route(route.intent, "model", False)  # the rules lean elsewhere: ask before minutes of work
    return route
