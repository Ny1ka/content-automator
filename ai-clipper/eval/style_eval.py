"""How well messages about styles are read (`chat/style_words.py`), on messages Codex wrote.

    uv run python -m eval.style_eval             # the practice set, with every miss
    uv run python -m eval.style_eval --heldout   # totals only: this set is never read or tuned on
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

import yaml

from chat.style_words import Want, read

HERE = Path(__file__).resolve().parent
STYLES = [(n.lower().replace(" ", "_").replace("-", "_"), n) for n in
          ("Funny short", "Kitchen", "Ranked recap", "Vertical short", "Square short", "Long-form")]  # fmt: skip
USUAL = "funny_short"


def load(heldout: bool) -> list[dict[str, Any]]:
    name = "style_cases_heldout.yaml" if heldout else "style_cases.yaml"
    return yaml.safe_load((HERE / name).read_text())


def right(case: dict[str, Any], got: Want) -> bool:
    if got.do != case["do"]:
        return False
    slugs = {n: s for s, n in STYLES}
    said = str(case.get("style") or "usual")
    want = {"usual": USUAL, "none": "none"}.get(said, slugs.get(said))
    if case["do"] != "list" and (got.style or USUAL) != want:
        return False
    if case["do"] == "rename" and got.name.casefold() != str(case["name"]).casefold():
        return False
    return case["do"] != "change" or sorted(c.label for c in got.changes) == sorted(case["changes"])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--heldout", action="store_true")
    held = ap.parse_args().heldout
    cases = load(held)
    ok = found = asked = wrong = 0
    kinds: dict[str, list[int]] = {}
    for c in cases:
        got = read(str(c["text"]), STYLES)
        good = right(c, got)
        ok += good
        tally = kinds.setdefault(str(c["do"]), [0, 0])
        tally[0] += good
        tally[1] += 1
        if c["do"] == "change":
            have = {x.label for x in got.changes}
            asked += len(c["changes"])
            found += len(have & set(c["changes"]))
            wrong += len(have - set(c["changes"]))
        if not good and not held:
            sys.stdout.write(f"{c['id']}  {c['text']}\n    want {c['do']} {c.get('style')} {c.get('changes') or c.get('name') or ''}\n"
                             f"    got  {got.do} {got.style} {[x.label for x in got.changes]} {list(got.unread)} {got.name}\n")  # fmt: skip
    label = "held-out" if held else "practice"
    sys.stdout.write(f"{label}: {ok}/{len(cases)} right; changes found {found}/{asked}, {wrong} wrong\n")
    sys.stdout.write("  " + ", ".join(f"{k} {a}/{b}" for k, (a, b) in kinds.items()) + "\n")


if __name__ == "__main__":
    main()
