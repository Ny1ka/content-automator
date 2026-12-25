"""Twitch ingest (M3.1, ADR 0016): chat replay files, viewer clips and stream markers.

Network use is opt-in: Helix calls happen only after the user connects their own Twitch account
(device-code OAuth with their own app's client id). Chat replay has no official API, so it comes
from a chat export file (TwitchDownloader JSON, or JSONL).
"""
