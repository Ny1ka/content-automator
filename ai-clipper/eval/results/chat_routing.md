# Chat routing eval (2026-12-29)

Does the chat understand what a message asks for? Run from `ai-clipper/`:
`uv run python -m eval.chat_eval --set main|dev2|dev3|heldout [--model [tier1|tier2]]` (no network).

- **Exact:** the case's intent, or another it lists as fine.
- **Asks:** it was unsure and asked a question. That counts as right.
- **Weighted:** a wrong answer that starts a long job counts double.

## Suites

- `chat_cases.yaml` (main, 101), `chat_cases_dev2.yaml` (160), `chat_cases_dev3.yaml` (160): the rules were tuned
  on these, so their scores are optimistic.
- `chat_cases_heldout.yaml` (30): never read or tuned on; the script prints only its totals.

## Results

Each cell: right (exact / asks / wrong), weighted.

| | Main | Dev 2 | Dev 3 | Held out |
|---|---|---|---|---|
| Rules alone | 99% (99/1/1), 0.990 | 99% (152/7/1), 0.988 | 95% (138/14/8), 0.944 | **90%** (22/5/3), 0.833 |
| Rules, then Apple's model | 99% (100/0/1), 0.990 | 98% (154/2/4), 0.969 | 94% (146/4/10), 0.931 | 87% (23/3/4), 0.800 |
| Rules, then Qwen 3.5 2B | 99% (100/0/1), 0.990 | 98% (156/0/4), 0.969 | 91% (145/1/14), 0.906 | 80% (22/2/6), 0.733 |

The usual order (Apple's model, then Qwen if it fails) scored the same as Apple's model on every set.

**Target (spec §12):** 95% on the main set and 90% held out. Rules alone meet it. With Apple's model, held out misses
it by one case; with Qwen, by three.

## Reading it

- A model turns questions into answers, and some of those answers are wrong: with either one, more messages are
  misread on every set but the main one. Asking is the safer habit.
- 30 held-out cases is a small set: one case is 3.3 points.
