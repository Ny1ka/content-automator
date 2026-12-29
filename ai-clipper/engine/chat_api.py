"""Daemon methods for the chat (docs/CHAT_UI_SPEC.md §9): `chat.list`, `get`, `send`, `act`, `stop`, `rename`
and `delete`. Replies arrive as `chat.event` notifications, next to `job.event`.

The service works through the daemon's own methods, so the chat can do exactly what the panel can.
"""

from __future__ import annotations

import threading
from collections.abc import Callable
from typing import Any

from chat.facts import Facts
from chat.service import ChatService
from chat.store import ChatStore

from .policy import EnginePolicy
from .settings import Settings


def register_chat(
    daemon: Any,
    engine: Any,
    settings: Settings,
    policy: EnginePolicy,
    *,
    run: Callable[[Callable[[], None]], None] | None = None,
) -> ChatService:
    svc = ChatService(
        ChatStore(engine.root / "chat.sqlite"),
        Facts(engine.root, settings.folder),
        lambda method, params: daemon.methods[method](params),
        lambda params: daemon.publish("chat.event", params),
        router=_Router(settings, engine.root),
        paused=policy.paused,
        run=run,
    )
    daemon.listeners.append(svc.hear)
    daemon.on_start.append(svc.resume)
    daemon.chat_of = svc.chat_of
    for name in ("list", "get", "send", "act", "stop", "rename", "delete", "versions", "use_version"):
        daemon.add_method(f"chat.{name}", getattr(svc, name))
    return svc


class _Router:
    """The on-device models for the one routing call, following the switches in Settings. Kept between
    messages, so a model that has been loaded stays warm."""

    def __init__(self, settings: Settings, root: Any) -> None:
        self._settings = settings
        self._root = root
        self._lock = threading.Lock()
        self._made: tuple[Any, Any] | None = None  # (the switches it was made for, the router)

    def __call__(self) -> Any:
        from ai.router import Router

        from .settings import ai_config

        on = self._settings.get()["ai"]
        with self._lock:
            if self._made is None or self._made[0] != on:
                cfg = ai_config(self._root)
                self._made = (on, None if cfg.disabled else Router(cfg))
            return self._made[1]
