"""AI task definitions: prompt version + output schema + Tier 0 fallback (§5)."""

from __future__ import annotations

import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Generic, Literal, TypeVar

from pydantic import BaseModel

PROMPTS_DIR = Path(__file__).resolve().parent.parent / "config" / "prompts"

Tier = Literal["tier0", "tier1", "tier2", "tier3"]
ALL_TIERS: tuple[Tier, ...] = ("tier0", "tier1", "tier2", "tier3")

T = TypeVar("T", bound=BaseModel)

_PROMPT_NAME = re.compile(r"^(?P<name>[a-z0-9_]+)_v(?P<v>\d+)$")


def estimate_tokens(text: str) -> int:
    """Conservative token estimate (no tokenizer dependency): ~3.2 chars/token for English+JSON."""
    return int(len(text) / 3.2) + 1


@dataclass(frozen=True)
class Task(Generic[T]):
    """One AI task. `prompt` names a versioned file `config/prompts/<prompt>.md` (never edited after an eval).

    `fallback(inputs)` is the Tier 0 answer and must always work. `check(output, inputs)` returns a list of
    semantic errors (e.g. an option id that wasn't offered); any error counts as invalid output.
    """

    name: str
    prompt: str
    output: type[T]
    fallback: Callable[[Mapping[str, Any]], T]
    tiers: tuple[Tier, ...] = ("tier1", "tier2", "tier3")
    models: tuple[str, ...] = ()  # only these, when others were tested and do worse than the fallback; else any
    needs_image: bool = False
    max_input_tokens: int = 3000
    max_output_tokens: int = 256
    system: str = "Answer only with the requested JSON structure."
    check: Callable[[T, Mapping[str, Any]], list[str]] = field(default=lambda out, inputs: [])
    # property -> input key holding the allowed values for this call (e.g. the option ids code prepared).
    # Guided generation then cannot produce anything else.
    dynamic_enums: Mapping[str, str] = field(default_factory=lambda: dict[str, str]())
    # the whole schema, for an answer whose keys depend on the inputs (one per line of a transcript)
    schema: Callable[[Mapping[str, Any]], dict[str, Any]] | None = None

    def __post_init__(self) -> None:
        if not _PROMPT_NAME.match(self.prompt):
            raise ValueError(f"prompt id must look like name_vN, got {self.prompt!r}")

    @property
    def prompt_path(self) -> Path:
        return PROMPTS_DIR / f"{self.prompt}.md"

    def template(self) -> str:
        return self.prompt_path.read_text()

    def render(self, inputs: Mapping[str, Any]) -> str:
        """Fill `{{key}}` placeholders. Values that aren't strings are rendered as compact JSON."""
        text = self.template()

        def sub(m: re.Match[str]) -> str:
            key = m.group(1)
            if key not in inputs:
                raise KeyError(f"prompt {self.prompt} needs input {key!r}")
            v = inputs[key]
            return v if isinstance(v, str) else json.dumps(v, ensure_ascii=False, separators=(",", ":"))

        return re.sub(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}", sub, text)

    def json_schema(self, inputs: Mapping[str, Any] | None = None) -> dict[str, Any]:
        """Flat JSON schema for guided generation (no $defs/titles: the on-device model wants it simple)."""
        if self.schema is not None and inputs is not None:
            return self.schema(inputs)
        schema = self.output.model_json_schema()
        props: dict[str, Any] = {}
        for k, v in schema.get("properties", {}).items():
            p = {kk: vv for kk, vv in v.items() if kk in ("type", "enum", "maxLength", "minimum", "maximum")}
            if "const" in v:
                p["enum"] = [v["const"]]
            if inputs is not None and k in self.dynamic_enums:
                p["enum"] = [str(x) for x in inputs[self.dynamic_enums[k]]]
                p.pop("maxLength", None)
            props[k] = p
        return {"type": "object", "properties": props, "required": list(schema.get("required", props.keys()))}


@dataclass(frozen=True)
class Result(Generic[T]):
    value: T
    tier: Tier
    model: str
    cached: bool = False
    calls: int = 0
    fallback_reason: str | None = None
    errors: list[str] = field(default_factory=lambda: list[str]())

    @property
    def is_fallback(self) -> bool:
        return self.tier == "tier0"
