# ScreenPolish

Mockup of the Polish tab at 400px: the selected range, its items, the conversation, the plan, versions. Layout reference, not an export.

- Order, top to bottom: deliverable + range badge, RangeTimeline, item Chips (targets), conversation, PlanPreview, Composer, VersionList.
- The range comes from Resolve's In/Out or a duration marker with a note; "Read selection" refreshes it. With no range: EmptyState.
- While a plan is pending the Composer is disabled; Apply or Discard first.
- With several markers (a review pass), show one collapsible group per marker, each with its own plan, plus "Apply all".
