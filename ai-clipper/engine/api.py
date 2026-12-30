"""The engine API: one object that the daemon, the CLI and tests all call (§4)."""

from __future__ import annotations

import json
import logging
import re
import threading
import time
from collections import defaultdict
from collections.abc import Callable, Generator, Mapping
from contextlib import contextmanager
from pathlib import Path
from typing import Any

from index.paths import data_root
from index.view import IndexView
from index.vod import vod_hash

from .find import find_candidates, search_transcript
from .jobs import Job, JobQueue
from .worker import Handler, JobContext, Worker

log = logging.getLogger("engine.api")

# Rough share of wall time per index stage (measured on the ranking VOD), for whole-job progress.
INDEX_STAGE_WEIGHTS: dict[str, float] = {
    "proxy": 0.35,
    "audio": 0.03,
    "transcript": 0.02,
    "silences": 0.03,
    "loudness": 0.05,
    "shots": 0.05,
    "vision": 0.45,
    "layout": 0.05,
    "twitch": 0.01,
    "context": 0.03,
}

_HASH = re.compile(r"^[0-9a-f]{16}$")


def index_params(
    vod: str,
    *,
    transcript: str | None = None,
    twitch_vod: str | None = None,
    chat_path: str | None = None,
    root: Path | None = None,
) -> dict[str, Any]:
    """Index job params. A chat file is keyed by size and mtime so editing it re-runs only the twitch stage.
    `ai_tiers` comes from the AI model switches in Settings (segment labels use them)."""
    from .settings import Settings

    params: dict[str, Any] = {"vod": str(Path(vod).expanduser().resolve())}
    on = Settings(root or data_root()).get()["ai"]
    params["ai_tiers"] = [t for t in ("tier1", "tier2") if on[t]]
    if transcript:
        params["transcript_path"] = str(Path(transcript).expanduser().resolve())
    if twitch_vod:
        from twitch.helix import parse_vod_id

        params["twitch_vod"] = parse_vod_id(twitch_vod)
    if chat_path:
        chat = Path(chat_path).expanduser().resolve()
        if not chat.is_file():
            raise FileNotFoundError(f"no chat file at {chat}")
        st = chat.stat()
        params["chat_path"] = str(chat)
        params["chat_sig"] = f"{st.st_size}:{int(st.st_mtime)}"
    return params


class Engine:
    def __init__(self, root: Path | None = None) -> None:
        self.root = root or data_root()
        self.root.mkdir(parents=True, exist_ok=True)
        self.queue = JobQueue(self.root / "jobs.sqlite")
        self.handlers: dict[str, Handler] = {"index": self._job_index}

    # ------------------------------------------------------------- jobs

    def register(self, kind: str, handler: Handler) -> None:
        self.handlers[kind] = handler

    def worker(
        self,
        name: str | None = None,
        *,
        may_start: Callable[[], bool] | None = None,
        hold: Callable[[], bool] | None = None,
    ) -> Worker:
        return Worker(self.queue, self.handlers, name=name, may_start=may_start, hold=hold)

    def submit_index(
        self,
        vod: str,
        *,
        transcript: str | None = None,
        twitch_vod: str | None = None,
        chat_path: str | None = None,
    ) -> Job:
        params = index_params(vod, transcript=transcript, twitch_vod=twitch_vod, chat_path=chat_path, root=self.root)
        about = json.dumps(
            {k: v for k, v in params.items() if k != "vod"}, sort_keys=True
        )  # with its chat: another job
        return self.queue.submit("index", params, dedupe_key=f"index:{vod_hash(params['vod'])}:{about}")

    def _job_index(self, ctx: JobContext) -> dict[str, Any]:
        return run_index(ctx.job.params, ctx.progress, root=self.root / "index")

    # ------------------------------------------------------------- index access

    def index_dir(self, vod: str) -> Path:
        """A VOD path or its 16-hex content hash -> its index directory."""
        h = vod if _HASH.match(vod) else vod_hash(Path(vod).expanduser())
        d = self.root / "index" / h
        if not (d / "manifest.json").exists():
            raise FileNotFoundError(f"no index for {vod}; run `ca index` first")
        return d

    def view(self, vod: str) -> IndexView:
        return IndexView(self.index_dir(vod))

    # ------------------------------------------------------------- find

    def find(self, vod: str, *, k: int = 15, query: str | None = None) -> dict[str, Any]:
        view = self.view(vod)
        if query:
            return {"query": query, "hits": search_transcript(view, query)}
        return {"candidates": [c.to_json() for c in find_candidates(view, k=k)]}


def eta_from_rate(elapsed_s: float, frac: float) -> float | None:
    """Seconds left if the rest goes at the average rate so far; None until there's enough to go on."""
    if frac < 0.05 or elapsed_s < 5 or frac >= 1:
        return None
    return round(elapsed_s * (1 - frac) / frac, 1)


_READING: defaultdict[str, threading.Lock] = defaultdict(threading.Lock)


@contextmanager
def _alone(vod: str, waiting: Callable[[], None]) -> Generator[None]:
    """One job at a time reads a video: two would write the same files (Fast runs two jobs at once).
    `waiting` is called while it waits, and may raise to give up."""
    lock = _READING[vod_hash(Path(vod).expanduser())]
    while not lock.acquire(timeout=0.5):
        waiting()
    try:
        yield
    finally:
        lock.release()


def run_index(
    params: Mapping[str, Any],
    progress: Callable[[str, float, float | None], None],
    *,
    root: Path | None = None,
    only: set[str] | None = None,
) -> dict[str, Any]:
    """Run the index pipeline, reporting whole-job progress as weighted stage progress. `only`: those stages
    and what they need (New edit's light pass over a folder); progress is then out of their weights."""
    from index.pipeline import index_vod

    done: dict[str, float] = {}
    t0 = time.monotonic()
    scale = 1.0
    if only is not None:
        from index.pipeline import STAGES
        from index.runner import _with_deps  # pyright: ignore[reportPrivateUsage]

        wanted = _with_deps(only, {st.name: st for st in STAGES})
        scale = 1.0 / max(0.01, sum(INDEX_STAGE_WEIGHTS.get(s, 0.05) for s in wanted))

    def on_stage(stage: str, frac: float, msg: str) -> None:
        done[stage] = frac
        total = scale * sum(INDEX_STAGE_WEIGHTS.get(s, 0.05) * f for s, f in done.items())
        progress(f"index:{stage}", min(0.99, total), eta_from_rate(time.monotonic() - t0, total))

    extra = {k: v for k, v in params.items() if k != "vod"}
    with _alone(str(params["vod"]), lambda: progress("index:wait", 0.0, None)):
        vod, out, recs = index_vod(str(params["vod"]), params=extra, only=only, progress=on_stage, root=root)
    return {
        "vod_hash": vod.hash,
        "dir": str(out),
        "stages": {k: {"status": r.status, "s": round(r.finished - r.started, 1)} for k, r in recs.items()},
    }
