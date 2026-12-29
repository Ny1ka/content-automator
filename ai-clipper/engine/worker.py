"""Single-process worker loop for engine jobs."""

from __future__ import annotations

import logging
import threading
import time
import uuid
from collections.abc import Callable, Mapping
from typing import Any

from .jobs import InvalidTransition, Job, JobQueue

LOGGER = logging.getLogger("engine.worker")


class Cancelled(Exception):
    """Raised by a handler when its job has been cancelled."""


class JobContext:
    """Handler access to job progress and cancellation."""

    def __init__(
        self,
        queue: JobQueue,
        job: Job,
        worker: str,
        hold: Callable[[], bool] | None = None,
        hold_poll_s: float = 2.0,
    ) -> None:
        self.job = job
        self._queue = queue
        self._worker = worker
        self._hold = hold
        self._hold_poll_s = hold_poll_s
        self.held_s = 0.0  # how long this job has been paused, so far
        self.undo: Callable[[], None] | None = None  # takes back what was already done, if a cancel comes that late

    def progress(self, stage: str, progress: float, eta_s: float | None = None) -> None:
        self._queue.progress(self.job.id, stage=stage, progress=progress, eta_s=eta_s)
        self._queue.heartbeat(self.job.id, self._worker)
        self.check_cancelled()
        self.wait_while_held()

    def wait_while_held(self) -> None:
        """Pause here while the engine says so (pause while live), staying cancellable and alive."""
        if self._hold is None or not self._hold():
            return
        self._queue.note(self.job.id, "held")
        t0 = time.monotonic()
        while self._hold():
            self._queue.heartbeat(self.job.id, self._worker)
            self.check_cancelled()
            time.sleep(self._hold_poll_s)
        self.held_s += time.monotonic() - t0
        self._queue.note(self.job.id, "resumed")

    def check_cancelled(self) -> None:
        if self._queue.get(self.job.id).cancel_requested:
            raise Cancelled()


Handler = Callable[[JobContext], dict[str, Any]]


class Worker:
    """Run registered job handlers one at a time."""

    def __init__(
        self,
        queue: JobQueue,
        handlers: Mapping[str, Handler],
        *,
        name: str | None = None,
        heartbeat_s: float = 5.0,
        stale_after_s: float = 60.0,
        may_start: Callable[[], bool] | None = None,
        hold: Callable[[], bool] | None = None,
    ) -> None:
        self.queue = queue
        self.handlers = handlers
        self.may_start = may_start
        self.hold = hold
        self.name = name or f"worker_{uuid.uuid4().hex[:12]}"
        self.heartbeat_s = heartbeat_s
        self.stale_after_s = stale_after_s
        self._looked_at: float | None = None
        self._trust_heartbeats_at = 0.0

    def _requeue_lost(self) -> None:
        """Put back the jobs of a worker that died. After the Mac has slept every heartbeat is old, also those of
        jobs that are still running, so wait until they've had time to beat again. (Wall-clock time: the
        monotonic clock stops during sleep.)"""
        now = time.time()
        if self._looked_at is not None and now - self._looked_at > self.stale_after_s / 2:
            self._trust_heartbeats_at = now + 3 * self.heartbeat_s
        self._looked_at = now
        if now >= self._trust_heartbeats_at:
            self.queue.requeue_stale(older_than_s=self.stale_after_s)

    def run_once(self) -> Job | None:
        self._requeue_lost()
        if self.may_start is not None and not self.may_start():
            return None
        job = self.queue.claim_next(self.name, self.handlers.keys())
        if job is None:
            return None
        handler = self.handlers[job.kind]
        stop_heartbeat = threading.Event()
        heartbeat_thread = threading.Thread(
            target=self._heartbeat_loop,
            args=(job.id, stop_heartbeat),
            name=f"{self.name}-heartbeat",
            daemon=True,
        )
        heartbeat_thread.start()
        context = JobContext(self.queue, job, self.name, hold=self.hold)
        try:
            try:
                result = handler(context)
                context.check_cancelled()
                return self.queue.complete(job.id, result)
            except Cancelled:
                self._take_back(context)
                return self.queue.finish_cancelled(job.id)
            except Exception as error:
                LOGGER.exception("job %s failed", job.id)
                return self.queue.fail(job.id, f"{type(error).__name__}: {error}")
        except InvalidTransition:
            # A cancel landed between the handler finishing and the state write: cancel wins.
            if self.queue.get(job.id).cancel_requested:
                self._take_back(context)
                return self.queue.finish_cancelled(job.id)
            raise
        finally:
            stop_heartbeat.set()
            heartbeat_thread.join()

    @staticmethod
    def _take_back(context: JobContext) -> None:
        if context.undo is None:
            return
        try:
            context.undo()
        except Exception:
            LOGGER.exception("could not take back job %s", context.job.id)

    def _heartbeat_loop(self, job_id: str, stop: threading.Event) -> None:
        while not stop.wait(self.heartbeat_s):
            try:
                self.queue.heartbeat(job_id, self.name)
            except Exception:
                LOGGER.exception("heartbeat failed for job %s", job_id)
                return

    def run_forever(self, *, poll_s: float = 0.5, stop: threading.Event | None = None) -> None:
        stop_event = stop or threading.Event()
        while not stop_event.is_set():
            try:
                ran = self.run_once()
            except InvalidTransition:  # the job was taken away while it ran: whoever has it now ends it
                LOGGER.exception("a job was lost while it ran")
                ran = None
            if ran is None:
                stop_event.wait(poll_s)
