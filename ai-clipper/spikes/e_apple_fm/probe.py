"""Spike (e): Apple on-device Foundation Model from Python, guided JSON output.

Runs a representative router task (classify a clip candidate) with a JSON
schema, N times, and reports availability, latency and schema validity.

Not a project dependency. Run in a throwaway env:
    uv venv /tmp/fm -p 3.13
    uv pip install -p /tmp/fm/bin/python apple-foundation-models pydantic
    /tmp/fm/bin/python -I spikes/e_apple_fm/probe.py 5

The official SDK (`apple-fm-sdk`) is preferred and is tried first if
importable, but it only builds with Xcode 26+ (this Mac has 15.4); see
docs/adr/0006-apple-on-device-model.md.
"""

from __future__ import annotations

import asyncio
import json
import platform
import statistics
import sys
import time

CANDIDATE = """Window 1:12:04-1:12:41 (37s). Signals: chat rate z=4.1 (LUL/KEKW heavy), laughter 3.2s at +18s,
viewer clip overlaps 30s. Transcript:
[+0.0] okay okay this one's definitely peru look at the bollard
[+4.1] the bollard is yellow with a black stripe that's peru right chat
[+9.8] I'm locking it in I'm locking it in
[+14.6] ... it's ecuador. it's ECUADOR. no way
[+18.0] (laughing) I'm deleting the game
[+26.3] chat stop typing peru I swear"""

TYPES = ["funny", "crazy", "cool", "wholesome", "informational", "trend_edit"]

SCHEMA = {
    "type": "object",
    "properties": {
        "type": {"type": "string", "enum": TYPES},
        "start_offset_s": {"type": "number"},
        "end_offset_s": {"type": "number"},
        "hook": {"type": "string"},
        "title": {"type": "string"},
    },
    "required": ["type", "start_offset_s", "end_offset_s", "hook", "title"],
}

PROMPT = (
    "You pick boundaries and labels for one short-form clip candidate from a stream.\n"
    "Offsets are seconds from the window start; keep the clip between 15 and 37 seconds.\n"
    "hook: the first line a viewer reads, under 10 words. title: how a viewer would describe the moment.\n\n"
    + CANDIDATE
)


# The spec's formulation (§1.6): code prepares candidates, the model picks.
CHOICE_PROMPT = (
    "Pick the best boundaries and a label for one short-form clip from a stream. Choose ONE option id.\n"
    "A: +0.0 to +26.0 (setup, guess, reveal, laugh)\n"
    "B: +4.1 to +26.3 (bollard reasoning, reveal, laugh, 'deleting the game')\n"
    "C: +14.6 to +37.0 (reveal onward, no setup)\n"
    "hook: the first line a viewer reads, under 10 words. title: how a viewer would describe the moment.\n\n"
    + CANDIDATE
)
CHOICE_SCHEMA = {
    "type": "object",
    "properties": {
        "option": {"type": "string", "enum": ["A", "B", "C"]},
        "type": {"type": "string", "enum": TYPES},
        "hook": {"type": "string"},
        "title": {"type": "string"},
    },
    "required": ["option", "type", "hook", "title"],
}


def run_community_choice(n: int) -> dict:
    from applefoundationmodels import Session  # type: ignore[import-not-found]

    lat, results = [], []
    for _ in range(n):
        t0 = time.perf_counter()
        with Session(instructions="Answer only with the requested structure.") as s:
            r = s.generate(CHOICE_PROMPT, schema=CHOICE_SCHEMA, temperature=0.0)
        lat.append(time.perf_counter() - t0)
        results.append(r.parsed if isinstance(r.parsed, dict) else json.loads(r.text))
    return {
        "binding": "apple-foundation-models (community), choice formulation, temperature 0",
        "runs": n,
        "latency_s": {"median": round(statistics.median(lat), 2), "max": round(max(lat), 2)},
        "options": [r.get("option") for r in results],
        "types": [r.get("type") for r in results],
        "valid": sum(1 for r in results if r.get("option") in "ABC" and r.get("type") in TYPES),
        "sample": results[0],
    }


def validate(d: dict) -> list[str]:
    errs = [f"missing {k}" for k in SCHEMA["required"] if k not in d]
    if d.get("type") not in TYPES:
        errs.append(f"bad type {d.get('type')!r}")
    try:
        if not (0 <= float(d["start_offset_s"]) < float(d["end_offset_s"]) <= 37.5):
            errs.append("offsets out of range")
    except Exception as e:  # noqa: BLE001
        errs.append(f"offsets: {e}")
    return errs


def _summarize(binding: str, lat: list[float], results: list[dict]) -> dict:
    errors = [validate(r) for r in results]
    return {
        "binding": binding,
        "available": True,
        "runs": len(results),
        "latency_s": {"median": round(statistics.median(lat), 2), "min": round(min(lat), 2), "max": round(max(lat), 2)},
        "valid": sum(1 for e in errors if not e),
        "errors": [e for e in errors if e],
        "sample": results[0],
        "types": [r.get("type") for r in results],
    }


def run_official(n: int) -> dict:
    import apple_fm_sdk as fm  # type: ignore[import-not-found]

    ok, reason = fm.SystemLanguageModel().is_available()
    if not ok:
        return {"binding": "apple-fm-sdk (official)", "available": False, "reason": str(reason)}

    @fm.generable
    class Candidate:
        type: str = fm.guide("one of: " + ", ".join(TYPES))
        start_offset_s: float
        end_offset_s: float
        hook: str
        title: str

    async def once() -> dict:
        session = fm.LanguageModelSession()
        r = await session.respond(PROMPT, generating=Candidate)
        return {k: getattr(r, k) for k in SCHEMA["required"]}

    lat, results = [], []
    for _ in range(n):
        t0 = time.perf_counter()
        results.append(asyncio.run(once()))
        lat.append(time.perf_counter() - t0)
    return _summarize("apple-fm-sdk (official)", lat, results)


def run_community(n: int) -> dict:
    from applefoundationmodels import Session, apple_intelligence_available  # type: ignore[import-not-found]

    if not apple_intelligence_available():
        return {"binding": "apple-foundation-models (community)", "available": False}
    lat, results = [], []
    for _ in range(n):
        t0 = time.perf_counter()
        with Session(instructions="Answer only with the requested structure.") as s:
            r = s.generate(PROMPT, schema=SCHEMA)
        lat.append(time.perf_counter() - t0)
        results.append(r.parsed if isinstance(r.parsed, dict) else json.loads(r.text))
    return _summarize("apple-foundation-models (community)", lat, results)


def main() -> int:
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 5
    info: dict = {"python": sys.version.split()[0], "macos": platform.mac_ver()[0], "machine": platform.machine()}
    for runner in (run_official, run_community):
        try:
            info["result"] = runner(n)
            break
        except ImportError as e:
            info.setdefault("skipped", []).append(f"{runner.__name__}: {e}")
        except Exception as e:  # noqa: BLE001
            info["result"] = {"binding": runner.__name__, "error": repr(e)}
            break
    if "result" in info and info["result"].get("available") and "community" in info["result"].get("binding", ""):
        try:
            info["choice"] = run_community_choice(n)
        except Exception as e:  # noqa: BLE001
            info["choice"] = {"error": repr(e)}
    print(json.dumps(info, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
