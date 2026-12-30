"""Changing an edit: planning it, applying it, going back, and what the user asks about it (spec §5, milestone 3).

A change is planned first and shown (PlanPreview). Nothing about the edit changes until it's applied, and applying
makes a new version, so every change can be taken back. What a plan is worth now (open, being made, applied, out of
date) is never stored: `plan_status` reads it from the edit's own versions, so it can't disagree with them.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Mapping, Sequence
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from polish.grammar import parse
from polish.intent import KIND_OF

from . import answer
from .refer import NUM, norm, number
from .route import Route
from .split import Ask, own_words, past_end, split
from .store import Message, Part, Thread
from .styles import suggest

if TYPE_CHECKING:
    from .service import ChatService, Turn

log = logging.getLogger("chat.changes")

SHORT_REPLY = 8  # words
AskJson = dict[str, Any]  # {text, said, in_s, out_s, answers, maybe}


# ------------------------------------------------------------------ which edit, which part


def edit_of(svc: ChatService, turn: Turn) -> dict[str, Any] | None:
    """The edit this message is about, at the version that's current now. A part picked in Resolve names its own."""
    t = turn.thread
    picked = next((r for r in turn.ranges if r.get("job")), None)
    cur = dict(t.current or {})
    elsewhere = picked and (picked["job"], picked["deliverable"]) != (cur.get("job"), cur.get("deliverable"))
    if picked and elsewhere:
        cur = {"job": str(picked["job"]), "deliverable": str(picked["deliverable"])}
    if not cur:
        return None
    version = svc.facts.store.current(str(cur["job"]), str(cur["deliverable"]))
    if version is None:
        return None
    cur = {**cur, "version": version}
    if cur != t.current:
        svc.store.update_thread(t.id, current=cur)
    return cur


def _length(svc: ChatService, cur: dict[str, Any]) -> float:
    ir = svc.facts.load(str(cur["job"]), str(cur["deliverable"]), int(cur["version"]))
    return ir.duration / float(ir.timeline.fps) if ir else 0.0


def _json(a: Ask, span: tuple[float, float] | None = None) -> AskJson:
    s = a.span or span
    out: AskJson = {"text": a.text, "said": a.said, "in_s": s[0] if s else None, "out_s": s[1] if s else None}
    if a.maybe:
        out["maybe"] = list(a.maybe)
    return {**out, "spoken": "point" if a.point else "part"} if a.span else out


def _placed(svc: ChatService, cur: dict[str, Any], a: AskJson) -> AskJson:
    """The ask as the planner gets it. People say times roughly, so a spoken one never cuts a caption in two, and a
    single time means the whole zoom, sound or picture that's there. A part picked on the timeline is exact."""
    keep = {k: a[k] for k in ("text", "in_s", "out_s", "answers") if a.get(k) is not None}
    if not a.get("spoken"):
        return keep
    kinds = {KIND_OF[i.target] for i in parse(a["text"]) or [] if i.target in KIND_OF} - {"music"}
    kinds = kinds if a["spoken"] == "point" else kinds & {"caption"}
    lo, hi = svc.facts.whole_items(cur, float(a["in_s"]), float(a["out_s"]), kinds)
    return {**keep, "in_s": lo, "out_s": hi}


def asks_in(
    text: str,
    ranges: Sequence[dict[str, Any]],
    duration: float,
    known: Mapping[str, str] | None = None,
) -> list[AskJson]:
    """What the message and the notes on its parts ask for. Words without a part of their own are about the parts
    that came without a note, or else about the whole edit."""
    out: list[AskJson] = []
    bare: list[tuple[float, float]] = []
    for r in ranges:
        span = (float(r["in_s"]), float(r["out_s"]))
        if note := str(r.get("note") or "").strip():
            out += [_json(a, span) for a in split(note, duration, known)]
        else:
            bare.append(span)
    said = split(text, duration, known) if text else []
    if out and not bare and not any(parse(a.text) for a in said):
        said = []  # "do these", next to parts that say it all
    for a in said:
        if a.span is None and bare:
            out += [_json(a, span) for span in bare]
        else:
            out.append(_json(a))
    return out


# ------------------------------------------------------------------ planning


def do_change(svc: ChatService, turn: Turn) -> None:
    cur = edit_of(svc, turn)
    if cur is None:
        svc.say(turn.thread.id, answer.NO_EDIT)
        return
    if busy(svc, turn.thread):  # planned now, it would miss the change that's still being made
        later: list[str] = [*(turn.thread.state.get("later") or []), turn.message.id]
        svc.state(turn.thread.id, later=list(dict.fromkeys(later)))
        svc.say(turn.thread.id, answer.ONE_AT_A_TIME)
        return
    if turn.args.get("asks"):  # a question about it was just answered
        if turn.args.get("on") != _where(cur):
            svc.say(turn.thread.id, answer.EDIT_MOVED)
            return
        plan(svc, turn, cur, list(turn.args["asks"]))
        return
    if turn.args.get("length"):
        from .edits import do_same_moment

        do_same_moment(svc, turn)
        return
    first = svc.facts.first_of(cur)
    old = next((r["version"] for r in turn.ranges if r.get("version") not in (None, cur["version"])), None)
    if old is not None:
        svc.say(turn.thread.id, answer.other_version(old - first + 1, int(cur["version"]) - first + 1))
        return
    duration = _length(svc, cur)
    for text in (turn.text, *(str(r.get("note") or "") for r in turn.ranges)):
        if (t := past_end(text, duration)) is not None:
            svc.say(turn.thread.id, answer.past_the_end(t, duration))
            return
    found = essentials(svc, turn, cur)
    more = bool(found["asked"] or str(found["rest"]).strip())
    if found["adds"] and not more and turn.thread.current and turn.thread.current.get("footage"):
        from .edits import do_same_moment  # what an edit doesn't have at all comes from making it again

        do_same_moment(svc, turn)
        return
    rest = str(found["rest"]) if found["asked"] or found["adds"] else turn.text
    asks: list[AskJson] = [*found["parts"], *asks_in(rest, turn.ranges, duration, svc.store.wording())]
    vague = [a for a in asks if a["in_s"] is None and _cuts_all(a)]
    asks = [a for a in asks if a not in vague]
    notes = answer.not_there(found["missing"], too_much=bool(found["too_much"]), vague=[str(a["said"]) for a in vague])
    if found["adds"]:
        notes.append(answer.made_without(found["adds"]))
    before = open_plan(svc, turn.thread)
    was: list[AskJson] = (before[1].get("asks") or []) if before and _where(before[1]) == _where(cur) else []
    spared = _spared(was, found["stay"])
    if not asks and len(spared) < len(was):  # "don't cut the wall", with that cut in the open plan
        if spared:
            plan(svc, turn, cur, spared, notes=[answer.STAYS_IN, *notes])
        else:
            drop_plan(svc, turn.thread)
            svc.say(turn.thread.id, " ".join([answer.STAYS_IN, *notes]))
        return
    if not notes and not asks and found["asked"]:  # "don't cut the part where I scream"
        svc.say(turn.thread.id, answer.STAYS_IN)
        return
    if notes and not asks:
        point = [answer.HOW_TO_POINT] if found["missing"] or found["too_much"] or vague else []
        svc.say(turn.thread.id, " ".join([*notes, *point]))
        return
    if turn.args.get("replan"):
        asks = [*_kept(spared, asks), *asks]
    plan(svc, turn, cur, asks, notes=notes)


def essentials(svc: ChatService, turn: Turn, cur: dict[str, Any]) -> dict[str, Any]:
    """The edits people ask for most, found in this edit (`polish.essentials`). Parts picked on the timeline say where
    to look."""
    within = [[float(r["in_s"]), float(r["out_s"])] for r in turn.ranges if not str(r.get("note") or "").strip()]
    if not turn.text.strip():
        return {"parts": [], "missing": [], "stay": [], "adds": [], "rest": "", "asked": False, "too_much": False}
    got = svc.call("polish.essentials", {**_where(cur), "text": turn.text, "within": within})
    parts = [{**p, "group": f"{turn.message.id}:{p['group']}"} if "group" in p else p for p in got["parts"]]
    return {**got, "parts": parts}


def _cuts_all(a: AskJson) -> bool:
    """ "cut the boring parts", with nothing that says which: never all of it."""
    return any(i.target in ("footage", "any") and i.action in ("cut", "remove") for i in parse(a["text"]) or [])


def _where(x: dict[str, Any]) -> dict[str, Any]:
    return {k: x[k] for k in ("job", "deliverable", "version")}


def busy(svc: ChatService, t: Thread) -> bool:
    """A change to this chat's edit is being made, or is next in line."""
    ids = [m.id for m in svc.store.messages_for_job(str(t.state["job"]))] if t.state.get("job") else []
    waiting: list[str] = t.state.get("waiting") or []
    for mid in [*ids, *waiting]:
        try:
            parts = svc.store.message(mid).parts
        except KeyError:
            continue
        if any(p["type"] == "work" and p["method"] == "polish.apply" and not p.get("ended") for p in parts):
            return True
    return False


def _kept(before: Sequence[AskJson], now: Sequence[AskJson]) -> list[AskJson]:
    """What the open plan was already going to do, without what the new words say differently."""

    def about(a: AskJson) -> set[str]:  # a cut and "no pauses" can both be wanted
        return {f"{i.action} footage" if i.target == "footage" else i.target for i in parse(a["text"]) or []}

    def meet(a: AskJson, b: AskJson) -> bool:
        if a["in_s"] is None or b["in_s"] is None:
            return True
        return a["in_s"] < b["out_s"] and b["in_s"] < a["out_s"]

    return [a for a in before if not any(about(a) & about(b) and meet(a, b) for b in now)]


def _spared(asks: Sequence[AskJson], stay: Sequence[Sequence[float]]) -> list[AskJson]:
    """The plan without the cuts that would touch what has to stay. A change of several cuts goes as one."""

    def hit(a: AskJson) -> bool:
        return _cuts_all(a) and any(float(a["in_s"]) < s[1] and s[0] < float(a["out_s"]) for s in stay)

    groups = {a["group"] for a in asks if a.get("group") and hit(a)}
    return [a for a in asks if not hit(a) and a.get("group") not in groups]


def _guessed(a: AskJson) -> bool:
    """It was read as something its own words don't plainly say, so the plan shows the words next to it."""

    def does(text: str) -> set[tuple[str, str]]:
        return {(i.action, i.target) for i in parse(text) or []}

    return does(str(a["said"])) != does(str(a["text"]))


def _lines(changes: Sequence[dict[str, str]], asks: Sequence[AskJson]) -> list[dict[str, Any]]:
    """The plan's lines, each with the ask it answers and, when that was a guess, what was said. Cuts that are one
    change ("cut every um") are one line."""
    out: list[dict[str, Any]] = []
    groups: set[str] = set()
    for c in changes:
        n = int(c.get("part", 0))
        if group := asks[n].get("group"):
            if group not in groups:
                groups.add(group)
                out.append({"kind": "cut", "label": asks[n]["label"], "detail": asks[n]["detail"], "ask": n})
            continue
        line: dict[str, Any] = {**{k: v for k, v in c.items() if k != "part"}, "ask": n}
        out.append({**line, "said": asks[n]["said"]} if _guessed(asks[n]) else line)
    return out


def plan(
    svc: ChatService,
    turn: Turn,
    cur: dict[str, Any],
    asks: list[AskJson],
    *,
    into: Message | None = None,
    notes: Sequence[str] = (),
) -> None:
    """Plan the asks and show it, ask one question, or say why there's nothing to do. `into`: the message whose open
    plan this takes the place of, on the same card. `notes`: what else there is to say about it."""
    thread = turn.thread.id
    readable = [a for a in asks if parse(a["text"]) is not None]
    unread = [str(a["said"]) for a in asks if parse(a["text"]) is None]
    where = _where(cur)
    offers = _offers([a for a in asks if parse(a["text"]) is None], where)
    if not readable:
        svc.say(thread, answer.didnt_get_change(unread, offers=bool(offers)), **offers)
        return
    parts = [_placed(svc, cur, a) for a in readable]
    try:
        got = svc.call("polish.request", {**where, "parts": parts, "text": turn.text or "notes", "ai": False})
    except ValueError as err:
        log.info("change refused", extra={"error": type(err).__name__})
        svc.say(thread, answer.didnt_get_change(unread))
        return
    if got["kind"] == "ask":
        _ask(svc, turn, got, asks, readable, where)
        return
    if got["kind"] == "say":
        said_so = [answer.nothing_to_do(str(got["text"])), *answer.not_understood(unread)]
        svc.say(thread, " ".join([*said_so, *([answer.DID_YOU_MEAN] if offers else [])]), **offers)
        return
    if into is None:
        drop_plan(svc, turn.thread)
    said = {a["text"]: a["said"] for a in readable}
    skipped = [(str(said.get(s["ask"], s["ask"])), str(s["why"])) for s in got["skipped"]]
    part: Part = {
        "type": "plan",
        "plan_id": got["plan_id"],
        **where,
        "first": svc.facts.first_of(cur),
        "ops": (lines := _lines(got["changes"], readable)),
        "asks": readable,
        "left": [a for a in asks if parse(a["text"]) is None],
    }
    seconds = float(got["ripple"]) / svc.facts.fps(cur)
    text = answer.plan_says(len(lines), seconds, skipped, unread, offers=bool(offers))
    text = " ".join([text, *notes])
    if into is not None:
        old = _plan_in(into)
        svc.store.update_message(into.id, [{"type": "text", "text": text, **offers}, part])
        if old is not None:
            svc.call("polish.discard", {"plan_id": old[1]["plan_id"]})
        svc.redraw(into.id)
        return
    m = svc.say(thread, text, part, **offers)
    svc.state(thread, plan=m.id, ask=None, offered=None)


def _offers(unread: Sequence[AskJson], where: dict[str, Any]) -> dict[str, Any]:
    """What words that weren't read may mean, as buttons, and what they need when one is pressed (`meant`). With more
    than one of them each gets its likeliest two."""
    each = 3 if len(unread) == 1 else 2
    actions: list[dict[str, Any]] = []
    for i, a in enumerate(unread[:2]):
        maybe: list[str] = a.get("maybe") or []
        for words in maybe[:each]:
            label = answer.upper(words)
            if all(x["label"] != label for x in actions):
                actions.append({"id": "meant", "label": label, "args": {"ask": i, "means": words}})
    return {"actions": actions, "unread": list(unread), "on": where} if actions else {}


def meant(svc: ChatService, t: Thread, m: Message, args: dict[str, Any]) -> None:
    """ "Did you mean…": it joins what's planned already, and those words are read like that from now on."""
    from .service import Turn

    part = next((p for p in m.parts if p.get("unread")), None)
    button = next((b for b in part["actions"] if b["args"] == args), None) if part else None
    if part is None or button is None or t.current is None:
        return
    if part["on"] != _where(t.current):
        svc.say(t.id, answer.EDIT_MOVED)
        return
    if busy(svc, t):
        svc.say(t.id, answer.STILL_CHANGING)
        return
    unread: list[AskJson] = list(part["unread"])
    was = unread.pop(int(args["ask"]))
    ask: AskJson = {**{k: v for k, v in was.items() if k != "maybe"}, "text": str(args["means"])}
    if theirs := own_words(str(was["said"])):
        svc.store.learn_wording(t.id, theirs, str(args["means"]))
    before = open_plan(svc, t)
    kept = _kept(before[1].get("asks") or [], [ask]) if before and _where(before[1]) == part["on"] else []
    asked = next((x for x in reversed(svc.store.messages(t.id)) if x.role == "user"), m)
    plan(svc, Turn(t, asked, Route("change"), str(was["said"])), t.current, [*kept, ask, *unread])


def leave_out(svc: ChatService, t: Thread, m: Message, args: dict[str, Any]) -> None:
    """One line of the open plan isn't wanted: the same card without it. If those words were learned, they aren't
    any more."""
    from .service import Turn

    before = open_plan(svc, t)
    if before is None or before[0].id != m.id or t.current is None or _where(before[1]) != _where(t.current):
        svc.redraw(m.id)
        return
    p = before[1]
    asks: list[AskJson] = list(p["asks"])
    n = int(args["ask"])
    if args.get("plan_id") != p["plan_id"] or not 0 <= n < len(asks):  # pressed twice: the lines have moved up
        svc.redraw(m.id)
        return
    gone = asks.pop(n)
    asks = [a for a in asks if not gone.get("group") or a.get("group") != gone["group"]]
    if theirs := own_words(str(gone["said"])):
        svc.store.forget_wording([theirs])
    if not asks:
        drop_plan(svc, t)
        return
    asked = next((x for x in reversed(svc.store.messages(t.id)) if x.role == "user"), m)
    plan(svc, Turn(t, asked, Route("change"), ""), t.current, [*asks, *(p.get("left") or [])], into=m)
    after = _plan_in(svc.store.message(m.id))
    if after and after[1]["plan_id"] == p["plan_id"]:  # what's left makes no plan: this one has the line in it
        drop_plan(svc, svc.store.thread(t.id))


def _ask(
    svc: ChatService,
    turn: Turn,
    got: dict[str, Any],
    asks: list[AskJson],
    readable: list[AskJson],
    where: dict[str, Any],
) -> None:
    """Its question, with each choice being the same asks with that one settled."""
    which = readable[int(got.get("part") or 0)]
    at = next(i for i, a in enumerate(asks) if a is which)

    def settled(value: str) -> dict[str, Any]:
        before: dict[str, str] = which.get("answers") or {}
        done: AskJson = {**which, "answers": {**before, str(got["fill"]): value}}
        return {"asks": [*asks[:at], done, *asks[at + 1 :]], "on": where}

    question = answer.plain_question(str(got["question"]))
    options = [
        {"label": answer.upper(str(label)), "intent": "change", "args": settled(str(fill))}
        for label, fill in zip(got["labels"], got["fills"], strict=True)
    ]
    if options:
        svc.ask(turn, question, options)
    elif got.get("fill"):  # "What should the picture show?": whatever they write next
        svc.ask(turn, question, [], fill={"intent": "change", **settled("")})
    else:
        svc.say(turn.thread.id, question)


def filled(fill: dict[str, Any], text: str) -> dict[str, Any]:
    """The asks with the open question's answer in it."""
    asks: list[AskJson] = []
    for a in fill["asks"]:
        if a.get("slot"):
            asks.append({**a, "text": f"fill this slot with {text}", "said": text, "slot": None})
            continue
        blanks: dict[str, str] = a.get("answers") or {}
        asks.append({**a, "answers": {k: v or text for k, v in blanks.items()}} if blanks else a)
    return {"asks": asks, "on": fill["on"]}


# ------------------------------------------------------------------ an open plan


def plan_status(svc: ChatService, p: Part) -> str:
    """open | applying | applied | undone (made, but they went back) | discarded | expired."""
    if p.get("dropped"):
        return "discarded"
    job, deliv = str(p["job"]), str(p["deliverable"])
    made = svc.facts.made(job, deliv, str(p["plan_id"]))
    current = svc.facts.store.current(job, deliv)
    if made is not None:
        return "applied" if made in svc.facts.line_of(job, deliv, current) else "undone"
    if p.get("applying"):
        return "applying"
    if current != p["version"] or not svc.facts.planned(job, deliv, str(p["plan_id"])):
        return "expired"
    return "open"


def plan_view(svc: ChatService, p: Part) -> dict[str, Any]:
    """`n`: the version it became, as the user counts them. `undo`: it's the last change, so it can be taken back."""
    made = svc.facts.made(str(p["job"]), str(p["deliverable"]), str(p["plan_id"]))
    current = svc.facts.store.current(str(p["job"]), str(p["deliverable"]))
    return {
        **{k: p[k] for k in ("type", "plan_id", "job", "deliverable", "version", "ops")},
        "status": plan_status(svc, p),
        "n": made - int(p["first"]) + 1 if made is not None else None,
        "undo": made is not None and made == current,
    }


def _plan_in(m: Message) -> tuple[int, Part] | None:
    return next(((i, p) for i, p in enumerate(m.parts) if p["type"] == "plan"), None)


def open_plan(svc: ChatService, t: Thread) -> tuple[Message, Part] | None:
    """The plan the chat is waiting on an answer about."""
    if not t.state.get("plan"):
        return None
    try:
        m = svc.store.message(str(t.state["plan"]))
    except KeyError:
        return None
    found = _plan_in(m)
    return (m, found[1]) if found and plan_status(svc, found[1]) == "open" else None


def drop_plan(svc: ChatService, t: Thread) -> bool:
    """A new plan takes the place of the one that was open."""
    before = open_plan(svc, t)
    if before is None:
        return False
    m, p = before
    svc.call("polish.discard", {"plan_id": p["plan_id"]})
    found = _plan_in(m)
    assert found is not None
    svc.store.update_part(m.id, found[0], dropped=True)
    svc.state(t.id, plan=None)
    svc.redraw(m.id)
    return True


def do_apply(svc: ChatService, turn: Turn) -> None:
    before = open_plan(svc, turn.thread)
    if before is None:
        svc.say(turn.thread.id, answer.NO_PLAN)
        return
    apply_plan(svc, turn.thread, before[0], {})


def apply_plan(svc: ChatService, t: Thread, m: Message, args: dict[str, Any]) -> None:
    """The Apply button, or "yes"."""
    del args
    found = _plan_in(m)
    if found is None:
        return
    i, p = found
    status = plan_status(svc, p)
    if status in ("applying", "applied"):  # pressed twice
        return
    if status == "undone":  # it was made already: going forward again needs no work
        made = svc.facts.made(str(p["job"]), str(p["deliverable"]), str(p["plan_id"]))
        assert made is not None
        go_to(svc, t, p, made)
        return
    if status != "open":
        svc.say(t.id, answer.OUT_OF_DATE)
        svc.redraw(m.id)
        return
    where = {k: p[k] for k in ("plan_id", "job", "deliverable")}
    svc.store.update_part(m.id, i, applying=True)
    svc.state(t.id, plan=None)
    if not svc.start(t.id, "", "polish.apply", where, {"plan": m.id}):
        svc.store.update_part(m.id, i, applying=False)
        svc.state(t.id, plan=m.id)
    svc.redraw(m.id)


def do_discard(svc: ChatService, turn: Turn) -> None:
    dropped = reject_plan(svc, turn.thread)
    svc.say(turn.thread.id, answer.LEFT_AS_IS if dropped else answer.NO_PLAN)


def reject_plan(svc: ChatService, t: Thread) -> bool:
    """They don't want it. If their words were taken wrong this is where it shows, so those are asked about again."""
    before = open_plan(svc, t)
    if before is None:
        return False
    asks: list[AskJson] = before[1].get("asks") or []
    said = [own_words(str(a["said"])) for a in asks]
    svc.store.forget_wording([s for s in said if s])
    return drop_plan(svc, t)


def discard_plan(svc: ChatService, t: Thread, m: Message, args: dict[str, Any]) -> None:
    """The Discard button."""
    del args
    before = open_plan(svc, t)
    if before is not None and before[0].id == m.id:
        reject_plan(svc, t)
    else:
        svc.redraw(m.id)


def end_change(svc: ChatService, t: Thread, m: Message, part: Part, job: dict[str, Any]) -> None:
    """A change was made: the new version, and what happened to edits made by hand in Resolve."""
    del m
    result: dict[str, Any] = job.get("result") or {}
    old = dict(t.current or {})
    same = (old.get("job"), old.get("deliverable")) == (result["job"], result["deliverable"])
    cur = {**(old if same else {}), "job": result["job"], "deliverable": result["deliverable"],
           "version": int(result["version"]), "video": result.get("video")}  # fmt: skip
    if same or not old:
        svc.store.update_thread(t.id, current=cur)
    ops: list[dict[str, str]] = []
    try:
        if found := _plan_in(svc.store.message(str(part["say"].get("plan")))):
            ops = list(found[1]["ops"])
    except KeyError:
        pass
    svc.say(t.id, answer.changed(result, ops), {"type": "result", **cur})
    _redraw_edits(svc, t.id)
    suggest(svc, svc.store.thread(t.id), cur)


def over_change(svc: ChatService, t: Thread, part: Part) -> None:
    """However it ended (done, failed, stopped): the plan can be applied again unless it was made, and what was asked
    meanwhile gets its turn."""
    try:
        m = svc.store.message(str(part["say"].get("plan")))
    except KeyError:
        return
    if found := _plan_in(m):
        svc.store.update_part(m.id, found[0], applying=False)
        if plan_status(svc, {**found[1], "applying": False}) == "open" and not open_plan(svc, t):
            svc.state(t.id, plan=m.id)
        svc.redraw(m.id)
    later: list[str] = svc.store.thread(t.id).state.get("later") or []
    if later:
        svc.state(t.id, later=None)
        svc.answer_later(t.id, later)


def settle_applying(svc: ChatService) -> None:
    """After a restart: a plan marked as being applied, with no work that's applying it, can be applied again."""
    for m in svc.store.messages_with_part("plan"):
        i, p = _plan_in(m) or (0, {})
        if not p.get("applying"):
            continue
        works = [x for w in svc.store.messages_with_part("work") if w.thread_id == m.thread_id for x in w.parts]
        if any(x.get("say", {}).get("plan") == m.id and not x.get("ended") for x in works):
            continue
        svc.store.update_part(m.id, i, applying=False)
        if not svc.store.thread(m.thread_id).state.get("plan"):
            svc.state(m.thread_id, touch=False, plan=m.id)


def _redraw_edits(svc: ChatService, thread_id: str) -> None:
    """Whether a plan shows Undo, and which result is the open one, depend on the version that's current."""
    for m in svc.store.messages(thread_id):
        if any(p["type"] == "result" or (p["type"] == "plan" and not p.get("dropped")) for p in m.parts):
            svc.redraw(m.id)


# ------------------------------------------------------------------ going back


_NTH = {"first": 1, "original": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5}


def _named_version(text: str) -> int | None:
    t = norm(text)
    if m := re.search(rf"\b(?:v|version|revision) ?({NUM})\b", t):
        return number(m.group(1))
    if m := re.search(r"\b(first|original|second|third|fourth|fifth)\b(?! \d)", t):
        return _NTH[m.group(1)]
    return None


def do_undo(svc: ChatService, turn: Turn) -> None:
    t = turn.thread
    if busy(svc, t):  # "undo that" while it's being made
        svc.halt(t.id)
        svc.say(t.id, answer.STOPPED)
        return
    cur = edit_of(svc, turn)
    if cur is None:
        svc.say(t.id, answer.NO_EDIT)
        return
    job, deliv, now = str(cur["job"]), str(cur["deliverable"]), int(cur["version"])
    first = svc.facts.first_of(cur)
    newest = svc.facts.store.versions(job, deliv)[-1] - first + 1
    n = _named_version(turn.text)
    if n is not None and not 1 <= n <= newest:
        svc.say(t.id, answer.no_such_version(n, newest))
        return
    want = first + n - 1 if n is not None else svc.facts.base_of(job, deliv, now)
    if want is None or want < first:
        svc.say(t.id, answer.FIRST_VERSION)
        return
    if want == now:
        svc.say(t.id, answer.FIRST_VERSION if now == first else answer.already_on(now - first + 1))
        return
    go_to(svc, t, cur, want)


def undo_plan(svc: ChatService, t: Thread, m: Message, args: dict[str, Any]) -> None:
    """The Undo button on a plan that was applied."""
    del args
    found = _plan_in(m)
    if found is None:
        return
    p = found[1]
    made = svc.facts.made(str(p["job"]), str(p["deliverable"]), str(p["plan_id"]))
    if made is None or made != svc.facts.store.current(str(p["job"]), str(p["deliverable"])) or busy(svc, t):
        svc.redraw(m.id)  # another change came after it, or one is on its way
        return
    back = svc.facts.base_of(str(p["job"]), str(p["deliverable"]), made)
    if back is not None:
        go_to(svc, t, p, back)


def pick_version(svc: ChatService, t: Thread, version: int) -> None:
    """One from the list of versions."""
    cur = dict(t.current or {})
    if not cur or version not in svc.facts.store.versions(str(cur["job"]), str(cur["deliverable"])):
        raise ValueError("there's no version like that")
    if busy(svc, t):
        raise ValueError("wait for the change that's being made")
    if version != svc.facts.store.current(str(cur["job"]), str(cur["deliverable"])):
        go_to(svc, t, cur, version)


def go_to(svc: ChatService, t: Thread, where: dict[str, Any], version: int) -> None:
    """Make an earlier (or later) version the one that's open. Nothing is deleted, so this can be taken back too."""
    job, deliv = str(where["job"]), str(where["deliverable"])
    svc.call("polish.revert", {"job": job, "deliverable": deliv, "version": version})
    old = dict(t.current or {})
    same = (old.get("job"), old.get("deliverable")) == (job, deliv)
    cur = {**(old if same else {}), "job": job, "deliverable": deliv, "version": version, "video": None}
    svc.store.update_thread(t.id, current=cur)
    svc.say(t.id, answer.back_to(version - svc.facts.first_of(cur) + 1), {"type": "result", **cur})
    _redraw_edits(svc, t.id)
    svc.tell(t.id)


# ------------------------------------------------------------------ notes in Resolve


def do_notes(svc: ChatService, turn: Turn) -> None:
    """The notes on the timeline's markers, all planned at once: one line for each, and one Apply."""
    got: dict[str, Any] = svc.call("polish.selection", {})
    if got["state"] not in ("ok", "no_range"):
        svc.say(turn.thread.id, answer.no_notes(str(got["state"])))
        return
    marked: list[dict[str, Any]] = got.get("reviews") or []
    notes = [r for r in marked if str(r.get("note") or "").strip()]
    if not notes:
        svc.say(turn.thread.id, answer.no_notes("none"))
        return
    fps = float(got["fps"])
    where = {k: got[k] for k in ("job", "deliverable", "version")}
    ranges = [{"in_s": r["in"] / fps, "out_s": r["out"] / fps, "note": r["note"], **where} for r in notes]
    do_change(svc, replace(turn, text="", ranges=ranges))


# ------------------------------------------------------------------ questions about it


def do_ask_edit(svc: ChatService, turn: Turn) -> None:
    from .stream import tell_whats_there

    if tell_whats_there(svc, turn):
        return
    cur = edit_of(svc, turn)
    view = svc.facts.edit(cur) if cur else None
    if cur is None or view is None:
        svc.say(turn.thread.id, answer.NO_EDIT)
        return
    more = svc.facts.about(cur)
    svc.say(turn.thread.id, answer.about_edit(norm(turn.text), view, more, str(turn.thread.state.get("part") or "")))
