"""Routing eval for the chat (docs/CHAT_UI_SPEC.md §12): rules alone, then rules plus the on-device model.

    uv run python -m eval.chat_eval [--set main|dev2|dev3|heldout] [--model [tier1|tier2]] [--show]

- exact: the case's intent (or another it lists as fine in `also`).
- asks: unsure, so the editor asks a question. That counts as right.
- weighted: a wrong intent that starts a long job counts double.

The held-out set is for reporting only: it prints totals, never the messages.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from dataclasses import replace
from pathlib import Path
from typing import Any

import yaml

from chat.route import LONG, Context, Route, route

HERE = Path(__file__).parent
CONTEXTS: dict[str, Context] = {
    "empty": Context(),
    "edit_open": Context(edit_open=True),
    "edit_open_ranged": Context(edit_open=True, has_range=True),
    "plan_open": Context(edit_open=True, plan_open=True),
    "clips_shown": Context(clips=4),
    "answer_shown": Context(listed=3, offered=True),
    "asked": Context(options=("The bot game", "The ranked game")),
    "working": Context(working=True),
    "added_footage": Context(footage_added=True),
    "added_reference": Context(refs_added=True),
}


FILES = {"main": "chat_cases.yaml", "dev2": "chat_cases_dev2.yaml", "dev3": "chat_cases_dev3.yaml", "heldout": "chat_cases_heldout.yaml"}


def load(name: str) -> list[dict[str, Any]]:
    return yaml.safe_load((HERE / FILES[name]).read_text())


def run(cases: list[dict[str, Any]], router: Any = None) -> dict[str, Any]:
    if router is not None:
        from chat.intent import settle

    wrong: list[dict[str, str]] = []
    n = Counter[str]()
    penalty = 0
    for c in cases:
        ctx = CONTEXTS[c["context"]]
        r: Route = route(str(c["text"] or ""), ctx)
        if not r.sure and router is not None:
            r = settle(str(c["text"]), ctx, r, router)
        fine = {c["intent"], *(c.get("also") or [])}
        if r.sure and r.intent in fine:
            n["exact"] += 1
        elif not r.sure:
            n["asks"] += 1
            wrong.append({"id": c["id"], "text": c["text"], "want": c["intent"], "got": f"asks ({r.intent}?)"})
        else:
            n["wrong"] += 1
            penalty += 2 if r.intent in LONG else 1
            wrong.append({"id": c["id"], "text": c["text"], "want": c["intent"], "got": r.intent})
    total = len(cases)
    return {
        "cases": total,
        "exact": n["exact"],
        "asks": n["asks"],
        "wrong": n["wrong"],
        "right": round((n["exact"] + n["asks"]) / total, 3),
        "exact_rate": round(n["exact"] / total, 3),
        "weighted": round(1 - penalty / total, 3),
        "misses": wrong,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", choices=list(FILES), default="main")
    ap.add_argument("--model", nargs="?", const="all", choices=["all", "tier1", "tier2"],
                    help="also spend the one model call on unsure messages: the usual order, or one model")  # fmt: skip
    ap.add_argument("--show", action="store_true", help="print the misses (never the held-out ones)")
    a = ap.parse_args()
    router: Any = None
    if a.model:
        from ai.router import Router
        from engine.settings import ai_config

        cfg = ai_config()
        router = Router(cfg if a.model == "all" else replace(cfg, order=(a.model,)))
    out = run(load(a.set), router)
    misses = out.pop("misses")
    print(json.dumps(out))  # noqa: T201
    if a.show and a.set != "heldout":
        for m in misses:
            print(f"{m['want']:>11} ← {m['got']:<22} {m['text']}")  # noqa: T201


if __name__ == "__main__":
    main()
