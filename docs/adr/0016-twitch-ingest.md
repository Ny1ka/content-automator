# ADR 0016: Twitch ingest (M3.1)

- Status: accepted (2026-12-19)
- Code: `ai-clipper/twitch/{chat,helix,auth}.py`, `index/stages.py` (`stage_twitch`), `engine/find.py`,
  `engine/panel_api.py` (`TwitchConnect`), `panel/src/settings/TwitchSection.tsx`, `panel/src/jobs`

## Decisions

- **Three sources, and each one is optional.** Clip detection works with none of them.
  1. **Chat replay, from a file.** It's a TwitchDownloader chat export (`comments[]`, with
     `content_offset_seconds`, `commenter.display_name`, `message.body` and `fragments[].emoticon`),
     or JSONL `{t, user, text, emotes}`. We don't fetch chat replays ourselves, because Twitch has
     no official API for them: the only route is the private GQL endpoint behind the website, which
     can break without notice and goes against Twitch's developer terms. If Twitch ever publishes a
     supported endpoint, it slots in behind `parse_chat`.
  2. **Markers**, from Helix `streams/markers`, using the official API.
  3. **Viewer clips**, from Helix `clips`, using the official API. Clips are filtered to this VOD
     (`video_id`), with `vod_offset`, duration and views. Helix's clip search is by channel and
     date range, so we query the VOD's own window and drop clips from other VODs.
- **Login is the OAuth device-code flow.** This is a public client: no secret, no redirect server,
  no browser embedded in Resolve. The user registers their own Twitch app and pastes its client ID
  once.
  - The panel shows the short code, and its button opens `twitch.tv/activate` (the daemon only
    opens an https Twitch URL).
  - The panel polls until the user approves. The device code never leaves the daemon.
  - The only scope is `user:read:broadcast`, which is read-only.
- **Tokens live in the macOS Keychain.** The service is `content-automator.twitch`; the item is one
  JSON blob with the access and refresh tokens, expiry, login and user id.
  - Writes go through `security -i` with the command on stdin, so the token never appears in a
    process list.
  - Values containing a quote, newline or backslash are refused, not escaped.
  - Tokens are refreshed within 5 minutes of expiry. A 401 asks the user to connect again.
  - Disconnect deletes the item.
- **Helix calls** go through `urllib` with an injectable opener, so the tests replay recorded
  responses. A 429 waits for `Ratelimit-Reset` and retries. Pagination follows `cursor`.
- **Network:** these are the first network calls outside Tier 3. They happen only when the user has
  connected Twitch *and* pasted a VOD link into a job. The default config still makes none. Twitch
  is a data source, not an AI call, so the "zero network AI calls" rule is unchanged.
- **Index stage `twitch`** is optional and has no dependencies. It is skipped unless the job has a
  chat file or a VOD link. Its cache key includes the chat file's size and mtime, so adding or
  editing chat later re-runs only this stage.
  - Outputs: `chat.json`, holding per-second rate, reaction categories (laugh, hype, shock, sad,
    love), up to 3 sample messages per 10 s window, chatter count and top emotes; and `twitch.json`,
    holding the VOD id, clips, markers and plain-language warnings.
  - A failed API call is a warning, never a failed index.
- **Signals for Detect Clips** (`find.per_second_signals`):
  - `chat` = rate above a 120 s rolling median + 2 × (laugh + hype + shock) per second.
  - `clips` = `log1p(views) + 1` over each viewer clip's span.
  - Starting weights are `chat` 1.5 and `clips` 2.0. **They are untuned:** M3.5's eval sets them.
    With no Twitch data both signals are zero, so existing rankings don't change.
  - Markers become context-timeline anchors in M3.2.

## Verified

- Unit tests:
  - both chat formats
  - categories and signals
  - Helix paging, the 429 retry, and 401 → reconnect
  - the device flow
  - Keychain stdin-only writes and the refresh
  - the panel connect flow
  - `stage_twitch`
  - find signals
- A live Keychain round trip (write, read, overwrite, delete) under a throwaway account.
- A live daemon index with a chat file: a laugh burst ranked as `chat=90`. The VOD link with no
  account connected gave a warning, not a failure.

## Not verified

- **Real Twitch.** That needs Nyika's app client ID and account; it's in the human test plan.
