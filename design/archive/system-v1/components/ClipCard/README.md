# ClipCard

A detected moment awaiting review: thumbnail, type, why it was picked, approve or reject.

- Provide `title` (the hook line, written as a viewer would describe it), `type`, `preset`, `score` (0–1, two decimals), `start`/`end` timecodes, `duration`, `thumbnail` (optional image URL), `signals` (`icon`, `label`: the evidence, e.g. "Chat ×4.8"), `status` (`approved`, `rejected`, or none), `onApprove`, `onReject`.
- Signals are the explanation. Always show at least one so the pick never feels random.
- Approve is the secondary icon button that turns `signal` when active; rejected cards dim but stay in the list until filtered.
- Clicking the card body selects it and previews the range in Resolve (sets In/Out).
