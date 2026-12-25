# PlanPreview: an applying state

The Polish tab (M6.4) applies a plan as a job that takes from under a second (a Resolve patch) to about
10 seconds (an FFmpeg render). Between pressing Apply and the job finishing, the preview needs to show
that something is happening and stop a second Apply or a Discard.

## Proposal

Add `applying?: boolean` to `PlanPreview`:
- **Apply:** uses `Button`'s existing `loading` state.
- **Discard:** disabled while applying.
- **No new tokens and no new classes.**

The panel port has it (`panel/src/ui/PlanPreview.tsx`). The reference `bundle.js` and `index.d.ts` in
`design/system/` don't have it yet.
