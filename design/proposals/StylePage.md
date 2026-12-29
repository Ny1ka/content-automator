# A style's own page, and the way to it

The prototype has every settings page except this one. The spec puts most of the old Presets screen here (§8):
references, learning, the report, fine-tuning, rename, duplicate, export and delete.

Mockup: `mockups/StylePage.html` (dark and light, the user's own style, a built-in one, and the list).

## The list ("Usual style")

- One tick, like the prototype: pressing a row makes that style the usual one.
- Each saved style's row ends in a small `IconButton` with a chevron, named "Open Funny short". It opens the page.
  `SettingRow` gets `onMore?: () => void` and `moreLabel?: string` for it. **No new tokens or classes** beyond one
  wrapper, because a button can't sit inside a button.
- Import is a row under "Learn a new style".

## The page

In this order, so most visits end at the top:

1. **Usual style**: a toggle. Off means new edits don't use a style.
2. **What it includes**: the same five switches as "What edits include". A built-in style shows On or Off as text.
3. **Learned from**: the videos, each with a remove button; "Add a video"; "Learn again". While it's learning: one line
   with the progress and Stop.
4. **More**: "What it learned" (with the report), "Fine-tune" and "Last check", each a page of its own.
5. Rename, make a copy, export, delete. Delete asks first.

A built-in style can't be changed, so its page has 1, 2, and "Make a copy".

## What each word replaces

"Preset" is never shown. Preset → style, references → videos, re-learn → learn again, duplicate → make a copy.
