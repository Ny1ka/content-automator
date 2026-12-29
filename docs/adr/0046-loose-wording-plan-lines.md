# ADR 0046: Loose wording: make a wrong line cheap

**Status:** accepted, 2026-12-29 (phase 8, milestone 5). Adds to ADR 0045.

## Context

After milestone 4, about one change in eight that a long, loose message asks for was still read as something else. What
to do about it was open: more examples, better rules, or a language model that chooses.

## What was tried

1. **A third bank of phrases,** 45 kinds of change in new words. On phrases it had never seen, the small model went from
   66 to 73% right and from 55 to 63%. On whole messages nothing moved: with more examples it's right more often but
   less sure, so more was left out.
2. **Rules for what still went wrong,** from a new practice set of 100 messages: "my mic is good" isn't a request,
   times in words, "zoom: sooner, tighter", "bigger yellow captions higher up", "turn it down" after a time. The practice
   set went from 50 to 69 right. Messages nobody tuned for hardly moved (below).
3. **Apple's on-device model choosing from the small model's five best.** On phrases the small model was unsure of, it
   was right 63% of the time against 48%. In whole messages it found 6 more changes and planned 9 more wrong ones, and
   no more messages came out right. Several phrases in one question made it worse than no model. Qwen was worse still.

| Never-tuned messages (165, 334 changes) | Fully right | Changes found | Wrong changes |
| --- | --- | --- | --- |
| Before this milestone | 111 | 285 | 38 |
| Now | 115 | 287 | 40 |
| Now, with Apple's model choosing (not kept) | 114 | 293 | 50 |

## Decision

1. **Reading has levelled off, so the plan carries the rest.** Each line of a plan can be left out with one press. The
   card stays, with a new plan for what's left. Before, one wrong line meant discarding everything and asking again.
2. **A guess shows its source.** When a line isn't plainly what the words say, the user's words are under it: You said
   “turn me down a touch”. A misreading is then visible before Apply.
3. **Leaving a line out forgets wording that was learned for it,** like Discard does.
4. **No language model for reading changes.** A wrong line costs more than being told what was left out.
5. **The third bank and the rules stay.** They help the kinds of message they were made for and cost nothing.

With the "Did you mean" buttons of ADR 0045, every mistake is now one press from right: a missed change to add, or a
wrong one to leave out. Except a change that's neither read nor offered: that has to be said again.

## Consequences

- The held-out sets were used once to decide about the language model, so they're a little less neutral than before.
  Their messages are still never read. A new set is needed before the next big change to the reading.
- The design system gets a proposal: `design/proposals/PlanPreview-leave-out.md`.
