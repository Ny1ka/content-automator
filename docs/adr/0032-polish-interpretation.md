# ADR 0032: Polish interpretation (phrase grammar, one model call, clarifying questions)

- Status: accepted (2026-12-22). M6.2 of the master prompt (§7.8 "Interpretation", §5 budget).
- Code: `ai-clipper/polish/intent.py`, `grammar.py`, `plan.py`, `interpret.py`, `context.py`.
  Prompts: `config/prompts/polish_intent_v1.md` (first eval), `polish_intent_v2.md` (current).
- Tests: `tests/test_polish_grammar.py`. Eval: `eval/m67_polish_eval.py` on `eval/polish_cases.yaml`
  (52 cases) and `eval/polish_cases_holdout.yaml` (16, never tuned on). Results:
  `eval/results/m67_polish.md`.

## Decision

**Words → intent → ops.**
- **Intent:** the middle layer is a flat `Intent` (action, target, item, word, value, question, many),
  with enums for action and target.
- **Grammar:** the phrase grammar parses a request into intents. It splits on "and", commas and "then";
  "black and white" is folded first. A clause with no noun keeps the previous target.
- **Model:** when the grammar can't parse every clause, one model call fills one intent with guided
  generation. `item` is a dynamic enum of the range's ids, and the budget is 1 call (§5), so there's no
  repair round.
- **Ops:** `polish.plan.build` turns intents into ops and dry-runs them through `apply_ops`, so every plan
  has already passed the scope lock. The model never writes an op.

**Ask instead of guessing.** A clarifying question comes back when:
- the target is ambiguous ("make it bigger" with both captions and a zoom in range);
- several inserts could be meant;
- a sound or a search is missing;
- the model answers `ask`;
- a model answer is implausible (`FITS`: a colour on a sound, extending a zoom);
- a model answer fails to apply.

A wrong plan costs the user more than a question does. A clicked chip decides the target ("delete it"
with an insert's chip removes the insert and doesn't cut footage).

**Plans read as the PlanPreview wants:**
- **Lines:** a verb (Remove, Set, Add, Swap, Trim, Extend, Regenerate, Mute), a mono target, and a
  consequence in plain words.
- **Caption runs fold** into one line ("cap_0005–cap_0007 size → 100").
- **Warnings** cover ripple ("the edit gets 0.67 s shorter; everything after moves earlier with its
  captions and sounds") and splits at the range edge.

**Words** come from the index transcript, mapped through the V1 clips into record frames
(`words_for`). Pauses are gaps ≥ 0.3 s between words, cut with 0.06 s kept either side.

## Evidence (eval/results/m67_polish.md)

| | Main (52, grammar tuned on it) | Held out (16) |
|---|---|---|
| Grammar alone, first run | 79% | 81% (before any tuning) |
| Grammar alone, after tuning | 98% | 88% |
| Apple on-device model alone (v2 prompt) | 42% | 38% |
| Qwen 3.5 2B alone (v2 prompt) | 48% | 50% |
| Grammar, then Apple model | 100% | 94% |
| Grammar, then Qwen | 100% | 94% |

A model call takes 1.2–1.8 s (median). The models are weak at this alone, so the grammar carries common
asks with zero calls. The model mainly handles the long tail and turns vague requests into questions.

## Consequences

- **The held-out number is the honest one for new phrasings.** One held-out case ("take the zoom out")
  became right as a side effect of a rule written for a main-suite case ("take it out").
- **Polish defaults** (pause length, nudge, caption step, zoom step) are hand-set in `polish/plan.py`.
  The eval checks directions, not amounts.
- **The v1 prompt stays as it was.** Its results are in `eval/results/m67_polish_v1.json`.
