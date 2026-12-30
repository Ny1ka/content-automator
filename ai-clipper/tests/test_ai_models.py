"""The optional model: which one is offered, and to which Macs (ADR 0050)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from ai import backends, models
from ai.backends import MlxVlmBackend
from ai.tasks import FINDS_LINES
from engine import panel_api
from engine.settings import ModelRouter, Settings, ai_config


@pytest.fixture
def mac(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A big Mac with nothing downloaded."""
    monkeypatch.setenv("HF_HOME", str(tmp_path / "hf"))
    for name in ("HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("CA_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setattr(models, "memory_gb", lambda: 36.0)
    return tmp_path


def put(mac: Path, model: models.LocalModel, parts: int = 1, *, missing: int = 0) -> None:
    snap = mac / "hf" / "hub" / f"models--{model.id.replace('/', '--')}" / "snapshots" / "abc"
    snap.mkdir(parents=True)
    names = [f"model-{i}-of-{parts}.safetensors" for i in range(parts)] if parts > 1 else ["model.safetensors"]
    (snap / "model.safetensors.index.json").write_text(
        json.dumps({"weight_map": {f"l{i}": n for i, n in enumerate(names)}})
    )
    for n in names[: parts - missing]:
        (snap / n).write_bytes(b"w")


def runs(mac: Path) -> None:
    py = backends.tier2_python()
    assert py.is_relative_to(mac)
    py.parent.mkdir(parents=True)
    py.touch()


def test_the_offered_model_may_find_lines() -> None:
    assert models.OFFERED.id in FINDS_LINES and models.EARLIER.id not in FINDS_LINES


def test_a_model_in_parts_is_there_only_when_every_part_is(mac: Path) -> None:
    assert not models.downloaded(models.OFFERED.id)
    put(mac, models.OFFERED, 2, missing=1)
    assert not models.downloaded(models.OFFERED.id)


def test_a_model_in_parts_is_found(mac: Path) -> None:
    put(mac, models.OFFERED, 2)
    assert models.downloaded(models.OFFERED.id)
    assert not MlxVlmBackend().available()  # nothing to run it with yet
    runs(mac)
    assert MlxVlmBackend().available() and not MlxVlmBackend(models.EARLIER.id).available()


def test_the_earlier_model_is_used_until_the_new_one_is_there(mac: Path) -> None:
    root = mac / "data"
    settings = Settings(root)
    router = ModelRouter(settings, root)
    runs(mac)
    put(mac, models.EARLIER)
    assert ai_config(root).tier2_model == models.EARLIER.id
    before = router()
    assert before is router() and before.backends["tier2"].model_id == models.EARLIER.id
    s = panel_api.tier2_status(True, None)
    assert (s["name"], s["available"], s["supported"], s["using"]) == ("Qwen3.5 9B", False, True, "Qwen3.5 2B")

    put(mac, models.OFFERED, 2)
    assert router().backends["tier2"].model_id == models.OFFERED.id  # without a restart
    s = panel_api.tier2_status(True, None)
    assert (s["name"], s["available"], s["using"]) == ("Qwen3.5 9B", True, "Qwen3.5 9B")


def test_a_smaller_mac_is_not_offered_it(mac: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(models, "memory_gb", lambda: 16.0)
    s = panel_api.tier2_status(True, None)
    assert (s["name"], s["available"], s["supported"], s["needs_gb"]) == ("Qwen3.5 9B", False, False, 24)
    with pytest.raises(ValueError, match="needs a Mac with 24 GB of memory, and this one has 16"):
        panel_api.can_install_tier2()


def test_a_smaller_mac_keeps_the_earlier_one(mac: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(models, "memory_gb", lambda: 16.0)
    runs(mac)
    put(mac, models.EARLIER)
    s = panel_api.tier2_status(True, None)
    assert (s["name"], s["available"], s["supported"], s["finds_parts"]) == ("Qwen3.5 2B", True, True, False)
    assert models.in_use() is models.EARLIER


def test_memory_is_counted_the_way_apple_writes_it(monkeypatch: pytest.MonkeyPatch) -> None:
    sizes = {"SC_PAGE_SIZE": 16384, "SC_PHYS_PAGES": 24 * 1024**3 // 16384}
    monkeypatch.setattr("os.sysconf", sizes.__getitem__)
    assert models.memory_gb() == 24 and models.fits(models.OFFERED)


def test_reading_a_stream_uses_the_model_this_mac_has(mac: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from index.stages import _context_router  # pyright: ignore[reportPrivateUsage]

    runs(mac)
    put(mac, models.EARLIER)
    assert _context_router(["tier2"]).backends["tier2"].model_id == models.EARLIER.id
    put(mac, models.OFFERED)
    assert _context_router(["tier2"]).backends["tier2"].model_id == models.OFFERED.id
    monkeypatch.setattr(models, "memory_gb", lambda: 16.0)  # the disk came from a bigger Mac
    assert _context_router(["tier2"]).backends["tier2"].model_id == models.EARLIER.id
    assert not MlxVlmBackend(models.OFFERED.id).available()
