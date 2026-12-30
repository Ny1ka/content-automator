"""Concrete AI tasks. Each is a choice over code-prepared options where possible (ADR 0006)."""

from __future__ import annotations

import functools
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field, RootModel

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
    prompt="clip_label_v1",  # v2 (a 1-5 "worth" rating to re-rank a bigger pool) was tried in M3.5 and rejected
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
_ALWAYS_OK = frozenset(
    """I YouTube Twitch Discord Chat Streamer Streamers The A An Q&A And With Of In On At To For Vs
    Gameplay Game Games Match Matches Round Rounds Ranked Unranked Casual Friends Squad Team Teammates
    Discussion Talk Talking Chatting Conversation Just Stream Intro Outro Setup Break Starting Ending
    Reaction Reacting Reactions Review Session Part Highlights Tier List Ranking Q Questions Answers""".lower().split()
)


def _corpus(inputs: Mapping[str, Any]) -> str:
    return " ".join(str(inputs.get(k, "")) for k in ("transcript", "ocr", "keywords", "markers", "previous")).lower()


@functools.cache
def _common_words() -> frozenset[str]:
    """Lowercase entries of the system word list: ordinary words, not names (macOS ships web2)."""
    try:
        return frozenset(w for w in Path("/usr/share/dict/words").read_text().split() if w.islower())
    except OSError:
        return frozenset()


def game_grounded(game: str, inputs: Mapping[str, Any]) -> bool:
    """On screen, in a marker or a standout word, every word of the name. Not merely said: streamers talk about
    other games (eval M3.5: "Rocket League" over Rainbow Six, on "league" from League of Legends talk)."""
    seen = " ".join(str(inputs.get(k, "")) for k in ("ocr", "markers", "keywords", "previous")).lower()
    words = [w for w in re.findall(r"[a-z0-9]+", game.lower()) if len(w) > 2]
    return bool(words) and all(w in seen for w in words)


ACTIVITY_TITLE = {
    "gameplay": "Gameplay",
    "just_chatting": "Just chatting",
    "reacting": "Reacting",
    "creative": "Creative",
    "irl": "IRL",
    "setup": "Stream setup",
    "break": "Break",
    "other": "Other",
}


def sanitize_segment_label(out: SegmentLabel, inputs: Mapping[str, Any]) -> SegmentLabel:
    """Drop an ungrounded game instead of throwing the whole label away; a title naming it becomes generic."""
    game = out.game.strip()
    if not game or game.lower() in ("none", "n/a", "unknown") or not game_grounded(game, inputs):
        words = [w for w in re.findall(r"[a-z0-9]+", game.lower()) if len(w) > 2]
        title = out.title
        if words and any(w in title.lower() for w in words):
            title = ACTIVITY_TITLE[out.activity]
        return out.model_copy(update={"game": "", "title": title})
    return out


def _segment_label_check(out: SegmentLabel, inputs: Mapping[str, Any]) -> list[str]:
    """Grounding: capitalised names must appear in the inputs. In the title, ordinary words in Title Case
    ("Usage", "Performance") are fine; the summary is sentence case, so a capital there means a name.
    An ungrounded game is not an error: `sanitize_segment_label` drops it."""
    corpus = _corpus(inputs)
    common = _common_words()

    def unknown(text: str, allow_common: bool) -> set[str]:
        return {
            w
            for w in _CAPWORD.findall(text)
            if w.lower().rstrip("'s") not in corpus
            and w.lower() not in _ALWAYS_OK
            and not (allow_common and w.lower() in common)
        }

    names = sorted(unknown(out.title, True) | unknown(out.summary, False))
    return [f"these names don't appear in the summary: {', '.join(names)}; leave them out"] if names else []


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


INSERT_KINDS = ("text_card", "screenshot", "meme", "photo", "clip")
InsertKind = Literal["text_card", "screenshot", "meme", "photo", "clip"]


class InsertLabel(BaseModel):
    kind: InsertKind
    description: str = Field(default="", max_length=120)


def _insert_label_fallback(inputs: Mapping[str, Any]) -> InsertLabel:
    """Tier 0: motion, OCR lines, background and Vision labels (styles.measure.inserts.label_fallback)."""
    from styles.measure.inserts import label_fallback

    feats: dict[str, Any] = dict(inputs.get("features") or {})
    labels: dict[str, float] = feats.get("labels") or {}
    return InsertLabel(kind=label_fallback(feats), description=", ".join(list(labels)[:4]))  # pyright: ignore[reportArgumentType]


INSERT_LABEL = Task(
    name="insert_label",
    prompt="insert_label_v1",
    output=InsertLabel,
    fallback=_insert_label_fallback,
    tiers=("tier2", "tier3"),
    needs_image=True,
    max_output_tokens=120,
)


class StyleNotes(BaseModel):
    text: str = Field(max_length=4000)


def _style_md_fallback(inputs: Mapping[str, Any]) -> StyleNotes:
    """Tier 0: the template's notes as they are (styles.notes.template_notes)."""
    return StyleNotes(text=str(inputs.get("notes", "")))


def _style_md_check(out: StyleNotes, inputs: Mapping[str, Any]) -> list[str]:
    from styles.notes import check_notes

    return check_notes(out.text, str(inputs.get("notes", "")))


STYLE_MD = Task(
    name="style_md",
    prompt="style_md_v1",
    output=StyleNotes,
    fallback=_style_md_fallback,
    tiers=("tier1", "tier2", "tier3"),
    max_input_tokens=1500,
    max_output_tokens=700,
    check=_style_md_check,
)


class InsertPick(BaseModel):
    line: str = Field(max_length=4)
    query: str = Field(max_length=60)


class InsertPlan(BaseModel):
    picks: list[InsertPick] = Field(max_length=12)


def _insert_plan_fallback(inputs: Mapping[str, Any]) -> InsertPlan:
    """Tier 0: the code's ranking as offered (best first), queries left to pass 6's keywords."""
    return InsertPlan(
        picks=[InsertPick(line=str(i), query="") for i in list(inputs["line_ids"])[: int(inputs["count"]) * 2]]
    )


def _insert_plan_check(out: InsertPlan, inputs: Mapping[str, Any]) -> list[str]:
    errs: list[str] = []
    ids = set(inputs["line_ids"])
    seen: set[str] = set()
    for p in out.picks:
        if p.line not in ids:
            errs.append(f"line must be one of {sorted(ids)}")
        if p.line in seen:
            errs.append(f"{p.line} is picked twice")
        seen.add(p.line)
        if len(p.query.split()) > 6:
            errs.append(f"{p.line}: the query is over 6 words")
    if not out.picks:
        errs.append("pick at least one line")
    return errs


INSERT_PLAN = Task(
    name="insert_plan",
    prompt="insert_plan_v1",
    output=InsertPlan,
    fallback=_insert_plan_fallback,
    tiers=("tier1", "tier2", "tier3"),
    max_input_tokens=1500,
    max_output_tokens=300,
    check=_insert_plan_check,
)


class FoundLines(RootModel[dict[str, str]]):
    """Every line number, with "yes" when that line belongs to the part that was asked about."""


def _found_lines_schema(inputs: Mapping[str, Any]) -> dict[str, Any]:
    numbers = [str(i + 1) for i in range(int(inputs["count"]))]
    return {
        "type": "object",
        "properties": {n: {"type": "string", "enum": ["yes", "no"]} for n in numbers},
        "required": numbers,
    }


def _found_lines_check(out: FoundLines, inputs: Mapping[str, Any]) -> list[str]:
    want = {str(i + 1) for i in range(int(inputs["count"]))}
    if set(out.root) != want or not set(out.root.values()) <= {"yes", "no"}:
        return [f'every line from 1 to {len(want)} needs "yes" or "no"']
    return []


# Only models that do better than the words alone, which get 82 of 120 practice messages right and cut something nobody
# asked for in 4 (`eval.essential_eval`, ADR 0049). Qwen3.5 9B: 112 and 3. Qwen3.5 4B: 103 and 9. Not Qwen3.5 2B (76 and
# 34), and not Apple's (66 to 82, and 31 to 45).
FINDS_LINES = ("mlx-community/Qwen3.5-4B-MLX-4bit", "mlx-community/Qwen3.5-9B-MLX-4bit")
FIND_LINES = Task(
    name="find_lines",
    prompt="find_lines_v3",
    output=FoundLines,
    fallback=lambda inputs: FoundLines({}),
    tiers=("tier2",),
    models=FINDS_LINES,
    max_input_tokens=3300,
    max_output_tokens=420,
    check=_found_lines_check,
    schema=_found_lines_schema,
)
