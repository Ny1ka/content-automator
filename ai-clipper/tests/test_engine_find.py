# pyright: reportUnknownMemberType=false
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import numpy as np

from engine.find import find_candidates, search_transcript
from index.view import IndexView


def _index(tmp_path: Path, dur: float = 300.0) -> IndexView:
    d = tmp_path / "idx"
    d.mkdir()
    (d / "manifest.json").write_text(json.dumps({"vod": {"duration_s": dur}, "stages": {}}))
    words: list[list[Any]] = []
    segments: list[list[object]] = []
    t = 0.0
    while t < dur - 5:
        segments.append([t, t + 4.0, "just talking here"])
        for i, w in enumerate(["just", "talking", "here"]):
            words.append([w, t + i, t + i + 0.8, 0.9])
        t += 5.0
    # a hype moment at 200 s
    words += [["no", 201.0, 201.3, 0.9], ["way", 201.3, 201.6, 0.9]]
    words += [["clip", 203.0, 203.3, 0.9], ["that", 203.3, 203.6, 0.9]]
    words.sort(key=lambda w: float(w[1]))
    (d / "transcript.json").write_text(json.dumps({"words": words, "segments": segments}))
    m = np.full(int(dur * 10), -28.0, dtype=np.float32)
    m[1995:2060] = -12.0
    np.save(d / "loudness_m.npy", m)
    (d / "audio_events.json").write_text(
        json.dumps({"events": [{"type": "loud_spike", "start": 199.5, "end": 206.0, "delta_lu": 16.0}], "onsets": []})
    )
    (d / "shots.json").write_text(json.dumps({"shots": [{"start": 0, "end": dur, "cut_score": 0}]}))
    return IndexView(d)


def test_find_ranks_the_hype_moment_first(tmp_path: Path) -> None:
    view = _index(tmp_path)
    cands = find_candidates(view, k=3)
    top = cands[0]
    assert top.start <= 201.0 and top.end >= 203.6
    assert {"no way", "clip that"} <= set(top.cues)
    assert 15.0 <= top.end - top.start <= 60.0
    # candidates never overlap
    spans = sorted((c.start, c.end) for c in cands)
    assert all(a[1] <= b[0] for a, b in zip(spans, spans[1:], strict=False))


def test_find_snaps_to_sentence_edges(tmp_path: Path) -> None:
    view = _index(tmp_path)
    top = find_candidates(view, k=1)[0]
    seg_edges = {s * 5.0 for s in range(60)} | {s * 5.0 + 4.0 for s in range(60)}
    assert top.start in seg_edges or top.start == 0.0


def test_search_transcript(tmp_path: Path) -> None:
    view = _index(tmp_path)
    hits = search_transcript(view, "No way!")
    assert len(hits) == 1 and hits[0]["t"] == 201.0 and "clip that" in hits[0]["text"]
    assert search_transcript(view, "  ") == []
