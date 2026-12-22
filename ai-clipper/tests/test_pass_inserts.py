"""M5.3 pass 6, placing inserts: lines and triggers, choosing, finding, the safe fallback, SFX and the
compilers. (tests/test_inserts.py covers finding inserts in references, M4.3.)"""

from __future__ import annotations

import json
import subprocess
from pathlib import Path
from typing import Any

import pytest
from PIL import Image

from compile.ffmpeg import compile_ffmpeg
from compile.resolve import compile_resolve
from edit_ir import EditIR, MediaInsert, Placement, Provenance, Range, Sfx, Zoom
from index.view import IndexView
from media.finder import Finder, Want
from media.library import Library, write_sidecar
from passes import build_short
from passes.inserts import keywords, reaction_query
from resolve_api import SPIKE_PREFIX
from styles import load_pack
from styles.check import check_plan, open_slots
from styles.pack import InsertRule, InsertSpec, StylePack
from tests.test_compile_resolve import _fake_project  # pyright: ignore[reportPrivateUsage]
from tests.test_passes import HAS_FFMPEG, make_index
from tests.test_passes import synth_vod as synth_vod  # pyright: ignore[reportUnusedImport]  # fixture

SCRIPT = [  # (start s, sentence)
    (0.8, "okay so here we go."),
    (2.6, "this is Lisbon right here."),
    (6.0, "three hours later we are back."),
    (11.2, "and then Brazil showed up again."),
    (15.0, "no way that is insane."),
]


def _view(tmp_path: Path, vod: Path) -> IndexView:
    view = make_index(tmp_path, vod)
    words: list[list[Any]] = []
    for t0, sent in SCRIPT:
        t = t0
        for w in sent.split():
            words.append([w, round(t, 2), round(t + 0.3, 2), 0.95])
            t += 0.4
    (view.dir / "transcript.json").write_text(json.dumps({"words": words, "segments": []}))
    (view.dir / "sounds.json").write_text(
        json.dumps({"events": [{"type": "laugh", "start": 16.6, "end": 17.4, "peak": 0.9}]})
    )
    return IndexView(view.dir)


def _style(cards: bool = True, per_min: float = 13.0) -> tuple[StylePack, Path]:
    style, folder = load_pack("shorts_9x16")
    rules = [
        InsertRule(trigger="names", media="photo", share=0.8, count=5),
        InsertRule(trigger="reaction", media="meme", share=0.7, count=3),
    ]
    if cards:
        rules.append(InsertRule(trigger="pause", media="text_card", share=0.5, count=2))
    ins = InsertSpec(enabled=True, per_min=per_min, min_s=1.0, max_s=2.0, placement="full", rules=rules, sfx="whoosh")
    return style.model_copy(update={"inserts": ins}), folder


def _img(path: Path, color: tuple[int, int, int]) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (640, 640), color).save(path)
    return path


def _library(tmp_path: Path, *, lisbon: bool = True) -> Library:
    lib_dir = tmp_path / "Library"
    if lisbon:
        meta = {"source": "commons", "license": "CC BY-SA 4.0", "credit": "Ann, CC BY-SA 4.0, via Wikimedia Commons"}
        write_sidecar(_img(lib_dir / "images" / "Lisbon.png", (255, 0, 255)), meta)
    _img(lib_dir / "reactions" / "laughing cat.png", (0, 255, 0))
    lib = Library(lib_dir, tmp_path / "lib.sqlite", root=tmp_path)
    lib.scan(analyze=lambda paths: {})
    return lib


def _build(view: IndexView, style: StylePack, folder: Path, finder: Any, report: dict[str, Any]) -> EditIR:
    return build_short(view, style, folder, (0.5, 19.0), job="j", deliverable="d", media=finder, report=report)


def test_helpers() -> None:
    assert keywords("we found the most beautiful sandy beach ever") == "found beautiful sandy beach"
    from passes.inserts import Line

    ln = Line("L1", [], 0, 1)
    ln.sound = "laugh"
    assert reaction_query(ln) == "laughing"


def test_pass6_places_cards_drops_and_slots(tmp_path: Path, synth_vod: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CA_DATA_DIR", str(tmp_path / "data"))
    view = _view(tmp_path, synth_vod)
    style, folder = _style()
    lib = _library(tmp_path)
    report: dict[str, Any] = {}
    ir = _build(view, style, folder, Finder(lib, cache=tmp_path / "cache"), report)
    ins = sorted((i for i in ir.items if isinstance(i, MediaInsert)), key=lambda i: i.record.start)
    roles = [(m.role, m.query, m.slot) for m in ins]
    assert ("referential", "Lisbon", False) in roles
    lis = next(m for m in ins if m.query == "Lisbon")
    assert lis.asset.endswith("Lisbon.png") and lis.license == "CC BY-SA 4.0" and lis.credit and lis.confidence == 0.9
    assert lis.line and "Lisbon" in lis.line and lis.provenance.pass_name == "inserts"
    lis_word = next(w for w in view.words if w.text == "Lisbon")
    fps = float(ir.timeline.fps)
    assert abs(lis.record.start / fps - (lis_word.start - 0.5)) < 0.6  # on the name (window starts at 0.5 s)
    card = next(m for m in ins if m.source == "generated")
    assert card.query == "three hours later" and Path(card.asset).exists() and card.placement == Placement()
    assert any(m.role == "reaction" and m.asset.endswith("laughing cat.png") for m in ins)
    inserts_report = report["inserts"]
    assert any("Brazil" in d["line"] for d in inserts_report["dropped"])  # not essential, not found: dropped
    assert inserts_report["slots"] == 0 and inserts_report["placed"] == len(ins)
    # never more than the budget, never in the first second, never overlapping
    assert len(ins) <= inserts_report["budget"] and all(m.record.start >= fps for m in ins)
    assert all(a.record.end <= b.record.start for a, b in zip(ins, ins[1:], strict=False))
    zooms = [z for z in ir.items if isinstance(z, Zoom)]
    assert not any(z.record.span.overlaps(m.record.span) for z in zooms for m in ins)
    hits = [s for s in ir.items if isinstance(s, Sfx) and s.trigger and s.trigger.startswith("media_")]
    assert {h.trigger for h in hits} == {m.id for m in ins}


def test_essential_name_not_found_is_a_slot(tmp_path: Path, synth_vod: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CA_DATA_DIR", str(tmp_path / "data"))
    view = _view(tmp_path, synth_vod)
    for cards in (True, False):
        style, folder = _style(cards=cards)
        report: dict[str, Any] = {}
        lib = _library(tmp_path / ("c" if cards else "n"), lisbon=False)
        ir = _build(view, style, folder, Finder(lib, cache=tmp_path / "cache"), report)
        slot = next(m for m in ir.items if isinstance(m, MediaInsert) and m.slot)
        assert slot.query == "Lisbon" and slot.role == "referential"
        if cards:  # the preset uses text cards: a self-made card naming it fills the slot for now
            assert slot.asset and slot.source == "generated" and open_slots(ir) == 0
        else:  # nothing renders; Resolve gets a disabled placeholder and a marker
            assert slot.asset == "" and open_slots(ir) == 1
            assert not any(s.trigger == slot.id for s in ir.items if isinstance(s, Sfx))  # no whoosh over nothing
        assert report["inserts"]["slots"] == 1


def test_finder_bars_and_lookalikes(tmp_path: Path) -> None:
    lib = _library(tmp_path)
    f = Finder(lib, cache=tmp_path / "c")
    got = f.find(Want("referential", "Lisbon", "Lisbon", ("image",)))
    assert got[0].confidence == 0.9 and got[0].path.endswith("Lisbon.png")
    assert f.find(Want("referential", "Porto", "Porto", ("image",))) == []
    assert f.lookups == 0  # sources off: nothing asked online

    calls: list[str] = []

    def fake_get(url: str, params: dict[str, Any], hosts: Any, headers: Any = None) -> dict[str, Any]:
        calls.append(str(params.get("action")))
        raise OSError("offline")

    off = Finder(lib, sources={"commons": True}, cache=tmp_path / "c", get_json=fake_get)
    assert off.find(Want("referential", "Porto", "Porto", ("image",))) == [] and off.errors  # an error is "nothing"
    off.find(Want("referential", "Porto", "Porto", ("image",)))
    assert calls == ["wbsearchentities"]  # cached for the re-plans


def test_commons_entity_confidence(tmp_path: Path) -> None:
    from tests.test_media_sources import _replay  # pyright: ignore[reportPrivateUsage]

    f = Finder(None, sources={"commons": True}, cache=tmp_path / "c", get_json=_replay())
    got = f.find(Want("referential", "Lisbon", "Lisbon", ("image",)))
    assert got[0].source == "commons" and got[0].confidence == pytest.approx(0.85) and got[0].remote is not None
    assert [g.remote.entity["role"] for g in got if g.remote] == ["image", "flag", "map"]
    assert got[2].confidence < 0.7  # the district's map: another item, not the city

    # the answers are on disk: a second finder (the next build) asks nothing
    def offline(*_: object) -> dict[str, object]:
        raise AssertionError("asked online")

    again = Finder(None, sources={"commons": True}, cache=tmp_path / "c", get_json=offline)
    assert [g.confidence for g in again.find(Want("referential", "Lisbon", "Lisbon", ("image",)))] == [
        g.confidence for g in got
    ] and not again.errors


def test_a_bare_name_must_be_famous() -> None:
    from media.finder import NOT_A_THING, entity_confidence

    assert entity_confidence(True, 1, 267) >= 0.85  # Lisbon, Brazil, Neymar
    assert entity_confidence(True, 1, 10) < 0.7  # "Ross": a family name, a small town
    assert entity_confidence(True, 2, 8) >= 0.85  # "Los Pollos …": two words narrow it
    assert entity_confidence(False, 1, 500) < 0.7
    assert NOT_A_THING.search("male given name") and NOT_A_THING.search("family name")
    assert not NOT_A_THING.search("Brazilian footballer (born 1992)")


def test_live_calls_are_capped_per_build(tmp_path: Path) -> None:
    from media import finder as fm

    calls: list[str] = []

    def get(url: str, params: dict[str, object], hosts: object, headers: object = None) -> dict[str, object]:
        calls.append(str(params.get("search", params.get("ids", ""))))
        return {"search": []}

    f = Finder(None, sources={"commons": True}, cache=tmp_path / "c", get_json=get)
    old = fm.MIN_INTERVAL_S
    fm.MIN_INTERVAL_S = 0.0
    try:
        for n in range(fm.MAX_LIVE_CALLS + 5):
            f.find(Want("referential", f"Place{n}", f"Place{n}", ("image",)))
    finally:
        fm.MIN_INTERVAL_S = old
    assert len(calls) == fm.MAX_LIVE_CALLS and f.errors  # the rest count as "nothing found"


def test_plan_check_counts_slots(tmp_path: Path, synth_vod: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CA_DATA_DIR", str(tmp_path / "data"))
    view = _view(tmp_path, synth_vod)
    style, folder = _style(cards=False)
    ir = _build(view, style, folder, Finder(_library(tmp_path, lisbon=False), cache=tmp_path / "c"), {})
    got = check_plan(ir, style, None, view)
    row = next(r for r in got["metrics"] if r["name"] == "inserts_per_min")
    assert row["value"] > 0  # the slot is planned


def _ir_with_insert(tmp_path: Path, view: IndexView, asset: str, *, slot: bool = False) -> EditIR:
    style, folder = load_pack("shorts_9x16")
    ir = build_short(view, style, folder, (0.5, 6.0), job="j", deliverable="d")
    m = MediaInsert(id="media_1", record=Range(start=30, duration=45), provenance=Provenance(pass_name="test"),
                    asset=asset, slot=slot, query="Lisbon", line="this is Lisbon", credit="Ann, CC BY-SA 4.0",
                    license="CC BY-SA 4.0", placement=Placement(x=0.1, y=0.1, w=0.8, h=0.4))  # fmt: skip
    data = ir.model_dump()
    data["items"] = [*data["items"], m.model_dump()]
    return EditIR.model_validate(data)


@pytest.mark.skipif(not HAS_FFMPEG, reason="needs ffmpeg")
def test_ffmpeg_renders_the_insert_in_its_box(tmp_path: Path, synth_vod: Path) -> None:
    view = make_index(tmp_path, synth_vod)
    pic = _img(tmp_path / "magenta.png", (255, 0, 255))
    ir = _ir_with_insert(tmp_path, view, str(pic))
    out = compile_ffmpeg(ir, tmp_path / "o.mp4", work_dir=tmp_path / "w").out
    W, H = ir.timeline.width, ir.timeline.height  # noqa: N806

    def frame_at(t: float) -> Image.Image:
        png = tmp_path / f"f{t}.png"
        subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-i", str(out), "-frames:v", "1", str(png)], check=True
        )
        return Image.open(png).convert("RGB")

    fps = float(ir.timeline.fps)
    mid, early = 52 / fps, 10 / fps  # the insert is frames 30–75
    inside = frame_at(mid).getpixel((W // 2, int(H * 0.3)))
    outside = frame_at(mid).getpixel((W // 2, int(H * 0.8)))
    before = frame_at(early).getpixel((W // 2, int(H * 0.3)))
    assert isinstance(inside, tuple) and isinstance(outside, tuple) and isinstance(before, tuple)
    assert inside[0] > 200 and inside[1] < 60 and inside[2] > 200  # magenta in the box during the insert
    assert not (outside[0] > 200 and outside[1] < 60 and outside[2] > 200)
    assert not (before[0] > 200 and before[1] < 60 and before[2] > 200)
    slot = _ir_with_insert(tmp_path, view, "", slot=True)
    graph = compile_ffmpeg(slot, tmp_path / "s.mp4", work_dir=tmp_path / "ws", dry_run=True)
    assert "magenta" not in " ".join(graph.command) and not any("insc" in c for c in graph.command)


@pytest.mark.skipif(not HAS_FFMPEG, reason="needs ffmpeg")
def test_resolve_places_inserts_and_disables_slot_placeholders(tmp_path: Path, synth_vod: Path) -> None:
    view = make_index(tmp_path, synth_vod)
    pic = _img(tmp_path / "pic.png", (255, 0, 255))
    for slot in (False, True):
        ir = _ir_with_insert(tmp_path, view, "" if slot else str(pic), slot=slot)
        _, app = _fake_project()
        project = app.open_project(f"{SPIKE_PREFIX}-unit")
        res = compile_resolve(ir, project, work_dir=tmp_path / f"w{slot}", encoder=lambda png, n, fps, out: out)  # pyright: ignore[reportUnknownLambdaType,reportUnknownArgumentType]
        tl = project.timeline(ir.timeline.name)
        assert tl is not None
        v3 = tl.items("video", 3)
        assert len(v3) == 1 and (v3[0].start, v3[0].end) == (30, 75)
        assert v3[0].custom_data() == ["media_1"]
        assert v3[0].raw.enabled is (not slot)  # a slot's placeholder never renders
        marks = [m for m in tl.raw.markers.values() if m["customData"].startswith("slot|")]
        assert len(marks) == (1 if slot else 0)
        if slot:
            assert marks[0]["color"] == "Red" and "Lisbon" in marks[0]["note"]
        assert not any("not compiled to Resolve" in w for w in res.warnings)


def test_polish_removing_a_slot_takes_its_marker(tmp_path: Path, synth_vod: Path) -> None:
    """M6.5: a removed (or filled) slot's "Fill this slot" marker goes with it on the patched timeline."""
    import json

    from compile.patch import patch_resolve
    from polish.ops import Remove, apply_ops

    view = make_index(tmp_path, synth_vod)
    ir = _ir_with_insert(tmp_path, view, "", slot=True)
    _, app = _fake_project()
    project = app.open_project(f"{SPIKE_PREFIX}-unit")
    mp = tmp_path / "v1.map.json"
    compile_resolve(ir, project, work_dir=tmp_path / "w", map_path=mp, encoder=lambda png, n, fps, out: out)  # pyright: ignore[reportUnknownLambdaType,reportUnknownArgumentType]
    slot = ir.by_id("media_1")
    new = apply_ops(ir, slot.record.span, [Remove(item="media_1")]).ir
    patch_resolve(project, ir, new, work_dir=tmp_path / "w", old_map=json.loads(mp.read_text()),
                  map_path=tmp_path / "v2.map.json", encoder=lambda png, n, fps, out: out)  # fmt: skip  # pyright: ignore[reportUnknownLambdaType,reportUnknownArgumentType]
    old_tl, new_tl = project.timeline(ir.timeline.name), project.timeline(new.timeline.name)
    assert old_tl is not None and new_tl is not None
    assert any(m["customData"] == "slot|media_1" for m in old_tl.raw.markers.values())  # v1 keeps it
    assert not any(m["customData"].startswith("slot|") for m in new_tl.raw.markers.values())
    assert not new_tl.items("video", 3)


def test_jobs_row_brief() -> None:
    from engine.panel_api import insert_brief

    assert insert_brief(None) is None
    slot = {"query": "Lisbon", "line": "this is Lisbon", "start_s": 2.0}
    full = {"placed": 2, "slots": [{"id": "m", **slot}], "credits": ["Ann"], "credits_file": "/r/a.credits.txt"}
    got = insert_brief({**full, "dropped": [{"line": "x"}]})
    assert got == {"placed": 2, "slots": [slot], "credits_file": "/r/a.credits.txt"}


def test_a_downloaded_picture_is_not_shown_twice(
    tmp_path: Path, synth_vod: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """M5.3 eval: one Commons picture went in three times, because a remote pick's ref changes from
    `commons:id` to the file path once it's downloaded."""
    from media.finder import Found
    from media.sources import Remote

    monkeypatch.setenv("CA_DATA_DIR", str(tmp_path / "data"))
    view = make_index(tmp_path, synth_vod)
    words: list[list[Any]] = []
    for t0, sent in [
        (1.5, "this is Lisbon right here."),
        (7.0, "Lisbon again for real."),
        (13.0, "back in Lisbon now."),
    ]:
        t = t0
        for w in sent.split():
            words.append([w, round(t, 2), round(t + 0.3, 2), 0.95])
            t += 0.4
    (view.dir / "transcript.json").write_text(json.dumps({"words": words, "segments": []}))
    view = IndexView(view.dir)
    pic = _img(tmp_path / "dl" / "Lisbon.jpg", (255, 0, 255))

    class OnePicture:
        errors: list[str] = []

        def find(self, want: Want) -> list[Found]:
            r = Remote("commons", "File:Lisbon.jpg", "Lisbon", "https://upload.wikimedia.org/x.jpg", "page", "image",
                       "CC BY-SA 4.0", "Ann, CC BY-SA 4.0, via Wikimedia Commons", 640, 640)  # fmt: skip
            return [Found("", 0.85, "commons", r.license, r.credit, "image", 640, 640, remote=r)]

        def materialize(self, f: Found) -> Found:
            f.path = str(pic)
            return f

    class LibraryFirst(OnePicture):
        """Once downloaded, the picture is also in the library, found by its path before Commons."""

        def __init__(self) -> None:
            self.got = False

        def find(self, want: Want) -> list[Found]:
            remote = super().find(want)
            own = Found(str(pic), 0.9, "commons", "CC BY-SA 4.0", "Ann", "image", 640, 640)
            return [own, *remote] if self.got else remote

        def materialize(self, f: Found) -> Found:
            self.got = True
            return super().materialize(f)

    style, folder = _style(cards=False)
    for finder in (OnePicture(), LibraryFirst()):
        report: dict[str, Any] = {}
        ir = _build(view, style, folder, finder, report)
        placed = [m for m in ir.items if isinstance(m, MediaInsert) and m.asset]
        assert len(placed) == 1 and placed[0].asset == str(pic)
        assert not any(m.slot for m in ir.items if isinstance(m, MediaInsert))  # shown once: nothing to fill
        assert any(d["why"] == "already shown in this short" for d in report["inserts"]["dropped"])


def test_reaction_alternatives_need_one_exact_name(tmp_path: Path) -> None:
    lib = _library(tmp_path)  # reactions/laughing cat.png
    f = Finder(lib, cache=tmp_path / "c", model=None)
    got = f.find(Want("reaction", "screaming laughing", kinds=("image",)))
    assert got and got[0].path.endswith("laughing cat.png") and got[0].confidence >= 0.9


def test_a_sticker_is_shown_whole(tmp_path: Path, synth_vod: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """M5.3 eval: emoji stickers were cropped to fill the box."""
    from media.generate import sticker
    from passes.inserts import STICKER_BOX, _cutout  # pyright: ignore[reportPrivateUsage]

    monkeypatch.setenv("CA_DATA_DIR", str(tmp_path / "data"))
    lib_dir = tmp_path / "Library"
    (lib_dir / "reactions").mkdir(parents=True)
    png = sticker("😂", tmp_path / "s")
    (lib_dir / "reactions" / "laughing.png").write_bytes(png.read_bytes())
    assert _cutout(str(lib_dir / "reactions" / "laughing.png"))
    assert not _cutout(str(_img(tmp_path / "solid.png", (1, 2, 3))))
    lib = Library(lib_dir, tmp_path / "lib.sqlite", root=tmp_path)
    lib.scan(analyze=lambda paths: {})
    view = _view(tmp_path, synth_vod)
    style, folder = _style(cards=False)
    ir = _build(view, style, folder, Finder(lib, cache=tmp_path / "c", model=None), {})
    m = next(i for i in ir.items if isinstance(i, MediaInsert) and i.role == "reaction")
    assert m.fit == "contain" and m.background == "none" and m.placement.w == pytest.approx(STICKER_BOX)


def test_names_match_wikidata_labels_but_not_common_nouns(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """M5.3 eval: "Counter Strike" missed "Counter-Strike"; "Neon" (a streamer) nearly became the element."""
    from media import finder as fm
    from media.sources import Remote

    def remote(qid: str, label: str, desc: str, role: str, links: int) -> Remote:
        ent = {"id": qid, "label": label, "description": desc, "matched": label, "role": role, "sitelinks": str(links)}
        return Remote("commons", f"File:{qid}.png", label, "u", "p", "image", "CC0", "c", 800, 800, entity=ent)

    answers = {
        "Counter Strike": [remote("Q1", "Counter-Strike", "video game series by Valve", "logo", 40)],
        "Neon": [remote("Q654", "neon", "chemical element with symbol Ne", "image", 200)],
    }

    class FakeCommons:
        def __init__(self, get: object) -> None:
            pass

        def for_name(self, name: str) -> list[Remote]:
            return answers[name]

    monkeypatch.setattr(fm, "Commons", FakeCommons)
    f = Finder(None, sources={"commons": True}, cache=tmp_path / "c")
    cs = f.find(Want("referential", "Counter Strike", "Counter Strike", ("image",)))
    assert cs and cs[0].confidence >= fm.BAR["referential"]  # hyphen or not, the same name
    assert f.find(Want("referential", "Neon", "Neon", ("image",))) == []  # lower-case label: a common noun
