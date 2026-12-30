"""A running job in words a person would use: its steps, the time left, and one line when it's over (spec §6).

`view(job, say)` turns the engine's `stage` and `eta_s` into what WorkSteps draws. `say` holds the words that were
true when the job started (the source, the part, the style), stored with the message.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

from . import answer

OVER = ("done", "failed", "cancelled")
# The first estimates of a job swing: nothing is shown until the job has run this long.
STEADY_S = 12.0

Say = dict[str, Any]
_DONE = {
    "index": "Read",
    "chat.clips": "Looked through",
    "learn": "Learned",
    "twitch.clip": "Got it",
    "edit.resolve": "Opened",
    "edit.render": "Made",
    "export.timeline": "Saved",
}


def labels(kind: str, say: Say) -> list[tuple[str, str]]:
    """(the stage it starts at, what it says)."""
    if kind == "edit":
        style = say.get("style")
        out = [
            ("edit:index", f"Reading {say.get('source') or 'your streams'}"),
            ("edit:find", f"Finding {say.get('find') or 'the best moment'}"),
            ("edit:build", f"Editing in your {style} style" if style else "Editing it the way you asked"),
            ("edit:build:check", "Checking it matches the style" if style else "Checking the cuts and sound"),
        ]
        if n := int(say.get("clips") or 0):  # picked from the list
            out[2] = ("edit:build", f"Building your {f'{n} shorts' if n > 1 else 'short'}")
        if say.get("window"):  # the part is already picked
            out.pop(1)
        if say.get("learn"):
            out.insert(0, ("edit:learn", f"Learning the style of {say['learn']}"))
        return out
    if kind == "index":
        return [("index", f"Reading {say.get('source') or 'your stream'}")]
    if kind == "chat.clips":
        return [
            ("clips:read", f"Reading {say.get('source') or 'your streams'}"),
            ("clips:find", "Looking for the moments that stand out"),
        ]
    if kind == "twitch.clip":
        return [("twitch.clip", "Getting it from Twitch")]
    if kind == "learn":
        return [("learn", f"Learning the style of {say.get('learn') or 'those videos'}")]
    if kind == "polish.apply":
        return [("polish", "Making the change")]
    if kind == "export.timeline":
        return [("export", "Saving a timeline file")]
    if kind == "edit.resolve":
        return [("edit:resolve", "Putting it on a timeline in Resolve")]
    if kind == "edit.render":
        return [("render", "Making the video")]
    return [(kind, "Working on it")]


def _at(stage: str, starts: Sequence[str]) -> int:
    """Which step a stage belongs to: the longest matching start. "edit:build:prepare" is still editing."""
    best, size = 0, -1
    for i, s in enumerate(starts):
        if (stage == s or stage.startswith(s + ":")) and len(s) > size:
            best, size = i, len(s)
    return best


def view(job: dict[str, Any], say: Say, *, paused: bool = False, running_s: float | None = None) -> dict[str, Any]:
    """What WorkSteps draws for one job."""
    kind, state = str(job["kind"]), str(job["state"])
    steps = labels(kind, say)
    names = [x for _, x in steps]
    if state == "cancelled" or (job.get("cancel_requested") and state not in OVER):
        return {"steps": [], "eta": "", "paused": False, "summary": answer.STOPPED, "over": True}
    if state == "done":
        verb = _DONE.get(kind, "Edited")
        made: dict[str, Any] = job.get("result") or {}
        whole = float(job.get("updated_at") or 0) - float(job.get("created_at") or 0)
        took = float(made.get("took_s") or whole)  # the work itself, without waiting its turn or being paused
        done = [{"label": x, "status": "done"} for x in names]
        return {"steps": done, "eta": "", "paused": False, "summary": answer.took(took, verb), "over": True}
    stage = str(job.get("stage") or "")
    at = _at(stage, [s for s, _ in steps])
    if state == "failed":
        rows = [
            {"label": x, "status": "done" if i < at else "failed" if i == at else "pending"}
            for i, x in enumerate(names)
        ]
        return {"steps": rows, "eta": "", "paused": False, "summary": "", "over": True}
    if state == "queued" and not paused and job.get("behind", True):  # else it starts in a moment
        later = [{"label": x, "status": "pending"} for x in names]
        first = {"label": "Waiting for another edit to finish", "status": "active"}
        return {"steps": [first, *later], "eta": "", "paused": False, "summary": "", "over": False}
    rows = [
        {"label": x, "status": "done" if i < at else "active" if i == at else "pending"} for i, x in enumerate(names)
    ]
    steady = running_s is None or running_s >= STEADY_S
    eta = answer.time_left(job.get("eta_s")) if steady and not paused else ""
    return {"steps": rows, "eta": eta, "paused": paused, "summary": "", "over": False}
