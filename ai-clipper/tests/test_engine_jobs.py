from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import pytest

from engine.jobs import InvalidTransition, JobQueue, JobState
from engine.worker import Cancelled, JobContext, Worker


def queue(tmp_path: Path) -> JobQueue:
    return JobQueue(tmp_path / "nested" / "jobs.sqlite")


def test_submit_get_list_dedupe_and_persistence(tmp_path: Path) -> None:
    jobs = queue(tmp_path)
    first = jobs.submit("index", {"source": "one"}, dedupe_key="source-one")
    assert first.id.startswith("job_") and len(first.id) == 16
    assert jobs.submit("index", {"source": "other"}, dedupe_key="source-one") == first
    second = jobs.submit("build", {"source": "two"})
    assert jobs.get(first.id) == first
    assert [job.id for job in jobs.list()] == [second.id, first.id]
    assert jobs.list(states=[JobState.QUEUED], kind="index") == [first]
    assert JobQueue(tmp_path / "nested" / "jobs.sqlite").get(first.id) == first
    with pytest.raises(KeyError):
        jobs.get("job_missing")


def test_claim_order_and_concurrent_claimers(tmp_path: Path) -> None:
    jobs = queue(tmp_path)
    ordered = [jobs.submit("index", {"number": number}) for number in range(3)]
    assert [jobs.claim_next("one").id for _ in ordered] == [job.id for job in ordered]  # type: ignore[union-attr]

    jobs = JobQueue(tmp_path / "concurrent.sqlite")
    submitted = {jobs.submit("index", {"number": number}).id for number in range(24)}
    claimed: list[str] = []
    claimed_lock = threading.Lock()
    barrier = threading.Barrier(2)

    def claim_all(name: str) -> None:
        barrier.wait()
        while (job := jobs.claim_next(name)) is not None:
            with claimed_lock:
                claimed.append(job.id)

    threads = [threading.Thread(target=claim_all, args=(name,)) for name in ("a", "b")]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert set(claimed) == submitted
    assert len(claimed) == len(set(claimed))


def test_progress_transitions_and_events(tmp_path: Path) -> None:
    jobs = queue(tmp_path)
    job = jobs.submit("index", {})
    assert jobs.cancel(job.id).state is JobState.CANCELLED
    with pytest.raises(InvalidTransition):
        jobs.complete(job.id, {})

    running = jobs.submit("index", {})
    jobs.claim_next("worker")
    jobs.progress(running.id, stage="work", progress=3.0)
    assert jobs.get(running.id).progress == 1.0
    jobs.progress(running.id, stage="work", progress=-1.0)
    assert jobs.get(running.id).progress == 0.0
    assert jobs.complete(running.id, {"ok": True}).state is JobState.DONE

    failed = jobs.submit("index", {})
    jobs.claim_next("worker")
    assert jobs.fail(failed.id, "nope").state is JobState.FAILED
    events = jobs.events()
    types = [event["type"] for event in events]
    seqs = [event["seq"] for event in events]
    assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs)
    assert {"submitted", "claimed", "progress", "done", "failed", "cancelled"} <= set(types)
    assert jobs.events(after=jobs.events()[0]["seq"])


def test_requeue_stale_and_worker_paths(tmp_path: Path) -> None:
    jobs = queue(tmp_path)
    stale = jobs.submit("index", {})
    jobs.claim_next("old-worker")
    assert jobs.requeue_stale(older_than_s=-1.0) == [stale.id]
    assert jobs.get(stale.id).state is JobState.QUEUED

    def successful(context: JobContext) -> dict[str, Any]:
        context.progress("running", 0.5)
        return {"id": context.job.id}

    worker = Worker(jobs, {"index": successful}, name="worker", heartbeat_s=0.01)
    done = worker.run_once()
    assert done is not None and done.state is JobState.DONE

    failed = jobs.submit("broken", {})

    def broken(_: JobContext) -> dict[str, Any]:
        raise RuntimeError("broken handler")

    failed_worker = Worker(jobs, {"broken": broken}, name="broken-worker")
    final = failed_worker.run_once()
    assert final is not None and final.id == failed.id
    assert final.state is JobState.FAILED and final.error == "RuntimeError: broken handler"


def test_running_cancellation_raises_from_context(tmp_path: Path) -> None:
    jobs = queue(tmp_path)
    jobs.submit("index", {})

    def cancelled(context: JobContext) -> dict[str, Any]:
        assert jobs.cancel(context.job.id).cancel_requested
        context.check_cancelled()
        raise AssertionError("unreachable")

    final = Worker(jobs, {"index": cancelled}, name="worker").run_once()
    assert final is not None and final.state is JobState.CANCELLED
    with pytest.raises(Cancelled):
        context = JobContext(jobs, final, "worker")
        context.check_cancelled()


def test_stale_job_with_cancel_request_is_cancelled_not_requeued(tmp_path: Path) -> None:
    jobs = queue(tmp_path)
    job = jobs.submit("index", {})
    jobs.claim_next("dead-worker")
    jobs.cancel(job.id)
    assert jobs.requeue_stale(older_than_s=-1.0) == []
    assert jobs.get(job.id).state is JobState.CANCELLED


def test_cancel_after_handler_returns_wins(tmp_path: Path) -> None:
    jobs = queue(tmp_path)
    jobs.submit("index", {})

    def finishes_then_cancelled(context: JobContext) -> dict[str, Any]:
        jobs.cancel(context.job.id)  # arrives after the handler's last check
        return {"ok": True}

    final = Worker(jobs, {"index": finishes_then_cancelled}, name="w").run_once()
    assert final is not None and final.state is JobState.CANCELLED


def test_connections_are_closed(tmp_path: Path) -> None:
    import os

    jobs = queue(tmp_path)
    before = len(os.listdir("/dev/fd"))
    for _ in range(50):
        jobs.submit("index", {})
    assert len(os.listdir("/dev/fd")) - before < 5


def test_a_job_that_runs_through_the_macs_sleep_is_left_alone(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    now = 1_000_000.0
    monkeypatch.setattr("time.time", lambda: now)
    jobs = queue(tmp_path)
    idle = Worker(jobs, {"other": lambda _: {}}, name="idle")
    job = jobs.submit("index", {})
    jobs.claim_next("busy")
    assert idle.run_once() is None
    now += 600  # everything stopped, heartbeats too; the idle worker is the first to wake
    idle.run_once()
    assert jobs.get(job.id).state is JobState.RUNNING
    jobs.heartbeat(job.id, "busy")
    for _ in range(8):  # and it stays that way while it beats
        now += 10
        jobs.heartbeat(job.id, "busy")
        idle.run_once()
    assert jobs.get(job.id).state is JobState.RUNNING
    for _ in range(8):  # a worker that really died is still noticed
        now += 10
        idle.run_once()
    assert jobs.get(job.id).state is JobState.QUEUED


def test_a_worker_goes_on_after_a_job_was_taken_from_it(tmp_path: Path) -> None:
    jobs = queue(tmp_path)
    stop = threading.Event()
    ran: list[str] = []

    def handler(context: JobContext) -> dict[str, Any]:
        ran.append(context.job.id)
        if len(ran) == 1:
            jobs.requeue_stale(older_than_s=-1.0)
        else:
            stop.set()
        return {}

    job = jobs.submit("index", {})
    Worker(jobs, {"index": handler}, name="w").run_forever(poll_s=0.01, stop=stop)
    assert ran == [job.id, job.id] and jobs.get(job.id).state is JobState.DONE
