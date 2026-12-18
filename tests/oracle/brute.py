"""Independent brute-force next-fire scanner (must NOT import proofcron.search)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from proofcron.parse import parse_expression
from proofcron.schedule import match_instant


def brute_next(
    expr: str,
    anchor: datetime,
    tz: ZoneInfo,
    nth: int = 1,
    limit: timedelta | None = None,
    ambiguous: str = "earlier",
) -> datetime | None:
    """Step minute-by-minute (or second-by-second for 6-field) until nth match."""
    if limit is None:
        limit = timedelta(days=90)
    if anchor.tzinfo is None:
        anchor = anchor.replace(tzinfo=timezone.utc)

    cron = parse_expression(expr)
    if cron.has_seconds:
        step = timedelta(seconds=1)
        t = (anchor + timedelta(seconds=1)).replace(microsecond=0)
    else:
        step = timedelta(minutes=1)
        # Align to minute grid so match_instant round-trip succeeds
        t = anchor.replace(second=0, microsecond=0) + timedelta(minutes=1)
    end = anchor + limit
    count = 0

    while t <= end:
        if match_instant(cron, t, tz, ambiguous=ambiguous):
            count += 1
            if count >= nth:
                return t
        t += step

    return None