# VersionList

Timeline versions for one deliverable, newest first. Each polish creates a version; reverting switches Resolve to that timeline.

- Provide `versions` (`id`, `note` = the polish summary in a few words, `time`, `current`) and `onRevert(id)`.
- Revert never deletes newer versions. It makes the chosen one current.
- `v1` always says which preset built it.
