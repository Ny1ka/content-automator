"""M3.1 Twitch ingest: chat files, Helix (recorded responses), device-code OAuth, Keychain, stage, signals."""

from __future__ import annotations

import io
import json
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from email.message import Message
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from engine.find import per_second_signals
from engine.panel_api import TwitchConnect
from engine.settings import Settings
from index.runner import StageContext, StageSkipped
from index.stages import stage_twitch
from twitch.auth import Keychain, poll_device, start_device, valid_token
from twitch.chat import ChatMessage, categorize, chat_signals, parse_chat
from twitch.helix import Helix, TwitchAuthError, TwitchError, parse_duration, parse_vod_id

# ------------------------------------------------------------------ chat


def _downloader_json(path: Path) -> Path:
    comments: list[dict[str, Any]] = [
        {
            "content_offset_seconds": 12.4,
            "commenter": {"display_name": "a"},
            "message": {
                "body": "KEKW that was so bad",
                "fragments": [{"text": "KEKW", "emoticon": {"emoticon_id": "1"}}],
            },
        },
        {
            "content_offset_seconds": 12.9,
            "commenter": {"display_name": "b"},
            "message": {"body": "LUL LUL", "fragments": []},
        },
        {
            "content_offset_seconds": 40.0,
            "commenter": {"display_name": "a"},
            "message": {"body": "Pog", "fragments": []},
        },
    ]
    path.write_text(json.dumps({"video": {"id": "1"}, "comments": comments}))
    return path


def test_parse_twitchdownloader_and_jsonl(tmp_path: Path) -> None:
    msgs = parse_chat(_downloader_json(tmp_path / "chat.json"))
    assert [(m.t, m.user, m.emotes) for m in msgs] == [(12.4, "a", ("KEKW",)), (12.9, "b", ()), (40.0, "a", ())]
    jl = tmp_path / "chat.jsonl"
    jl.write_text('{"t": 5, "user": "x", "text": "monkaS"}\n\n{"offset": 1.5, "user": "y", "text": "hi"}\n')
    assert [m.t for m in parse_chat(jl)] == [1.5, 5.0]
    bad = tmp_path / "bad.jsonl"
    bad.write_text('{"user": "x"}\n')
    with pytest.raises(ValueError):
        parse_chat(bad)


def test_categories_and_signals() -> None:
    assert categorize(ChatMessage(0, "u", "KEKW omg")) == {"laugh", "shock"}
    assert categorize(ChatMessage(0, "u", "nice", ("PogChamp",))) == {"hype"}
    assert categorize(ChatMessage(0, "u", "what is this")) == {"shock"}
    msgs = [
        ChatMessage(1.2, "a", "LUL"),
        ChatMessage(1.8, "b", "KEKW"),
        ChatMessage(3.0, "c", "Pog"),
        ChatMessage(99, "d", "late"),
    ]
    sig = chat_signals(msgs, duration=10)
    assert sig["rate"][:4] == [0, 2, 0, 1] and len(sig["rate"]) == 10
    assert sig["categories"]["laugh"][1] == 2 and sig["categories"]["hype"][3] == 1
    assert sig["chatters"] == 3  # the out-of-range message isn't counted
    assert sig["samples"]["0"] == ["LUL", "KEKW", "Pog"]


# ------------------------------------------------------------------ helix


def test_vod_ids_and_durations() -> None:
    assert parse_vod_id("https://www.twitch.tv/videos/2301234567") == "2301234567"
    assert parse_vod_id(" 2301234567 ") == "2301234567"
    with pytest.raises(ValueError):
        parse_vod_id("https://evil.example/videos/1")
    assert parse_duration("3h12m7s") == 3 * 3600 + 12 * 60 + 7
    assert parse_duration("45s") == 45


class Recorder:
    """Plays recorded Helix responses by path prefix and records the requests."""

    def __init__(self, routes: dict[str, list[Any]]) -> None:
        self.routes = routes
        self.requests: list[urllib.request.Request] = []

    def __call__(self, req: urllib.request.Request, timeout: float) -> Any:
        self.requests.append(req)
        path = req.full_url.split("/helix/", 1)[1].split("?", 1)[0]
        item = self.routes[path].pop(0)
        if isinstance(item, int):
            hdrs = Message()
            hdrs["Ratelimit-Reset"] = str(time.time())
            raise urllib.error.HTTPError(req.full_url, item, "err", hdrs, io.BytesIO(b"{}"))
        return io.BytesIO(json.dumps(item).encode())


VIDEO = {
    "id": "777",
    "user_id": "42",
    "user_login": "nyika",
    "title": "ranking streamers",
    "created_at": "2026-10-09T20:00:00Z",
    "duration": "2h0m0s",
}


def test_helix_video_clips_markers_with_paging_and_retry() -> None:
    rec = Recorder(
        {
            "videos": [{"data": [VIDEO]}],
            "clips": [
                429,
                {
                    "data": [
                        {"id": "c1", "video_id": "777", "vod_offset": 3930, "duration": 30, "view_count": 120},
                        {"id": "other", "video_id": "999", "vod_offset": 10, "duration": 30},
                    ],
                    "pagination": {"cursor": "abc"},
                },
                {"data": [{"id": "c0", "video_id": "777", "vod_offset": 1200, "duration": 25.5, "view_count": 3}]},
            ],
            "streams/markers": [
                {"data": [{"videos": [{"markers": [{"position_seconds": 600, "description": "GeoGuessr"}]}]}]}
            ],
        }
    )
    api = Helix("cid", "tok", opener=rec)
    v = api.video("777")
    clips = api.clips_for_video(v)
    assert [c["id"] for c in clips] == ["c0", "c1"]  # other VOD dropped, sorted by offset
    assert clips[1] == {"id": "c1", "title": "", "vod_offset": 3930.0, "duration": 30.0, "views": 120, "creator": ""}
    assert api.markers("777") == [{"t": 600.0, "text": "GeoGuessr"}]
    first = rec.requests[0]
    assert first.get_header("Client-id") == "cid" and first.get_header("Authorization") == "Bearer tok"
    assert "after=abc" in rec.requests[3].full_url
    assert "started_at=2026-10-09T20%3A00%3A00Z" in rec.requests[1].full_url


def test_helix_errors_are_plain() -> None:
    with pytest.raises(TwitchAuthError, match="connect Twitch again"):
        Helix("c", "t", opener=Recorder({"users": [401]})).me()
    with pytest.raises(TwitchError, match="no video"):
        Helix("c", "t", opener=Recorder({"videos": [{"data": []}]})).video("1")


# ------------------------------------------------------------------ oauth + keychain


class FakePost:
    def __init__(self, replies: list[dict[str, Any]]) -> None:
        self.replies = replies
        self.calls: list[tuple[str, dict[str, str]]] = []

    def __call__(self, url: str, form: dict[str, str]) -> dict[str, Any]:
        self.calls.append((url, form))
        return self.replies.pop(0)


def test_device_flow() -> None:
    post = FakePost(
        [
            {"device_code": "dev", "user_code": "ABCD-1234", "verification_uri": "https://www.twitch.tv/activate"},
            {"_status": 400, "message": "authorization_pending"},
            {"access_token": "at", "refresh_token": "rt", "expires_in": 14000},
        ]
    )
    assert start_device("cid", post)["user_code"] == "ABCD-1234"
    assert poll_device("cid", "dev", post) is None
    tok = poll_device("cid", "dev", post)
    assert tok is not None and tok["access_token"] == "at"
    assert post.calls[0][1]["scopes"] == "user:read:broadcast"
    with pytest.raises(TwitchAuthError):
        poll_device("cid", "dev", FakePost([{"_status": 400, "message": "access_denied"}]))


class FakeSecurity:
    def __init__(self) -> None:
        self.items: dict[str, str] = {}
        self.calls: list[tuple[list[str], str | None]] = []

    def __call__(self, cmd: list[str], **kw: Any) -> Any:
        self.calls.append((cmd, kw.get("input")))
        if cmd[1] == "-i":
            blob = str(kw["input"]).split(" -w '", 1)[1].rsplit("'", 1)[0]
            self.items["k"] = blob
            return SimpleNamespace(returncode=0, stdout="")
        if cmd[1] == "find-generic-password":
            v = self.items.get("k")
            return SimpleNamespace(returncode=0 if v else 44, stdout=v or "")
        self.items.pop("k", None)
        return SimpleNamespace(returncode=0, stdout="")


def test_keychain_token_never_on_the_command_line_and_refreshes() -> None:
    sec = FakeSecurity()
    kc = Keychain(runner=sec)
    kc.set({"access_token": "secret-at", "refresh_token": "rt", "expires_in": 100, "obtained_at": 0})
    cmd, stdin = sec.calls[0]
    assert cmd == ["security", "-i"] and "secret-at" not in " ".join(cmd) and stdin and "secret-at" in stdin
    with pytest.raises(TwitchError):
        kc.set({"access_token": "it's"})
    post = FakePost([{"access_token": "new", "refresh_token": "rt2", "expires_in": 14000}])
    assert valid_token("cid", kc, post) == "new"  # expired → refreshed and saved
    stored = kc.get()
    assert stored is not None and stored["access_token"] == "new"
    kc.delete()
    assert valid_token("cid", kc, post) is None


def test_panel_connect_flow(tmp_path: Path) -> None:
    sec = FakeSecurity()
    opened: list[list[str]] = []
    post = FakePost(
        [
            {
                "device_code": "dev",
                "user_code": "WXYZ",
                "verification_uri": "https://www.twitch.tv/activate",
                "expires_in": 1800,
            },
            {"_status": 400, "message": "authorization_pending"},
            {"access_token": "at", "refresh_token": "rt", "expires_in": 14000},
        ]
    )
    me = SimpleNamespace(me=lambda: {"login": "nyika", "id": "42"})
    tw = TwitchConnect(
        Settings(tmp_path), store=Keychain(runner=sec), post=post, opener=opened.append, helix=lambda c, t: me
    )
    with pytest.raises(ValueError, match="client ID"):
        tw.start({})
    with pytest.raises(ValueError, match="doesn't look like"):
        tw.start({"client_id": "nope!"})
    r = tw.start({"client_id": "abcdefghij0123456789abcdefghij"})
    assert r == {"user_code": "WXYZ", "verification_uri": "https://www.twitch.tv/activate", "expires_in": 1800}
    assert "device_code" not in r
    tw.open_activate({})
    assert opened == [["open", "https://www.twitch.tv/activate"]]
    assert tw.poll({}) == {"state": "pending"}
    assert tw.poll({}) == {"state": "connected", "login": "nyika"}
    assert tw.status() == {"client_id_set": True, "connected": True, "login": "nyika", "pending": False}
    assert tw.disconnect({})["connected"] is False


# ------------------------------------------------------------------ stage + signals


def _ctx(tmp_path: Path, **params: Any) -> StageContext:
    vod: Any = SimpleNamespace(duration_s=60.0)
    return StageContext(vod=vod, dir=tmp_path, params=params, stage="twitch")


def test_stage_twitch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(StageSkipped):
        stage_twitch(_ctx(tmp_path))
    chat = _downloader_json(tmp_path / "in.json")
    monkeypatch.setenv("CA_DATA_DIR", str(tmp_path / "data"))

    def no_token(self: Keychain) -> None:
        return None

    monkeypatch.setattr(Keychain, "get", no_token)
    out = stage_twitch(_ctx(tmp_path, chat_path=str(chat), twitch_vod="777"))
    assert out["chat"] is True and out["clips"] == 0
    assert "isn't connected" in out["warnings"][0]
    assert json.loads((tmp_path / "chat.json").read_text())["messages"] == 3
    kept = [json.loads(x) for x in (tmp_path / "chat_messages.jsonl").read_text().splitlines()]
    assert len(kept) == 3 and set(kept[0]) == {"t", "user", "text"}  # for chat-card callbacks (M5.4)
    assert json.loads((tmp_path / "twitch.json").read_text())["vod_id"] == "777"


def test_twitch_times_become_the_recordings_own(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    video = tmp_path / "2026-12-20 21-02-00.mp4"
    video.touch()
    start = datetime(2026, 12, 20, 21, 0).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    page: dict[str, Any] = {
        "video": {"created_at": start, "duration": "1h0m0s"},
        "clips": [{"vod_offset": 600.0, "duration": 30.0}, {"vod_offset": 60.0, "duration": 30.0}],
        "markers": [{"t": 700.0, "text": "x"}],
    }

    def api(vod_id: str, warnings: list[str]) -> dict[str, Any]:
        del vod_id, warnings
        return page

    monkeypatch.setattr("index.stages._twitch_api", api)
    vod: Any = SimpleNamespace(duration_s=3600.0, path=str(video))
    stage_twitch(StageContext(vod=vod, dir=tmp_path, params={"twitch_vod": "7"}, stage="twitch"))
    out = json.loads((tmp_path / "twitch.json").read_text())
    assert [c["vod_offset"] for c in out["clips"]] == [480.0]  # the other was before OBS started
    assert out["markers"][0]["t"] == 580.0 and out["offset_s"] == -120.0


def test_a_chat_file_is_kept_when_twitch_cant_be_reached(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    chat = _downloader_json(tmp_path / "in.json")

    def down(vod_id: str, warnings: list[str]) -> dict[str, Any]:
        raise OSError("no route to host")

    monkeypatch.setattr("index.stages._twitch_api", down)
    with pytest.raises(OSError, match="no route"):  # reported, and tried again next time
        stage_twitch(_ctx(tmp_path, chat_path=str(chat), twitch_vod="777"))
    assert json.loads((tmp_path / "chat.json").read_text())["messages"] == 3
    assert not (tmp_path / "twitch.json").exists()


class FakeView:
    def __init__(self, files: dict[str, Any], duration: float) -> None:
        self.files = files
        self.duration = duration
        self.audio_events: list[Any] = []
        self.sounds = None
        self.sound_events: list[Any] = []

    def has(self, name: str) -> bool:
        return name in self.files

    def read_json(self, name: str) -> Any:
        return self.files[name]


def test_chat_and_viewer_clips_become_signals() -> None:
    n = 300
    rate = [1] * n
    laugh = [0] * n
    for s in range(100, 110):
        rate[s] = 12
        laugh[s] = 6
    chat = {"rate": rate, "categories": {"laugh": laugh}}
    clips = {"clips": [{"vod_offset": 200, "duration": 20, "views": 50}]}
    view: Any = FakeView({"chat.json": chat, "twitch.json": clips}, n)
    sig, _ = per_second_signals(view)
    chat_sig: np.ndarray[Any, np.dtype[np.float64]] = sig["chat"]
    assert int(chat_sig.argmax()) in range(100, 110) and sig["chat"][50] == 0
    assert sig["clips"][205] > 4 and sig["clips"][199] == 0 and sig["clips"][220] == 0
    bare: Any = FakeView({}, n)
    sig0, _ = per_second_signals(bare)
    assert not sig0["chat"].any() and not sig0["clips"].any()
