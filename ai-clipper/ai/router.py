"""The Model Router: `run(task, inputs) -> Result` (§5).

Tiers are tried in the configured order; unavailable tiers are skipped. Output is guided JSON,
validated by pydantic and by the task's own checks. On invalid output: one repair retry, then the
Tier 0 fallback. Every result is cached by (task, prompt version, rendered prompt, images, model).
Per-job budgets cap model calls; an exhausted budget means Tier 0.
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
import sqlite3
import threading
import time
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, cast

from pydantic import ValidationError

from index.paths import data_root

from .backends import AppleFoundationBackend, Backend, BackendUnavailable, CloudBackend, MlxVlmBackend
from .models import in_use
from .task import Result, T, Task, Tier, estimate_tokens

log = logging.getLogger("ai.router")


@dataclass
class AIConfig:
    order: tuple[Tier, ...] = ("tier1", "tier2", "tier0")
    tier3_enabled: bool = False
    tier3_provider: str = "anthropic"
    tier2_model: str = field(default_factory=lambda: in_use().id)  # the one this Mac has
    tier2_idle_s: float = 300.0
    cache_path: Path | None = None
    disabled: bool = False  # "AI off": everything is Tier 0

    def effective_order(self) -> tuple[Tier, ...]:
        if self.disabled:
            return ("tier0",)
        order: list[Tier] = [t for t in self.order if t != "tier0" and (t != "tier3" or self.tier3_enabled)]
        if self.tier3_enabled and "tier3" not in order:
            order.append("tier3")
        return (*order, "tier0")


@dataclass
class Budget:
    """Model calls allowed for one job (§5: ≤3 per short, ≤12 per long-form, ≤1 per polish)."""

    max_calls: int
    used: int = 0
    _lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def take(self) -> bool:
        with self._lock:
            if self.used >= self.max_calls:
                return False
            self.used += 1
            return True

    @classmethod
    def short(cls) -> Budget:
        return cls(3)

    @classmethod
    def long_form(cls) -> Budget:
        return cls(12)

    @classmethod
    def polish(cls) -> Budget:
        return cls(1)


class AiCache:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._conn() as c:
            c.execute("CREATE TABLE IF NOT EXISTS ai_cache (key TEXT PRIMARY KEY, value TEXT NOT NULL, ts REAL)")

    def _conn(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path, timeout=30)

    def get(self, key: str) -> dict[str, Any] | None:
        c = self._conn()
        try:
            row = c.execute("SELECT value FROM ai_cache WHERE key = ?", (key,)).fetchone()
        finally:
            c.close()
        if row is None:
            return None
        value: dict[str, Any] = json.loads(row[0])
        return value

    def put(self, key: str, value: dict[str, Any]) -> None:
        c = self._conn()
        try:
            with c:
                c.execute(
                    "INSERT OR REPLACE INTO ai_cache (key, value, ts) VALUES (?, ?, ?)",
                    (key, json.dumps(value, sort_keys=True), time.time()),
                )
        finally:
            c.close()


def cache_key(task: Task[Any], prompt: str, images: Sequence[Path], model_id: str) -> str:
    h = hashlib.sha256()
    for part in (task.name, task.prompt, prompt, model_id):
        h.update(part.encode())
        h.update(b"\0")
    for img in images:
        h.update(hashlib.sha256(Path(img).read_bytes()).digest())
    return h.hexdigest()


def parse_json_object(text: str) -> dict[str, Any]:
    """The first JSON object in `text` (models sometimes wrap it in ``` fences)."""
    try:
        obj = json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            raise ValueError("no JSON object in output") from None
        obj = json.loads(m.group(0))
    if isinstance(obj, list):  # one object per key: [{"1": "no"}, {"2": "yes"}]
        rows = cast("list[Any]", obj)
        if rows and all(isinstance(x, dict) for x in rows):
            obj = {k: v for x in cast("list[dict[str, Any]]", rows) for k, v in x.items()}
    if not isinstance(obj, dict):
        raise ValueError("output is not a JSON object")
    return obj  # pyright: ignore[reportUnknownVariableType]


class Router:
    def __init__(
        self,
        config: AIConfig | None = None,
        *,
        backends: Mapping[str, Backend] | None = None,
        cache: AiCache | None = None,
    ) -> None:
        self.config = config or AIConfig()
        if backends is None:
            backends = {
                "tier1": AppleFoundationBackend(),
                "tier2": MlxVlmBackend(self.config.tier2_model, idle_s=self.config.tier2_idle_s),
                "tier3": CloudBackend(enabled=self.config.tier3_enabled, provider=self.config.tier3_provider),
            }
        self.backends: dict[str, Backend] = dict(backends)
        self.cache = cache or AiCache(self.config.cache_path or (data_root() / "ai_cache.sqlite"))

    def run(
        self,
        task: Task[T],
        inputs: Mapping[str, Any],
        *,
        images: Sequence[Path] = (),
        budget: Budget | None = None,
    ) -> Result[T]:
        prompt = task.render(inputs)
        tokens = estimate_tokens(prompt) + estimate_tokens(task.system)
        if tokens > task.max_input_tokens:
            return self._fallback(task, inputs, f"prompt is ~{tokens} tokens > {task.max_input_tokens}")
        if task.needs_image and not images:
            return self._fallback(task, inputs, "task needs an image and none was given")
        errors: list[str] = []
        calls = 0
        for tier in self.config.effective_order():
            if tier == "tier0":
                break
            if tier not in task.tiers:
                continue
            backend = self.backends.get(tier)
            if backend is None or not backend.available():
                continue
            if images and not backend.supports_images:
                continue
            if task.models and backend.model_id not in task.models:
                continue
            key = cache_key(task, prompt, images, backend.model_id)
            hit = self.cache.get(key)
            if hit is not None:
                # re-check: a cached answer the current checks reject (they tightened since) is a miss
                try:
                    cached = task.output.model_validate(hit)
                    if not task.check(cached, inputs):
                        return Result(cached, tier, backend.model_id, cached=True)
                except ValidationError:
                    pass
                log.info("ai cache entry fails checks", extra={"task": task.name, "tier": tier})
            attempt_prompt = prompt
            for attempt in range(2):  # first try + one repair
                if budget is not None and not budget.take():
                    return self._fallback(task, inputs, "budget exhausted", calls=calls, errors=errors)
                calls += 1
                t0 = time.perf_counter()
                try:
                    raw = backend.generate(
                        attempt_prompt,
                        system=task.system,
                        schema=task.json_schema(inputs),
                        images=images,
                        max_tokens=task.max_output_tokens,
                    )
                except BackendUnavailable as e:
                    errors.append(f"{tier}: {e}")
                    break  # try the next tier
                except Exception as e:
                    errors.append(f"{tier}: {type(e).__name__}: {e}")
                    break
                dt = time.perf_counter() - t0
                try:
                    value = task.output.model_validate(parse_json_object(raw))
                    problems = task.check(value, inputs)
                    if problems:
                        raise ValueError("; ".join(problems))
                except (ValidationError, ValueError) as e:
                    msg = str(e).splitlines()[0][:300]
                    errors.append(f"{tier} attempt {attempt + 1}: {msg}")
                    log.info("ai invalid output", extra={"task": task.name, "tier": tier, "err": msg})
                    if attempt == 0:
                        attempt_prompt = (
                            f"{prompt}\n\nYour previous answer was invalid ({msg}). "
                            "Reply again with only a JSON object that follows the schema and the rules."
                        )
                        continue
                    # §5: one repair retry, then the Tier 0 fallback.
                    return self._fallback(task, inputs, "invalid output after repair", calls=calls, errors=errors)
                self.cache.put(key, value.model_dump(mode="json"))
                log.info("ai ok", extra={"task": task.name, "tier": tier, "s": round(dt, 2)})
                return Result(value, tier, backend.model_id, calls=calls, errors=errors)
        reason = f"all tiers failed: {errors[-1]}" if errors else "no model tier available"
        return self._fallback(task, inputs, reason, calls=calls, errors=errors)

    def _fallback(
        self,
        task: Task[T],
        inputs: Mapping[str, Any],
        reason: str,
        *,
        calls: int = 0,
        errors: list[str] | None = None,
    ) -> Result[T]:
        return Result(
            task.fallback(inputs), "tier0", "heuristic", calls=calls, fallback_reason=reason, errors=errors or []
        )

    def status(self) -> dict[str, Any]:
        return {
            "order": list(self.config.effective_order()),
            "tiers": {
                name: {"available": b.available(), "model": b.model_id, "images": b.supports_images}
                for name, b in self.backends.items()
            },
        }
