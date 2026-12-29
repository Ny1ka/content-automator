"""M4.1 preset management: the store, zip import safety, builds with a user preset, RPC and CLI."""

from __future__ import annotations

import json
import zipfile
from pathlib import Path
from typing import Any

import pytest

from engine.cli import main as cli_main
from engine.client import DaemonClient, RpcCallError
from engine.daemon import Daemon
from engine.panel_api import register, validate_build
from engine.policy import EnginePolicy
from engine.settings import Settings
from styles import PresetError, PresetStore, load_pack
from styles.pack import STYLE_SCHEMA_VERSION, StylePack, builtin_slugs
from styles.store import MAX_REFS
from tests.test_engine_daemon import daemon as daemon  # pyright: ignore[reportUnusedImport]


@pytest.fixture
def store(tmp_path: Path) -> PresetStore:
    return PresetStore(tmp_path / "Styles")


def test_builtins_listed_and_read_only(store: PresetStore) -> None:
    got = {p["slug"]: p for p in store.list()}
    assert set(builtin_slugs()) <= set(got)
    assert got["shorts_9x16"]["builtin"] is True
    assert got["shorts_9x16"]["aspect"] == "9:16"
    with pytest.raises(PresetError, match="duplicate it first"):
        store.update("shorts_9x16", {"zoom": {"scale": 1.1}})
    with pytest.raises(PresetError, match="duplicate it first"):
        store.delete("shorts_9x16")
    with pytest.raises(PresetError, match="duplicate it first"):
        store.add_ref("shorts_9x16", "https://youtu.be/x")


def test_create_copies_base_and_loads_for_builds(store: PresetStore) -> None:
    s = store.create("Funny short", base="shorts_1x1")
    assert s == {
        "slug": "funny_short", "name": "Funny short", "description": "", "aspect": "1:1",
        "builtin": False, "refs": 0, "learned": None, "score": None,
    }  # fmt: skip
    pack, folder = load_pack("funny_short", store.user_dir)
    assert folder == store.user_dir / "funny_short"
    assert pack.schema_version == STYLE_SCHEMA_VERSION
    assert pack.captions == load_pack("shorts_1x1")[0].captions
    assert (folder / "style.md").exists() and (folder / "feedback.jsonl").exists()
    assert json.loads((folder / "refs.json").read_text())["base"] == "shorts_1x1"
    with pytest.raises(PresetError, match="already a preset called"):
        store.create("funny SHORT")
    with pytest.raises(PresetError, match="already a preset called"):
        store.create("square SHORT")  # a builtin's name
    with pytest.raises(PresetError, match="no preset"):
        store.create("X y", base="nope")
    assert not [d for d in store.user_dir.iterdir() if d.name.startswith(".new_")]


def test_slug_is_unique_and_stable_across_rename(store: PresetStore) -> None:
    a = store.create("Shorts 9x16")  # slug would clash with the builtin
    assert a["slug"] == "shorts_9x16_2"
    b = store.rename(a["slug"], "  Hype   edit ")
    assert b["slug"] == "shorts_9x16_2" and b["name"] == "Hype edit"
    assert store.rename("shorts_9x16_2", "Hype edit")["name"] == "Hype edit"  # same name is a no-op
    d = store.duplicate("shorts_9x16_2")
    assert d["name"] == "Hype edit copy"
    assert store.duplicate("shorts_9x16_2")["name"] == "Hype edit copy 2"
    assert store.duplicate("shorts_9x16", "Mine")["slug"] == "mine"


def test_update_validates_merges_and_records_provenance(store: PresetStore) -> None:
    store.create("Mine")
    out = store.update("mine", {"zoom": {"scale": 1.15}, "description": "Fast GeoGuessr cuts"})
    assert out["style"]["zoom"]["scale"] == 1.15
    assert out["style"]["zoom"]["punch_scale"] == 1.3  # untouched siblings stay
    assert out["style"]["provenance"] == {"zoom.scale": "hand"}
    assert out["description"] == "Fast GeoGuessr cuts"
    with pytest.raises(PresetError, match=r"zoom.scale"):
        store.update("mine", {"zoom": {"scale": 5}})
    with pytest.raises(PresetError, match="captions.bogus"):
        store.update("mine", {"captions": {"bogus": 1}})
    with pytest.raises(PresetError, match="can't change slug"):
        store.update("mine", {"slug": "x"})
    assert store.pack("mine").zoom.scale == 1.15  # a failed update wrote nothing


def test_delete_moves_to_trash(store: PresetStore) -> None:
    store.create("Gone")
    out = store.delete("gone")
    assert Path(out["trash"]).parent == store.user_dir / ".trash"
    assert (Path(out["trash"]) / "style.json").exists()
    assert "gone" not in store.slugs()
    with pytest.raises(PresetError, match="no preset"):
        store.get("gone")
    with pytest.raises(PresetError, match="isn't a preset id"):
        store.get("../etc")


def test_references(store: PresetStore, tmp_path: Path) -> None:
    store.create("Mine")
    vid = tmp_path / "ref.mp4"
    vid.write_bytes(b"x")
    store.add_ref("mine", "https://www.youtube.com/watch?v=abc")
    out = store.add_ref("mine", str(vid))
    assert [(r["id"], r["kind"]) for r in out["references"]] == [("r1", "link"), ("r2", "file")]
    assert out["refs"] == 2
    with pytest.raises(PresetError, match="already in this preset"):
        store.add_ref("mine", "https://www.youtube.com/watch?v=abc")
    for bad, msg in [
        ("ftp://x.com/a", "only web links"),
        ("javascript:alert(1)", "only web links"),
        ("https://localhost", "doesn't look right"),
        ("ref.mp4", "paste"),
        (str(tmp_path / "missing.mp4"), "no file"),
    ]:
        with pytest.raises(PresetError, match=msg):
            store.add_ref("mine", bad)
    store.remove_ref("mine", "r1")
    assert store.add_ref("mine", "https://tiktok.com/@a/video/1")["references"][-1]["id"] == "r1"
    with pytest.raises(PresetError, match="isn't in this preset"):
        store.remove_ref("mine", "r9")
    for i in range(MAX_REFS - 2):  # creator presets: many clips of one creator
        store.add_ref("mine", f"https://example.com/{i}")
    with pytest.raises(PresetError, match=f"at most {MAX_REFS}"):
        store.add_ref("mine", "https://example.com/x")


def test_export_import_round_trip(store: PresetStore, tmp_path: Path) -> None:
    store.create("Mine")
    store.update("mine", {"captions": {"size_px": 90}})
    store.add_ref("mine", "https://youtu.be/abc")
    (store.user_dir / "mine" / "assets" / "sfx").mkdir(parents=True)
    (store.user_dir / "mine" / "assets" / "sfx" / "pop.wav").write_bytes(b"RIFF")
    z = store.export("mine", tmp_path / "out")
    assert z.name == "mine.zip"
    assert store.export("mine", tmp_path / "out").name == "mine_2.zip"
    with zipfile.ZipFile(z) as f:
        assert sorted(f.namelist()) == [
            "mine/assets/sfx/pop.wav", "mine/feedback.jsonl", "mine/refs.json", "mine/style.json", "mine/style.md",
        ]  # fmt: skip
    got = store.import_zip(z)
    assert got["slug"] == "mine_2" and got["name"] == "Mine (imported)" and got["refs"] == 1
    assert store.pack("mine_2").captions.size_px == 90
    assert (store.user_dir / "mine_2" / "assets" / "sfx" / "pop.wav").read_bytes() == b"RIFF"
    other = PresetStore(tmp_path / "elsewhere")
    assert other.import_zip(z)["slug"] == "mine"  # free slug and name keep the pack's own


def _zip(path: Path, files: dict[str, bytes], symlink: str | None = None) -> Path:
    with zipfile.ZipFile(path, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
        if symlink:
            info = zipfile.ZipInfo(symlink)
            info.external_attr = 0o120777 << 16
            z.writestr(info, "/etc/passwd")
    return path


def _style(**kw: Any) -> bytes:
    data = json.loads((load_pack("shorts_9x16")[1] / "style.json").read_text())
    data.update({"slug": "evil", "name": "Evil", **kw})
    return json.dumps(data).encode()


@pytest.mark.parametrize(
    ("files", "symlink", "msg"),
    [
        ({"p/style.json": _style(), "p/../../x.txt": b"x"}, None, "doesn't use"),
        ({"style.json": _style(), "/abs/x": b"x"}, None, "unsafe paths"),
        ({"style.json": _style(), "run.sh": b"x"}, None, "doesn't use"),
        ({"style.json": _style(), "assets/sfx/.hidden": b"x"}, None, "doesn't use"),
        ({"style.json": _style(), "assets/bin/x": b"x"}, None, "doesn't use"),
        ({"style.json": _style()}, "assets/sfx/link.wav", "links"),
        ({"style.md": b"hi"}, None, "no style.json"),
        ({"style.json": b"{"}, None, "isn't valid"),
        ({"style.json": _style(slug="../x")}, None, "isn't valid"),
    ],
)
def test_import_refuses_unsafe_zips(
    store: PresetStore, tmp_path: Path, files: dict[str, bytes], symlink: str | None, msg: str
) -> None:
    z = _zip(tmp_path / "p.zip", files, symlink)
    with pytest.raises(PresetError, match=msg):
        store.import_zip(z)
    assert not store.user_dir.exists() or not [d for d in store.user_dir.iterdir() if d.name != ".trash"]
    assert not (tmp_path / "x.txt").exists()


def test_import_refuses_non_zip_and_huge(store: PresetStore, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "a.zip").write_text("nope")
    with pytest.raises(PresetError, match="isn't a preset .zip"):
        store.import_zip(tmp_path / "a.zip")
    import styles.store as st

    monkeypatch.setattr(st, "MAX_ZIP_BYTES", 10)
    z = _zip(tmp_path / "b.zip", {"style.json": _style()})
    with pytest.raises(PresetError, match="too big"):
        store.import_zip(z)


def test_old_schema_still_loads() -> None:
    data = json.loads((load_pack("shorts_9x16")[1] / "style.json").read_text())
    assert data["schema_version"] == "1.0"
    p = StylePack.model_validate(data)
    assert p.transitions.kind == "cut" and p.provenance == {}


def test_validate_build_accepts_user_presets() -> None:
    p = {"vod": "x", "window": [1, 2], "presets": ["funny_short"]}
    with pytest.raises(ValueError, match="presets must be"):
        validate_build(p)
    assert validate_build(p, ["shorts_9x16", "funny_short"])["presets"] == ["funny_short"]


def test_cli(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    d = str(tmp_path / "S")
    assert cli_main(["presets", "new", "--name", "Funny short", "--dir", d]) == 0
    assert json.loads(capsys.readouterr().out)["slug"] == "funny_short"
    vals = ["--value", "zoom.scale=1.12", "--value", "captions.uppercase=false"]
    assert cli_main(["presets", "set", "funny_short", *vals, "--dir", d]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["style"]["zoom"]["scale"] == 1.12 and out["style"]["captions"]["uppercase"] is False
    assert cli_main(["presets", "list", "--dir", d]) == 0
    assert "funny_short" in capsys.readouterr().out
    assert cli_main(["presets", "set", "funny_short", "--value", "zoom.scale=9", "--dir", d]) == 1
    assert "zoom.scale" in capsys.readouterr().err
    assert cli_main(["presets", "export", "funny_short", "--out", str(tmp_path), "--dir", d]) == 0
    assert json.loads(capsys.readouterr().out)["path"].endswith("funny_short.zip")
    assert cli_main(["presets", "delete", "shorts_9x16", "--dir", d]) == 1


def test_presets_over_rpc(tmp_path: Path, daemon: Daemon) -> None:
    engine = daemon.engine
    settings = register(daemon, engine, policy=EnginePolicy(Settings(engine.root), apply_background=lambda on: True))
    settings.patch({"folders": {"styles": str(tmp_path / "Styles")}})
    with DaemonClient(daemon.port, daemon.token) as c:
        made = c.call("presets.create", {"name": "Funny short", "base": "shorts_9x16"})
        assert made["slug"] == "funny_short"
        got = c.call("presets.update", {"slug": "funny_short", "patch": {"zoom": {"scale": 1.1}}})
        assert got["style"]["zoom"]["scale"] == 1.1
        assert c.call("presets.addRef", {"slug": "funny_short", "value": "https://youtu.be/a"})["refs"] == 1
        assert c.call("presets.rename", {"slug": "funny_short", "name": "Funny"})["name"] == "Funny"
        dup = c.call("presets.duplicate", {"slug": "funny_short"})
        names = [p["name"] for p in c.call("presets.list", {})["presets"]]
        assert "Funny" in names and dup["name"] in names
        z = c.call("presets.export", {"slug": "funny_short"})["path"]
        assert Path(z).parent == tmp_path / "Styles" / "Exports"
        assert c.call("presets.import", {"path": z})["name"] == "Funny (imported)"
        with pytest.raises(RpcCallError, match="duplicate it first"):
            c.call("presets.delete", {"slug": "shorts_9x16"})
        assert c.call("presets.delete", {"slug": dup["slug"]})["ok"] is True
        with pytest.raises(RpcCallError, match="presets must be"):
            c.call("build.submit", {"vod": "f" * 16, "window": [1, 2], "presets": ["nope"]})


def test_learn_over_rpc(tmp_path: Path, daemon: Daemon) -> None:
    engine = daemon.engine
    opened: list[list[str]] = []
    policy = EnginePolicy(Settings(engine.root), apply_background=lambda on: True)
    settings = register(daemon, engine, policy=policy, opener=opened.append)
    settings.patch({"folders": {"styles": str(tmp_path / "Styles")}})
    with DaemonClient(daemon.port, daemon.token) as c:
        c.call("presets.create", {"name": "Mine"})
        with pytest.raises(RpcCallError, match="add a reference first"):
            c.call("presets.learn", {"slug": "mine"})
        with pytest.raises(RpcCallError, match="built-in"):
            c.call("presets.learn", {"slug": "shorts_9x16"})
        with pytest.raises(RpcCallError, match="no preset"):
            c.call("presets.learn", {"slug": "nope"})
        with pytest.raises(RpcCallError, match="no style report yet"):
            c.call("presets.openReport", {"slug": "mine"})
        c.call("presets.addRef", {"slug": "mine", "value": "https://youtu.be/a"})
        job = c.call("presets.learn", {"slug": "mine"})
        assert job["kind"] == "learn" and job["params"] == {"slug": "mine", "name": "Mine"}
        assert c.call("presets.learn", {"slug": "mine"})["id"] == job["id"]  # one at a time per preset
        (tmp_path / "Styles" / "mine" / "report.html").write_text("<html></html>")
        assert c.call("presets.openReport", {"slug": "mine"}) == {"ok": True}
        assert opened == [["open", str(tmp_path / "Styles" / "mine" / "report.html")]]


def test_build_uses_a_user_preset(tmp_path: Path) -> None:
    from edit_ir.model import EditIR
    from engine.build import build
    from tests.test_passes import make_index

    store = PresetStore(tmp_path / "Styles")
    store.create("Square mine", base="shorts_1x1")
    store.update("square_mine", {"captions": {"enabled": False}})
    view = make_index(tmp_path, tmp_path / "vod.mp4")
    res = build(
        view, presets=["square_mine"], window=(2.0, 12.0), edits_root=tmp_path / "edits",
        renders_root=tmp_path / "r", render=False, styles_dir=store.user_dir,
    )  # fmt: skip
    assert res[0].deliverable.endswith("_square_mine")
    ir = EditIR.model_validate_json(res[0].ir_path.read_text())
    assert (ir.timeline.width, ir.timeline.height) == (1080, 1080)
    assert not [i for i in ir.items if i.kind == "caption"]
    assert [i for i in ir.items if i.kind == "clip"]


def test_default_preset_any_existing_preset(tmp_path: Path, daemon: Daemon) -> None:
    from engine.panel_api import default_preset

    engine = daemon.engine
    settings = register(daemon, engine, policy=EnginePolicy(Settings(engine.root), apply_background=lambda on: True))
    settings.patch({"folders": {"styles": str(tmp_path / "Styles")}})
    with DaemonClient(daemon.port, daemon.token) as c:
        c.call("presets.create", {"name": "Mine"})
        assert c.call("settings.set", {"default_preset": "mine"})["default_preset"] == "mine"
        with pytest.raises(RpcCallError, match="no preset"):
            c.call("settings.set", {"default_preset": "nope"})
        assert default_preset(settings) == "mine"
        c.call("presets.delete", {"slug": "mine"})
        assert default_preset(settings) == "shorts_9x16"


def test_put_back_restores_values_and_where_they_came_from(tmp_path: Path) -> None:
    store = PresetStore(tmp_path)
    slug = store.create("Funny short")["slug"]
    store.update(slug, {"zoom": {"scale": 1.4}}, source="measured")
    before = json.loads((tmp_path / slug / "style.json").read_text())
    change = {"zoom": {"scale": 1.1}, "inserts": {"per_min": 3.0}}
    was = store.values(slug, change)
    store.update(slug, change)
    store.put_back(slug, was, change)
    assert json.loads((tmp_path / slug / "style.json").read_text()) == before


def test_put_back_touches_nothing_that_changed_since(tmp_path: Path) -> None:
    store = PresetStore(tmp_path)
    slug = store.create("Funny short")["slug"]
    change = {"zoom": {"scale": 1.1}}
    was = store.values(slug, change)
    store.update(slug, change)
    store.update(slug, {"zoom": {"scale": 1.5}})
    with pytest.raises(PresetError, match="changed since"):
        store.put_back(slug, was, change)
    assert store.pack(slug).zoom.scale == 1.5
