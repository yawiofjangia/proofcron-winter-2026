"""Schedule matching against aware UTC instants."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal, Optional, Union
from zoneinfo import ZoneInfo

from proofcron.fields import match_day, match_time_fields
from proofcron.parse import ParsedCron, parse_expression
from proofcron.tzutil import AmbiguousPolicy, wall_to_instant

CronInput = Union[str, ParsedCron]


def _get_cron(expr: CronInput) -> ParsedCron:
    if isinstance(expr, str):
        return parse_expression(expr)
    return expr


def match_instant(
    expr: CronInput,
    instant: datetime,
    tz: ZoneInfo,
    ambiguous: AmbiguousPolicy = "earlier",
) -> bool:
    """True if instant matches cron in tz (wall-clock semantics + DST)."""
    cron = _get_cron(expr)
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=timezone.utc)

    wall = instant.astimezone(tz).replace(tzinfo=None)
    if not _match_wall(cron, wall):
        return False

    loc = wall_to_instant(
        wall.year,
        wall.month,
        wall.day,
        wall.hour,
        wall.minute,
        wall.second,
        tz,
        ambiguous=ambiguous,
    )
    if loc.instant is None:
        return False

    target = instant.astimezone(timezone.utc)
    if ambiguous == "both" and loc.both_instants:
        return any(
            i.astimezone(timezone.utc) == target for i in loc.both_instants
        )

    return loc.instant.astimezone(timezone.utc) == target


def _match_at_instant(cron: ParsedCron, instant: datetime, tz: ZoneInfo) -> bool:
    wall = instant.astimezone(tz).replace(tzinfo=None)
    return _match_wall(cron, wall)


def _match_wall(cron: ParsedCron, wall) -> bool:
    tm = match_time_fields(cron, wall)
    if not all(tm.values()):
        return False
    return match_day(cron, wall).day_ok


def match_wall_for_policy(
    cron: ParsedCron,
    year: int,
    month: int,
    day: int,
    hour: int,
    minute: int,
    second: int,
    tz: ZoneInfo,
    ambiguous: AmbiguousPolicy,
) -> tuple[bool, Optional[datetime]]:
    loc = wall_to_instant(
        year, month, day, hour, minute, second, tz, ambiguous=ambiguous
    )
    if loc.instant is None:
        return False, None
    if ambiguous == "both" and loc.both_instants:
        for inst in loc.both_instants:
            if _match_wall(
                cron, inst.astimezone(tz).replace(tzinfo=None)
            ):
                return True, inst
        return False, loc.instant
    wall = datetime(year, month, day, hour, minute, second)
    if not _match_wall(cron, wall):
        return False, loc.instant
    return True, loc.instant