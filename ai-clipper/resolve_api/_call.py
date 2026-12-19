"""The one place a Resolve scripting method is invoked (§6.3): check, log, raise typed errors."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from typing import Any

from .errors import ResolveApiMissing, ResolveCallFailed, summarize

log = logging.getLogger("resolve_api")


def ok(ret: Any) -> bool:
    """Resolve's failure values are `None` and `False`."""
    return ret is not None and ret is not False


def non_empty(ret: Any) -> bool:
    return ok(ret) and len(ret) > 0


def anything(ret: Any) -> bool:  # noqa: ARG001
    return True


def call(obj: Any, method: str, *args: Any, accept: Callable[[Any], bool] = ok) -> Any:
    """Call `obj.method(*args)`; raise `ResolveCallFailed` unless `accept(result)`."""
    fn = getattr(obj, method, None)
    if fn is None or not callable(fn):
        raise ResolveApiMissing(f"{type(obj).__name__}.{method}")
    t0 = time.perf_counter()
    try:
        ret = fn(*args)
    except Exception as e:
        log.warning("resolve.call", extra={"method": method, "call_args": summarize(args), "error": repr(e)})
        raise ResolveCallFailed(method, args, repr(e)) from e
    good = accept(ret)
    ms = round((time.perf_counter() - t0) * 1000, 2)
    log.log(
        logging.DEBUG if good else logging.WARNING,
        "resolve.call",
        extra={"method": method, "call_args": summarize(args), "ms": ms, "ok": good},
    )
    if not good:
        raise ResolveCallFailed(method, args, ret)
    return ret


def as_list(ret: Any) -> list[Any]:
    """Resolve returns lists, `None`, or proxies of lists; normalize to a typed list."""
    return list(ret) if ret else []


def as_dict(ret: Any) -> dict[Any, Any]:
    return dict(ret) if ret else {}
