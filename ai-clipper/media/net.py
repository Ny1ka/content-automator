"""HTTP for media sources: JSON GETs and capped downloads, only to each source's own hosts.

Spec §7.6: never fetch a URL that came from page content rather than the user or a configured source.
A source's API answers name the files to download, so each download is checked against the hosts that
source is allowed to use. Links the user typed (`media.links`) are the one exception, and they come in
through their own function.
"""

from __future__ import annotations

import json
import urllib.parse
import urllib.request
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, cast

from common import https

USER_AGENT = "content-automator/0.5 (on-device video editor)"  # generic: no user details (privacy rule)
TIMEOUT_S = 20
MAX_BYTES = 200_000_000


class SourceError(RuntimeError):
    pass


def _check(url: str, hosts: frozenset[str]) -> None:
    u = urllib.parse.urlparse(url)
    if u.scheme != "https" or (u.hostname or "") not in hosts:
        raise SourceError(f"refusing to fetch {u.hostname or url!r}: not one of this source's hosts")


def get_json(
    url: str, params: Mapping[str, str | int], hosts: frozenset[str], headers: Mapping[str, str] | None = None
) -> dict[str, Any]:
    full = url + ("?" + urllib.parse.urlencode(params) if params else "")
    _check(full, hosts)
    req = urllib.request.Request(full, headers={"User-Agent": USER_AGENT, **(headers or {})})
    try:
        with https.urlopen(req, timeout=TIMEOUT_S) as r:  # noqa: S310 (https, allow-listed host)
            data = json.loads(r.read().decode("utf-8"))
    except (OSError, ValueError) as e:
        raise SourceError(f"{urllib.parse.urlparse(url).hostname}: {e}") from e
    return cast(dict[str, Any], data) if isinstance(data, dict) else {}


def download(
    url: str,
    dest: Path,
    hosts: frozenset[str] | None,
    *,
    headers: Mapping[str, str] | None = None,
    max_bytes: int = MAX_BYTES,
    progress: Callable[[int], None] | None = None,
) -> Path:
    """Download to `dest` (atomically). `hosts=None` only for a link the user typed."""
    if hosts is not None:
        _check(url, hosts)
    elif urllib.parse.urlparse(url).scheme != "https":
        raise SourceError("only https links")
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    got = 0
    try:
        with https.urlopen(req, timeout=TIMEOUT_S) as r, open(tmp, "wb") as out:  # noqa: S310
            final = r.geturl()
            if hosts is not None:
                _check(final, hosts)  # a redirect must stay on the source's hosts too
            while block := r.read(1 << 16):
                got += len(block)
                if got > max_bytes:
                    raise SourceError(f"file is over {max_bytes // 1_000_000} MB")
                out.write(block)
                if progress:
                    progress(got)
    except (OSError, SourceError) as e:
        tmp.unlink(missing_ok=True)
        raise e if isinstance(e, SourceError) else SourceError(str(e)) from e
    tmp.replace(dest)
    return dest
