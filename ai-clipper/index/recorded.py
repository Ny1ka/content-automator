"""When a video was recorded. No AI, and nothing is opened: its name and its file date."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from pathlib import Path

DAY_STARTS = 6  # a stream at 2 am belongs to the evening before
EVENING = 17


@dataclass(frozen=True)
class Recording:
    path: str
    start: datetime
    end: datetime
    by: str = "file"  # how the time is known: its "name", its "file" date, or a "guess" (only the day is)


STAMP = re.compile(r"(20\d\d)[-_. ]?([01]\d)[-_. ]?([0-3]\d)(?:[ _T-]+([0-2]\d)[-_:.]([0-5]\d)(?:[-_:.]([0-5]\d))?)?")


def recording(path: str, modified: float, duration_s: float | None = None) -> Recording:
    """When a video was recorded: from its name (OBS writes "2026-12-20 21-04-11"), else its file date, which
    is when the recording ended."""
    length = timedelta(seconds=duration_s or 0.0)
    m = STAMP.search(Path(path).stem)
    if m:
        try:
            y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
            if m.group(4):
                start = datetime(y, mo, d, int(m.group(4)), int(m.group(5)), int(m.group(6) or 0))
                return Recording(path, start, start + length, by="name")
            # a date with no time: the evening of that day, or the file's own time when that agrees
            end = datetime.fromtimestamp(modified)
            if stream_day(end - length) == datetime(y, mo, d).date():
                return Recording(path, end - length, end)
            start = datetime(y, mo, d, EVENING)
            return Recording(path, start, start + length, by="guess")
        except ValueError:
            pass
    end = datetime.fromtimestamp(modified)
    return Recording(path, end - length, end)


def stream_day(t: datetime) -> date:
    return (t - timedelta(hours=DAY_STARTS)).date()


SAME_LENGTH = 0.01  # a file this close in length to the stream on Twitch, with no time in its name, was downloaded
OVERLAP_S = 300.0


def behind(rec: Recording, length_s: float, stream_start: float, stream_s: float) -> float:
    """How far into this recording a stream on Twitch started, in seconds: add it to a time in the stream to get the
    time in the recording. Negative when the recording began later. 0 when the two can't be lined up."""
    same = abs(length_s - stream_s) <= max(5.0, SAME_LENGTH * stream_s)
    if rec.by == "guess" or rec.by == "file" and same:
        return 0.0
    start = rec.start.timestamp()
    both = min(start + length_s, stream_start + stream_s) - max(start, stream_start)
    return round(stream_start - start, 2) if both >= OVERLAP_S else 0.0
