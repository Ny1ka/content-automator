# JobRow

One job in the queue (index, detect, build, render, learn style, polish): what it is, where it is, what you can do.

- Provide `title` ("Verb · object"), `meta` (source and size, or when it finished), `status` (see Badge), optional `stages` (`name`, `status` = done/active/pending/failed), `progress` + `stage` + `eta`, `actions` (small buttons), and optional children.
- Running jobs show stages and progress; finished jobs collapse to title, meta and actions.
- Failures keep their last progress and say why in `meta` in plain words, with Retry and View log.
- Order: running, then needs review, then queued, then finished (newest first).
