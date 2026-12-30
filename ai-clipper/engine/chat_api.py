"""Daemon methods for the chat (docs/CHAT_UI_SPEC.md §9): `chat.list`, `get`, `send`, `act`, `stop`, `rename`
and `delete`. Replies arrive as `chat.event` notifications, next to `job.event`.

The service works through the daemon's own methods, so the chat can do exactly what the panel can.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from chat.facts import Facts
from chat.service import ChatService
from chat.store import ChatStore

from .policy import EnginePolicy
from .settings import ModelRouter, Settings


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
        router=ModelRouter.of(settings, engine.root),
        paused=policy.paused,
        run=run,
    )
    daemon.listeners.append(svc.hear)
    daemon.on_start.append(svc.resume)
    daemon.chat_of = svc.chat_of
    for name in ("list", "get", "send", "act", "stop", "rename", "delete", "versions", "use_version"):
        daemon.add_method(f"chat.{name}", getattr(svc, name))
    return svc
