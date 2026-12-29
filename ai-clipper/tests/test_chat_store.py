from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest

from chat.store import ChatStore


def test_threads_titles_and_persistence(tmp_path: Path) -> None:
    db_path = tmp_path / "data" / "chat.sqlite"
    store = ChatStore(db_path)
    first = store.create_thread("  First \n request  ", created_at=0)
    second = store.create_thread("Second", style="none", footage=("vod.mov",), created_at=10)
    assert first.title == "First request"
    assert first.created_at == first.updated_at == 0
    assert re.fullmatch(r"chat_[0-9a-f]{12}", first.id)
    assert store.threads(limit=1) == [second]

    changed = store.update_thread(first.id, touch=False, style="shorts", state={"pending": True})
    assert changed.updated_at == 0
    current = {"job": "job_a", "deliverable": "main", "version": 1}
    touched = store.update_thread(first.id, style=None, current=current, footage=["other.mov"])
    assert touched.updated_at > 10
    assert touched.to_json()["current"] == current
    assert store.update_thread(first.id, touch=False, current=None).current is None
    with pytest.raises(ValueError, match="title"):
        store.update_thread(first.id, title="Other")

    assert store.set_title(first.id, "Edit title", by_user=False).title == "Edit title"
    with pytest.raises(ValueError, match="title"):
        store.set_title(first.id, " \n ", by_user=True)
    renamed = store.set_title(first.id, "  My  " + "x" * 100, by_user=True)
    assert renamed.renamed and len(renamed.title) == 80
    assert renamed.title.startswith("My x")
    assert store.set_title(first.id, "Automatic title", by_user=False) == renamed

    assert store.get_meta("seeded") is None
    store.set_meta("seeded", "false")
    store.set_meta("seeded", "true")
    reopened = ChatStore(db_path)
    assert reopened.get_meta("seeded") == "true"
    assert reopened.threads() == [renamed, second]


def test_messages_search_and_delete(tmp_path: Path) -> None:
    store = ChatStore(tmp_path / "chat.sqlite")
    first = store.create_thread("Title", created_at=10)
    second = store.create_thread("STRASSE", created_at=20)
    message = store.add_message(first.id, "user", [{"type": "text", "text": r"Straße 50%_\file"}], created_at=5)
    assert store.thread(first.id).updated_at == 10
    unrelated = store.add_message(second.id, "editor", [{"type": "files", "text": "50XXfile"}], created_at=21)
    working = store.add_message(
        first.id,
        "editor",
        [{"type": "work", "job_id": "job_a"}, {"type": "work", "jobs": ["job_a", "job_b"]}, {"type": "text"}],
        created_at=30,
    )
    assert re.fullmatch(r"msg_[0-9a-f]{12}", message.id)
    assert message.seq < unrelated.seq < working.seq
    assert store.thread(first.id).updated_at == 30
    assert store.threads(query="straße") == [store.thread(first.id), store.thread(second.id)]
    assert store.threads(query=r"%_\file") == [store.thread(first.id)]
    assert store.threads(query="50XXfile") == []
    assert store.threads(query="STR%") == []
    assert store.messages(first.id) == [message, working]
    assert store.messages(first.id, limit=1) == [working]
    assert store.messages(first.id, limit=0) == []
    assert store.messages_with_part("work") == [working]
    assert store.messages_for_job("job_a") == [working]
    assert store.messages_for_job("job_b") == [working]

    changed = store.update_message(working.id, [{"type": "plan", "jobs": "job_a"}])
    assert changed.seq == working.seq
    assert store.messages_for_job("job_a") == []
    with pytest.raises(IndexError):
        store.update_part(working.id, 1, status="expired")
    assert store.message(working.id) == changed
    assert store.update_part(working.id, 0, status="expired").parts[0]["status"] == "expired"

    store.delete_thread(first.id)
    assert store.messages(first.id) == []
    assert store.messages(second.id) == [unrelated]
    with pytest.raises(KeyError):
        store.thread(first.id)
    with pytest.raises(KeyError):
        store.message(message.id)
    with pytest.raises(KeyError):
        store.delete_thread(first.id)
    with pytest.raises(KeyError):
        store.add_message(first.id, "editor", [])


def test_concurrent_part_updates_and_message_inserts(tmp_path: Path) -> None:
    store = ChatStore(tmp_path / "chat.sqlite")
    thread = store.create_thread("Concurrent", created_at=0)
    message = store.add_message(thread.id, "editor", [{"type": "work"}], created_at=0)
    workers, iterations = 8, 20
    start = Barrier(workers)

    def write(worker: int) -> None:
        start.wait(timeout=10)
        for step in range(iterations):
            index = worker * iterations + step
            store.update_part(message.id, 0, **{f"field_{index}": index})
            store.add_message(thread.id, "user", [], created_at=float(index))

    with ThreadPoolExecutor(max_workers=workers) as pool:
        list(pool.map(write, range(workers)))

    count = workers * iterations
    assert store.message(message.id).parts == [{"type": "work", **{f"field_{i}": i for i in range(count)}}]
    added = store.messages(thread.id)[1:]
    assert [m.seq for m in added] == list(range(message.seq + 1, message.seq + count + 1))
    assert {m.created_at for m in added} == set(range(count))
    assert store.thread(thread.id).updated_at == count - 1
