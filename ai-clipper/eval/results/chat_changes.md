# Reading change requests in the chat (milestones 3 to 5)

## Milestone 5 (2026-12-29)

A third bank of phrases, rules from a new practice set (`dev3`), and new cut-offs (`SURE` 0.35, `OVERRULE` 0.5, `MAYBE`
0.08) fitted on the practice sets. `heldout3` is new and was never read. Decisions are in ADR 0046.

| Set | Fully right | Asks found | Wrong | Not read | Offered as a button |
| --- | --- | --- | --- | --- | --- |
| dev (60, tuned on) | 60 → 60 | 116 → 116 of 116 | 0 → 0 | 1 | 0 |
| dev2 (60, tuned on) | 50 → 50 | 118 → 120 of 129 | 5 → 5 | 5 | 3 |
| dev3 (100, tuned on) | 55 → 69 | 154 → 170 of 203 | 29 → 10 | 31 | 17 |
| held out (25) | 12 → 15 | 40 → 42 of 53 | 5 → 6 | 5 | 3 |
| held out 2 (60) | 44 → 45 | 106 → 107 of 120 | 13 → 12 | 10 | 3 |
| held out 3 (80) | 55 → 55 | 139 → 138 of 161 | 20 → 22 | 19 | 3 |

**Held out together: 111 → 115 of 165 right, 285 → 287 of 334 found, 38 → 40 wrong.** dev3 got much better and the
held-out sets didn't: rules only help the messages they're written for.

The classifier alone, tested on a bank it didn't learn from: a 65.7 → 73.3% right, b 55.4 → 62.8%, c 54.9%. It took 58%
of bank c's remarks for a change ("my mic is good"), which is what the new rules for remarks are for.

**Apple's on-device model, choosing from the classifier's best few.** On 60 phrases it was unsure of (bank b):

| How it was asked | Right | Classifier alone |
| --- | --- | --- |
| One phrase, lettered choices and "nothing" | 63% | 48% |
| One phrase, choices in words | 50% | 48% |
| Three phrases in one question | 38% | 48% |

The first, planning a change only when both agreed: dev3 found 11 more and planned 2 more wrong (with the final rules),
but the held-out sets together found 6 more and planned 9 more wrong, with no message more right. Not kept. Qwen 2B was right 39% of
the time.

The rest of this page is milestones 3 and 4, with their cut-offs.

`uv run python -m eval.change_eval --set dev|dev2|heldout|heldout2 [--rules]`, 2026-12-29. The messages were written by
Codex without seeing the code, for a 40-second edit. They're harder than what people usually type: slang, typos, up to
four asks in one message. `heldout2` was written after everything in the rules, and before the model below.

| Set | Fully right, rules → with the model | Asks found | Wrong | Not read | Offered as a button |
| --- | --- | --- | --- | --- | --- |
| dev (60, tuned on) | 60 → 60 | 116 → 116 of 116 | 0 → 0 | 1 → 1 | 0 |
| dev2 (60, tuned on) | 45 → 50 | 114 → 118 of 129 | 6 → 5 | 11 → 7 | 4 |
| held out (25, never read) | 9 → **12** (48%) | 33 → **40** of 53 (75%) | 7 → 5 | 14 → 9 | 7 |
| held out 2 (60, never read) | 31 → **44** (73%) | 91 → **106** of 120 (88%) | 14 → 13 | 29 → 12 | 4 |

**Trust the held-out rows.** Counting the buttons, 47 of 53 and 110 of 120 asks are planned or one press away.

What the user sees for each:

- Not read: "I didn't get “…”, so I left it out. Did you mean one of these?", with up to three buttons. Pressing one adds
  it to the plan, and those words are read like that from then on.
- Wrong: a line in the plan they didn't ask for. Nothing changes until they press Apply. This is what's left to improve.

## The model (`chat/guess.py`)

Vocabulary was the limit of the rules: they know the words somebody thought of. So 44 changes and "nothing" were each
written down in 90 or more loose ways by Codex, in two banks made separately, and a softmax regression over words, word
pairs, letter groups and what the rules make of it learned them. It's 0.2 MB, needs only numpy, and takes about a
millisecond. `uv run python -m eval.train_guess --check` learns from one bank and is tested on the other:

| | Right | In the top 3 | When over 50% sure |
| --- | --- | --- | --- |
| Rules alone, bank a / b | 27% / 15% | | |
| Learned from b, tested on a | 66% | 88% | 91% right |
| Learned from a, tested on b | 55% | 78% | 87% right |

The cut-offs come from the same test, about 4,350 phrases, not from the messages:

- Rules can't read it: right 76 to 79% of the time when 40 to 50% sure, 90% above that. So it's planned from 40%.
- Rules read something else: from 40% sure the model is right 51 to 95% of the time, and the rules 0 to 33%. So it
  overrules from there.
- "This isn't asking for anything": 75 to 92% right at 40 to 60% sure. Words are passed over from 50%, and never when
  they start like an instruction ("make it feel like a movie").

Apple's own sentence vectors (`NLContextualEmbedding`) on top added 0 to 2 points, so they were left out: they'd need a
Swift helper.

## Being taken for a change at all

A message is only read like this if `chat/route.py` sees it's a change. It didn't always: with a plan open, "make the
zoom kick in sooner at 0:16" *applied* the open plan, because it looked like "make them". A message that names a time and
something to change there is now a change before anything else.

| Taken for a change | dev | dev2 | held out | held out 2 |
| --- | --- | --- | --- | --- |
| An edit is open | 52 → 58 of 60 | 51 → 60 of 60 | 22 → 25 of 25 | 55 → 59 of 60 |
| A plan is open too | 47 → 58 | 45 → 58 | 21 → 25 | 51 → 59 |

`eval/chat_eval.py`, everything else people say to it, is where it was: 99%, 99%, 95%, and 90% held out.

## No language model for the ones that aren't read

One guided call for all unread asks was tried (spec §5 allows one per message), and dropped:

- Apple's model picked the first pair in the list almost every time, on ten phrases that aren't in any set.
- Qwen got five of those ten right and called the other five unsure.
- On the held-out set Qwen found none of the unread asks, and added 8 wrong ones. Only accepting an answer about a
  thing the message names itself still found none and added 3.

A wrong line in the plan costs more than being told what was left out, so the rules stay alone. Worth trying again with
a better on-device model: the sets and the numbers to beat are here.
