# ADR 0045: A small model for loose wording

**Status:** accepted, 2026-12-29 (phase 8, milestone 4). Changes decision 4 of ADR 0043.

## Context

Changing an edit by asking was held back by vocabulary: the rules know the words somebody thought of. On messages they
had never seen they found 33 of 53 changes. More rules only helped the messages they were written for, and Apple's
on-device model and Qwen made it worse (ADR 0043).

## Decision

1. **A softmax regression, learned from examples** (`chat/guess.py`): 44 changes and "nothing", each written in at least
   90 loose ways by Codex. It's 0.2 MB in the repo, needs only numpy, runs in about a millisecond, and nothing leaves
   the Mac. The phrases are next to it, and `python -m eval.train_guess` makes the same weights from them every time.
2. **It picks which change, never how.** Its answer is put in the change grammar's own words and goes the same way as
   anything else: the grammar, the passes and the tuned constants are untouched, and there's a plan to apply first.
3. **It plans when it's sure, and asks when it isn't.** From 40% sure it's planned. Below that, the reply names what it
   didn't get and offers the likeliest meanings as buttons. Pressing one adds it to the plan.
4. **Confirmed wording is remembered** in the chat's own database on this Mac. Discarding a plan made with it forgets it,
   and so does deleting the chat it came from. Words that only make sense in place ("make it nicer") aren't kept.
5. **An instruction is never passed over in silence.** Only words that don't sound like one can be taken for a remark.
6. **A time and a change make it a change.** Such a message can't apply or discard the open plan any more, whatever its
   words look like.

## Measured

In `eval/results/chat_changes.md`, with a second set that was written for this and never read.

| Never-read messages | Changes found | One press away | Wrong changes |
| --- | --- | --- | --- |
| First set (25 messages, 53 changes) | 33 → 40 | 7 more | 7 → 5 |
| Second set (60 messages, 120 changes) | 91 → 106 | 4 more | 14 → 13 |

## Consequences

- **Wrong changes barely moved.** They show in the plan before anything is made. More phrases are the way to lower them:
  add to the banks, train again, and compare.
- Changing `chat/wording.py`, `chat/guess.py` or the phrases means training again. A test fails until that's done.
