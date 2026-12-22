"""M6.7 polish eval: op accuracy of the phrase grammar alone, each model tier alone, and grammar then model.

    uv run python eval/m67_polish_eval.py [--tiers tier1,tier2] [--out eval/results/m67_polish.json]

Runs on the synthetic fixture short (eval/polish_fixture.py) with a fake media search and the fixture's
sound library, so it makes no network calls. Model answers are cached like every AI result.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai.backends import AppleFoundationBackend, MlxVlmBackend  # noqa: E402
from ai.router import AIConfig, Budget, Router  # noqa: E402
from edit_ir import Span  # noqa: E402
from eval.polish_fixture import f, ir, sfx_lookup, words  # noqa: E402
from eval.polish_score import CASES, HOLDOUT, load_cases, score  # noqa: E402
from polish.context import RangeContext  # noqa: E402
from polish.grammar import parse  # noqa: E402
from polish.interpret import MAX_CALLS, POLISH_INTENT, from_model, model_inputs  # noqa: E402
from polish.ops import FoundMedia, PolishEnv  # noqa: E402
from polish.plan import Say, build  # noqa: E402

ENV = PolishEnv(
    sfx=sfx_lookup,
    media=lambda q: FoundMedia(asset=f"/found/{q}.png", source="library"),
    regenerate=lambda ir, pass_name, span, overrides: [],  # the engine's regenerator is tested on its own
)


def ctx_for(case: dict[str, Any]) -> RangeContext:
    a, b = case["range"]
    return RangeContext(ir(), Span(f(a), f(b)), list(case.get("targets", [])), words(), 1.2, ["boom", "whoosh", "ding"])


def grammar(case: dict[str, Any]) -> dict[str, Any] | None:
    intents = parse(case["request"])
    if intents is None:
        return None
    return build(intents, ctx_for(case), ENV, source="rule").to_json()


def model(case: dict[str, Any], router: Router) -> tuple[dict[str, Any], float]:
    ctx = ctx_for(case)
    t0 = time.perf_counter()
    res = router.run(POLISH_INTENT, model_inputs(case["request"], ctx), budget=Budget(max_calls=MAX_CALLS))
    dt = time.perf_counter() - t0
    if res.is_fallback:
        return Say(f"fallback: {res.fallback_reason}", source="tier0").to_json(), dt
    out = from_model(res.value, ctx, ENV, res.tier).to_json()
    out["intent"] = res.value.model_dump()
    return out, dt


def run_suite(cases: list[dict[str, Any]], tiers: list[str], backends: dict[str, Any]) -> dict[str, Any]:
    rows: list[dict[str, Any]] = []
    for c in cases:
        g = grammar(c)
        ok, why = score(g, c) if g is not None else (False, "grammar: no match")
        rows.append(
            {"id": c["id"], "request": c["request"], "grammar": {"matched": g is not None, "ok": ok, "why": why}}
        )
    summary: dict[str, Any] = {"cases": len(cases)}
    g_ok = sum(r["grammar"]["ok"] for r in rows)
    g_hit = sum(r["grammar"]["matched"] for r in rows)
    summary["grammar"] = {"matched": g_hit, "right": g_ok, "accuracy": round(g_ok / len(cases), 3)}
    for tier in tiers:
        be = backends[tier]
        if not be.available():
            summary[tier] = {"available": False}
            continue
        router = Router(AIConfig(order=(tier, "tier0")), backends={tier: be})  # type: ignore[arg-type]
        right = combined = 0
        secs: list[float] = []
        for c, r in zip(cases, rows, strict=True):
            out, dt = model(c, router)
            secs.append(dt)
            ok, why = score(out, c)
            right += ok
            r[tier] = {"ok": ok, "why": why, "s": round(dt, 2), "intent": out.get("intent")}
            combined += r["grammar"]["ok"] if r["grammar"]["matched"] else ok
        secs.sort()
        summary[tier] = {
            "model_alone": round(right / len(cases), 3),
            "grammar_then_model": round(combined / len(cases), 3),
            "median_s": round(secs[len(secs) // 2], 2),
            "model": be.model_id,
        }
    return {"summary": summary, "rows": rows}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--tiers", default="tier1,tier2")
    ap.add_argument("--out", default="eval/results/m67_polish.json")
    args = ap.parse_args()
    tiers = [t for t in args.tiers.split(",") if t]
    backends = {"tier1": AppleFoundationBackend(), "tier2": MlxVlmBackend(AIConfig().tier2_model)}
    suites = {
        "main": run_suite(load_cases(CASES), tiers, backends),
        "holdout": run_suite(load_cases(HOLDOUT), tiers, backends),
    }
    sha = subprocess.run(["git", "rev-parse", "--short", "HEAD"], capture_output=True, text=True).stdout.strip()
    result = {"date": time.strftime("%Y-%m-%d"), "git": sha, "prompt": POLISH_INTENT.prompt, **suites}
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(result, indent=1))
    for name, suite in suites.items():
        print(name, json.dumps(suite["summary"], indent=1))
        for r in suite["rows"]:
            for k in ("grammar", *tiers):
                if k in r and not r[k]["ok"]:
                    print(f"  - {k} miss {r['id']}: {r[k]['why'][:150]}")


if __name__ == "__main__":
    main()
