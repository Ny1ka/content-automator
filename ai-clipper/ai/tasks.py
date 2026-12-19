"""Concrete AI tasks. Each is a choice over code-prepared options where possible (ADR 0006)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any, Literal

from pydantic import BaseModel, Field

from .task import Task

CLIP_TYPES = ("funny", "crazy", "cool", "wholesome", "informational", "trend_edit")
ClipType = Literal["funny", "crazy", "cool", "wholesome", "informational", "trend_edit"]
SCENES = ("gameplay", "facecam", "browser", "desktop", "menu", "other")
Scene = Literal["gameplay", "facecam", "browser", "desktop", "menu", "other"]


class ClipLabel(BaseModel):
    option: str = Field(max_length=2)
    type: ClipType
    hook: str = Field(max_length=3)
    title: str = Field(min_length=3, max_length=60)


def _clip_label_check(out: ClipLabel, inputs: Mapping[str, Any]) -> list[str]:
    errs: list[str] = []
    if out.option not in inputs["option_ids"]:
        errs.append(f"option must be one of {inputs['option_ids']}")
    if out.hook not in inputs["hook_ids"]:
        errs.append(f"hook must be one of {inputs['hook_ids']}")
    if "#" in out.title:
        errs.append("no hashtags in the title")
    return errs


def _clip_label_fallback(inputs: Mapping[str, Any]) -> ClipLabel:
    """Tier 0: first (default) option, type from measured signals, first hook line as title."""
    sig: Mapping[str, float] = inputs.get("signal_values", {})
    cues: list[str] = list(inputs.get("cue_list", []))
    funny = any(c in ("haha", "hahaha", "lmao", "lol") for c in cues)
    kind: ClipType = "funny" if funny else ("crazy" if sig.get("spike", 0) > 1.0 else "cool")
    hook_texts: Mapping[str, str] = inputs.get("hook_texts", {})
    first_hook = str(inputs["hook_ids"][0])
    title = " ".join(hook_texts.get(first_hook, "Stream moment").split()[:8])[:60] or "Stream moment"
    return ClipLabel(option=str(inputs["option_ids"][0]), type=kind, hook=first_hook, title=title.ljust(3, "."))


CLIP_LABEL = Task(
    name="clip_label",
    prompt="clip_label_v1",
    output=ClipLabel,
    fallback=_clip_label_fallback,
    tiers=("tier1", "tier2", "tier3"),
    max_output_tokens=120,
    check=_clip_label_check,
    dynamic_enums={"option": "option_ids", "hook": "hook_ids"},
)


def clip_label_inputs(
    transcript: str,
    options: Mapping[str, tuple[float, float, str]],
    hooks: Mapping[str, str],
    signals: Mapping[str, float],
    cues: list[str],
) -> dict[str, Any]:
    """Build the prompt inputs; the same dict feeds the checks and the fallback."""
    return {
        "types": ", ".join(CLIP_TYPES),
        "options": "\n".join(f"{k}: +{a:.1f} to +{b:.1f} ({note})" for k, (a, b, note) in options.items()),
        "hooks": "\n".join(f"{k}: {v}" for k, v in hooks.items()),
        "signals": ", ".join(f"{k}={v:g}" for k, v in signals.items() if v)
        + (f"; cues: {', '.join(cues)}" if cues else ""),
        "transcript": transcript,
        "option_ids": list(options),
        "hook_ids": list(hooks),
        "hook_texts": dict(hooks),
        "signal_values": dict(signals),
        "cue_list": cues,
    }


class FrameLabel(BaseModel):
    scene: Scene
    on_screen_text: str = Field(default="", max_length=80)
    description: str = Field(max_length=120)


_VISION_TO_SCENE = {"screenshot": "browser", "document": "browser", "people": "facecam", "adult": "facecam"}


def _frame_label_fallback(inputs: Mapping[str, Any]) -> FrameLabel:
    """Tier 0: map Apple Vision classifier labels (from the index) to a scene."""
    labels: list[str] = list(inputs.get("vision_labels", []))
    scene: Scene = "other"
    for lab in labels:
        s = _VISION_TO_SCENE.get(lab)
        if s == "facecam":
            scene = "facecam"
            break
        if s == "browser":
            scene = "browser"
    return FrameLabel(scene=scene, on_screen_text=str(inputs.get("ocr", ""))[:80], description=", ".join(labels[:4]))


FRAME_LABEL = Task(
    name="frame_label",
    prompt="frame_label_v1",
    output=FrameLabel,
    fallback=_frame_label_fallback,
    tiers=("tier2", "tier3"),
    needs_image=True,
    max_output_tokens=160,
)


ACTIVITIES = ("gameplay", "just_chatting", "reacting", "creative", "irl", "setup", "break", "other")
Activity = Literal["gameplay", "just_chatting", "reacting", "creative", "irl", "setup", "break", "other"]


class SegmentLabel(BaseModel):
    activity: Activity
    game: str = Field(default="", max_length=40)
    title: str = Field(min_length=3, max_length=60)
    summary: str = Field(default="", max_length=200)


def _segment_label_fallback(inputs: Mapping[str, Any]) -> SegmentLabel:
    """Tier 0: activity from the layout share, title from the words that stand out."""
    share: Mapping[str, float] = inputs.get("layout_share", {})
    activity: Activity = "other"
    if float(inputs.get("speech_share", 1.0)) < 0.05:
        activity = "break"
    elif share.get("full_cam", 0.0) >= 0.6:
        activity = "just_chatting"
    kw: list[str] = list(inputs.get("keyword_list", []))[:4]
    title = (", ".join(kw) if kw else "Stream segment")[:60]
    return SegmentLabel(activity=activity, game="", title=title.ljust(3, "."), summary="")


_CAPWORD = re.compile(r"(?<![.!?]\s)(?<!^)\b([A-Z][a-zA-Z']+)")
_ALWAYS_OK = frozenset("I YouTube Twitch Discord Chat Streamer Streamers The A An Q&A".lower().split())


def _corpus(inputs: Mapping[str, Any]) -> str:
    return " ".join(str(inputs.get(k, "")) for k in ("transcript", "ocr", "keywords", "markers", "previous")).lower()


def _segment_label_check(out: SegmentLabel, inputs: Mapping[str, Any]) -> list[str]:
    """Grounding: a game must be named in on-screen text, markers or standout words; names must appear below."""
    errs: list[str] = []
    if out.game.strip():
        seen = " ".join(str(inputs.get(k, "")) for k in ("ocr", "markers", "keywords", "previous")).lower()
        words = [w for w in re.findall(r"[a-z0-9]+", out.game.lower()) if len(w) > 2]
        if not words or not any(w in seen for w in words):
            errs.append('"game" must be named in the on-screen text, markers or standout words; otherwise use ""')
    corpus = _corpus(inputs)
    unknown = sorted(
        {
            w
            for text in (out.title, out.summary)
            for w in _CAPWORD.findall(text)
            if w.lower().rstrip("'s") not in corpus and w.lower() not in _ALWAYS_OK
        }
    )
    if unknown:
        errs.append(f"these names don't appear in the summary: {', '.join(unknown)}; leave them out")
    return errs


SEGMENT_LABEL = Task(
    name="segment_label",
    prompt="segment_label_v1",
    output=SegmentLabel,
    fallback=_segment_label_fallback,
    tiers=("tier1", "tier2", "tier3"),
    max_input_tokens=3000,
    max_output_tokens=160,
    check=_segment_label_check,
)
