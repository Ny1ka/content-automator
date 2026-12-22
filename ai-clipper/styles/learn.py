"""Learn Style (M4.4, ADR 0025): a preset's references → measured values, style notes and a report.

1. Measure every reference file (`measure.measure_reference`, cached per video). Links wait for the
   downloader, which isn't installed (it needs Nyika's OK).
2. Pool sound effects across references: a creator reuses one sample in every video, so the zoom
   starts (and insert starts) of all references are compared together (`repeats.repeated_across`).
3. Combine (`measure.aggregate`), with what all references agree on (`signature`), and apply the
   patch to the preset (`PresetStore.update`, source "measured").
4. Write `style.md` (≤ 400 words): the local model condenses the numbers when AI tiers allow it;
   otherwise a template fills it (`notes.style_notes`).
5. Write `report.html` in the preset folder: what was learned, with frames from the references.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false
from __future__ import annotations

import time
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import numpy as np

from .measure import measure as me
from .measure import repeats as rp
from .notes import report_html, style_notes
from .store import PresetStore

Progress = Callable[[str, float], None]
COMPACT_PAD_S = 0.75  # each event keeps this much audio either side of it for pooling
FILLER_S = 3.0  # and this much random audio per event, for the null runs


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def compact(x: rp.F32, times: Sequence[float], sr: int = rp.SR) -> tuple[rp.F32, list[float]]:
    """Only what pooling needs from one reference's audio: a piece around each event, then random
    pieces away from them (where the null runs look). Keeps memory flat for fifty references."""
    pad = int(COMPACT_PAD_S * sr)
    pieces: list[rp.F32] = []
    new_t: list[float] = []
    pos = 0
    for t in times:
        c = int(t * sr)
        piece = x[max(0, c - pad) : c + pad]
        if len(piece) < 2 * pad:
            piece = np.pad(piece, (0, 2 * pad - len(piece)))
        pieces.append(piece.astype(np.float32))
        new_t.append((pos + pad) / sr)
        pos += 2 * pad
    rng = np.random.default_rng(len(x))
    dur = len(x) / sr
    want = int(FILLER_S * sr)
    for _ in times:
        for _try in range(20):
            a = float(rng.uniform(0, max(0.0, dur - FILLER_S)))
            if all(abs(a + FILLER_S / 2 - t) > FILLER_S / 2 + 1.3 for t in times):
                pieces.append(x[int(a * sr) : int(a * sr) + want].astype(np.float32))
                break
    y = np.concatenate(pieces) if pieces else np.zeros(0, dtype=np.float32)
    return y.astype(np.float32), new_t


def pooled_effects(videos: Sequence[Path], times: Sequence[Sequence[float]]) -> dict[str, Any] | None:
    """The effect reused at these events across references: share of events, the asset it's closest to,
    and per reference which events had it. None when there are too few events to pool."""
    from passes.context import builtin_sfx, builtin_sfx_names

    total = sum(len(t) for t in times)
    if total < rp.COHERENT_MIN or sum(1 for t in times if t) < 2:
        return None
    sources: list[tuple[rp.F32, list[float]]] = []
    for v, ts in zip(videos, times, strict=True):
        sources.append(compact(rp.load_audio(v), ts) if ts else (np.zeros(0, dtype=np.float32), []))
    res = rp.repeated_across(sources)
    hits = [set(r["times"]) for r in res]
    n_hit = sum(len(h) for h in hits)
    out: dict[str, Any] = {
        "share": round(n_hit / total, 2),
        "pooled": total,
        "hits": [
            [ts[i] for i, t in enumerate(new) if round(t, 3) in h]
            for (_, new), ts, h in zip(sources, times, hits, strict=True)
        ],
    }
    if n_hit:
        assets = {n: builtin_sfx(n) for n in builtin_sfx_names()}
        scores: dict[str, list[float]] = {}
        for (x, _), h in zip(sources, hits, strict=True):
            if h:
                for name, wav in assets.items():
                    near = rp.nearest_asset(x, sorted(h), {name: wav})
                    if near:
                        scores.setdefault(name, []).append(near[1])
        if scores:
            best = max(scores, key=lambda k: float(np.mean(scores[k])))
            out["asset"], out["asset_score"] = best, round(float(np.mean(scores[best])), 3)
    return out


def _download_link(folder: Path) -> Callable[[str, Callable[[float], None]], Path]:
    def get(url: str, progress: Callable[[float], None]) -> Path:
        from media.links import download_reference

        return download_reference(url, folder, progress=progress)[0]

    return get


def learn(
    store: PresetStore,
    slug: str,
    work: Path,
    *,
    progress: Progress | None = None,
    router: Any = None,
    cancelled: Callable[[], bool] = lambda: False,
    fetch_link: Callable[[str, Callable[[float], None]], Path] | None = None,
) -> dict[str, Any]:
    """Learn the preset `slug` from its references. Returns a summary; the preset, `refs.json`,
    `style.md` and `report.html` are updated. Link references are downloaded first (small, for
    measuring only) by `fetch_link`, yt-dlp into `<work>/downloads` by default."""
    t0 = time.monotonic()

    def report(stage: str, f: float) -> None:
        if progress is not None:
            progress(stage, f)

    folder = store.folder(slug)
    store.pack(slug)  # fails early for a bad pack
    if store.is_builtin(slug):
        raise ValueError("built-in presets can't learn; duplicate it first")
    refs = store.refs(slug)["refs"]
    links = [r for r in refs if r.get("kind") == "link"]
    get = fetch_link or _download_link(work / "downloads")
    local: dict[int, Path] = {}
    for k, r in enumerate(links):
        if cancelled():
            raise InterruptedError("cancelled")
        try:
            local[id(r)] = get(str(r["value"]), lambda f, k=k: report("download", 0.1 * (k + f) / len(links)))
        except Exception as e:  # noqa: BLE001 (one bad link doesn't stop the rest)
            r.update(status="failed", error=str(e)[:200])
    files = [r for r in refs if r.get("kind") == "file" or id(r) in local]
    ms: list[dict[str, Any]] = []
    for k, r in enumerate(files):
        if cancelled():
            raise InterruptedError("cancelled")
        path = local.get(id(r)) or Path(str(r["value"]))
        if not path.exists():
            r.update(status="missing", error="the file moved or was deleted")
            continue
        try:
            m = me.measure_reference(
                path,
                work,
                progress=lambda st, f, k=k: report(f"measure:{st}", 0.1 + (k + min(1.0, f)) / max(1, len(files)) * 0.7),
            )
        except Exception as e:  # one bad reference doesn't stop the rest
            r.update(status="failed", error=str(e)[:200])
            continue
        r.update(status="measured", analyzed=_now(), index=Path(str(m["index"])).name, summary=_summary(m))
        ms.append(m)
    if not ms:
        store.set_learned(slug, refs, None)
        raise ValueError("no reference could be measured: check the links, or add the videos as files")
    report("combine", 0.82)
    agg = me.aggregate(ms)
    report("effects", 0.85)
    videos = [Path(str(m["video"])) for m in ms]
    zoom_fx = pooled_effects(videos, [list(m["zoom"].get("in_times") or []) for m in ms])
    ins_fx = pooled_effects(videos, [[float(i["start"]) for i in m["inserts"].get("items") or []] for m in ms])
    _apply_pooled(agg, zoom_fx, ins_fx)
    height = int(ms[0]["layout"]["height"])
    patch = me.style_patch(agg, height)
    store.update(slug, patch, source="measured")
    report("notes", 0.9)
    pack = store.pack(slug)
    md = style_notes(pack, agg, router)
    (folder / "style.md").write_text(md)
    report("report", 0.95)
    (folder / "report.html").write_text(report_html(pack, agg, ms, md))
    learned = {
        "learned": _now(),
        "references": len(ms),
        "signature": agg["signature"],
        "agreement": agg["agreement"],
        "values": {k: v for k, v in agg.items() if isinstance(v, dict) and "median" in v},
        "choices": {k: v for k, v in agg.items() if isinstance(v, str)},
        "rules": patch.get("inserts", {}).get("rules", []),
        "effects": {"zoom": zoom_fx, "inserts": ins_fx},
        "seconds": round(time.monotonic() - t0, 1),
    }
    store.set_learned(slug, refs, learned)
    report("done", 1.0)
    return {"slug": slug, "measured": len(ms), "of": len(refs), "patch": patch, **learned}


def _summary(m: dict[str, Any]) -> dict[str, Any]:
    return {
        "duration_s": m["layout"].get("duration_s"),
        "cuts_per_min": m["pacing"].get("per_min"),
        "zooms_per_min": m["zoom"].get("per_min"),
        "inserts_per_min": m["inserts"].get("per_min"),
        "captions": bool(m["captions"].get("present")),
    }


def _apply_pooled(agg: dict[str, Any], zoom_fx: dict[str, Any] | None, ins_fx: dict[str, Any] | None) -> None:
    """Pooled effects decide over each reference's own reading when there were enough events."""
    if zoom_fx is not None:
        own = agg.get("triggers.sfx")
        share = max(float(zoom_fx["share"]), float(own["median"]) if isinstance(own, dict) else 0.0)
        agg["triggers.sfx"] = {**(own if isinstance(own, dict) else {}), "median": share}
        if zoom_fx.get("asset") and zoom_fx["share"] > 0:
            agg["audio.sfx.repeated.asset"] = zoom_fx["asset"]
    if ins_fx is not None and ins_fx.get("asset"):
        items: list[dict[str, Any]] = agg.get("inserts.items") or []
        for i in items:
            if float(i.get("start") or -1) in ins_fx["hits"][int(i["ref"])]:
                i["sfx"] = ins_fx["asset"]
        agg["inserts.sfx.asset"] = ins_fx["asset"]
