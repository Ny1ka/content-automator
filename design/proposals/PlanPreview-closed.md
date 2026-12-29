# PlanPreview: closed, and Applied readable on the card

Two changes for plans that stay in a chat's history. The panel port has both (`panel/src/ui/PlanPreview.tsx`).

- **`status: 'closed'` with `note`:** a plan that was discarded or is out of date keeps its list, muted, with one
  caption in place of the buttons ("Discarded. Nothing was changed."). Buttons that can't work would be worse, and
  taking the plan away would leave a hole in the conversation.
- **No Discard on a plan that was made and undone.** There's nothing to throw away. Apply brings it back.
- **"Applied as version 2" without the badge's tint.** The tint on top of the card on top of the grey glass leaves
  the text at 4.0:1. On the plain card it passes 4.5:1. The check mark still carries the meaning without color.

The title in `PanelBar` has a small chevron when it opens the version list, so it reads as something to press.
