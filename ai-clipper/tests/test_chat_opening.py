"""Opening, showing and saving an edit from the chat, and working without Resolve (Chat UI milestone 4)."""

from __future__ import annotations

import importlib
import json
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from chat import answer
from engine.worker import JobContext
from tests.test_chat_changes import Edit


@pytest.fixture
def edit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Edit:
    e = Edit(tmp_path, monkeypatch)
    e.daemon.methods["resolve.status"] = lambda _p: {"state": "offline"}
    return e


def with_resolve(edit: Edit) -> None:
    edit.daemon.methods["resolve.status"] = lambda _p: {"state": "connected"}
    edit.engine.register("edit.resolve", lambda ctx: {**ctx.job.params, "timeline": "short_ranking_v1"})


def exported(edit: Edit, manual: list[str]) -> None:
    def job(ctx: JobContext) -> dict[str, Any]:
        out = edit.tmp / "renders" / "short.otio"
        out.parent.mkdir(exist_ok=True)
        out.write_text("{}")
        return {**ctx.job.params, "path": str(out), "folder": str(out.parent), "manual": manual}

    edit.engine.register("export.timeline", job)


def shown(edit: Edit) -> list[str]:
    paths: list[str] = []

    def reveal(p: dict[str, Any]) -> dict[str, Any]:
        paths.append(str(p["path"]))
        return {"ok": True}

    edit.daemon.methods["files.reveal"] = reveal
    return paths


@pytest.mark.parametrize("text", ["open it in resolve", "put it on a timeline in davinci", "open it"])
def test_it_opens_in_resolve_when_that_is_open(edit: Edit, text: str) -> None:
    with_resolve(edit)
    edit.send(text, edit.t)
    edit.work()
    assert edit.new()[-1] == "It's open in Resolve, as short_ranking_v1."


def test_with_resolve_closed_it_offers_a_timeline_file(edit: Edit) -> None:
    exported(edit, ["mu_1: music volume -3 dB"])
    paths = shown(edit)
    edit.send("open it in resolve", edit.t)
    assert edit.new()[-1] == answer.RESOLVE_CLOSED
    said = edit.call("chat.get", id=edit.t)["messages"][-1]
    assert [a["id"] for a in said["parts"][0]["actions"]] == ["save_timeline"]
    edit.press("save_timeline", said["id"])
    edit.work()
    assert edit.new()[-1].startswith("I saved a timeline file.") and "Volume" in edit.new()[-1]
    done = edit.call("chat.get", id=edit.t)["messages"][-1]["id"]
    edit.call("chat.act", message=done, action="reveal", args={"path": "/etc/passwd"})  # its own path is used
    assert [Path(p).name for p in paths] == ["short.otio"]


@pytest.mark.parametrize("text", ["save a timeline file", "export the timeline", "can i get an xml for premiere"])
def test_a_timeline_file_can_be_asked_for(edit: Edit, text: str) -> None:
    exported(edit, [])
    edit.send(text, edit.t)
    edit.work()
    assert edit.new()[-1].startswith("I saved a timeline file.") and "Volume" not in edit.new()[-1]


def test_a_version_without_a_video_gets_one_when_it_is_needed(edit: Edit) -> None:
    """A change made in Resolve only has a timeline."""
    paths = shown(edit)
    edit.send("where's the file", edit.t)
    assert answer.NO_VIDEO_YET in edit.new()[-1]
    edit.work()
    assert edit.new()[-1] == answer.IN_FINDER and paths[0].endswith("short_ranking_v1.mp4")
    edit.send("show me the video", edit.t)
    assert edit.parts(edit.t, "result")[-1]["view"]["video"] == paths[0]
    edit.send("where's the file", edit.t)  # now it's there
    assert len(paths) == 2


def test_play_on_a_card_without_a_video_makes_one(edit: Edit) -> None:
    card = edit.message_of("result")
    edit.press("render", card)
    edit.press("render", card)  # it's on it already
    assert len([p for p in edit.parts(edit.t, "work") if p.get("method") == "edit.render" or "video" in str(p)]) <= 1
    edit.work()
    assert edit.parts(edit.t, "result")[0]["view"]["video"]


def test_a_failed_open_says_what_to_do(edit: Edit) -> None:
    with_resolve(edit)

    def closed(ctx: JobContext) -> dict[str, Any]:
        del ctx
        raise RuntimeError("open DaVinci Resolve first, then try again")

    edit.engine.register("edit.resolve", closed)
    edit.send("open it in resolve", edit.t)
    edit.work()
    assert "Resolve is closed. Open it, then try again." in edit.new()[-1]


# ------------------------------------------------------------------ Resolve closes during a build


@pytest.mark.parametrize("still_open", [False, True])
def test_a_build_whose_resolve_closes_becomes_a_video(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, still_open: bool
) -> None:
    """Halfway through the timeline. An error with Resolve still open is a real one, and isn't hidden."""
    from tests.test_passes import make_index

    build = importlib.import_module("engine.build")
    ffmpeg = importlib.import_module("compile.ffmpeg")
    monkeypatch.setattr(importlib.import_module("resolve_api.connect"), "running", lambda: still_open)

    def halfway(*_a: object, **_k: object) -> Any:
        raise RuntimeError("AppendToTimeline returned None")

    def render(_ir: object, out: Path, *, work_dir: Path) -> Any:
        del work_dir
        return SimpleNamespace(out=out, to_json=lambda: {"file": str(out)})

    monkeypatch.setattr(build, "_to_resolve", halfway)
    monkeypatch.setattr(ffmpeg, "compile_ffmpeg", render)

    def run() -> Any:
        return build.build(
            make_index(tmp_path, tmp_path / "vod.mp4"), presets=["shorts_9x16"], window=(2.0, 12.0), check=False,
            edits_root=tmp_path / "edits", renders_root=tmp_path / "r", resolve=True, render_with="resolve",
            launch=False,
        )[0]  # fmt: skip

    if still_open:
        with pytest.raises(RuntimeError, match="AppendToTimeline"):
            run()
        return
    made = run()
    assert made.summary["resolve_closed"] is True and made.video.suffix == ".mp4"


def test_automatic_never_starts_resolve_again(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    build = importlib.import_module("engine.build")
    asked: list[bool] = []

    def connect(*, launch_headless: bool = False) -> Any:
        asked.append(launch_headless)
        raise importlib.import_module("resolve_api").ResolveUnavailable("not running")

    monkeypatch.setattr(importlib.import_module("resolve_api"), "connect", connect)
    ir: Any = SimpleNamespace()
    for launch in (False, True):
        with pytest.raises(Exception, match="not running"):
            build._to_resolve(ir, None, tmp_path, tmp_path / "m.json", None, launch=launch)
    assert asked == [False, True]


def test_the_reply_says_that_resolve_closed() -> None:
    said = answer.done({"deliverables": [{"resolve_closed": True}]})
    assert said == "Done. Resolve closed while I was working, so I saved it as a video."


# ------------------------------------------------------------------ notifications


def test_the_mac_app_gets_the_notification_with_its_chat(edit: Edit) -> None:
    import asyncio

    plain: list[tuple[str, str]] = []

    def notifier(title: str, body: str) -> None:
        plain.append((title, body))

    edit.daemon.notifier = notifier
    sent: list[dict[str, Any]] = []

    class Socket:
        async def send(self, msg: str) -> None:
            sent.append(json.loads(msg))

    ws: Any = Socket()
    job = next(j["id"] for j in edit.call("jobs.list") if j["kind"] == "edit")
    asyncio.run(edit.daemon._notify(job))  # pyright: ignore[reportPrivateUsage]
    assert len(plain) == 1 and not sent
    take = edit.daemon._takes_notifications  # pyright: ignore[reportPrivateUsage]
    assert take(ws, '{"id": 1, "method": "ping", "params": {"x": "\\"notify.here\\""}}') is None
    assert json.loads(take(ws, '{"id": 2, "method": "notify.here", "params": {"on": true}}') or "")["id"] == 2
    asyncio.run(edit.daemon._notify(job))  # pyright: ignore[reportPrivateUsage]
    assert len(plain) == 1
    assert sent[0]["method"] == "notify" and sent[0]["params"]["thread"] == edit.t
    assert sent[0]["params"]["body"] == "The bot beats me is ready"
