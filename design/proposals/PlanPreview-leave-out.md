# PlanPreview: leave out one line

A plan often has three or four lines. When one is wrong, the only way out was Discard, then asking for the other
three again. Loosely worded messages make this common: about one asked-for change in eight is read as something else
(`ai-clipper/eval/results/chat_changes.md`).

## Proposal

- `onLeaveOut?: (index: number) => void`: with it, each line of an open plan ends in a small `IconButton` with the `x`
  icon, named "Leave out: Bigger captions". The card stays where it is and loses the line. It isn't given for a plan
  with one line, where Discard does the same.
- `PlanOp.said?: string`: the user's own words, shown as a caption under the line: You said “turn me down a touch”. It's
  only there when the line is a guess, so a wrong one stands out before Apply.
- Both hide or stop working like Discard does while the change is being made and after it.
- **No new tokens and no new classes.**

The panel port has it (`panel/src/ui/PlanPreview.tsx`). The reference `bundle.js` and `index.d.ts` don't have it yet.
