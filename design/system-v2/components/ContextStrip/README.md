# ContextStrip

One line tucked behind the Composer that says what the next request will use: which footage on the left, which style on the right.

- Provide `source` ("Your last 3 streams", "Only the stream you added"), `styles` (`id`, `label`, `aspect`, `checked`) and `onStyle(id)`.
- Changing the style here is for this edit only. The usual style lives in Settings.
- `range` replaces the source with the Resolve range in amber, and `onClearRange` adds a way out.
- Two facts at most. It's a reminder, not a toolbar.
