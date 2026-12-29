"""Request → outcome: the phrase grammar first (0 AI calls), else one guided model call (§5 budget: ≤ 1).

The model fills one `Intent` with guided generation; `item` can only be an id from the range. Code turns
the intent into ops (`polish.plan.build`), so a model answer can't reach outside the range or invent an op.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ai.router import Budget
from ai.task import Task

from .context import RangeContext, label
from .grammar import parse
from .intent import Intent
from .ops import PolishEnv
from .plan import Ask, Outcome, Say, build

MAX_CALLS = 1  # §5: at most one model call per polish request (guided generation, so no repair round)
MAX_WORDS = 120  # transcript words sent to the model; the range context must fit the small window


def _fallback(inputs: Mapping[str, Any]) -> Intent:  # noqa: ARG001
    return Intent(action="none")


def _check(out: Intent, inputs: Mapping[str, Any]) -> list[str]:
    errs: list[str] = []
    if out.item and out.item not in inputs["item_ids"]:
        errs.append(f"item must be one of {inputs['item_ids']}")
    if out.action == "ask" and not out.question:
        errs.append("an ask needs a question")
    return errs


POLISH_INTENT: Task[Intent] = Task(
    name="polish_intent",
    prompt="polish_intent_v2",  # v1: eval/results/m67_polish.json (first run)
    output=Intent,
    fallback=_fallback,
    tiers=("tier1", "tier2", "tier3"),
    max_input_tokens=1500,
    max_output_tokens=120,
    check=_check,
    dynamic_enums={"item": "item_ids"},
)


# What each action can act on. A model answer outside this (a colour on a sound) is a guess: ask instead.
FITS: dict[str, set[str]] = {
    "remove": {"zoom", "captions", "media", "sfx", "music", "footage", "voice"},
    "cut": {"footage", "any"},
    "cut_pauses": {"footage", "any", "voice"},
    "extend_start": {"footage", "any"},
    "extend_end": {"footage", "any"},
    "more": {"zoom", "any"},
    "less": {"zoom", "any"},
    "punch": {"zoom", "any"},
    "smooth": {"zoom", "any"},
    "bigger": {"captions", "zoom", "any"},
    "smaller": {"captions", "zoom", "any"},
    "color": {"captions", "any"},
    "uppercase": {"captions", "any"},
    "lowercase": {"captions", "any"},
    "higher": {"captions", "any"},
    "lower": {"captions", "any"},
    "add": {"zoom", "sfx", "media"},
    "swap": {"media", "any", "picture"},
    "bw": {"picture", "any", "footage"},
    "restore_color": {"picture", "any", "footage"},
    "saturate": {"picture", "any", "footage"},
    "desaturate": {"picture", "any", "footage"},
    "louder": {"voice", "music", "sfx", "any"},
    "quieter": {"voice", "music", "sfx", "any"},
    "mute": {"voice", "music", "sfx", "any"},
    "regenerate": {"zoom", "captions", "sfx", "media"},
    "earlier": {"zoom", "sfx", "media"},
    "later": {"zoom", "sfx", "media"},
    "longer": {"zoom", "media"},
    "shorter": {"zoom", "media"},
    "fit_whole": {"media", "any", "picture"},
}
ASK_FALLBACK = "I'm not sure what to change here. Could you say it another way, like “no zoom here” or “music quieter”?"


def plausible(intent: Intent) -> bool:
    return intent.action in ("ask", "none") or intent.target in FITS.get(intent.action, set())


def model_inputs(request: str, ctx: RangeContext) -> dict[str, Any]:
    items = ctx.items()
    words = " ".join(w.text for w in ctx.words_in()[:MAX_WORDS]) or "(no words)"
    return {
        "request": request.strip()[:300],
        "items": "\n".join(f"{i.id}: {i.kind} {label(i)}" for i in items) or "(nothing but footage)",
        "words": words,
        "item_ids": ["", *[i.id for i in items]],
    }


def settle(intent: Intent, answers: Mapping[str, str]) -> Intent:
    """Fill in what a question was asked about ("Bigger captions or a bigger zoom?"). What was said stays."""
    out: dict[str, str] = {}
    if (t := answers.get("target")) and intent.target == "any":
        out["target"] = t
    if (v := answers.get("value")) and intent.action == "add" and not intent.value:
        out["value"] = v
    if (i := answers.get("item")) and intent.action == "swap" and not intent.item:
        out["item"] = i
    return Intent.model_validate({**intent.model_dump(), **out}) if out else intent


def interpret(
    request: str,
    ctx: RangeContext,
    env: PolishEnv | None = None,
    router: Any = None,
    *,
    version: int | None = None,
    answers: Mapping[str, str] | None = None,
) -> Outcome:
    intents = parse(request)
    if intents is not None:
        return build([settle(i, answers or {}) for i in intents], ctx, env, source="rule", version=version)
    if router is None:
        return Say(
            "I couldn't match that to an edit, and no on-device model is set up for the rest. "
            "Try “no zoom here”, “captions bigger”, “cut the pause” or “music quieter”."
        )
    res = router.run(POLISH_INTENT, model_inputs(request, ctx), budget=Budget(max_calls=MAX_CALLS))
    if res.is_fallback:
        return Say(
            "I couldn't turn that into an edit. Try “no zoom here”, “captions bigger” or “cut the pause”.",
            source="tier0",
        )
    return from_model(settle(res.value, answers or {}), ctx, env, res.tier, version=version)


def from_model(
    intent: Intent, ctx: RangeContext, env: PolishEnv | None, tier: str, *, version: int | None = None
) -> Outcome:
    """A model intent → outcome. A guess that doesn't fit, or fails, becomes a question: a wrong plan
    costs the user more than a question does."""
    if not plausible(intent):
        return Ask(intent.question if intent.action == "ask" and intent.question else ASK_FALLBACK, source=tier)
    out = build([intent], ctx, env, source=tier, version=version)
    if isinstance(out, Say):
        return Ask(ASK_FALLBACK, source=tier)
    return out
