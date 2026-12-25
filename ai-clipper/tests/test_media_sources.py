"""M5.2 opt-in media sources, links and keys. Offline: recorded Wikidata/Commons answers and fakes."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from engine.client import DaemonClient, RpcCallError
from engine.daemon import Daemon
from engine.panel_api import register, storage
from media import links, net
from media.keys import Keys
from media.library import read_sidecar
from media.sources import Commons, Freesound, Pexels, Remote, fetch, usable_license
from tests.test_engine_daemon import daemon as daemon  # pyright: ignore[reportUnusedImport]

FIX = Path(__file__).parent / "fixtures" / "media" / "commons_recorded.json"


def _replay() -> Any:
    calls: list[dict[str, Any]] = json.loads(FIX.read_text())

    def get(url: str, params: dict[str, Any], hosts: frozenset[str], headers: Any = None) -> dict[str, Any]:
        for c in calls:
            if c["url"] == url and all(str(params.get(k)) == str(v) for k, v in c["params"].items()):
                return c["response"]
        raise AssertionError(f"no recorded answer for {url} {params}")

    return get


def test_licenses() -> None:
    ok = ["CC0", "Public domain", "CC BY 4.0", "CC BY-SA 3.0", "Pexels License", "PD-USGov"]
    bad = ["CC BY-NC 4.0", "CC BY-ND 2.0", "CC BY-NC-SA 3.0", "Fair use", "All rights reserved", ""]
    assert all(usable_license(x) for x in ok) and not any(usable_license(x) for x in bad)


def test_commons_finds_the_named_things_own_pictures() -> None:
    got = Commons(_replay()).for_name("Lisbon")
    assert [(r.entity["label"], r.entity["role"]) for r in got] == [
        ("Lisbon", "image"), ("Lisbon", "flag"), ("Lisbon District", "map")]  # fmt: skip
    first = got[0]
    assert first.source == "commons" and first.kind == "image" and first.license == "CC BY-SA 4.0"
    assert first.credit.endswith("CC BY-SA 4.0, via Wikimedia Commons") and first.url.startswith("https://upload.")
    assert first.page.startswith("https://commons.wikimedia.org/wiki/File:") and first.width == 1280
    assert got[1].license == "Public domain"


def _page(title: str, index: int, lic: str, artist: str = "") -> dict[str, Any]:
    meta: dict[str, Any] = {"LicenseShortName": {"value": lic}}
    if artist:
        meta["Artist"] = {"value": artist}
    info: dict[str, Any] = {
        "thumburl": f"https://upload.wikimedia.org/x/1280px-{title}", "thumbwidth": 1280, "thumbheight": 853,
        "descriptionurl": f"https://commons.wikimedia.org/wiki/File:{title}", "mime": "image/jpeg",
        "extmetadata": meta,
    }  # fmt: skip
    return {"title": f"File:{title}", "index": index, "imageinfo": [info]}


def test_commons_search_and_busy_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    pages = {
        "1": _page("Sandy beach.jpg", 1, "CC BY 4.0", "<a href='x'>Ann</a>"),
        "2": _page("NC.jpg", 2, "CC BY-NC 2.0"),
    }
    answers: list[dict[str, Any]] = [{"error": {"code": "cirrussearch-too-busy-error"}}, {"query": {"pages": pages}}]
    monkeypatch.setattr("media.sources.RETRY_S", 0)

    def busy_then_ok(*a: Any, **k: Any) -> dict[str, Any]:
        return answers.pop(0)

    got = Commons(busy_then_ok).search("sandy beach")
    assert [r.title for r in got] == ["Sandy beach"] and got[0].credit == "Ann, CC BY 4.0, via Wikimedia Commons"

    def bad(*a: Any, **k: Any) -> dict[str, Any]:
        return {"error": {"code": "badvalue"}}

    with pytest.raises(net.SourceError, match="badvalue"):
        Commons(bad).search("x")


def test_pexels_and_freesound_parse_and_send_keys() -> None:
    seen: list[tuple[str, Any, Any]] = []

    def pex(url: str, params: Any, hosts: Any, headers: Any = None) -> dict[str, Any]:
        seen.append((url, params, headers))
        if "videos" in url:
            files = [
                {"file_type": "video/mp4", "height": 720, "width": 1280, "link": "https://videos.pexels.com/720.mp4"},
                {"file_type": "video/mp4", "height": 1080, "width": 1920, "link": "https://videos.pexels.com/1080.mp4"},
            ]
            v = {"id": 7, "url": "https://www.pexels.com/video/7/", "duration": 9, "user": {"name": "Bo"},
                 "image": "https://images.pexels.com/v.jpg", "video_files": files}  # fmt: skip
            return {"videos": [v]}
        src = {"large2x": "https://images.pexels.com/3.jpeg", "medium": "m"}
        photo = {"id": 3, "url": "https://www.pexels.com/photo/3/", "photographer": "Al", "alt": "a beach",
                 "width": 4000, "height": 3000, "src": src}  # fmt: skip
        return {"photos": [photo]}

    p = Pexels("k" * 20, pex)
    photo = p.search("beach")[0]
    assert photo.credit == "Photo by Al on Pexels" and photo.license == "Pexels License" and photo.id == "p3"
    vid = p.search("beach", video=True)[0]
    assert vid.url.endswith("1080.mp4") and vid.kind == "video" and vid.duration_s == 9
    assert seen[0][2] == {"Authorization": "k" * 20}

    def fs(url: str, params: Any, hosts: Any, headers: Any = None) -> dict[str, Any]:
        assert params["token"] == "t" * 20 and "Attribution" in params["filter"]
        cc0 = "http://creativecommons.org/publicdomain/zero/1.0/"
        by = "https://creativecommons.org/licenses/by/4.0/"
        return {"results": [
            {"id": 1, "name": "Boom", "username": "u1", "duration": 1.2, "url": "https://freesound.org/s/1/",
             "license": cc0, "previews": {"preview-hq-mp3": "https://cdn.freesound.org/1.mp3"}},
            {"id": 2, "name": "NC", "license": "https://creativecommons.org/licenses/by-nc/4.0/", "previews": {}},
            {"id": 3, "name": "Whoosh", "username": "u3", "duration": 0.5, "url": "https://freesound.org/s/3/",
             "license": by, "previews": {"preview-hq-mp3": "https://cdn.freesound.org/3.mp3"}},
        ]}  # fmt: skip

    got = Freesound("t" * 20, fs).search("boom")
    assert [(r.id, r.license) for r in got] == [("s1", "CC0"), ("s3", "CC BY")]
    assert got[1].credit == "“Whoosh” by u3 (freesound.org), CC BY"


def test_downloads_stay_on_the_sources_hosts(tmp_path: Path) -> None:
    with pytest.raises(net.SourceError, match="not one of this source's hosts"):
        net.download("https://evil.example.com/x.jpg", tmp_path / "x.jpg", frozenset({"upload.wikimedia.org"}))
    with pytest.raises(net.SourceError):
        net.get_json("http://upload.wikimedia.org/x", {}, frozenset({"upload.wikimedia.org"}))  # not https
    with pytest.raises(net.SourceError, match="only https"):
        net.download("http://example.com/a.png", tmp_path / "a.png", None)


def test_fetch_writes_the_file_and_its_sidecar(tmp_path: Path) -> None:
    got: list[tuple[str, frozenset[str]]] = []

    def dl(url: str, dest: Path, hosts: frozenset[str], **_: Any) -> Path:
        got.append((url, hosts))
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"jpg")
        return dest

    r = Remote(source="commons", id="Lisboa837.png", title="Lisboa837", url="https://upload.wikimedia.org/a/Lisboa837.png",
               page="https://commons.wikimedia.org/wiki/File:Lisboa837.png", kind="image", license="CC BY-SA 4.0",
               credit="Lacobrigo, CC BY-SA 4.0, via Wikimedia Commons", entity={"id": "Q597", "label": "Lisbon"},
               tags=["Lisbon", "image"])  # fmt: skip
    path = fetch(r, tmp_path / "Library", download=dl)
    assert path.parent == tmp_path / "Library" / "downloaded" / "commons" and path.suffix == ".png"
    side = read_sidecar(path)
    assert side["license"] == "CC BY-SA 4.0" and side["entity"]["id"] == "Q597" and side["tags"] == ["Lisbon", "image"]
    assert "upload.wikimedia.org" in got[0][1]
    fetch(r, tmp_path / "Library", download=dl)
    assert len(got) == 1  # cached


def test_links_check_and_download(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    for bad in ("ftp://x", "not a link", "https://www.youtube.com/playlist?list=PL1",
                "https://www.youtube.com/watch?v=a&list=PL1", "https://www.youtube.com/@creator"):  # fmt: skip
        with pytest.raises(links.LinkError):
            links.check_link(bad)
    opts_seen: list[dict[str, Any]] = []

    def fake_ytdlp(url: str, opts: dict[str, Any]) -> dict[str, Any]:
        opts_seen.append(opts)
        Path(opts["outtmpl"].replace("%(ext)s", "mp4")).write_bytes(b"v")
        return {"title": "Big moment", "uploader": "SomeCreator", "duration": 30}

    url = "https://www.tiktok.com/@a/video/123"
    ref, info = links.download_reference(url, tmp_path / "dl", ytdlp=fake_ytdlp)
    assert ref.suffix == ".mp4" and info["title"] == "Big moment"
    assert opts_seen[0]["noplaylist"] is True and "height<=720" in opts_seen[0]["format"]
    assert opts_seen[0]["match_filter"]({"duration": 3600}) is not None  # an hour-long video is refused
    assert links.download_reference(url, tmp_path / "dl", ytdlp=fake_ytdlp)[1] == {"cached": True}
    media = links.download_media(url, tmp_path / "Library", ytdlp=fake_ytdlp)
    side = read_sidecar(media)
    assert side["source"] == "link" and side["license"] == links.UNKNOWN_LICENSE and "SomeCreator" in side["credit"]
    assert "height<=1080" in opts_seen[-1]["format"]

    def boom(url: str, opts: dict[str, Any]) -> dict[str, Any]:
        raise RuntimeError("\x1b[0;31mERROR:\x1b[0m [generic] Unsupported URL: https://x.example/")

    with pytest.raises(links.LinkError, match="isn't supported"):
        links.download_reference("https://x.example/page", tmp_path / "dl2", ytdlp=boom)
    direct: list[str] = []

    def fake_download(url: str, dest: Path, hosts: Any, **k: Any) -> Path:
        direct.append(url)
        return dest

    monkeypatch.setattr(links.net, "download", fake_download)
    links.download_reference("https://example.com/clip.MP4", tmp_path / "dl3", ytdlp=boom)
    assert direct == ["https://example.com/clip.MP4"]


class _FakeSecurity:
    def __init__(self) -> None:
        self.items: dict[str, str] = {}
        self.argv: list[list[str]] = []

    def __call__(self, argv: list[str], **kw: Any) -> Any:
        self.argv.append(argv)
        out, code = "", 0
        if argv[1] == "-i":
            parts = str(kw["input"]).split()
            self.items[parts[parts.index("-a") + 1]] = str(kw["input"]).split("-w '")[1].split("'")[0]
        elif argv[1] == "find-generic-password":
            acct = argv[argv.index("-a") + 1]
            out, code = (self.items[acct], 0) if acct in self.items else ("", 44)
        else:
            self.items.pop(argv[argv.index("-a") + 1], None)
        return type("R", (), {"returncode": code, "stdout": out})()


def test_keys_live_in_the_keychain_not_argv() -> None:
    sec = _FakeSecurity()
    k = Keys(sec)
    k.set("pexels", "  abcDEF123456789xyz  ")
    assert k.get("pexels") == "abcDEF123456789xyz" and k.status() == {"pexels": True, "freesound": False}
    assert all("abcDEF123456789xyz" not in " ".join(a) for a in sec.argv)
    for bad in ("short", "has space in it 123", "quote'injection12345"):
        with pytest.raises(ValueError):
            k.set("pexels", bad)
    with pytest.raises(ValueError):
        k.set("commons", "abcdefghijk")
    k.delete("pexels")
    assert k.status()["pexels"] is False


def test_media_rpc_keys_links_and_storage(daemon: Daemon, tmp_path: Path) -> None:
    sec = _FakeSecurity()
    register(daemon, daemon.engine, media_keys=Keys(sec))
    with DaemonClient(daemon.port, daemon.token) as c:
        assert c.call("media.status")["keys"] == {"pexels": False, "freesound": False}
        assert c.call("media.setKey", {"source": "freesound", "key": "f" * 32})["keys"]["freesound"] is True
        with pytest.raises(RpcCallError):
            c.call("media.setKey", {"source": "pexels", "key": "bad key"})
        assert c.call("media.clearKey", {"source": "freesound"})["keys"]["freesound"] is False
        with pytest.raises(RpcCallError):
            c.call("media.addLink", {"url": "https://www.youtube.com/playlist?list=PL1"})
        job = c.call("media.addLink", {"url": "https://www.youtube.com/watch?v=abc"})
        assert c.call("media.addLink", {"url": "https://www.youtube.com/watch?v=abc"})["id"] == job["id"]
    dl = daemon.engine.root / "references" / "downloads"
    dl.mkdir(parents=True)
    (dl / "ref_1.mp4").write_bytes(b"x" * 10)
    item = next(i for i in storage(daemon.engine.root)["items"] if i["id"] == "ref_downloads")
    assert item["bytes"] == 10 and item["detail"].startswith("1 video ")
