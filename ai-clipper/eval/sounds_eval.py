"""ADR 0022: Tier 0 picks with and without the sound signals, on the indexed ranking VOD.

    uv run python -m eval.sounds_eval [index-hash]

Needs the VOD indexed with the `sounds` stage. Precision uses `eval/judgements/sounds_ranking.json`: Claude
read each pick's transcript, blind to which list it came from, and judged whether it stands alone as a
short. That is not Nyika's judgement (docs/HUMAN_TEST_PLAN.md). New picks without a judgement are listed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from engine.api import Engine
from engine.find import SOUND_WEIGHTS, Candidate, find_candidates
from index.paths import data_root

HERE = Path(__file__).parent
RANKING = "0fdd7eeef912d0cd"


def key(c: Candidate) -> str:
    return f"{int(c.start)}-{int(c.end)}"


def main(argv: list[str]) -> int:
    view = Engine(data_root()).view(argv[0] if argv else RANKING)
    if not view.has("sounds.json"):
        print("index this VOD again first: it has no sounds stage", file=sys.stderr)
        return 1
    judged: dict[str, dict[str, bool]] = json.loads((HERE / "judgements" / "sounds_ranking.json").read_text())
    lists = {
        "without sounds": find_candidates(view, k=15, weights={k: 0.0 for k in SOUND_WEIGHTS}),
        "with sounds": find_candidates(view, k=15),
    }
    out: dict[str, object] = {}
    lines = ["# Tier 0 with and without sound signals (ADR 0022)", "", "| | Judged good (K=15) | Top 5 | Unjudged |", "|---|---|---|---|"]
    for name, cands in lists.items():
        keys = [key(c) for c in cands]
        good = [k for k in keys if judged.get(k, {}).get("worthy")]
        missing = [k for k in keys if k not in judged]
        top5 = sum(1 for k in keys[:5] if judged.get(k, {}).get("worthy"))
        out[name] = {"picks": keys, "good": len(good), "top5": top5, "unjudged": missing}
        lines.append(f"| {name} | {len(good)}/{len(keys)} | {top5}/5 | {len(missing)} |")
    events = view.sound_events
    out["events"] = {k: sum(1 for e in events if e["type"] == k) for k in SOUND_WEIGHTS}
    lines += ["", f"Sound events: {out['events']}"]
    res = HERE / "results"
    res.mkdir(exist_ok=True)
    (res / "sounds_ranking.json").write_text(json.dumps(out, indent=2) + "\n")
    (res / "sounds_ranking.md").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
