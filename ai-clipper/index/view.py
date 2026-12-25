"""Typed read access to an index directory for downstream stages (understand, find, passes)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from typing import Any, cast

import numpy as np
import numpy.typing as npt


@dataclass(frozen=True)
class Word:
    text: str
    start: float
    end: float
    conf: float


@dataclass(frozen=True)
class LayoutRun:
    start: float
    end: float
    kind: str  # full_cam | corner_cam | screen


class IndexView:
    def __init__(self, path: Path) -> None:
        self.dir = path

    def read_json(self, name: str) -> Any:
        return json.loads((self.dir / name).read_text())

    def has(self, name: str) -> bool:
        return (self.dir / name).exists()

    @cached_property
    def manifest(self) -> dict[str, Any]:
        return cast(dict[str, Any], self.read_json("manifest.json"))

    @cached_property
    def duration(self) -> float:
        return float(self.manifest["vod"]["duration_s"])

    @cached_property
    def words(self) -> list[Word]:
        raw = cast(list[list[Any]], self.read_json("transcript.json")["words"])
        return [Word(str(w[0]), float(w[1]), float(w[2]), float(w[3])) for w in raw]

    def words_between(self, start: float, end: float) -> list[Word]:
        return [w for w in self.words if w.end > start and w.start < end]

    @cached_property
    def loudness(self) -> npt.NDArray[np.float32]:
        """Momentary loudness, LUFS, 10 Hz."""
        return cast(npt.NDArray[np.float32], np.load(self.dir / "loudness_m.npy"))

    def loudness_at(self, t: float) -> float:
        lm = self.loudness
        return float(lm[min(len(lm) - 1, max(0, int(t * 10)))]) if len(lm) else -70.0

    @cached_property
    def audio_events(self) -> list[dict[str, Any]]:
        return cast(list[dict[str, Any]], self.read_json("audio_events.json")["events"])

    @cached_property
    def sound_events(self) -> list[dict[str, Any]]:
        """Laugh/scream/gasp/cheer events (ADR 0022); empty for indexes made before the sounds stage."""
        if not self.has("sounds.json"):
            return []
        return cast(list[dict[str, Any]], self.read_json("sounds.json")["events"])

    @cached_property
    def chat_messages(self) -> list[dict[str, Any]]:
        """{t, user, text} per chat message, in time order; empty without a chat export (M5.4)."""
        if not self.has("chat_messages.jsonl"):
            return []
        lines = (self.dir / "chat_messages.jsonl").read_text().splitlines()
        return [cast(dict[str, Any], json.loads(ln)) for ln in lines if ln.strip()]

    @cached_property
    def sounds(self) -> npt.NDArray[np.float32] | None:
        """[seconds, kinds] confidences (index.sounds.KIND_ORDER), or None without the sounds stage."""
        if not self.has("sounds.npy"):
            return None
        return cast(npt.NDArray[np.float32], np.load(self.dir / "sounds.npy").astype(np.float32))

    @cached_property
    def onsets(self) -> list[float]:
        return cast(list[float], self.read_json("audio_events.json")["onsets"])

    @cached_property
    def silences(self) -> dict[str, list[dict[str, float]]]:
        """Legacy-format silences: {"voice": [...], "energy": [...]} of {"start", "end"} seconds."""
        return cast(dict[str, list[dict[str, float]]], self.read_json("silences.json"))

    @cached_property
    def shots(self) -> list[tuple[float, float]]:
        return [(float(s["start"]), float(s["end"])) for s in self.read_json("shots.json")["shots"]]

    @cached_property
    def facecam(self) -> tuple[float, float, float, float] | None:
        if not self.has("layout.json"):
            return None
        fc = self.read_json("layout.json")["facecam"]
        return None if fc is None else cast(tuple[float, float, float, float], tuple(fc))

    @cached_property
    def layout_runs(self) -> list[LayoutRun]:
        if not self.has("layout.json"):
            return []
        return [
            LayoutRun(float(r["start"]), float(r["end"]), str(r["kind"])) for r in self.read_json("layout.json")["runs"]
        ]

    def layout_at(self, t: float) -> str:
        for r in self.layout_runs:
            if r.start <= t < r.end:
                return r.kind
        return "screen"

    @cached_property
    def vision_rows(self) -> list[dict[str, Any]]:
        if not self.has("vision.jsonl"):
            return []
        return [json.loads(line) for line in (self.dir / "vision.jsonl").read_text().splitlines()]

    def faces_between(self, start: float, end: float) -> list[list[float]]:
        return [
            f for r in self.vision_rows if start <= r["t"] < end for f in cast(list[list[float]], r.get("faces", []))
        ]

    @cached_property
    def embeddings(self) -> tuple[npt.NDArray[np.float32], npt.NDArray[np.float32]] | None:
        if not self.has("embeddings.npy"):
            return None
        emb = np.load(self.dir / "embeddings.npy").astype(np.float32)
        t = cast(npt.NDArray[np.float32], np.load(self.dir / "embeddings_t.npy"))
        return emb, t
