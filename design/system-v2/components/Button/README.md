# Button

Text buttons for actions. Verb first, sentence case, two or three words: "Open in Resolve", "Build 2 shorts", "Apply".

- `variant`: `primary` (the `signal` fill) for the one action the view exists for, at most once per view. `secondary` (default) for everything else, `ghost` for cancel/dismiss and inline row actions, `danger` only for destructive actions, which also confirm.
- `size`: `md` (30px, default), `sm` (26px) inside cards and rows, `lg` (36px) for first run only.
- `icon` / `iconRight` take an icon name. `loading` swaps the icon for a spinner, disables the button and sets `aria-busy`.
- Consumer provides `onClick` and the label. Never put two primary buttons side by side.
