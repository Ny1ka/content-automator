"""Contract tests for resolve_api: the same assertions against the fake and against a real Resolve.

    uv run pytest -q tests/test_resolve_contract.py              # fake only (CI)
    uv run pytest -q -m resolve tests/test_resolve_contract.py   # also the real one (Resolve running)

The real run only ever touches a fresh `content-automator-spike-contract-*` project.
"""

from __future__ import annotations

import shutil
import subprocess
import time
import uuid
from collections.abc import Iterator
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

import pytest

from resolve_api import (
    SPIKE_PREFIX,
    AppendSpec,
    MediaItem,
    Project,
    ProjectGuardError,
    ResolveApp,
    ResolveCallFailed,
    fps_setting,
    try_connect,
)
from resolve_api.fake import FakeResolve

SRC_FPS, SRC_FRAMES = 60, 1200  # 20 s at 60 fps


@dataclass
class Env:
    kind: str
    app: ResolveApp
    project: Project
    media: MediaItem
    silent: MediaItem  # video only, no audio stream
    out_dir: Path


def _make_media(d: Path) -> tuple[Path, Path]:
    a, b = d / "ca_contract_src.mov", d / "ca_contract_silent.mov"
    ff = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=s=640x360:r={SRC_FPS}:d=20"]
    subprocess.run(
        [*ff, "-f", "lavfi", "-i", "sine=f=440:d=20", "-c:v", "prores_ks", "-profile:v", "0", "-c:a", "pcm_s16le",
         "-shortest", str(a)],
        check=True,
    )  # fmt: skip
    subprocess.run([*ff, "-c:v", "prores_ks", "-profile:v", "0", str(b)], check=True)
    return a, b


@pytest.fixture(scope="module", params=["fake", pytest.param("real", marks=pytest.mark.resolve)])
def env(request: pytest.FixtureRequest, tmp_path_factory: pytest.TempPathFactory) -> Iterator[Env]:
    d = tmp_path_factory.mktemp("resolve_contract")
    name = f"{SPIKE_PREFIX}-contract-{time.strftime('%Y%m%d-%H%M%S')}"
    if request.param == "fake":
        a, b = d / "ca_contract_src.mov", d / "ca_contract_silent.mov"
        info = {str(a): (float(SRC_FPS), SRC_FRAMES, True), str(b): (float(SRC_FPS), SRC_FRAMES, False)}
        raw = FakeResolve(media_info=lambda p: info[p])
    else:
        if shutil.which("ffmpeg") is None:
            pytest.skip("ffmpeg needed to make contract media")
        raw = try_connect()
        if raw is None:
            pytest.skip("Resolve is not running with External scripting = Local")
        a, b = _make_media(d)
    app = ResolveApp(raw)
    project = app.open_project(name, allow=lambda n: n.startswith(SPIKE_PREFIX))
    pool = project.media_pool
    media, silent = pool.import_media([a, b], pool.folder("CA/Source"))
    yield Env(request.param, app, project, media, silent, d / "renders")
    if request.param == "real":
        app.save_project()


def _tl(env: Env, fps: int = 60, w: int = 1080, h: int = 1920):  # noqa: ANN202
    return env.project.media_pool.create_timeline(f"ct_{uuid.uuid4().hex[:8]}", fps=Fraction(fps), width=w, height=h)


def test_identity(env: Env) -> None:
    assert "DaVinci Resolve" in env.app.product
    assert env.app.is_studio
    assert env.app.version


def test_project_guard(env: Env) -> None:
    with pytest.raises(ProjectGuardError):
        env.app.open_project("someone-elses-project", allow=lambda n: n.startswith(SPIKE_PREFIX))
    cur = env.app.current_project()
    assert cur is not None and cur.name == env.project.name


def test_folders_are_found_not_duplicated(env: Env) -> None:
    pool = env.project.media_pool
    pool.folder("CA/SFX")
    pool.folder("CA/SFX")
    ca = [f for f in pool.root().subfolders() if f.name == "CA"]
    assert len(ca) == 1
    assert sorted(f.name for f in ca[0].subfolders()) == ["SFX", "Source"]


def test_import_is_idempotent(env: Env) -> None:
    pool = env.project.media_pool
    src = pool.folder("CA/Source")
    again = pool.import_media([env.media.path], src)
    assert [m.path for m in again] == [env.media.path]
    assert len(src.clips()) == 2
    assert env.media.fps == SRC_FPS
    assert env.media.frames == SRC_FRAMES


def test_timeline_settings_override_project(env: Env) -> None:
    tl = _tl(env, fps=30, w=1080, h=1920)
    assert tl.fps == 30
    assert str(tl.setting("timelineResolutionWidth")) == "1080"
    assert str(tl.setting("timelineResolutionHeight")) == "1920"
    assert tl.start_frame == 3600 * 30
    with pytest.raises(ResolveCallFailed):
        env.project.media_pool.create_timeline(tl.name, fps=Fraction(30), width=1080, height=1920)


def test_append_is_half_open_and_relative(env: Env) -> None:
    tl = _tl(env)
    pool = env.project.media_pool
    items = pool.append(
        tl,
        [
            AppendSpec(env.media, 0, 120, track=1, record=0),
            AppendSpec(env.media, 600, 660, track=1, record=200),  # leaves a gap at 120..200
        ],
    )
    assert [(i.start, i.end, i.source_start, i.source_end) for i in items] == [(0, 120, 0, 120), (200, 260, 600, 660)]
    assert tl.end_frame == 260
    assert [(i.start, i.end) for i in tl.items("audio", 1)] == [(0, 120), (200, 260)]


def test_video_only_and_upper_tracks(env: Env) -> None:
    tl = _tl(env)
    tl.ensure_tracks("video", 5)
    tl.ensure_tracks("audio", 3)
    assert (tl.track_count("video"), tl.track_count("audio")) == (5, 3)
    tl.set_track_name("video", 4, "Captions")
    pool = env.project.media_pool
    pool.append(tl, [AppendSpec(env.media, 0, 60, track=2, record=30, media_type="video")])
    pool.append(tl, [AppendSpec(env.silent, 0, 60, track=4, record=0)])
    assert [(i.start, i.end) for i in tl.items("video", 2)] == [(30, 90)]
    assert [(i.start, i.end) for i in tl.items("video", 4)] == [(0, 60)]
    assert tl.items("audio", 1) == []


def test_source_frames_conform_to_timeline_rate(env: Env) -> None:
    tl = _tl(env, fps=30)
    items = env.project.media_pool.append(
        tl, [AppendSpec(env.media, 0, 300, record=0), AppendSpec(env.media, 300, 599, record=150)]
    )
    assert [(i.start, i.end) for i in items] == [(0, 150), (150, 299)]  # 299 source frames floor to 149


def test_empty_range_is_refused(env: Env) -> None:
    tl = _tl(env)
    with pytest.raises(ResolveCallFailed):
        env.project.media_pool.append(tl, [AppendSpec(env.media, 600, 600)])


def test_mark_in_out_round_trip(env: Env) -> None:
    tl = _tl(env)
    env.project.media_pool.append(tl, [AppendSpec(env.media, 0, 300)])
    assert tl.mark_in_out() is None
    tl.set_mark_in_out(10, 50)
    assert tl.mark_in_out() == (10, 50)


def test_item_markers_survive_duplicate(env: Env) -> None:
    tl = _tl(env)
    specs = [AppendSpec(env.media, 0, 120), AppendSpec(env.media, 200, 320, record=120)]
    items = env.project.media_pool.append(tl, specs)
    for n, it in enumerate(items):
        it.add_marker(0, custom_data=f"clip_{n:04d}")
    tl.add_marker(30, name="polish", note="bigger captions", duration=20, custom_data="req_001")
    dup = tl.duplicate(f"{tl.name}_v2")
    assert [i.custom_data() for i in dup.items("video", 1)] == [["clip_0000"], ["clip_0001"]]
    assert dup.markers()[30]["customData"] == "req_001"


def test_properties_round_trip_and_unknown_fails(env: Env) -> None:
    tl = _tl(env)
    (it,) = env.project.media_pool.append(tl, [AppendSpec(env.media, 0, 120)])
    it.set_props({"ZoomX": 1.25, "ZoomY": 1.25, "Pan": 120.0, "Tilt": -40.0})
    assert pytest.approx(float(it.prop("ZoomX"))) == 1.25
    assert pytest.approx(float(it.prop("Tilt"))) == -40.0
    with pytest.raises(ResolveCallFailed):
        it.set_props({"NotAProperty": 1})


def test_delete_items(env: Env) -> None:
    tl = _tl(env)
    items = env.project.media_pool.append(tl, [AppendSpec(env.media, 0, 60), AppendSpec(env.media, 60, 120, record=60)])
    tl.delete_items(items[:1])
    assert [(i.start, i.end) for i in tl.items("video", 1)] == [(60, 120)]


def test_fusion_zoom_comp(env: Env) -> None:
    tl = _tl(env)
    (it,) = env.project.media_pool.append(tl, [AppendSpec(env.media, 0, 120)])
    it.add_fusion_zoom([(0, 1.0), (15, 1.3), (105, 1.3), (119, 1.0)], pivot=(0.6, 0.4))
    assert it.fusion_comp_count() == 1


def test_render_one_second(env: Env) -> None:
    tl = _tl(env, fps=30, w=640, h=360)
    env.project.media_pool.append(tl, [AppendSpec(env.media, 0, 60)])
    job = env.project.queue_render(tl, env.out_dir, f"{tl.name}_render", settings={"ExportAudio": True})
    status = env.project.render(job, timeout_s=300)
    assert status["JobStatus"] == "Complete"
    if env.kind == "real":
        files = list(env.out_dir.glob(f"{tl.name}_render*"))
        assert files and files[0].stat().st_size > 0
    env.project.delete_render_job(job)


def test_connect_keeps_the_process_locale(env: Env) -> None:
    import locale

    before = locale.setlocale(locale.LC_CTYPE)
    try_connect()
    assert locale.setlocale(locale.LC_CTYPE) == before
    assert env.app.version


def test_fps_setting_strings() -> None:
    assert fps_setting(Fraction(30)) == "30"
    assert fps_setting(Fraction(30000, 1001)) == "29.97"
    assert fps_setting(Fraction(24000, 1001)) == "23.976"
    assert fps_setting(Fraction(60000, 1001)) == "59.94"
