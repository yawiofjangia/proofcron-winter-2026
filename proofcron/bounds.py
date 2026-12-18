"""Representable datetime range guards (years 1–9999)."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from proofcron.errors import EXIT_NO_MATCH, ProofCronError

REPRESENTABLE_MIN = datetime(1, 1, 1, tzinfo=timezone.utc)
REPRESENTABLE_MAX = datetime(9999, 12, 31, 23, 59, 59, tzinfo=timezone.utc)


def utc_instant(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def is_representable_utc(dt: datetime) -> bool:
    u = utc_instant(dt)
    return REPRESENTABLE_MIN <= u <= REPRESENTABLE_MAX


def safe_add_timedelta(anchor: datetime, delta: timedelta) -> datetime:
    """Add delta to anchor; raise E_LIMIT (65) on overflow past representable range."""
    try:
        end = anchor + delta
    except OverflowError as e:
        raise _limit_overflow() from e
    if not is_representable_utc(end):
        raise _limit_overflow()
    return end


def guard_wall_year(year: int) -> None:
    if year > 9999 or year < 1:
        raise _limit_overflow()


def _limit_overflow() -> ProofCronError:
    return ProofCronError(
        code="E_LIMIT",
        kind="no_match",
        message="datetime outside representable range (years 1–9999)",
        hint="narrow anchor, limit, or expression window",
        exit_code=EXIT_NO_MATCH,
    )