"""HTTPS with a CA bundle that's always there.

A python.org Python on macOS ships without system CA certificates until "Install Certificates" is run,
so every plain `urllib` HTTPS call fails with CERTIFICATE_VERIFY_FAILED. All network code goes through
`urlopen` here, which verifies against certifi's bundle.
"""

from __future__ import annotations

import functools
import ssl
import urllib.request
from typing import Any


@functools.cache
def context() -> ssl.SSLContext:
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:  # pragma: no cover
        return ssl.create_default_context()


def urlopen(req: urllib.request.Request | str, timeout: float = 20) -> Any:
    return urllib.request.urlopen(req, timeout=timeout, context=context())  # noqa: S310 (callers check the host)
