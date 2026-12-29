# Badge

A one- or two-word label for status or category. `StatusBadge` maps job states to tone, icon and word.

- `Badge` props: `tone` (`neutral` default, `signal`, `range`, `danger`, `warn`), `icon`, `dot` (false hides the dot).
- `StatusBadge` props: `status` = `queued`, `running`, `done`, `review`, `failed`, `paused`.
- Status is never color alone: every non-neutral badge carries a word, and danger/warn also carry the alert icon.
- In the chat a sentence is usually better. Badges are for a settled fact, such as "Applied as v2".
- `range` tone only for time-range labels.
