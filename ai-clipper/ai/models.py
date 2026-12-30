"""The optional model for this Mac (Tier 2): which one is offered, what it needs, and whether it's here (ADR 0050)."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any

GIB = 1024**3
RUNTIME = "mlx-vlm==0.8.5"  # what runs it; the version the evals ran on


@dataclass(frozen=True)
class LocalModel:
    id: str
    name: str
    size_gb: float  # what the download adds up to: the weights and the 0.8 GB that runs them
    needs_gb: int  # the memory a Mac needs before it's offered


OFFERED = LocalModel("mlx-community/Qwen3.5-9B-MLX-4bit", "Qwen3.5 9B", 6.8, 24)
# What Settings offered before. Never offered now, but a Mac that has it keeps it until the new one is there.
EARLIER = LocalModel("mlx-community/Qwen3.5-2B-4bit", "Qwen3.5 2B", 2.4, 0)


def _hub() -> Path:
    """Where Hugging Face keeps downloads: the same settings, in the same order, as its own library."""
    for name in ("HF_HUB_CACHE", "HUGGINGFACE_HUB_CACHE"):
        if at := os.environ.get(name):
            return Path(at).expanduser()
    if home := os.environ.get("HF_HOME"):
        return Path(home).expanduser() / "hub"
    cache = os.environ.get("XDG_CACHE_HOME")
    return (Path(cache).expanduser() if cache else Path.home() / ".cache") / "huggingface" / "hub"


def downloaded(model_id: str) -> bool:
    """Every file of the weights is here. Big ones come in parts, and a stopped download leaves some of them."""
    for snap in (_hub() / f"models--{model_id.replace('/', '--')}" / "snapshots").glob("*"):
        try:
            index: dict[str, Any] = json.loads((snap / "model.safetensors.index.json").read_text())
            parts = {str(p) for p in index["weight_map"].values()}
        except (OSError, ValueError, KeyError, AttributeError):
            parts = {"model.safetensors"}
        if parts and all((snap / p).exists() for p in parts):
            return True
    return False


# Speech to text, in GB: `medium` hears a recording, `small` listens to a finished edit or a reference video
# (`styles/measure/reference.py`). Every edit uses both.
WHISPER = {"medium": 1.5, "small": 0.5}


def whisper_here(size: str) -> Path | None:
    """The folder of a speech model that's completely here: loading that asks Hugging Face nothing."""
    for snap in (_hub() / f"models--Systran--faster-whisper-{size}" / "snapshots").glob("*"):
        if all((snap / f).exists() for f in ("model.bin", "config.json", "tokenizer.json")):
            return snap
    return None


def whisper_missing() -> list[str]:
    return [size for size in WHISPER if whisper_here(size) is None]


def memory_gb() -> float:
    return os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / GIB


def fits(model: LocalModel) -> bool:
    return memory_gb() >= model.needs_gb


def usable(model_id: str) -> bool:
    """It's here, and this Mac has the memory for it."""
    return downloaded(model_id) and (model_id != OFFERED.id or fits(OFFERED))


def in_use() -> LocalModel:
    """The model to run: the offered one, or the earlier one on a Mac that has only that."""
    if not usable(OFFERED.id) and downloaded(EARLIER.id):
        return EARLIER
    return OFFERED
