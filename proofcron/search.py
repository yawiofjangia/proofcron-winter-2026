"""Next-fire search with field-jumping (odometer), not minute brute force."""

from __future__ import annotations

import calendar
from datetime import datetime, timedelta, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from proofcron.bounds import guard_wall_year, safe_add_timedelta
from proofcron.errors import ProofCronError, EXIT_NO_MATCH
from proofcron.fields import match_day, valid_calendar_day
from proofcron.parse import ParsedCron, parse_expression
from proofcron.schedule import _match_wall
from proofcron.tzutil import AmbiguousPolicy, wall_to_instant

MAX_ITERATIONS = 2_000_000


def next_fire(
    expr: str | ParsedCron,
    anchor: datetime,
    tz: ZoneInfo,
    nth: int = 1,
    limit: timedelta | None = None,
    ambiguous: AmbiguousPolicy = "earlier",
) -> datetime:
    if limit is None:
        limit = timedelta(days=365 * 8)
    if nth < 1:
        from proofcron.errors import EXIT_CONFLICT
        raise ProofCronError(
            code="E_CONFLICT",
            kind="conflict",
            message=f"--nth must be >= 1, got {nth}",
            exit_code=EXIT_CONFLICT,
        )
    if ambiguous == "both":
        from proofcron.errors import EXIT_CONFLICT
        raise ProofCronError(
            code="E_CONFLICT",
            kind="conflict",
            message="--dst-ambiguous both is not allowed for next",
            exit_code=EXIT_CONFLICT,
        )

    cron = parse_expression(expr) if isinstance(expr, str) else expr
    if anchor.tzinfo is None:
        anchor = anchor.replace(tzinfo=timezone.utc)

    end_instant = safe_add_timedelta(anchor, limit)

    found = 0
    iterations = 0

    # Seed wall strictly after anchor
    wall_start = anchor.astimezone(tz)
    y, mo, d = wall_start.year, wall_start.month, wall_start.day
    h, mi, s = wall_start.hour, wall_start.minute, wall_start.second
  # Bump by 1 second minimum
    try:
        s += 1
        if s >= 60:
            s = 0
            mi += 1
            if mi >= 60:
                mi = 0
                h += 1
                if h >= 24:
                    h = 0
                    d += 1
                    maxd = calendar.monthrange(y, mo)[1]
                    if d > maxd:
                        d = 1
                        mo += 1
                        if mo > 12:
                            mo = 1
                            y += 1
        guard_wall_year(y)
    except (OverflowError, ProofCronError):
        raise ProofCronError(
            code="E_LIMIT",
            kind="no_match",
            message="no matching fire time within representable datetime range",
            hint="anchor is near datetime limits; narrow --limit or adjust anchor",
            exit_code=EXIT_NO_MATCH,
        )

    while iterations < MAX_ITERATIONS:
        iterations += 1

        # Align to next valid field combination via odometer
        y, mo, d, h, mi, s, advanced_past = _sync_to_cron(
            cron, y, mo, d, h, mi, s
        )
        if advanced_past:
            break

        if not valid_calendar_day(y, mo, d):
            y, mo, d, h, mi, s = _next_day(y, mo, d, 0, 0, 0)
            continue

        try:
            guard_wall_year(y)
            loc = wall_to_instant(y, mo, d, h, mi, s, tz, ambiguous=ambiguous)
        except (OverflowError, ValueError):
            break
        except ProofCronError as e:
            if e.code == "E_LIMIT":
                break
            raise
        if loc.instant is None:
            # DST gap: skip until UTC round-trip localizes (whole hour jump).
            y, mo, d, h, mi, s = _skip_gap_hour(y, mo, d, h, mi, s, cron)
            continue

        if loc.instant <= anchor:
            y, mo, d, h, mi, s = _bump_resolution(cron, y, mo, d, h, mi, s)
            continue

        if loc.instant > end_instant:
            break

        wall = datetime(y, mo, d, h, mi, s)
        # Fire only if localized wall equals candidate (no PEP495 shift).
        wall_back = loc.instant.astimezone(tz).replace(tzinfo=None)
        if wall_back == wall and _match_wall(cron, wall):
            found += 1
            if found >= nth:
                return loc.instant

        y, mo, d, h, mi, s = _bump_resolution(cron, y, mo, d, h, mi, s)

    raise ProofCronError(
        code="E_LIMIT",
        kind="no_match",
        message=f"no matching fire time within search limit ({_fmt_limit(limit)})",
        hint="expression may be sparse or unsatisfiable in range; try adjusting --limit",
        exit_code=EXIT_NO_MATCH,
    )


def _fmt_limit(limit: timedelta) -> str:
    days = limit.days
    if days % 365 == 0:
        return f"{days // 365}y"
    return f"{days}d"


def _next_in_set(current: int, allowed: frozenset[int]) -> tuple[int, bool]:
    """Next value > current in set; if none, return (min, True) for rollover."""
    greater = [v for v in allowed if v > current]
    if greater:
        return min(greater), False
    return min(allowed), True


def _sync_to_cron(
    cron: ParsedCron,
    y: int,
    mo: int,
    d: int,
    h: int,
    mi: int,
    s: int,
) -> tuple[int, int, int, int, int, int, bool]:
    """Advance (y,mo,d,h,mi,s) until calendar+fields could match or past max years."""
    guard = 0
    while guard < 50000:
        guard += 1
        if mo not in cron.month:
            mo, roll = _next_in_set(mo, cron.month)
            if roll:
                y += 1
                if y > 9999:
                    return y, mo, d, h, mi, s, True
            d, h, mi, s = 1, min(cron.hour), min(cron.minute), min(cron.second)
            continue

        if not valid_calendar_day(y, mo, d):
            d = 1
            mo, roll = _next_in_set(mo, cron.month)
            if roll:
                y += 1
            continue

        dt = datetime(y, mo, d, h, mi, s)
        if not match_day(cron, dt).day_ok:
            y, mo, d, h, mi, s = _next_day(y, mo, d, 0, 0, 0)
            continue

        if h not in cron.hour:
            h, roll = _next_in_set(h, cron.hour)
            if roll:
                y, mo, d, h, mi, s = _next_day(y, mo, d, 0, 0, 0)
                h = min(cron.hour)
            mi, s = min(cron.minute), min(cron.second)
            continue

        if mi not in cron.minute:
            mi, roll = _next_in_set(mi, cron.minute)
            if roll:
                h, roll2 = _next_in_set(h, cron.hour)
                if roll2:
                    y, mo, d, h, mi, s = _next_day(y, mo, d, 0, 0, 0)
                    h = min(cron.hour)
                else:
                    mi, s = min(cron.minute), min(cron.second)
                    continue
            s = min(cron.second)
            continue

        if s not in cron.second:
            s, roll = _next_in_set(s, cron.second)
            if roll:
                mi, roll2 = _next_in_set(mi, cron.minute)
                if roll2:
                    h, roll3 = _next_in_set(h, cron.hour)
                    if roll3:
                        y, mo, d, h, mi, s = _next_day(y, mo, d, 0, 0, 0)
                        h, mi, s = min(cron.hour), min(cron.minute), min(cron.second)
                        continue
                else:
                    s = min(cron.second)
                    continue
            continue

        return y, mo, d, h, mi, s, False

    return y, mo, d, h, mi, s, True


def _next_day(y: int, mo: int, d: int, h: int, mi: int, s: int):
    d += 1
    maxd = calendar.monthrange(y, mo)[1]
    if d > maxd:
        d = 1
        mo += 1
        if mo > 12:
            mo = 1
            y += 1
    guard_wall_year(y)
    return y, mo, d, h, mi, s


def _skip_gap_hour(
    y: int,
    mo: int,
    d: int,
    h: int,
    mi: int,
    s: int,
    cron: ParsedCron,
) -> tuple[int, int, int, int, int, int]:
    """Advance past a nonexistent local hour during DST spring gap."""
    h += 1
    if h < 24:
        mi = min(cron.minute)
        s = min(cron.second)
        return y, mo, d, h, mi, s
    h = 0
    return _next_day(y, mo, d, h, mi, s)


def _bump_resolution(
    cron: ParsedCron, y: int, mo: int, d: int, h: int, mi: int, s: int
):
    if cron.has_seconds:
        s += 1
        if s < 60:
            return y, mo, d, h, mi, s
        s = 0
    mi += 1
    if mi < 60:
        return y, mo, d, h, mi, s
    mi = 0
    h += 1
    if h < 24:
        return y, mo, d, h, mi, s
    h = 0
    return _next_day(y, mo, d, h, mi, s)