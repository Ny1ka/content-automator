"""macOS notifications for finished and failed jobs (§7.11).

Uses `osascript` with the text passed as arguments (never spliced into the script), so job names
and error messages can't inject AppleScript. macOS files these under Script Editor until the app is
packaged with its own bundle (Phase 7).
"""

from __future__ import annotations

import logging
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

from ai.models import OFFERED

log = logging.getLogger("engine.notify")

TITLE = "Content Automator"
NOTIFY_KINDS = {"index", "build", "edit", "tier2.install"}
_SCRIPT = ["on run argv", "display notification (item 2 of argv) with title (item 1 of argv)", "end run"]

Notifier = Callable[[str, str], None]


def osascript_notify(title: str, body: str) -> None:
    cmd = ["osascript"]
    for line in _SCRIPT:
        cmd += ["-e", line]
    try:
        subprocess.run([*cmd, title[:120], body[:240]], capture_output=True, timeout=10, check=False)
    except (OSError, subprocess.TimeoutExpired) as e:
        log.warning("notification failed", extra={"error": str(e)})


def _plain(error: str | None) -> str:
    line = (error or "").splitlines()[0] if error else ""
    head, sep, rest = line.partition(": ")
    return rest if sep and head.replace(".", "").isidentifier() else line or "see the job log"


def message(job: dict[str, Any]) -> tuple[str, str] | None:
    """(title, body) for a finished job, or None when it shouldn't notify."""
    kind = str(job.get("kind"))
    state = str(job.get("state"))
    if kind not in NOTIFY_KINDS or state not in ("done", "failed"):
        return None
    params: dict[str, Any] = job.get("params") or {}
    result: dict[str, Any] = job.get("result") or {}
    vod = Path(str(params.get("vod", ""))).name
    made: list[dict[str, Any]] = result.get("deliverables") or []
    if kind == "index":
        what = f"Indexed {vod}" if state == "done" else f"Couldn't index {vod}"
    elif kind == "build":
        n = len(made)
        what = f"{n} short{'s' if n != 1 else ''} ready from {vod}" if state == "done" else f"Build failed for {vod}"
    elif kind == "edit":
        title = str(made[0].get("title") or "Your edit") if made else "Your edit"
        ready = f"{len(made)} edits are ready" if len(made) > 1 else f"{title} is ready"
        what = ready if state == "done" else "I couldn't finish that edit"
    else:
        what = f"{OFFERED.name} is ready on this Mac" if state == "done" else "The model download stopped"
    if state == "done":
        return TITLE, what
    return TITLE, f"{what}: {_plain(job.get('error'))}"
