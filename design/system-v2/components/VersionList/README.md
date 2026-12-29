# VersionList

Timeline versions for one deliverable, newest first. Each change creates a version; reverting switches Resolve to that timeline.

- Provide `versions` (`id`, `note` = the change in a few words, `time`, `current`) and `onRevert(id)`.
- Revert never deletes newer versions. It makes the chosen one current.
- `v1` always says which preset built it.
