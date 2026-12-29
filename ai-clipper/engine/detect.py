"""Detect Clips (§7.4): free signals → top-K windows → one small model call each → review list.

Results live next to the index: `clips/detect.json` (what was found) and `clips/review.json` (what the user
approved or rejected). A clip's id is its rounded window, so re-detecting keeps reviews of the same moments.
"""

# numpy's overloaded stubs report Unknown members under strict mode.
# pyright: reportUnknownMemberType=false

from __future__ import annotations

import base64
import json
import subprocess
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from index.view import IndexView

from .find import Candidate, all_weights, find_candidates, per_second_signals

# Clip type → style pack. None means the user's default preset; Phase 4's packs fill this in per type.
PRESET_BY_TYPE: dict[str, str | None] = {
    "funny": None,
    "crazy": None,
    "cool": None,
    "wholesome": None,
    "informational": None,
    "trend_edit": "shorts_9x16",
}
DEDUPE_OVERLAP = 0.5  # share of the shorter clip; the same rule as the old overlap logic
THUMB_WIDTH = 240
STATUSES = ("approved", "rejected")


def clip_id(start: float, end: float) -> str:
    return f"{int(round(start * 10))}-{int(round(end * 10))}"


def evidence(
    cand: Candidate, window: tuple[float, float], sig: dict[str, Any], view: IndexView
) -> list[dict[str, str]]:
    """The reasons a clip was picked, in words (ClipCard `signals`). Always at least one."""
    a, b = int(window[0]), int(np.ceil(window[1]))
    out: list[dict[str, str]] = []
    if view.has("chat.json"):
        chat: dict[str, Any] = view.read_json("chat.json")
        rate = np.asarray(chat.get("rate") or [], dtype=np.float64)
        if len(rate) > a:
            base = float(np.median(rate[rate > 0])) if (rate > 0).any() else 0.0
            here = float(rate[a:b].mean())
            if base > 0 and here / base >= 1.5:
                out.append({"icon": "messages", "label": f"Chat ×{here / base:.1f}"})
            cats: dict[str, list[float]] = chat.get("categories") or {}
            laughs = int(sum(cats.get("laugh", [])[a:b]))
            if laughs >= 3:
                out.append({"icon": "laugh", "label": f"{laughs} laughs in chat"})
    if view.has("twitch.json"):
        tw: dict[str, Any] = view.read_json("twitch.json")
        viewer_clips: list[dict[str, Any]] = tw.get("clips") or []
        markers: list[dict[str, Any]] = tw.get("markers") or []
        n = sum(
            1
            for c in viewer_clips
            if float(c["vod_offset"]) < window[1] and window[0] < float(c["vod_offset"]) + float(c.get("duration", 30))
        )
        if n:
            out.append({"icon": "film", "label": f"{n} viewer clip{'s' if n > 1 else ''}"})
        for m in markers:
            if window[0] - 30 <= float(m["t"]) <= window[1]:
                out.append({"icon": "flag", "label": f"Marker: {str(m.get('text') or 'marker')[:24]}"})
                break
    heard = _sound_badges(view, window)
    out += heard
    events = view.audio_events
    spikes = sum(1 for e in events if window[0] <= float(e["start"]) < window[1])
    if spikes and view.duration > 0:
        usual = len(events) / view.duration
        here = spikes / max(1.0, window[1] - window[0])
        if heard:
            pass  # a laugh or scream already says why it's loud
        elif spikes == 1 and (usual == 0 or here / usual >= 1.5):
            out.append({"icon": "sfx", "label": "Loud reaction"})
        elif usual > 0 and here / usual >= 1.5:
            out.append({"icon": "sfx", "label": f"Loud reactions ×{here / usual:.1f}"})
    if cand.cues:
        out.append({"icon": "type", "label": f"Cue: “{cand.cues[0]}”"})
    if not out:
        loud = sig.get("loud")
        if loud is not None and float(np.asarray(loud)[a:b].mean()) > float(np.asarray(loud).mean()):
            out.append({"icon": "sfx", "label": "Louder than usual"})
        else:
            out.append({"icon": "messages", "label": "Busy talking"})
    return out[:4]


SOUND_BADGE = {
    "laugh": ("laugh", "Laughing"),
    "scream": ("sfx", "Screaming"),
    "cheer": ("sfx", "Cheering"),
    "gasp": ("sfx", "Gasp"),
}


def _sound_badges(view: IndexView, window: tuple[float, float]) -> list[dict[str, str]]:
    """Laughs, screams, cheers and gasps heard in the window (ADR 0022), strongest kinds first."""
    found: dict[str, list[dict[str, Any]]] = {}
    for e in view.sound_events:
        if window[0] <= float(e["start"]) < window[1]:
            found.setdefault(str(e["type"]), []).append(e)
    out: list[dict[str, str]] = []
    for kind in sorted(found, key=lambda k: -max(float(e["peak"]) for e in found[k])):
        icon, label = SOUND_BADGE.get(kind, ("sfx", kind.title()))
        n = len(found[kind])
        out.append({"icon": icon, "label": f"{label} ×{n}" if n > 1 else label})
    return out[:2]


def peak_second(sig: dict[str, Any], window: tuple[float, float]) -> float:
    a, b = int(window[0]), max(int(window[0]) + 1, int(np.ceil(window[1])))
    w = all_weights()
    total = sum(
        w.get(k, 0.0) * np.asarray(v, dtype=np.float64)[a:b]
        for k, v in sig.items()
        if k in ("loud", "spike", "chat", "clips", "laugh", "scream")
    )
    if isinstance(total, np.ndarray) and len(total) and float(total.max()) > 0:
        return float(a + int(total.argmax()))
    return (window[0] + window[1]) / 2


def thumbnail(proxy: Path, t: float, *, width: int = THUMB_WIDTH, timeout_s: float = 20.0) -> str | None:
    """A small JPEG of the proxy at `t`, as a data URL (the panel shows it without file access)."""
    if not proxy.exists():
        return None
    cmd = ["ffmpeg", "-hide_banner", "-nostdin", "-v", "error", "-ss", f"{max(0.0, t):.2f}", "-i", str(proxy)]
    cmd += ["-frames:v", "1", "-vf", f"scale={width}:-2", "-q:v", "6", "-f", "image2", "-c:v", "mjpeg", "-"]
    try:
        r = subprocess.run(cmd, capture_output=True, timeout=timeout_s, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if r.returncode != 0 or not r.stdout:
        return None
    return "data:image/jpeg;base64," + base64.b64encode(r.stdout).decode()


def _segment_at(view: IndexView, t: float) -> dict[str, Any] | None:
    if not view.has("context/segments.json"):
        return None
    for s in view.read_json("context/segments.json").get("segments", []):
        if float(s["start"]) <= t < float(s["end"]):
            return {"title": s["title"], "activity": s["activity"], "game": s.get("game", "")}
    return None


def dedupe(clips: list[dict[str, Any]], overlap: float = DEDUPE_OVERLAP) -> list[dict[str, Any]]:
    """Keep the higher-ranked of two clips that share more than `overlap` of the shorter one."""
    kept: list[dict[str, Any]] = []
    for c in clips:
        clash = False
        for k in kept:
            inter = min(c["end"], k["end"]) - max(c["start"], k["start"])
            shorter = min(c["end"] - c["start"], k["end"] - k["start"])
            if shorter > 0 and inter / shorter > overlap:
                clash = True
                break
        if not clash:
            kept.append(c)
    return kept


def describe(
    view: IndexView, cand: Candidate, sig: dict[str, Any], router: Any, *, picture: Path | None
) -> dict[str, Any]:
    """One clip as the list shows it: its exact window, a title, and why it stood out. `picture`: the video its
    thumbnail comes from."""
    from .build import ai_label

    window, label = ai_label(view, cand, router)
    start, end = round(window[0], 2), round(window[1], 2)
    return {
        "id": clip_id(start, end),
        "rank": cand.rank,
        "start": start,
        "end": end,
        "type": label["type"],
        "title": label["title"],
        "hook": label["hook"],
        "preset": PRESET_BY_TYPE.get(str(label["type"])),
        "raw_score": cand.score,
        "signals": evidence(cand, (start, end), sig, view),
        "measures": cand.signals,
        "snippet": cand.snippet[:280],
        "segment": _segment_at(view, (start + end) / 2),
        "thumb": thumbnail(picture, peak_second(sig, (start, end))) if picture else None,
        "tier": label["tier"],
        "model": label["model"],
    }


def detect_clips(
    view: IndexView,
    *,
    k: int = 15,
    router: Any,
    progress: Callable[[str, float], None] = lambda stage, f: None,
    thumbs: bool = True,
) -> dict[str, Any]:
    t0 = time.monotonic()
    progress("score", 0.02)
    cands = find_candidates(view, k=k)
    sig, _ = per_second_signals(view)
    proxy = view.dir / "proxy.mp4"
    clips: list[dict[str, Any]] = []
    tiers: dict[str, int] = {}
    for i, cand in enumerate(cands):
        clips.append(describe(view, cand, sig, router, picture=proxy if thumbs else None))
        tiers[clips[-1]["tier"]] = tiers.get(clips[-1]["tier"], 0) + 1
        progress("label", 0.05 + 0.9 * (i + 1) / max(1, len(cands)))
    clips = dedupe(clips)
    top = max((c["raw_score"] for c in clips), default=0.0)
    for c in clips:
        c["score"] = round(max(0.0, c["raw_score"]) / top, 2) if top > 0 else 0.0
    return {
        "version": 1,
        "created": time.time(),
        "vod_hash": view.manifest["vod"]["hash"],
        "vod": view.manifest["vod"].get("path"),
        "k": k,
        "seconds": round(time.monotonic() - t0, 1),
        "tiers": tiers,
        "sources": sources(view),
        "clips": clips,
    }


def sources(view: IndexView) -> list[str]:
    """What the scores drew on, for the summary banner."""
    out = ["loudness", "speech"]
    if view.audio_events:
        out.insert(0, "loud reactions")
    if view.has("sounds.json"):
        out.insert(0, "laughs and screams")
    if view.has("chat.json"):
        out.insert(0, "chat")
    if view.has("twitch.json") and view.read_json("twitch.json").get("clips"):
        out.append("viewer clips")
    if view.has("twitch.json") and view.read_json("twitch.json").get("markers"):
        out.append("stream markers")
    return out


# ------------------------------------------------------------------ persistence


def results_dir(index_dir: Path) -> Path:
    return index_dir / "clips"


def save(index_dir: Path, result: dict[str, Any]) -> Path:
    d = results_dir(index_dir)
    d.mkdir(exist_ok=True)
    tmp = d / "detect.json.tmp"
    tmp.write_text(json.dumps(result))
    tmp.replace(d / "detect.json")
    return d / "detect.json"


def keep(index_dir: Path, view: IndexView, clips: list[dict[str, Any]]) -> None:
    """Add clips found some other way to a stream's list, so they can be reviewed and shown like the rest."""
    found = load(index_dir) or {
        "version": 1, "vod_hash": view.manifest["vod"]["hash"], "vod": view.manifest["vod"].get("path"),
        "k": 0, "seconds": 0.0, "tiers": {}, "sources": sources(view), "clips": [],
    }  # fmt: skip
    new = {c["id"] for c in clips}
    rows = [*({**c, "asked": True} for c in clips), *(c for c in found["clips"] if c["id"] not in new)]
    top = max((c["raw_score"] for c in rows), default=0.0)
    for c in rows:
        c["score"] = round(max(0.0, c["raw_score"]) / top, 2) if top > 0 else 0.0
    save(index_dir, {**found, "created": time.time(), "clips": sorted(rows, key=lambda c: -c["raw_score"])})


def save_new(index_dir: Path, result: dict[str, Any]) -> Path:
    """Save what Detect clips found. What was found for a chat stays: its cards are still on show there."""
    before: list[dict[str, Any]] = (load(index_dir) or {}).get("clips") or []
    asked = {c["id"]: c for c in before if c.get("asked")}
    found = [{**c, "asked": True} if c["id"] in asked else c for c in result["clips"]]
    kept = [c for i, c in asked.items() if all(i != f["id"] for f in found)]
    return save(index_dir, {**result, "clips": [*found, *kept]})


def load(index_dir: Path) -> dict[str, Any] | None:
    p = results_dir(index_dir) / "detect.json"
    return json.loads(p.read_text()) if p.exists() else None


def reviews(index_dir: Path) -> dict[str, str]:
    p = results_dir(index_dir) / "review.json"
    return dict(json.loads(p.read_text())) if p.exists() else {}


def set_review(index_dir: Path, cid: str, status: str | None) -> dict[str, str]:
    if status is not None and status not in STATUSES:
        raise ValueError(f"status must be one of {', '.join(STATUSES)} or null")
    found = load(index_dir)
    if found is None or not any(c["id"] == cid for c in found["clips"]):
        raise KeyError(f"no detected clip {cid}")
    cur = reviews(index_dir)
    if status is None:
        cur.pop(cid, None)
    else:
        cur[cid] = status
    d = results_dir(index_dir)
    tmp = d / "review.json.tmp"
    tmp.write_text(json.dumps(cur, sort_keys=True))
    tmp.replace(d / "review.json")
    return cur
