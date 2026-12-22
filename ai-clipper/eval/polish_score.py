"""Scoring for the polish eval: does an outcome match a case's expected ops (or ask / say)?"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

CASES = Path(__file__).with_name("polish_cases.yaml")
HOLDOUT = Path(__file__).with_name("polish_cases_holdout.yaml")
FPS = 60


def load_cases(path: Path = CASES) -> list[dict[str, Any]]:
    return list(yaml.safe_load(path.read_text()))


def _num(x: Any) -> float | None:
    if isinstance(x, bool):
        return None
    if isinstance(x, int | float):
        return float(x)
    return None


def _match(op: dict[str, Any], pat: dict[str, Any]) -> bool:  # noqa: C901, PLR0911
    for k, want in pat.items():
        if k == "many":
            continue
        if k == "item_prefix":
            if not str(op.get("item", "")).startswith(want):
                return False
        elif k in ("start_s", "end_s"):
            got = op.get(k[:-2])
            if got is None or abs(got / FPS - float(want)) > 0.05:
                return False
        elif k == "value_lt":
            v = _num(op.get("value"))
            if v is None or not v < float(want):
                return False
        elif k == "value_gt":
            v = _num(op.get("value"))
            if v is None or not v > float(want):
                return False
        elif k == "query":
            if want.lower() not in str(op.get("query") or op.get("params", {}).get("query") or "").lower():
                return False
        elif k == "db_sign":
            db = float(op.get("db") or 0)
            if (want == "+" and db <= 0) or (want == "-" and db >= 0):
                return False
        elif k == "value":
            got = op.get("value")
            if isinstance(want, bool) or isinstance(got, bool):
                if got != want:
                    return False
            elif _num(want) is not None and _num(got) is not None:
                if abs(float(got) - float(want)) > 0.02 * abs(float(want)):
                    return False
            elif str(got).lower() != str(want).lower():
                return False
        elif op.get(k) != want:
            return False
    return True


def score(outcome: dict[str, Any], case: dict[str, Any]) -> tuple[bool, str]:
    """(right?, why not). `outcome` is Plan/Ask/Say.to_json()."""
    want_kind = case.get("expect_kind", "plan")
    if outcome["kind"] != want_kind:
        got = outcome.get("text") or outcome.get("question") or [o["op"] for o in outcome.get("ops", [])]
        return False, f"wanted {want_kind}, got {outcome['kind']}: {got}"
    if want_kind != "plan":
        return True, ""
    ops = outcome["ops"]
    pats: list[dict[str, Any]] = case["expect"]
    used = [False] * len(ops)
    for pat in pats:
        hits = [i for i, op in enumerate(ops) if not used[i] and _match(op, pat)]
        if not hits:
            return False, f"no op matches {pat}; ops {ops}"
        for i in hits if pat.get("many") else hits[:1]:
            used[i] = True
    if not all(used):
        extra = [ops[i] for i, u in enumerate(used) if not u]
        return False, f"extra ops {extra}"
    return True, ""
