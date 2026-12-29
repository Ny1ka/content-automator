"""Which function answers which intent, finishes which job, and runs which button."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from . import edits
from .store import Message, Thread

if TYPE_CHECKING:
    from .service import ChatService, Ender, Handler, Turn

Action = Callable[["ChatService", Thread, Message, dict[str, Any]], None]


def not_yet(svc: ChatService, turn: Turn) -> None:
    svc.say(turn.thread.id, "I can't do that from the chat yet. It still works in Settings, under Everything else.")


HANDLERS: dict[str, Handler] = {
    "edit": edits.window_or_edit,
    "read": edits.do_read,
    "stop": edits.do_stop,
    "status": edits.do_status,
    "help": edits.do_help,
    "other": edits.do_other,
    "answer": edits.do_answer,
    "pick_other": edits.do_pick_other,
    **dict.fromkeys(
        ("clips", "build", "change", "undo", "ask_stream", "ask_edit", "style", "open", "apply", "discard", "notes"),
        not_yet,
    ),
}
ENDERS: dict[str, Ender] = {"edit": edits.end_edit, "index": edits.end_index}
ACTIONS: dict[str, Action] = {"retry": edits.retry, "rename_style": edits.rename_style}
