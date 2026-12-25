"""Find media for one insert, with a confidence (external-media plan §3.1, §3.3; M5.3).

The role picks the sources, in order:
- **referential** (the thing being named): the library by name or on-screen text, then the Wikidata
  item's own picture on Commons. A picture that only *looks* like it (CLIP alone) is capped below the
  bar: a look-alike is worse than nothing here.
- **illustrative** ("a beach", "3 hours later"): the library by meaning, then Commons and Pexels search,
  ranked by CLIP on their previews.
- **reaction** (a shocked face): the library's reactions and memes only. No GIF API (decision e).

Confidence is 0–1, against a bar per role (BAR). Below it the planner falls back (§3.6). Lookups are
cached per finder, so the style check's re-plans cost nothing, and a source that errors counts as having
nothing, never as a failed build.
"""

from __future__ import annotations

import dataclasses
import hashlib
import logging
import math
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from . import net
from .clip import Clip
from .library import Asset, Library
from .search import clip_scale, search, text_score
from .sources import Commons, Freesound, Pexels, Remote, fetch

log = logging.getLogger("media.finder")

# Judgement, to be calibrated at CHECKPOINT 5 (eval/results/m53_inserts.md has the first numbers).
BAR = {"referential": 0.7, "illustrative": 0.6, "reaction": 0.6, "callback": 0.6}
LOOKALIKE_CAP = 0.5  # a referential match by picture alone never passes the bar
ENTITY_EXACT = 0.85  # the Wikidata item's label (or alias) is the name itself
ENTITY_PARTIAL = 0.55
# How famous an item must be for a name to mean it, in Wikipedias that cover it (sitelinks). A bare
# "Ross" said on stream is a friend, not the town of Ross in Tasmania (about 10 sitelinks); "Brazil",
# "Lisbon" and "Neymar" have well over 100.
FAME_ONE_WORD = 60
FAME_ONE_WORD_LOW = 20
FAME_MULTI_WORD = 5
NOT_A_THING = re.compile(r"given name|family name|surname|disambiguation page|Wikimedia (list|category)", re.I)
ROLE_WEIGHT = {"image": 1.0, "logo": 0.95, "flag": 0.95, "map": 0.9}
# Wikimedia rate-limits clients that ask quickly (HTTP 429 after about a dozen calls a minute), so answers
# are cached on disk for a month, live calls are spaced out, and a build makes a limited number.
CACHE_DAYS = 30
MIN_INTERVAL_S = 1.0
MAX_LIVE_CALLS = 16
NO_MODEL_STOCK = 0.55  # a stock search's own first hit when there's no CLIP to check it
MAX_REMOTE = 6


@dataclass
class Want:
    role: str
    query: str
    name: str = ""
    kinds: tuple[str, ...] = ("image", "video")
    aspect: float = 0.0  # the placement box's width/height
    seconds: float = 0.0  # how long the insert stays


@dataclass
class Found:
    path: str  # local file; "" until a remote one is fetched
    confidence: float
    source: str
    license: str
    credit: str
    kind: str
    width: int = 0
    height: int = 0
    duration_s: float = 0.0
    why: list[str] = field(default_factory=lambda: list[str]())
    remote: Remote | None = None

    @property
    def ref(self) -> str:
        """What an IR alternate stores: the local path, or `source:id` for a file not downloaded yet."""
        return self.path or (f"{self.remote.source}:{self.remote.id}" if self.remote else "")


def _fit(f: Found, want: Want) -> float:
    """Quality and fit to the slot: small pictures and clips too short for the insert lose a little."""
    m = 1.0
    if f.kind != "audio" and f.width and f.width < 400:
        m *= 0.8
    if want.seconds and f.kind == "video" and f.duration_s and f.duration_s < 0.6 * want.seconds:
        m *= 0.9
    if want.aspect and f.width and f.height and abs(math.log((f.width / f.height) / want.aspect)) > 1.0:
        m *= 0.95  # very different shape: shown contained over a blur, which reads a little weaker
    return m


def _letters(s: str) -> str:
    return re.sub(r"[^0-9a-z]", "", s.casefold())


def entity_confidence(exact: bool, words: int, sitelinks: int) -> float:
    """How sure that a name said on stream means this Wikidata item."""
    if not exact:
        return ENTITY_PARTIAL
    if words >= 2:
        return ENTITY_EXACT if sitelinks >= FAME_MULTI_WORD else 0.6
    if sitelinks >= FAME_ONE_WORD:
        return ENTITY_EXACT
    return 0.6 if sitelinks >= FAME_ONE_WORD_LOW else 0.4


class Finder:
    def __init__(
        self,
        library: Library | None,
        *,
        sources: Mapping[str, bool] | None = None,
        keys: Mapping[str, str | None] | None = None,
        cache: Path | None = None,
        model: Clip | None = None,
        get_json: Any = net.get_json,
        download: Any = net.download,
    ) -> None:
        self.library = library
        self.sources = dict(sources or {})
        self.keys = dict(keys or {})
        self.cache = cache or ((library.root / "media_cache") if library else Path("media_cache"))
        self.model = model if model is not None else (Clip.load(library.root) if library else None)
        self._get = self._cached(get_json)
        self._download = download
        self._memo: dict[tuple[str, str, str, tuple[str, ...]], list[Found]] = {}
        self.errors: list[str] = []
        self.lookups = 0

    # ---------------------------------------------------------------------------------- public
    def find(self, want: Want) -> list[Found]:
        key = (want.role, want.query.lower(), want.name.lower(), want.kinds)
        if key not in self._memo:
            got = self._find(want)
            for f in got:
                f.confidence = round(min(1.0, f.confidence * _fit(f, want)), 3)
            got.sort(key=lambda f: -f.confidence)
            self._memo[key] = got[:6]
        return [dataclasses.replace(f, why=list(f.why)) for f in self._memo[key]]

    def materialize(self, f: Found) -> Found:
        """Download a remote pick into the library (with its sidecar) and point at the file."""
        if f.path or f.remote is None or self.library is None:
            return f
        path = fetch(f.remote, self.library.folder, download=self._download)
        f.path = str(path)
        return f

    # ---------------------------------------------------------------------------------- per role
    def _find(self, want: Want) -> list[Found]:
        if want.role == "referential":
            return self._library(want) + self._commons_entity(want)
        if want.role == "reaction":
            return self._library(want, categories=("reactions", "memes"))
        out = self._library(want)
        if not any(f.confidence >= BAR["illustrative"] for f in out):
            out += self._stock(want)
        return out

    def _library(self, want: Want, categories: tuple[str, ...] | None = None) -> list[Found]:
        if self.library is None:
            return []
        q = want.name or want.query
        hits = search(self.library, q, kinds=want.kinds, categories=categories, k=8, model=self.model)
        out: list[Found] = []
        for h in hits:
            conf = h.score
            if want.role == "referential":
                t, _ = text_score(want.name or want.query, h.asset)
                conf = 0.9 * t if t >= 0.99 else min(LOOKALIKE_CAP, max(0.7 * t, 0.5 * max(0.0, h.clip)))
            elif want.role == "reaction":
                # a reaction query lists alternatives ("screaming shocked"): one exact name is enough
                one = max((text_score(w, h.asset)[0] for w in want.query.split()), default=0.0)
                conf = max(conf, 0.9) if one >= 0.99 else conf
            out.append(self._from_asset(h.asset, conf, h.why))
        return out

    def _from_asset(self, a: Asset, conf: float, why: list[str]) -> Found:
        return Found(
            path=a.path, confidence=conf, source=a.source, license=a.license, credit=a.credit, kind=a.kind,
            width=a.width, height=a.height, duration_s=a.duration_s, why=[f"library: {', '.join(why)}"],
        )  # fmt: skip

    def _commons_entity(self, want: Want) -> list[Found]:
        if not self.sources.get("commons") or not want.name or "image" not in want.kinds:
            return []
        remotes = self._safe(lambda: Commons(self._get).for_name(want.name))
        out: list[Found] = []
        seen: list[str] = []
        for r in remotes[:MAX_REMOTE]:
            ent = r.entity
            if ent.get("id") not in seen:
                seen.append(ent.get("id", ""))
            rank = seen.index(ent.get("id", ""))
            label = ent.get("label", "")
            if NOT_A_THING.search(ent.get("description", "")):
                continue
            if label[:1].islower():
                continue  # "neon" the element: Wikidata writes common nouns in lower case, names capitalised
            exact = _letters(want.name) in (_letters(label), _letters(ent.get("matched", "")))  # Counter-Strike
            conf = entity_confidence(exact, len(want.name.split()), int(ent.get("sitelinks") or 0))
            conf *= ROLE_WEIGHT.get(ent.get("role", "image"), 0.9) * (1.0, 0.9, 0.8)[min(rank, 2)]
            out.append(
                self._from_remote(
                    r,
                    conf,
                    f"Wikidata {ent.get('id')} “{ent.get('label')}” ({ent.get('description', '')[:40]}), "
                    f"its {ent.get('role')}",
                )
            )
        return out

    def _stock(self, want: Want) -> list[Found]:
        remotes: list[Remote] = []
        if self.sources.get("commons") and "image" in want.kinds:
            remotes += self._safe(lambda: Commons(self._get).search(want.query, limit=MAX_REMOTE))
        key = self.keys.get("pexels")
        if self.sources.get("pexels") and key:
            if "image" in want.kinds:
                remotes += self._safe(lambda: Pexels(key, self._get).search(want.query, limit=MAX_REMOTE))
            if "video" in want.kinds and want.seconds:
                remotes += self._safe(lambda: Pexels(key, self._get).search(want.query, video=True, limit=4))
        if not remotes:
            return []
        sims = self._preview_sims(want.query, remotes)
        out: list[Found] = []
        for n, r in enumerate(remotes):
            s = sims.get(id(r))
            conf = 0.9 * clip_scale(s) if s is not None else (NO_MODEL_STOCK if n == 0 else NO_MODEL_STOCK * 0.8)
            why = f"{r.source} search" + (f", looks like it ({s:.2f})" if s is not None else ", not checked by picture")
            out.append(self._from_remote(r, conf, why))
        return out

    def sound(self, query: str) -> list[Found]:
        """SFX: the library's sfx folder, then Freesound with the user's key."""
        out: list[Found] = []
        if self.library is not None:
            hits = search(self.library, query, kinds=["audio"], categories=("sfx",), k=4, use_clip=False)
            for h in hits:
                out.append(self._from_asset(h.asset, h.score, h.why))
        key = self.keys.get("freesound")
        if not any(f.confidence >= 0.6 for f in out) and self.sources.get("freesound") and key:
            for n, r in enumerate(self._safe(lambda: Freesound(key, self._get).search(query))):
                out.append(self._from_remote(r, 0.65 if n == 0 else 0.5, "freesound search"))
        return sorted(out, key=lambda f: -f.confidence)

    # ---------------------------------------------------------------------------------- helpers
    def _cached(self, get_json: Any) -> Any:
        """`get_json` with a disk cache (keyed by URL and parameters, keys never stored), spacing and a cap."""
        import json
        import time

        folder = self.cache / "answers"
        last = [0.0]
        live = [0]

        def get(url: str, params: Mapping[str, Any], hosts: Any, headers: Any = None) -> dict[str, Any]:
            safe = {k: v for k, v in params.items() if k != "token"}
            key = hashlib.sha256(json.dumps([url, safe, bool(headers)], sort_keys=True).encode()).hexdigest()[:24]
            f = folder / f"{key}.json"
            if f.exists() and time.time() - f.stat().st_mtime < CACHE_DAYS * 86400:
                try:
                    got: dict[str, Any] = json.loads(f.read_text())
                    return got
                except ValueError:
                    pass
            if live[0] >= MAX_LIVE_CALLS:
                raise net.SourceError("enough online lookups for one build; the rest wait for the next")
            wait = MIN_INTERVAL_S - (time.monotonic() - last[0])
            if wait > 0 and last[0]:
                time.sleep(wait)
            live[0] += 1
            last[0] = time.monotonic()
            r: dict[str, Any] = get_json(url, params, hosts, headers)
            if "error" not in r:
                folder.mkdir(parents=True, exist_ok=True)
                f.write_text(json.dumps(r))
            return r

        return get

    def _from_remote(self, r: Remote, conf: float, why: str) -> Found:
        return Found(path="", confidence=conf, source=r.source, license=r.license, credit=r.credit, kind=r.kind,
                     width=r.width, height=r.height, duration_s=r.duration_s, why=[why], remote=r)  # fmt: skip

    def _safe(self, fn: Any) -> list[Remote]:
        self.lookups += 1
        try:
            got: list[Remote] = fn()
            return got
        except (net.SourceError, OSError, ValueError, KeyError) as e:
            self.errors.append(str(e)[:200])
            log.warning("media source failed", extra={"error": str(e)[:200]})
            return []

    def _preview_sims(self, query: str, remotes: list[Remote]) -> dict[int, float]:
        """Text–image cosine for each remote's preview picture (downloaded small, from its own host)."""
        if self.model is None:
            return {}
        from .sources import HOSTS

        paths: list[tuple[int, Path]] = []
        for r in remotes:
            if not r.preview:
                continue
            p = self.cache / "previews" / f"{hashlib.sha256(r.preview.encode()).hexdigest()[:16]}.jpg"
            if not p.exists():
                try:
                    self._download(r.preview, p, HOSTS[r.source], max_bytes=5_000_000)
                except (net.SourceError, OSError) as e:
                    self.errors.append(str(e)[:200])
                    continue
            paths.append((id(r), p))
        if not paths:
            return {}
        try:
            img = self.model.images([p for _, p in paths])
        except Exception as e:  # noqa: BLE001 (a broken preview file)
            self.errors.append(str(e)[:200])
            return {}
        q = self.model.texts([query])[0]
        return {k: float(img[i] @ q) for i, (k, _) in enumerate(paths)}
