from __future__ import annotations

from pathlib import Path

import pytest

from compile.otio import OtioResult
from edit_ir import EditIR, VersionStore
from engine import export_api
from engine.api import Engine
from engine.daemon import Daemon
from engine.jobs import JobState
from engine.settings import Settings


def test_export_uses_pinned_version_and_copied_media(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    engine = Engine(tmp_path)
    daemon = Daemon(engine)
    settings = Settings(tmp_path)
    renders = tmp_path / "custom-renders"
    settings.patch({"folders": {"renders": str(renders)}})
    store = VersionStore(tmp_path / "edits")
    for version in (1, 2):
        store.save(
            EditIR.model_validate(
                {
                    "job": "job_a",
                    "deliverable": "main",
                    "version": version,
                    "timeline": {"name": "Example", "fps": "30", "width": 1920, "height": 1080},
                    "sources": {},
                }
            )
        )
    store.set_current("job_a", "main", 1)
    folder = renders / "job_a" / "Example_otio"
    output = folder / "Example.otio"

    def fake_compile(ir: EditIR, out: Path, *, work_dir: Path, media: str) -> OtioResult:
        assert ir.version == 1
        assert out == output
        assert work_dir == renders / "job_a" / ".work" / "Example_otio"
        assert media == "copy"
        out.parent.mkdir(parents=True)
        out.write_text("fake OTIO")
        return OtioResult(out=out, tracks={}, manual=["Redo effect"])

    monkeypatch.setattr(export_api, "compile_otio", fake_compile)
    export_api.register_export(daemon, engine, settings)
    submit = daemon.methods["export.timeline"]
    params = {"job": "job_a", "deliverable": "main"}
    queued = submit(params)
    assert submit({**params, "version": 1})["id"] == queued["id"]
    store.set_current("job_a", "main", 2)
    newer = submit(params)
    assert newer["id"] != queued["id"]
    assert newer["params"]["version"] == 2
    assert engine.worker().run_once()
    done = engine.queue.get(queued["id"])
    assert done.state is JobState.DONE, done.error
    assert done.result == {
        **params,
        "version": 1,
        "path": str(output),
        "folder": str(folder),
        "manual": ["Redo effect"],
    }
    assert output.is_file()
    assert [e["data"] for e in engine.queue.events() if e["type"] == "progress"] == [
        {"stage": "export:timeline", "progress": 0.0, "eta_s": None},
        {"stage": "export:timeline", "progress": 1.0, "eta_s": None},
    ]
    assert submit(params)["id"] == newer["id"]


def test_export_rejects_invalid_ids_versions_and_missing_edits(tmp_path: Path) -> None:
    engine = Engine(tmp_path)
    daemon = Daemon(engine)
    export_api.register_export(daemon, engine, Settings(tmp_path))
    submit = daemon.methods["export.timeline"]
    params = {"job": "job_a", "deliverable": "main"}
    for invalid in ({"job": "../escape"}, {"deliverable": "x" * 81}, {"deliverable": "a/b"}):
        with pytest.raises(ValueError, match="ids"):
            submit({**params, **invalid})
    for version in (False, 1.5, 0, "abc"):
        with pytest.raises(ValueError, match="version"):
            submit({**params, "version": version})
    for missing in (params, {**params, "version": 10}):
        with pytest.raises(ValueError, match="no such edit"):
            submit(missing)
    assert engine.queue.list() == []
