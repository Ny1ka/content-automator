"""The conversation (docs/CHAT_UI_SPEC.md §9): runs what a message wants, follows its jobs, writes the replies.

The daemon owns this, so a chat fills in with every window closed. It works through the engine's own methods
(`call`), reads disk through `Facts`, and says things through `answer`. What each intent does lives next door:
`edits`, `changes`, `streams`, `styles`. Message text never reaches a log: only the intent and where it came from.
"""

from __future__ import annotations

import logging
import threading
import time
from collections import defaultdict
from collections.abc import Callable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any

from media.links import clip_slug
from twitch.chat import is_chat

from . import answer, steps
from .clip_links import fetch_first, here, split_links
from .facts import Facts
from .intent import settle
from .refer import one_of
from .route import ABOUT_ONE, Context, Route, route
from .store import ChatStore, Message, Part, Thread

log = logging.getLogger("chat.service")

MAX_TEXT = 500  # like the engine's MAX_GUIDANCE
MAX_ADDED = 50
PROGRESS_EVERY_S = 0.5  # how often a running job redraws its line
ACTIVE = ("queued", "running")
OVER = ("done", "failed", "cancelled")

Call = Callable[[str, dict[str, Any]], Any]
Publish = Callable[[dict[str, Any]], None]


@dataclass(frozen=True)
class Turn:
    """One message being answered, with everything that was sent along with it."""

    thread: Thread
    message: Message
    route: Route
    text: str = ""
    footage: list[str] = field(default_factory=lambda: list[str]())
    refs: list[str] = field(default_factory=lambda: list[str]())
    twitch: str | None = None  # the stream's own page
    replay: str | None = None  # a saved chat: what TwitchDownloader exports
    ranges: list[dict[str, Any]] = field(default_factory=lambda: list[dict[str, Any]]())
    clips: list[str] = field(default_factory=lambda: list[str]())  # links to Twitch clips that aren't here yet
    linked: int = 0  # how many clips were linked, those that are here too

    @property
    def args(self) -> dict[str, Any]:
        return self.route.args


Handler = Callable[["ChatService", Turn], None]
# (service, thread, message the job belongs to, its work part, the finished job)
Ender = Callable[["ChatService", Thread, Message, Part, dict[str, Any]], None]
# (service, thread, the work part of a job that's over, however it ended)
Closer = Callable[["ChatService", Thread, Part], None]


class ChatService:
    def __init__(
        self,
        store: ChatStore,
        facts: Facts,
        call: Call,
        publish: Publish,
        *,
        router: Callable[[], Any] = lambda: None,
        paused: Callable[[], bool] = lambda: False,
        now: Callable[[], datetime] = datetime.now,
        run: Callable[[Callable[[], None]], None] | None = None,
    ) -> None:
        from . import handlers

        self.store = store
        self.facts = facts
        self.call = call
        self.paused = paused
        self.now = now
        self._publish = publish
        self._router = router
        self._handlers: dict[str, Handler] = handlers.HANDLERS
        self._enders: dict[str, Ender] = handlers.ENDERS
        self._closers: dict[str, Closer] = handlers.CLOSERS
        self._pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix="chat") if run is None else None
        self._run = run or self._in_pool
        self._events = ThreadPoolExecutor(max_workers=1, thread_name_prefix="chat-events")  # so they stay in order
        self._locks: defaultdict[str, threading.RLock] = defaultdict(threading.RLock)
        self._drawn: dict[str, float] = {}  # job id -> when its line was last redrawn
        self._draw = threading.RLock()  # what's drawn is read and sent in one go, so an old view can't come last
        self._closing: dict[str, str] = {}  # thread -> the job whose ending is being written up
        self._sending = threading.Lock()
        self._born = time.time()

    def _in_pool(self, fn: Callable[[], None]) -> None:
        assert self._pool is not None
        self._pool.submit(fn)

    # ------------------------------------------------------------- methods

    def list(self, p: dict[str, Any]) -> dict[str, Any]:
        found = self.store.threads(limit=int(p.get("limit") or 200), query=str(p.get("query") or "").strip())
        return {"threads": [self.summary(t) for t in found], "source": self.source(None)}

    def get(self, p: dict[str, Any]) -> dict[str, Any]:
        t = self.store.thread(str(p["id"]))
        return {
            **self.summary(t),
            "messages": [self.view(m) for m in self.store.messages(t.id)],
            "source": self.source(t),
            "paused": self.paused(),
        }

    def send(self, p: dict[str, Any]) -> dict[str, Any]:
        """Store the message and answer it in the background: this returns at once. `key`: the panel's own name
        for this send. Sent again after a lost connection, it gives back the first one instead of a second edit."""
        key = str(p.get("key") or "")[:80]
        with self._sending:
            m = self.store.message_by_key(key) if key else None
            if m is None:
                m = self._take(p, key)
                self._tell_message(m)
                self._run(lambda: self._answer(m.thread_id, m))
        return {"thread": self.summary(self.store.thread(m.thread_id)), "message": self.view(m)}

    def _take(self, p: dict[str, Any], key: str) -> Message:
        text = str(p.get("text") or "").strip()
        if len(text) > MAX_TEXT:
            raise ValueError(f"keep a message under {MAX_TEXT} characters")
        footage, refs, ranges = _strings(p.get("footage")), _strings(p.get("refs")), _ranges(p.get("ranges"))
        if not (text or footage or refs or any(r.get("note") for r in ranges)):
            raise ValueError("say what to change in that part" if ranges else "write a message, or add a video")
        style = p.get("style")
        if p.get("thread"):
            t = self.store.thread(str(p["thread"]))
        else:
            said = text or next((str(r["note"]) for r in ranges if r.get("note")), "")
            title = answer.title_from(said) if said else Path((footage or refs)[0]).stem[:48] or "New edit"
            t = self.store.create_thread(title)
        if style is not None and str(style) != t.style:  # picked in the strip: for this chat only
            t = self.store.update_thread(t.id, style=str(style))
        parts: list[Part] = []
        if footage or refs:
            parts.append({"type": "files", "footage": footage, "refs": refs})
        if ranges:
            parts.append({"type": "range", "ranges": ranges})
        if text:
            parts.append({"type": "text", "text": text})
        if key:
            parts[0]["key"] = key
        return self.store.add_message(t.id, "user", parts)

    def act(self, p: dict[str, Any]) -> dict[str, Any]:
        """A button under a message: `action` with `args`, on the message's own part."""
        from .handlers import ACTIONS

        m = self.store.message(str(p["message"]))
        action = str(p.get("action"))
        if action not in ACTIONS:
            raise ValueError("there's no button like that")
        args: dict[str, Any] = dict(p.get("args") or {})

        def do() -> None:
            with self._locks[m.thread_id]:
                try:
                    ACTIONS[action](self, self.store.thread(m.thread_id), self.store.message(m.id), args)
                except Exception:  # noqa: BLE001 - said in the chat, details in the log
                    log.exception("chat action failed", extra={"action": action})
                    self.say(m.thread_id, answer.BROKE)

        self._run(do)
        return {"ok": True}

    def chat_of(self, job_id: str) -> str | None:
        """The chat that's waiting for this job, for its notification."""
        return next((m.thread_id for m in self.store.messages_for_job(job_id)), None)

    def stop(self, p: dict[str, Any]) -> dict[str, Any]:
        """Stop everything this chat is doing or waiting to do."""
        thread_id = str(p["thread"])
        with self._locks[thread_id]:
            return {"stopped": self.halt(thread_id)}

    def versions(self, p: dict[str, Any]) -> dict[str, Any]:
        """Every version of the chat's edit, for the list under its title."""
        t = self.store.thread(str(p["thread"]))
        return {"versions": self.facts.versions(t.current) if t.current else []}

    def use_version(self, p: dict[str, Any]) -> dict[str, Any]:
        """One picked from that list: the same as asking for it."""
        from .changes import pick_version

        thread_id, version = str(p["thread"]), int(p["version"])
        with self._locks[thread_id]:
            pick_version(self, self.store.thread(thread_id), version)
        return self.versions(p)

    def rename(self, p: dict[str, Any]) -> dict[str, Any]:
        t = self.store.set_title(str(p["id"]), str(p.get("title") or ""), by_user=True)
        self._tell_thread(t)
        return self.summary(t)

    def delete(self, p: dict[str, Any]) -> dict[str, Any]:
        """The chat goes; its edits and videos stay."""
        thread_id = str(p["id"])
        with self._locks[thread_id]:
            self.halt(thread_id)
            self.store.delete_thread(thread_id)
        self._publish({"thread": thread_id, "type": "deleted"})
        return {"ok": True}

    # ------------------------------------------------------------- answering

    def _answer(self, thread_id: str, m: Message, redo: Route | None = None) -> None:
        with self._locks[thread_id]:
            t0 = time.monotonic()
            try:
                turn = self._turn(self.store.thread(thread_id), m, redo)
                log.info(
                    "chat message",
                    extra={"intent": turn.route.intent, "source": turn.route.source, "sure": turn.route.sure},
                )
                if turn.route.intent != "answer" and _aside(turn.thread):
                    turn = replace(turn, thread=self.state(thread_id, ask=None))
                if not turn.route.sure:
                    self._ask_which(turn)
                else:
                    self._handle(turn)
            except KeyError as err:
                if err.args == (thread_id,):  # the chat was deleted meanwhile
                    return
                log.exception("chat reply failed")
                self.say(thread_id, answer.BROKE)
            except Exception:  # noqa: BLE001 - an unanswered message is worse than a plain apology
                log.exception("chat reply failed")
                self.say(thread_id, answer.BROKE)
            finally:
                log.info("chat replied", extra={"s": round(time.monotonic() - t0, 3)})

    def again(self, m: Message, redo: Route, reply: Turn, *, more: str = "") -> None:
        """Answer an earlier message now that `reply` settled a question about it. `more`: what they added in
        words. Videos added to the reply count too, over the ones from before."""
        turn = self._turn(self.store.thread(reply.thread.id), m, redo)
        turn = replace(
            turn,
            text=f"{turn.text}, {more}" if more else turn.text,
            footage=reply.footage or turn.footage,
            refs=reply.refs or turn.refs,
            twitch=reply.twitch or turn.twitch,
            replay=reply.replay or turn.replay,
        )
        self._handle(turn)

    def _handle(self, turn: Turn) -> None:
        if turn.replay and not is_chat(Path(turn.replay)):
            self.say(turn.thread.id, answer.not_a_chat(Path(turn.replay).name))
            return
        if not fetch_first(self, turn):
            self._handlers[turn.route.intent](self, turn)

    def answer_as(self, thread_id: str, message_id: str, redo: Route) -> None:
        """Answer an earlier message now that what it was waiting for is there."""
        try:
            m = self.store.message(message_id)
        except KeyError:
            return
        self._handle(self._turn(self.store.thread(thread_id), m, redo))

    def _turn(self, t: Thread, m: Message, redo: Route | None = None) -> Turn:
        none: Part = {}
        files = next((x for x in m.parts if x["type"] == "files"), none)
        text = next((str(x["text"]) for x in m.parts if x["type"] == "text"), "")
        refs, twitch = _twitch(_strings(files.get("refs")))
        replay = next((r for r in refs if _is_replay(r)), None)
        refs = [r for r in refs if not _is_replay(r)]
        text, links = _links(text)
        more, link = _twitch(links)
        ranges: list[dict[str, Any]] = [r for x in m.parts if x["type"] == "range" for r in x["ranges"]]
        clips, refs = split_links(text, [*refs, *more])
        turn = Turn(
            t, m, Route("help"), text, _strings(files.get("footage")), refs, twitch or link, replay, ranges, clips,
            len(clips),
        )  # fmt: skip
        ctx = self.context(t, turn)
        r = redo or route(text, ctx)
        made: list[dict[str, Any]] = t.state.get("made") or []
        if r.intent in ABOUT_ONE and (i := one_of(text, len(made))) is not None:
            version = self.facts.store.current(str(made[i]["job"]), str(made[i]["deliverable"])) or made[i]["version"]
            t = self.store.update_thread(t.id, current={**made[i], "version": version})
            turn = replace(turn, thread=t)
        if not r.sure:
            r = settle(text, ctx, r, self._router())
        if clips and not text and redo is None:  # a clip and nothing else: edit it
            r = Route("edit")
        return here(self, replace(turn, route=r))

    def context(self, t: Thread, turn: Turn | None = None) -> Context:
        from .changes import busy, open_plan
        from .styles import last_change

        s = t.state
        ask: dict[str, Any] = s.get("ask") or {}
        options: Sequence[dict[str, Any]] = ask.get("options") or []
        listed: Sequence[Any] = s.get("listed") or []
        clips: dict[str, Any] = s.get("clips") or {}
        shown: Sequence[Any] = clips.get("shown") or []
        return Context(
            edit_open=t.current is not None,
            has_range=bool(turn and turn.ranges),
            plan_open=open_plan(self, t) is not None,
            fill_open=bool(ask.get("fill")),
            clips=len(shown),
            made=len(s.get("made") or []),
            listed=len(listed),
            options=[str(o["label"]) for o in options],
            aside=_aside(t),
            styles=[(str(r["slug"]), str(r["name"])) for r in self.call("presets.list", {})["presets"]],
            style_changed=last_change(self, t) is not None,
            offered=bool(s.get("offered")),
            working=bool(s.get("job") or s.get("waiting")),
            changing=busy(self, t),
            footage_added=bool(turn and (turn.footage or turn.clips)),
            refs_added=bool(turn and turn.refs),
        )

    def _ask_which(self, turn: Turn) -> None:
        question, options = answer.which_did_you_mean(self.context(turn.thread, turn), turn.route.intent)
        self.ask(turn, question, [{"label": label, "intent": intent} for label, intent in options])

    # ------------------------------------------------------------- for the handlers

    def say(self, thread_id: str, text: str, *parts: Part, **extra: Any) -> Message:
        """An editor message. `extra` goes on the text part: `suggest` (buttons that send their words),
        `actions` (buttons that do something), `options` (the choices of a question)."""
        every: list[Part] = [*([{"type": "text", "text": text, **extra}] if text else []), *parts]
        if ends := self._closing.get(thread_id):  # so a restart can tell that this ending has been written up
            every[0] = {**every[0], "ends": ends}
        m = self.store.add_message(thread_id, "editor", every)
        self._tell_message(m)
        return m

    def ask(
        self, turn: Turn, question: str, options: Sequence[dict[str, Any]], *, fill: dict[str, Any] | None = None
    ) -> None:
        """One short question. Each option: {label, intent, args?, text?}: what to do with the message that led
        here once it's chosen. `fill`: there's nothing to choose from, and their next words are the answer."""
        waiting = {"message": turn.message.id, "options": list(options), **({"fill": fill} if fill else {})}
        self.state(turn.thread.id, ask=waiting, offered=False)
        self.say(turn.thread.id, question, **({"options": [str(o["label"]) for o in options]} if options else {}))

    def offer(
        self, thread_id: str, question: str, options: Sequence[dict[str, Any]], *, fill: dict[str, Any] | None = None
    ) -> None:
        """A question nobody has to answer, like `ask`. It's forgotten as soon as they talk about something else."""
        last = next(m for m in reversed(self.store.messages(thread_id)) if m.role == "user")
        waiting = {"message": last.id, "options": list(options), "aside": True, **({"fill": fill} if fill else {})}
        self.state(thread_id, ask=waiting)
        self.say(thread_id, question, **({"options": [str(o["label"]) for o in options]} if options else {}))

    def state(self, thread_id: str, *, touch: bool = True, **changes: Any) -> Thread:
        t = self.store.thread(thread_id)
        merged = {k: v for k, v in {**t.state, **changes}.items() if v not in (None, [], {}, False)}
        return self.store.update_thread(thread_id, touch=touch, state=merged)

    def start(self, thread_id: str, text: str, method: str, params: dict[str, Any], say: dict[str, Any]) -> bool:
        """Say what's about to happen and start the job, or line it up behind the one this chat is on.
        `say`: the words for its steps (`steps.labels`)."""
        t = self.store.thread(thread_id)
        part: Part = {"type": "work", "method": method, "params": params, "say": say}
        if t.state.get("job"):
            m = self.say(thread_id, f"{text} {answer.waiting()}".strip(), {**part, "waiting": True})
            waiting: list[str] = [*(t.state.get("waiting") or []), m.id]
            self._tell_thread(self.state(thread_id, waiting=waiting))
            return True
        try:
            job, outside = self._submit(method, params)
        except (ValueError, KeyError, OSError) as err:
            log.info("chat job refused", extra={"method": method, "error": type(err).__name__})
            self.say(thread_id, answer.refused(str(err)))
            return False
        self.say(thread_id, text, {**part, "job_id": job["id"], "outside": outside})
        self._tell_thread(self.state(thread_id, job=job["id"]))
        self._caught_up(thread_id, job["id"])
        return True

    def _submit(self, method: str, params: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        """The job, and whether it was already there without a chat (started from Jobs): that one isn't ours to
        stop."""
        asked_at = time.time()
        job = self.call(method, params)
        return job, job["created_at"] < asked_at and not self.store.messages_for_job(str(job["id"]))

    def _caught_up(self, thread_id: str, job_id: str) -> None:
        """A job can end before a message points at it, and then its event found nobody."""
        try:
            job = self.call("jobs.get", {"id": job_id})
        except KeyError:
            return
        if job["state"] in OVER:
            self._ended(job, only=thread_id)

    def go_on(self, thread_id: str) -> None:
        """Start what's waiting, if nothing else is being made."""
        self._next(thread_id)

    def halt(self, thread_id: str, *, waiting_too: bool = True) -> int:
        """Cancel this chat's running job, and the waiting ones. How many there were. A job that another chat is
        also waiting for goes on for that one, one started from Jobs just goes on, and one that finished a moment
        ago is written up instead."""
        t = self.store.thread(thread_id)
        n = 0
        closed: list[Part] = []
        waiting: list[str] = (t.state.get("waiting") or []) if waiting_too else []
        for mid in waiting:
            for m, i, _part in self._works(mid):
                self.store.update_part(m.id, i, waiting=False, stopped=True, ended=True)
                self._tell_message(self.store.message(m.id))
                closed.append(_part)
            n += 1
        t = self.state(thread_id, waiting=None) if waiting_too else t
        job = str(t.state.get("job") or "")
        if job:
            every = [(m, i, x) for m in self.store.messages_for_job(job)
                     for i, x in enumerate(m.parts) if x.get("job_id") == job]  # fmt: skip
            follow = [(m, i, x) for m, i, x in every if not x.get("ended")]
            if all(m.thread_id == thread_id for m, _, _ in follow) and not any(x.get("outside") for _, _, x in every):
                try:
                    got = self.call("jobs.cancel", {"id": job})
                except (ValueError, KeyError):
                    got = {"state": "cancelled"}
                if got["state"] in ("done", "failed"):
                    self._ended(got, only=thread_id)
                    return n
            n += 1
            for m, i, x in follow:
                if m.thread_id == thread_id:
                    closed.append(x)
                    self.store.update_part(m.id, i, ended=True, stopped=True)
                    self._tell_message(self.store.message(m.id))
        self._tell_thread(self.state(thread_id, job=None))
        for x in closed:
            self._close(thread_id, x)
        return n

    def _close(self, thread_id: str, part: Part) -> None:
        if (closer := self._closers.get(str(part["method"]))) is not None:
            closer(self, self.store.thread(thread_id), part)

    def answer_later(self, thread_id: str, messages: Sequence[str]) -> None:
        """Messages that had to wait for the work to be over."""
        for mid in messages:
            try:
                m = self.store.message(mid)
            except KeyError:
                continue
            self._run(lambda m=m: self._answer(thread_id, m))

    def _works(self, message_id: str) -> list[tuple[Message, int, Part]]:
        try:
            m = self.store.message(message_id)
        except KeyError:
            return []
        return [(m, i, p) for i, p in enumerate(m.parts) if p["type"] == "work"]

    # ------------------------------------------------------------- jobs

    def hear(self, ev: dict[str, Any]) -> None:
        """`on_job_event` without making the engine wait: a chat that's busy thinking must not hold up everyone
        else's events. An ending waits for its chat to be free, so it doesn't stand in line with the rest."""
        if ev["type"] in OVER:
            self._run(lambda: self._heard(ev))
        else:
            self._events.submit(self._heard, ev)

    def _heard(self, ev: dict[str, Any]) -> None:
        try:
            self.on_job_event(ev)
        except Exception:  # noqa: BLE001 - nobody is waiting for this, so it has to be in the log
            log.exception("chat job event failed", extra={"job": ev.get("job_id"), "type": ev.get("type")})

    def on_job_event(self, ev: dict[str, Any]) -> None:
        """Every job event of the engine. Ours are the jobs a message points at."""
        job_id, kind = str(ev["job_id"]), str(ev["type"])
        if kind in ("progress", "held", "resumed", "claimed"):
            now = time.monotonic()
            if kind == "progress" and now - self._drawn.get(job_id, 0.0) < PROGRESS_EVERY_S:
                return
            self._drawn[job_id] = now
            with self._draw:
                for m in self.store.messages_for_job(job_id):
                    for i, part in enumerate(m.parts):
                        if part.get("job_id") == job_id and not part.get("ended"):
                            self._publish({"thread": m.thread_id, "type": "work", "message": m.id, "index": i,
                                           "view": self._work(part)})  # fmt: skip
        elif kind in ("done", "failed", "cancelled"):
            self._drawn.pop(job_id, None)
            self._ended(self.call("jobs.get", {"id": job_id}))

    def _ended(self, job: dict[str, Any], *, only: str | None = None) -> None:
        """`only`: the chat whose lock is held. Another chat with the same job hears about it from the job's own
        event: taking its lock from here could leave two chats waiting for each other."""
        for m in self.store.messages_for_job(str(job["id"])):
            if only is not None and m.thread_id != only:
                continue
            with self._locks[m.thread_id]:
                try:
                    self._end_one(job, self.store.message(m.id))
                except KeyError:  # the chat was deleted meanwhile
                    continue

    def _end_one(self, job: dict[str, Any], m: Message) -> None:
        """Write up how a job ended. The reply is stored before the job is marked as dealt with, and names the
        job, so being stopped halfway neither loses the reply nor writes it twice."""
        for i, part in enumerate(m.parts):
            if part.get("job_id") != job["id"] or part.get("ended"):
                if part.get("job_id") == job["id"] and part.get("stopped") and part["say"].get("plan"):
                    self.redraw(str(part["say"]["plan"]))  # it had got further than Stop knew, and was taken back
                continue  # not this one, or already written up (an event and a restart can both arrive here)
            t = self.store.thread(m.thread_id)
            self._tell_message(m)
            if not any(x.get("ends") == job["id"] for later in self.store.messages(t.id) for x in later.parts):
                self._closing[t.id] = str(job["id"])
                try:
                    if job["state"] == "done" and job["kind"] in self._enders:
                        self._enders[job["kind"]](self, t, m, part, job)
                    elif job["state"] == "failed":
                        log.info("chat job failed", extra={"job": job["id"], "kind": job["kind"]})
                        self.say(t.id, answer.failed(job.get("error")), actions=[{"id": "retry", "label": "Try again"}])
                except Exception:  # noqa: BLE001
                    log.exception("chat job write-up failed", extra={"job": job["id"]})
                    self.say(t.id, answer.BROKE)
                finally:
                    self._closing.pop(t.id, None)
            self.store.update_part(m.id, i, ended=True)
            if self.store.thread(t.id).state.get("job") == job["id"]:
                self.state(t.id, job=None)
            self._close(t.id, part)
            self._next(t.id)

    def _next(self, thread_id: str) -> None:
        """Start the next request this chat has waiting."""
        t = self.store.thread(thread_id)
        waiting: list[str] = list(t.state.get("waiting") or [])
        if t.state.get("job") or not waiting:
            self._tell_thread(t)
            return
        mid = waiting.pop(0)
        works = [w for w in self._works(mid) if not w[2].get("ended")]
        if not works:
            self.state(thread_id, waiting=waiting)
            self._next(thread_id)
            return
        for m, i, part in works:
            try:
                if part.get("job_id"):  # started, and then the engine was stopped before it left the line
                    job, outside = self.call("jobs.get", {"id": part["job_id"]}), bool(part.get("outside"))
                else:
                    job, outside = self._submit(str(part["method"]), dict(part["params"]))
            except (ValueError, KeyError, OSError) as err:
                self.state(thread_id, waiting=waiting)
                self.store.update_part(m.id, i, waiting=False, stopped=True, ended=True)
                self._tell_message(self.store.message(m.id))
                self.say(thread_id, answer.refused(str(err)))
                self._close(thread_id, part)
                self._next(thread_id)
                return
            # it stays in line until its job is linked: asking for the same job again gives the same job
            self.store.update_part(m.id, i, waiting=False, job_id=job["id"], outside=outside)
            self.state(thread_id, job=job["id"], waiting=waiting)
            self._tell_message(self.store.message(m.id))
            self._tell_thread(self.store.thread(thread_id))
            self._caught_up(thread_id, job["id"])

    # ------------------------------------------------------------- starting up

    def resume(self) -> None:
        """After a restart: pick up every job a chat was following, and close what can't be picked up."""
        from .changes import settle_applying

        self._adopt_old_edits()
        for m in self.store.messages_with_part("work"):
            for part in m.parts:
                if part["type"] != "work" or part.get("ended") or not part.get("job_id"):
                    continue
                try:
                    job = self.call("jobs.get", {"id": part["job_id"]})
                except KeyError:
                    job = {"id": part["job_id"], "kind": "", "state": "failed", "error": "the job is gone"}
                if job["state"] not in ACTIVE:
                    self._ended(job)
        settle_applying(self)
        for found in self.store.threads(limit=100_000):
            with self._locks[found.id]:
                t = self.store.thread(found.id)
                job = t.state.get("job")
                if job and not any(x.get("job_id") == job and not x.get("ended")
                                   for m in self.store.messages_for_job(str(job)) for x in m.parts):  # fmt: skip
                    t = self.state(t.id, touch=False, job=None)
                if t.state.get("waiting") and not t.state.get("job"):
                    self._next(t.id)
                later: list[str] = self.store.thread(t.id).state.get("later") or []
                if later and not self.store.thread(t.id).state.get("job"):
                    self.state(t.id, touch=False, later=None)
                    self.answer_later(t.id, later)
                    continue
                last = self.store.messages(t.id, limit=1)
                if last and last[0].role == "user" and last[0].created_at < self._born:
                    self.say(t.id, answer.RESTARTED)

    def _adopt_old_edits(self) -> None:
        """The first time the chat runs: a chat for each edit and clip made before there were chats, and for the
        ones still being made."""
        if self.store.get_meta("adopted_edits"):
            return
        from .edits import finished_parts, from_build

        jobs: list[dict[str, Any]] = self.call("jobs.list", {"limit": 100_000})
        for job in reversed([j for j in jobs if j["kind"] in ("edit", "build")]):
            active = job["state"] in ACTIVE
            result = from_build(job)
            made: list[dict[str, Any]] = result.get("deliverables") or []
            if not active and not (job["state"] == "done" and made):
                continue
            p: dict[str, Any] = job["params"]
            asked = str(p.get("guidance") or "").strip()
            title = "" if active else str(made[0].get("title") or "")
            used = _strings(p.get("footage")) or _strings([p.get("footage") or p.get("vod") or ""])
            t = self.store.create_thread(title or answer.title_from(asked), style=result.get("style"), footage=used,
                                         created_at=job["created_at"])  # fmt: skip
            self.store.add_message(t.id, "user", [{"type": "text", "text": asked or "Make an edit"}],
                                   created_at=job["created_at"])  # fmt: skip
            if active:  # `resume` follows it from here, like one that was started in a chat
                method = "edit.start" if job["kind"] == "edit" else "build.submit"
                work: Part = {"type": "work", "method": method, "params": p, "say": {}, "job_id": job["id"]}
                self.store.add_message(t.id, "editor", [work], created_at=job["created_at"])
                self.state(t.id, touch=False, job=job["id"])
                continue
            parts, current = finished_parts(result)
            self.store.add_message(t.id, "editor", [{"type": "text", "text": answer.done(result)}, *parts],
                                   created_at=job["updated_at"])  # fmt: skip
            self.store.update_thread(t.id, touch=False, current=current)
        self.store.set_meta("adopted_edits", "1")

    # ------------------------------------------------------------- what the panel draws

    def summary(self, t: Thread) -> dict[str, Any]:
        return {
            "id": t.id,
            "title": t.title,
            "updated_at": t.updated_at,
            "working": bool(t.state.get("job") or t.state.get("waiting")),
            "style": t.style,
            "current": t.current,
        }

    def source(self, t: Thread | None) -> dict[str, Any]:
        """What the next message will use, for the strip."""
        from .edits import usual_footage

        return usual_footage(self, t).to_json()

    def view(self, m: Message) -> dict[str, Any]:
        """A message with everything the panel needs to draw it."""
        return {
            "id": m.id,
            "thread": m.thread_id,
            "role": m.role,
            "created_at": m.created_at,
            "parts": [self._part(p) for p in m.parts],
        }

    def _part(self, p: Part) -> dict[str, Any]:
        kind = p["type"]
        if kind == "work":
            return {"type": kind, "job_id": p.get("job_id"), "view": self._work(p)}
        if kind == "result":
            return {**p, "view": self.facts.edit(p)}
        if kind == "plan":
            from .changes import plan_view

            return plan_view(self, p)
        if kind == "clips":
            from .clips import view

            return view(self, p)
        if kind == "files":
            return {
                "type": kind,
                "files": [*[self._file(f) for f in _strings(p.get("footage"))],
                          *[self._file(r, ref=True) for r in _strings(p.get("refs"))]],
            }  # fmt: skip
        return dict(p)

    def _file(self, path: str, *, ref: bool = False) -> dict[str, Any]:
        out: dict[str, Any] = {"name": Path(path).name or path, "meta": "Style to copy" if ref else "", "ref": ref}
        if path.startswith("http"):
            meta = "Twitch clip" if clip_slug(path) else out["meta"]
            return {**out, "name": path.split("://", 1)[-1][:80], "meta": meta}
        if ref and _is_replay(path):
            return {**out, "meta": "Chat from this stream"}
        if not ref:
            try:
                f = Path(path)
                length = None if f.is_dir() else self.facts.video(path).duration_s
                out["meta"] = "Folder" if f.is_dir() else answer.clock(length) if length else ""
            except OSError:
                out["meta"] = "Moved or deleted"
        return out

    def _work(self, p: Part) -> dict[str, Any]:
        if p.get("stopped"):
            return {"steps": [], "eta": "", "paused": False, "summary": answer.STOPPED, "over": True}
        job: dict[str, Any] = {"kind": _kind(str(p["method"])), "state": "queued"}
        paused = False
        if p.get("job_id"):
            try:
                job = self.call("jobs.get", {"id": p["job_id"]})
            except KeyError:
                job["state"] = "failed"
            paused = job["state"] in ACTIVE and self.paused()
            if job["state"] == "queued" and not paused:
                job["behind"] = bool(self.call("jobs.list", {"states": ["running"], "limit": 1}))
        ran = time.time() - float(job["created_at"]) if job.get("created_at") else None
        return steps.view(job, dict(p.get("say") or {}), paused=paused, running_s=ran)

    # ------------------------------------------------------------- events

    def _tell_message(self, m: Message) -> None:
        with self._draw:
            self._publish({"thread": m.thread_id, "type": "message", "message": self.view(m)})

    def _tell_thread(self, t: Thread) -> None:
        self._publish({"thread": t.id, "type": "thread", "summary": self.summary(t)})

    def tell(self, thread_id: str) -> None:
        self._tell_thread(self.store.thread(thread_id))

    def redraw(self, message_id: str) -> None:
        self._tell_message(self.store.message(message_id))


_KINDS = {"edit.start": "edit", "index.submit": "index", "clips.find": "chat.clips", "presets.learn": "learn"}


def _aside(t: Thread) -> bool:
    ask: dict[str, Any] = t.state.get("ask") or {}
    return bool(ask.get("aside"))


def _kind(method: str) -> str:
    return _KINDS.get(method, method)


def _strings(value: Any) -> list[str]:
    raw: list[Any] = list(value) if isinstance(value, list | tuple) else []  # pyright: ignore[reportUnknownArgumentType]
    return list(dict.fromkeys(str(x).strip() for x in raw if str(x).strip()))[:MAX_ADDED]


def _ranges(value: Any) -> list[dict[str, Any]]:
    """Parts of an edit picked in the panel or in Resolve: {in_s, out_s, note?, job?, deliverable?,
    version?}. `version` is the one it was picked in: its times mean nothing in another."""
    raw: list[Any] = list(value) if isinstance(value, list) else []  # pyright: ignore[reportUnknownArgumentType]
    out: list[dict[str, Any]] = []
    for r in raw[:MAX_ADDED]:
        a, b = float(r["in_s"]), float(r["out_s"])
        if not 0 <= a < b:
            raise ValueError("that part has no length")
        keep: dict[str, Any] = {k: str(r[k]) for k in ("job", "deliverable") if r.get(k)}
        if r.get("version") is not None:
            keep["version"] = int(r["version"])
        note = str(r.get("note") or "").strip()[:MAX_TEXT]
        out.append({"in_s": round(a, 3), "out_s": round(b, 3), **keep, **({"note": note} if note else {})})
    return out


def _links(text: str) -> tuple[str, list[str]]:
    """(the message without its links, the links): a pasted link is something added, not something said."""
    import re

    found = re.findall(r"https?://[^\s<>\"]+", text)
    for u in found:
        text = text.replace(u, " ")
    return re.sub(r"\s+", " ", text).strip(), [u.rstrip(".,)") for u in found]


def _is_replay(ref: str) -> bool:
    """A saved chat, not a video whose style to copy."""
    return not ref.startswith("http") and ref.lower().endswith((".json", ".jsonl"))


def _twitch(links: list[str]) -> tuple[list[str], str | None]:
    """A twitch.tv/videos link is the stream's own page (its chat and markers), never a style to copy."""
    import re

    page = next((u for u in links if re.match(r"https?://(?:www\.|m\.)?twitch\.tv/videos/\d+", u)), None)
    return [u for u in links if u != page], page
