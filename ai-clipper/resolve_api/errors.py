"""Typed errors for the Resolve layer. Resolve signals failure with `None`/`False`; we raise these instead."""

from __future__ import annotations

from typing import Any


class ResolveError(RuntimeError):
    """Base class for every failure raised by `resolve_api`."""


class ResolveUnavailable(ResolveError):
    """Resolve is not installed, not running, or refuses external scripting."""


class ResolveApiMissing(ResolveError):
    """The installed Resolve has no such scripting method (check capabilities before calling)."""


class ResolveCallFailed(ResolveError):
    """A scripting call returned a failure value (`None`, `False`, an empty result) or raised."""

    def __init__(self, method: str, args: tuple[Any, ...], returned: Any) -> None:
        self.method = method
        self.args_summary = summarize(args)
        self.returned = returned
        super().__init__(f"{method}({self.args_summary}) returned {returned!r}")


class ProjectGuardError(ResolveError):
    """Refused to touch a project outside the allowed set."""


def summarize(args: tuple[Any, ...], limit: int = 160) -> str:
    text = ", ".join(_short(a) for a in args)
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _short(a: Any) -> str:
    if isinstance(a, (str, int, float, bool)) or a is None:
        return repr(a)
    if isinstance(a, (list, tuple)):
        seq: list[Any] = list(a)  # pyright: ignore[reportUnknownArgumentType]
        return f"[{len(seq)} items]"
    if isinstance(a, dict):
        d: dict[Any, Any] = a  # pyright: ignore[reportUnknownVariableType]
        return "{" + ", ".join(str(k) for k in d) + "}"
    return type(a).__name__
