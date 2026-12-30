"""Model backends behind the router. Only Tier 1/2 run by default; Tier 3 is opt-in and off."""

from __future__ import annotations

import json
import logging
import os
import subprocess
import threading
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Protocol

from index.paths import data_root

from .models import OFFERED, downloaded

log = logging.getLogger("ai.backends")


class BackendUnavailable(RuntimeError):
    pass


class Backend(Protocol):
    tier: str
    model_id: str
    supports_images: bool

    def available(self) -> bool: ...

    def generate(
        self,
        prompt: str,
        *,
        system: str,
        schema: Mapping[str, Any],
        images: Sequence[Path] = (),
        max_tokens: int = 256,
    ) -> str: ...


# ------------------------------------------------------------------ Tier 1: Apple on-device model


class AppleFoundationBackend:
    """Apple Foundation Models via the community binding (ADR 0006); guided generation, temperature 0."""

    tier = "tier1"
    model_id = "apple-fm-system"
    supports_images = False  # the community binding has no image attachments yet

    def __init__(self) -> None:
        self._available: bool | None = None

    def available(self) -> bool:
        if self._available is None:
            try:
                import applefoundationmodels as afm

                self._available = bool(afm.apple_intelligence_available())
            except Exception:  # ImportError, or the framework missing on older macOS
                self._available = False
        return self._available

    def generate(
        self,
        prompt: str,
        *,
        system: str,
        schema: Mapping[str, Any],
        images: Sequence[Path] = (),
        max_tokens: int = 256,
    ) -> str:
        if images:
            raise BackendUnavailable("tier1 binding does not take images")
        from applefoundationmodels import Session

        with Session(instructions=system) as s:
            r: Any = s.generate(prompt, schema=dict(schema), temperature=0.0, max_tokens=max_tokens)
        parsed: Any = getattr(r, "parsed", None)
        return json.dumps(parsed) if isinstance(parsed, dict) else str(getattr(r, "text", r))


# ------------------------------------------------------------------ Tier 2: MLX VLM in its own venv


def tier2_python() -> Path:
    return data_root() / "components" / "tier2" / ".venv" / "bin" / "python"


WORKER = Path(__file__).resolve().parent / "tier2_worker.py"


class MlxVlmBackend:
    """The optional local model (ai.models, ADR 0050) in the Tier 2 venv, via a long-lived worker process.

    The model loads lazily on the first call and the worker exits after `idle_s` without calls (§4:
    models unloaded after idle), so the daemon stays small when AI isn't in use.
    """

    tier = "tier2"
    supports_images = True

    def __init__(self, model_id: str = OFFERED.id, *, idle_s: float = 300.0) -> None:
        self.model_id = model_id
        self.idle_s = idle_s
        self._proc: subprocess.Popen[str] | None = None
        self._lock = threading.Lock()
        self._last = 0.0
        self._timer: threading.Timer | None = None

    def available(self) -> bool:
        return tier2_python().exists() and downloaded(self.model_id)

    def _ensure(self) -> subprocess.Popen[str]:
        if self._proc is not None and self._proc.poll() is None:
            return self._proc
        if not self.available():
            raise BackendUnavailable("Tier 2 component not installed (ca ai install-tier2)")
        env = {**os.environ, "HF_HUB_OFFLINE": "1"}  # never download at call time; install does that
        self._proc = subprocess.Popen(
            [str(tier2_python()), "-I", str(WORKER), self.model_id],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
            env=env,
        )
        assert self._proc.stdout is not None
        ready = json.loads(self._proc.stdout.readline() or "{}")
        if not ready.get("ready"):
            self._proc.kill()
            self._proc = None
            raise BackendUnavailable(f"tier2 worker failed to start: {ready.get('error', 'no output')}")
        log.info("tier2 loaded", extra={"model": self.model_id, "load_s": ready.get("load_s")})
        return self._proc

    def generate(
        self,
        prompt: str,
        *,
        system: str,
        schema: Mapping[str, Any],
        images: Sequence[Path] = (),
        max_tokens: int = 256,
    ) -> str:
        with self._lock:
            proc = self._ensure()
            assert proc.stdin is not None and proc.stdout is not None
            req = {
                "prompt": f"{system}\nJSON schema: {json.dumps(schema)}\n\n{prompt}",
                "images": [str(p) for p in images],
                "max_tokens": max_tokens,
            }
            proc.stdin.write(json.dumps(req) + "\n")
            proc.stdin.flush()
            line = proc.stdout.readline()
            self._last = time.monotonic()
            self._arm_idle()
        if not line:
            raise BackendUnavailable("tier2 worker died")
        resp: dict[str, Any] = json.loads(line)
        if "error" in resp:
            raise RuntimeError(f"tier2: {resp['error']}")
        return str(resp["text"])

    def _arm_idle(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
        self._timer = threading.Timer(self.idle_s, self.unload)
        self._timer.daemon = True
        self._timer.start()

    def unload(self) -> None:
        with self._lock:
            if self._proc is not None and self._proc.poll() is None:
                if self._proc.stdin is not None:
                    self._proc.stdin.close()
                try:
                    self._proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self._proc.kill()
            self._proc = None


# ------------------------------------------------------------------ Tier 3: cloud (opt-in, stub)


class CloudBackend:
    """Tier 3 placeholder: never available unless the user enabled it *and* set a key (§5).

    The legacy Anthropic/Gemini backends in `analysis/` get wrapped here when a task first needs them.
    """

    tier = "tier3"
    supports_images = True

    def __init__(self, *, enabled: bool = False, provider: str = "anthropic") -> None:
        self.enabled = enabled
        self.provider = provider
        self.model_id = f"{provider}-byok"

    def available(self) -> bool:
        key = "ANTHROPIC_API_KEY" if self.provider == "anthropic" else "GEMINI_API_KEY"
        return self.enabled and bool(os.environ.get(key))

    def generate(
        self,
        prompt: str,
        *,
        system: str,
        schema: Mapping[str, Any],
        images: Sequence[Path] = (),
        max_tokens: int = 256,
    ) -> str:
        raise BackendUnavailable("Tier 3 is not wired yet; it is off by default")


# ------------------------------------------------------------------ recorded (tests and CI)


class RecordedBackend:
    """Returns canned responses (by substring match on the prompt) so CI runs the router without models."""

    supports_images = True

    def __init__(self, tier: str, responses: Mapping[str, str | Exception], *, model_id: str = "recorded") -> None:
        self.tier = tier
        self.model_id = model_id
        self.responses = dict(responses)
        self.calls: list[str] = []

    def available(self) -> bool:
        return True

    def generate(
        self,
        prompt: str,
        *,
        system: str,
        schema: Mapping[str, Any],
        images: Sequence[Path] = (),
        max_tokens: int = 256,
    ) -> str:
        self.calls.append(prompt)
        for key, resp in self.responses.items():
            if key in prompt:
                if isinstance(resp, Exception):
                    raise resp
                return resp
        raise BackendUnavailable("no recorded response")
