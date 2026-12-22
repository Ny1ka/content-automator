# M6.7 polish eval (2026-12-22)

Op accuracy for polish requests on a synthetic 20 s short (`eval/polish_fixture.py`, no real footage).
A case is right when the plan's ops match what a careful editor would do, or when the answer is the right
kind (a question for vague asks, "nothing to change" when there's nothing). Run:
`uv run python eval/m67_polish_eval.py` (no network; model answers cached).

## Suites

- `polish_cases.yaml`: 52 cases.
  - **Content:** zooms, captions, inserts and slots, pauses and cuts, extending footage, sounds, colour,
    volume, regenerate, ambiguity and chip targets.
  - **Tuning:** the grammar was tuned on these, so their grammar score is optimistic.
- `polish_cases_holdout.yaml`: 16 cases written before tuning and never used for it.

## Results (prompt `polish_intent_v2`)

| | Main | Held out |
|---|---|---|
| Grammar alone | 51/52 (98%) | 14/16 (88%) |
| Apple on-device model alone | 42% | 38% |
| Qwen 3.5 2B (MLX) alone | 48% | 50% |
| Grammar, then Apple model | 52/52 | 15/16 |
| Grammar, then Qwen | 52/52 | 15/16 |
| Model call, median | 1.2 s (Qwen) | 1.2–1.8 s |

Before tuning, the grammar alone got 41/52 (79%) and 13/16 (81%) held out. With the v1 prompt
and no plausibility guard, the models alone got 35–37% and the combined pipeline 98% / 88%
(`m67_polish_v1.json`).

## What changed between runs

- **Grammar bugs:**
  - "smooth instead of snapping" chose punch;
  - a repeated clause doubled an op;
  - "too loud" wasn't a volume ask.
- **General phrasings:** "take it out", "get X out", "can't hear myself", "can barely read", and remarks like
  "it's distracting" read as reasons, not asks.
- **Prompt v2:** worked examples, and "vague means ask".
- **Guard:** an implausible or failing model answer becomes a question (`polish.interpret.FITS`).
- **Bug the models exposed:** a model naming an item of the wrong kind crashed the planner; now it's refused.

## Misses left

- "show a confused dog instead" (held out) has no noun the grammar knows. The Apple model asks "Can you
  show a different dog instead?", and Qwen makes a different edit.
- **Models alone** most often:
  - pick the wrong item kind;
  - cut a range when asked about a pause;
  - put a number in the wrong field.
