"""Twitch OAuth with the device-code flow (public client: the user's own app client id, no secret).

Tokens live in the macOS Keychain (service "content-automator.twitch"), written through
`security -i` on stdin so the token never appears in a process list.
"""

from __future__ import annotations

import json
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

from common import https

from .helix import TwitchAuthError, TwitchError

DEVICE_URL = "https://id.twitch.tv/oauth2/device"
TOKEN_URL = "https://id.twitch.tv/oauth2/token"
SCOPES = ("user:read:broadcast",)  # stream markers; clips and videos need no extra scope
SERVICE = "content-automator.twitch"
Post = Callable[[str, dict[str, str]], dict[str, Any]]


def _post(url: str, form: dict[str, str]) -> dict[str, Any]:
    data = urllib.parse.urlencode(form).encode()
    req = urllib.request.Request(url, data=data, method="POST")
    try:
        with https.urlopen(req, timeout=20) as resp:  # noqa: S310 - fixed https host
            body: dict[str, Any] = json.loads(resp.read().decode())
            return body
    except urllib.error.HTTPError as e:
        try:
            err: dict[str, Any] = json.loads(e.read().decode())
        except (ValueError, OSError):
            err = {}
        return {"_status": e.code, **err}
    except urllib.error.URLError as e:
        raise TwitchError(f"Can't reach Twitch: {e.reason}") from e


def start_device(client_id: str, post: Post = _post) -> dict[str, Any]:
    """→ {device_code, user_code, verification_uri, interval, expires_in}."""
    r = post(DEVICE_URL, {"client_id": client_id, "scopes": " ".join(SCOPES)})
    if "device_code" not in r:
        raise TwitchError(f"Twitch refused the device login: {r.get('message', r.get('_status', 'unknown'))}")
    return r


def poll_device(client_id: str, device_code: str, post: Post = _post) -> dict[str, Any] | None:
    """One poll: the token dict when the user approved, None while pending; raises if denied/expired."""
    r = post(
        TOKEN_URL,
        {
            "client_id": client_id,
            "scopes": " ".join(SCOPES),
            "device_code": device_code,
            "grant_type": "urn:ietf:params:oauth:grant-type:device_code",
        },
    )
    if "access_token" in r:
        return {**r, "obtained_at": time.time()}
    msg = str(r.get("message", ""))
    if "authorization_pending" in msg or "slow_down" in msg:
        return None
    raise TwitchAuthError(f"Twitch login didn't complete: {msg or r.get('_status')}")


def refresh(client_id: str, refresh_token: str, post: Post = _post) -> dict[str, Any]:
    r = post(TOKEN_URL, {"client_id": client_id, "grant_type": "refresh_token", "refresh_token": refresh_token})
    if "access_token" not in r:
        raise TwitchAuthError("Twitch login expired; connect Twitch again in Settings")
    return {**r, "obtained_at": time.time()}


class Keychain:
    """Generic-password items for one account name under SERVICE."""

    def __init__(self, account: str = "default", runner: Callable[..., Any] = subprocess.run) -> None:
        self.account = account
        self._run = runner

    def get(self) -> dict[str, Any] | None:
        r = self._run(
            ["security", "find-generic-password", "-s", SERVICE, "-a", self.account, "-w"],
            capture_output=True,
            text=True,
        )
        if r.returncode != 0 or not r.stdout.strip():
            return None
        try:
            v: dict[str, Any] = json.loads(r.stdout.strip())
            return v
        except ValueError:
            return None

    def set(self, value: dict[str, Any]) -> None:
        blob = json.dumps(value, separators=(",", ":"))
        if any(c in blob for c in "'\n\\"):
            raise TwitchError("unexpected characters in the Twitch token")
        cmd = f"add-generic-password -U -s {SERVICE} -a {self.account} -w '{blob}'\n"
        r = self._run(["security", "-i"], input=cmd, capture_output=True, text=True)
        if r.returncode != 0:
            raise TwitchError("couldn't save the Twitch login to the Keychain")

    def delete(self) -> None:
        self._run(["security", "delete-generic-password", "-s", SERVICE, "-a", self.account], capture_output=True)


def valid_token(client_id: str, store: Keychain, post: Post = _post) -> str | None:
    """The stored access token, refreshed when it's near expiry; None when Twitch isn't connected."""
    tok = store.get()
    if not tok:
        return None
    age = time.time() - float(tok.get("obtained_at", 0))
    if age > float(tok.get("expires_in", 0)) - 300 and tok.get("refresh_token"):
        tok = refresh(client_id, str(tok["refresh_token"]), post)
        store.set(tok)
    return str(tok["access_token"])
