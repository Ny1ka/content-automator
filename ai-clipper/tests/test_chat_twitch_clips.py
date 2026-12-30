"""A link to a Twitch clip: it's downloaded, then edited the way the message says. Only the download is faked."""

from __future__ import annotations

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from chat.clip_links import split_links
from chat.route import Context, route
from media import links
from tests.test_chat_service import Chat
from tests.test_chat_service import chat as chat  # the fixture

ONE = "https://clips.twitch.tv/FaintLightGullWholeWheat"
TWO = "https://www.twitch.tv/kai/clip/StormyThankful-Fox_1?filter=clips"


@pytest.fixture
def got(chat: Chat, monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The clips that were downloaded."""
    done: list[str] = []

    def download(url: str, folder: Path, *, progress: Callable[[float], None] | None = None) -> Path:
        done.append(url)
        if "Gone" in url:
            raise links.LinkError("couldn't download that clip: This clip is no longer available")
        if progress:
            progress(1.0)
        folder.mkdir(parents=True, exist_ok=True)
        f = folder / f"A clip [{links.clip_slug(url)}].mp4"
        f.write_bytes(url.encode() * 20)
        return f

    monkeypatch.setattr(links, "download_clip", download)
    chat.svc.facts._probe = lambda _p: 32.0  # type: ignore[assignment]  # pyright: ignore[reportPrivateUsage]
    return done


@pytest.mark.parametrize(
    ("text", "refs", "guidance"),
    [
        (f"{ONE} cut out the part about food and remove the silence", [], "cut out the part about food"),
        ("make this vertical with big captions", [ONE], "make this vertical with big captions"),
        ("", [ONE], ""),
        (ONE, [], ""),
    ],
)
def test_a_clip_is_downloaded_then_edited(
    chat: Chat, got: list[str], text: str, refs: list[str], guidance: str
) -> None:
    t = chat.send(text, refs=refs, style="shorts_9x16")
    assert chat.says(t) == ["I'll get that clip from Twitch first."] and not chat.jobs()
    chat.work()
    [job] = chat.jobs()
    assert got == [ONE] and [Path(f).name for f in job.params["footage"]] == ["A clip [FaintLightGullWholeWheat].mp4"]
    assert job.params["style"] == "shorts_9x16" and not job.params.get("refs")
    assert str(job.params["guidance"]).startswith(guidance)
    assert "of that clip, in your" in chat.says(t)[1] and "I'll look through" not in chat.says(t)[1]
    assert any(s.startswith("Done.") for s in chat.says(t))


def test_what_will_be_cut_is_said_before_the_work(chat: Chat, got: list[str]) -> None:
    t = chat.send(f"{ONE} cut out the part where I talk about food, remove the silence and every um", style="none")
    chat.work()
    assert "I'll cut the part where you talk about food, the pauses and the filler words." in chat.says(t)[1]


def test_the_same_clip_isnt_downloaded_twice_and_several_come_together(chat: Chat, got: list[str]) -> None:
    chat.send(f"make a short of {ONE}")
    chat.work()
    t = chat.send(f"make a short of {ONE}")
    assert len(chat.jobs()) == 2 and "clip from Twitch first" not in chat.says(t)[0]
    chat.work()
    t = chat.send(f"edit these {ONE} {TWO}")
    assert chat.says(t) == ["I'll get that clip from Twitch first."]
    chat.work()
    assert len(got) == 2 and len(chat.jobs()[-1].params["footage"]) == 2


def test_a_clip_thats_gone_is_said_plainly(chat: Chat, got: list[str]) -> None:
    t = chat.send("make a short of https://clips.twitch.tv/GoneClip")
    chat.work()
    assert not chat.jobs() and "That clip isn't on Twitch anymore." in chat.says(t)[-1]


def test_a_clip_to_copy_is_a_style_not_footage(chat: Chat, got: list[str]) -> None:
    chat.vod("a.mp4")
    chat.send("make a short of my best moment, edited like this clip", refs=[ONE])
    [job] = chat.jobs()
    assert job.params["refs"] == [ONE] and not got
    assert split_links("make it vertical", [ONE, "https://youtu.be/x"]) == ([ONE], ["https://youtu.be/x"])


@pytest.mark.parametrize(
    ("url", "slug"),
    [
        (ONE, "FaintLightGullWholeWheat"),
        (TWO, "StormyThankful-Fox_1"),
        ("https://clips.twitch.tv/embed?clip=Abc", "Abc"),
        ("https://m.twitch.tv/clip/Abc", "Abc"),
        ("https://clips.twitch.tv/kai/Abc-1?x=2", "Abc-1"),
        ("https://www.twitch.tv/videos/123456", None),
        ("https://www.twitch.tv/kai", None),
        ("https://evil.example/clips.twitch.tv/Abc", None),
    ],
)
def test_which_links_are_clips(url: str, slug: str | None) -> None:
    assert links.clip_slug(url) == slug


def test_the_download_itself(tmp_path: Path) -> None:
    folder = tmp_path / links.TWITCH_CLIPS

    def ytdlp(url: str, opts: dict[str, Any]) -> dict[str, Any]:
        assert url == ONE  # rebuilt from the clip's name: nothing else of what was pasted is used
        assert opts["match_filter"]({"duration": 3600.0}) and not opts["match_filter"]({"duration": 60.0})
        Path(str(opts["outtmpl"]).replace("%(ext)s", "mp4")).write_bytes(b"video")
        return {"title": "../../RUN: it's <over>"}

    out = links.download_clip(ONE + "?x=1", folder, ytdlp=ytdlp)
    assert out.parent == folder and out.name == "RUN it's over [FaintLightGullWholeWheat].mp4"
    assert links.clip_file(ONE, folder) == out and [f.name for f in folder.iterdir()] == [out.name]

    def boom(url: str, opts: dict[str, Any]) -> dict[str, Any]:
        raise RuntimeError("ERROR: This clip is no longer available")

    assert links.download_clip(ONE, folder, ytdlp=boom) == out  # it's here already
    assert out.name.startswith(links.clip_title(out)) and links.clip_title(out)
    assert links.clip_title(tmp_path / "vods" / "My stream [final].mp4") == ""
    with pytest.raises(links.LinkError, match="no longer available"):
        links.download_clip(TWO, folder, ytdlp=boom)


def test_too_many_clips_is_the_same_whether_they_are_here_or_not(chat: Chat, got: list[str]) -> None:
    chat.send(f"make a short of {ONE}")
    chat.work()
    n = len(chat.jobs())
    t = chat.send("edit these " + " ".join([ONE, *(f"https://clips.twitch.tv/Clip{i}" for i in range(5))]))
    assert "up to five" in chat.says(t)[-1] and len(chat.jobs()) == n and got == [ONE]


def test_the_style_from_before_isnt_the_clips() -> None:
    assert split_links("edit this clip in the same style as before", [ONE]) == ([ONE], [])
    assert split_links("make a short in the same style as this clip", [ONE]) == ([], [ONE])


def test_two_messages_with_the_same_clip_fetch_it_once(tmp_path: Path) -> None:
    folder = tmp_path / links.TWITCH_CLIPS
    asked: list[str] = []

    def ytdlp(url: str, opts: dict[str, Any]) -> dict[str, Any]:
        asked.append(url)
        time.sleep(0.05)
        Path(str(opts["outtmpl"]).replace("%(ext)s", "mp4")).write_bytes(b"video")
        return {"title": "One"}

    def fetch(_: int) -> Path:
        return links.download_clip(ONE, folder, ytdlp=ytdlp)

    with ThreadPoolExecutor(4) as pool:
        out = set(pool.map(fetch, range(4)))
    assert len(out) == 1 and asked == [ONE]


def test_a_time_with_a_clip_is_a_time_in_that_clip() -> None:
    open_edit = Context(edit_open=True)
    assert route("cut from 0:04 to 0:08", open_edit).intent == "change"
    assert route("cut from 0:04 to 0:08", replace(open_edit, footage_added=True)).intent == "edit"
