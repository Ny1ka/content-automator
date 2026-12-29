"""Which function answers which intent, finishes which job, and runs which button."""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Any

from . import changes, clips, edits, opening, stream
from .store import Message, Thread

if TYPE_CHECKING:
    from .service import ChatService, Closer, Ender, Handler, Turn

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
    "change": changes.do_change,
    "undo": changes.do_undo,
    "apply": changes.do_apply,
    "discard": changes.do_discard,
    "notes": changes.do_notes,
    "ask_edit": changes.do_ask_edit,
    "open": opening.do_open,
    "clips": clips.do_clips,
    "build": clips.do_build,
    "ask_stream": stream.do_ask_stream,
    "style": not_yet,
}
ENDERS: dict[str, Ender] = {
    "edit": edits.end_edit,
    "index": edits.end_index,
    "chat.clips": clips.end_clips,
    "polish.apply": changes.end_change,
    "edit.resolve": opening.end_resolve,
    "edit.render": opening.end_render,
    "export.timeline": opening.end_export,
}
CLOSERS: dict[str, Closer] = {"polish.apply": changes.over_change}
ACTIONS: dict[str, Action] = {
    "retry": edits.retry,
    "pick": clips.pick,
    "build": clips.build_picked,
    "more": clips.more,
    "rename_style": edits.rename_style,
    "apply": changes.apply_plan,
    "discard": changes.discard_plan,
    "undo": changes.undo_plan,
    "meant": changes.meant,
    "leave_out": changes.leave_out,
    "render": opening.render,
    "save_timeline": opening.save_timeline,
    "reveal": opening.reveal,
}
