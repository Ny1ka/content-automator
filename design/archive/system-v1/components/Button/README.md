# Button

Text buttons for actions. Verb first, sentence case, two or three words: "Build in Resolve", "Apply as v4", "Re-learn".

- `variant`: `primary` (signal fill) for the one action the view exists for, at most once per view. `secondary` (default) for everything else, `ghost` for cancel/dismiss and inline row actions, `danger` only for destructive actions, which also confirm.
- `size`: `md` (28px, default), `sm` (24px) inside cards, rows and plan footers, `lg` (36px) for first-run only.
- `icon` / `iconRight` take an icon name. `loading` swaps the icon for a spinner, disables the button and sets `aria-busy`.
- Consumer provides `onClick` and the label. Never put two primary buttons side by side.
