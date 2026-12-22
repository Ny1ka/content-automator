"""A small Twitch Helix client over urllib (no new dependency). Read-only calls only."""

from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

from common import https

log = logging.getLogger("twitch.helix")

API = "https://api.twitch.tv/helix"
Opener = Callable[[urllib.request.Request, float], Any]


class TwitchError(RuntimeError):
    pass


class TwitchAuthError(TwitchError):
    """401: the token is missing, expired or revoked; reconnect Twitch."""


def _default_open(req: urllib.request.Request, timeout: float) -> Any:
    return https.urlopen(req, timeout=timeout)  # noqa: S310 - fixed https host


def _ts(s: str) -> datetime:
    return datetime.fromisoformat(s.replace("Z", "+00:00"))


def parse_duration(s: str) -> float:
    """Helix video durations look like '3h12m7s'."""
    total, num = 0.0, ""
    for ch in s:
        if ch.isdigit():
            num += ch
        else:
            total += int(num or 0) * {"h": 3600, "m": 60, "s": 1}.get(ch, 0)
            num = ""
    return total


class Helix:
    def __init__(self, client_id: str, token: str, *, opener: Opener | None = None, timeout_s: float = 20.0) -> None:
        self.client_id = client_id
        self.token = token
        self._open = opener or _default_open
        self.timeout_s = timeout_s

    def get(self, path: str, params: dict[str, Any]) -> dict[str, Any]:
        q = urllib.parse.urlencode([(k, v) for k, v in params.items() if v is not None], doseq=True)
        req = urllib.request.Request(
            f"{API}/{path}?{q}", headers={"Client-Id": self.client_id, "Authorization": f"Bearer {self.token}"}
        )
        for attempt in range(3):
            try:
                with self._open(req, self.timeout_s) as resp:
                    body: dict[str, Any] = json.loads(resp.read().decode())
                    return body
            except urllib.error.HTTPError as e:
                if e.code == 401:
                    raise TwitchAuthError("Twitch says the login expired; connect Twitch again in Settings") from e
                if e.code == 429 and attempt < 2:
                    reset = float(e.headers.get("Ratelimit-Reset", time.time() + 1))
                    time.sleep(min(10.0, max(0.5, reset - time.time())))
                    continue
                raise TwitchError(f"Twitch API {path} failed: HTTP {e.code}") from e
            except urllib.error.URLError as e:
                raise TwitchError(f"Can't reach Twitch: {e.reason}") from e
        raise TwitchError(f"Twitch API {path} kept rate-limiting")

    def paged(self, path: str, params: dict[str, Any], limit: int = 1000) -> Iterator[dict[str, Any]]:
        cursor: str | None = None
        seen = 0
        while True:
            body = self.get(path, {**params, "first": 100, "after": cursor})
            for item in body.get("data") or []:
                yield item
                seen += 1
                if seen >= limit:
                    return
            cursor = (body.get("pagination") or {}).get("cursor")
            if not cursor:
                return

    def me(self) -> dict[str, Any]:
        data = self.get("users", {}).get("data") or []
        if not data:
            raise TwitchAuthError("Twitch didn't return the connected account")
        return data[0]

    def video(self, video_id: str) -> dict[str, Any]:
        data = self.get("videos", {"id": video_id}).get("data") or []
        if not data:
            raise TwitchError(f"Twitch has no video {video_id} (deleted, or not visible to this account)")
        return data[0]

    def clips_for_video(self, video: dict[str, Any]) -> list[dict[str, Any]]:
        """Viewer clips made from this VOD (vod_offset is seconds into the VOD)."""
        start = _ts(str(video["created_at"]))
        end = start + timedelta(seconds=parse_duration(str(video["duration"])) + 3600)
        out: list[dict[str, Any]] = []
        for c in self.paged(
            "clips",
            {
                "broadcaster_id": video["user_id"],
                "started_at": start.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "ended_at": end.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
            },
        ):
            if str(c.get("video_id")) == str(video["id"]) and c.get("vod_offset") is not None:
                out.append(
                    {
                        "id": c["id"],
                        "title": c.get("title", ""),
                        "vod_offset": float(c["vod_offset"]),
                        "duration": float(c.get("duration", 30)),
                        "views": int(c.get("view_count", 0)),
                        "creator": c.get("creator_name", ""),
                    }
                )
        return sorted(out, key=lambda x: x["vod_offset"])

    def markers(self, video_id: str) -> list[dict[str, Any]]:
        """Stream markers the broadcaster placed (needs user:read:broadcast; only for your own VODs)."""
        out: list[dict[str, Any]] = []
        for entry in self.paged("streams/markers", {"video_id": video_id}):
            for v in entry.get("videos") or []:
                for m in v.get("markers") or []:
                    out.append({"t": float(m.get("position_seconds", 0)), "text": m.get("description", "")})
        return sorted(out, key=lambda x: x["t"])


def parse_vod_id(s: str) -> str:
    """'https://www.twitch.tv/videos/2301234567' or '2301234567' → '2301234567'."""
    s = s.strip()
    if s.isdigit():
        return s
    u = urllib.parse.urlparse(s)
    parts = [p for p in u.path.split("/") if p]
    if u.netloc.endswith("twitch.tv") and len(parts) >= 2 and parts[-2] == "videos" and parts[-1].isdigit():
        return parts[-1]
    raise ValueError("that isn't a Twitch VOD link (twitch.tv/videos/<number>)")
