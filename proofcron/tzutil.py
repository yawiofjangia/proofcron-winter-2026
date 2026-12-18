"""Timezone loading, DST gap/fold, wall-clock round-trip validation."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from enum import Enum
from typing import Literal, Optional, Union
from zoneinfo import ZoneInfo

from proofcron.digits import parse_ascii_int
from proofcron.errors import ProofCronError, EXIT_DATAERR

AmbiguousPolicy = Literal["earlier", "later", "both"]


class DstKind(Enum):
    STANDARD = "standard"
    DAYLIGHT = "daylight"
    GAP = "nonexistent_local_time"
    FOLD = "ambiguous_local_time"


@dataclass
class LocalizeResult:
    instant: Optional[datetime]  # UTC-aware
    kind: DstKind
    ambiguous: bool
    fold: int
    both_instants: Optional[tuple[datetime, datetime]] = None


def load_timezone(name: str) -> ZoneInfo:
    if "+" in name or name.upper().startswith("UTC") and name != "UTC":
        if name != "Etc/UTC" and ("+" in name or "-" in name[3:]):
            pass
    # Reject fixed-offset strings like UTC+5
    if _looks_like_fixed_offset(name):
        raise ProofCronError(
            code="E_TZ",
            kind="tz",
            message=f"fixed-offset timezone {name!r} is not supported",
            hint="use IANA names such as Etc/GMT-5 or America/New_York",
            exit_code=EXIT_DATAERR,
        )
    try:
        return ZoneInfo(name)
    except Exception as e:
        raise ProofCronError(
            code="E_TZ",
            kind="tz",
            message=f"unknown or invalid IANA timezone {name!r}",
            actual=str(e),
            exit_code=EXIT_DATAERR,
        ) from e


def _looks_like_fixed_offset(name: str) -> bool:
    import re
    if re.match(r"^UTC[+-]\d", name, re.I):
        return True
    if re.match(r"^GMT[+-]\d", name, re.I) and "/" not in name:
        return True
    return False


def _strict_wall_roundtrip(naive: datetime, aware: datetime) -> bool:
    """True if UTC-normalized instant maps back to the same civil wall time."""
    utc = aware.astimezone(timezone.utc)
    back = utc.astimezone(aware.tzinfo).replace(tzinfo=None)
    return back == naive


def wall_to_instant(
    year: int,
    month: int,
    day: int,
    hour: int,
    minute: int,
    second: int,
    tz: ZoneInfo,
    ambiguous: AmbiguousPolicy = "earlier",
    microsecond: int = 0,
) -> LocalizeResult:
    """Convert wall time to UTC instant; gap yields nonexistent."""
    naive = datetime(year, month, day, hour, minute, second, microsecond)

    candidates: list[tuple[datetime, int]] = []
    for fold in (0, 1):
        try:
            aware = naive.replace(tzinfo=tz, fold=fold)
            if _strict_wall_roundtrip(naive, aware):
                candidates.append((aware.astimezone(timezone.utc), fold))
        except Exception:
            continue

    if not candidates:
        return LocalizeResult(
            instant=None,
            kind=DstKind.GAP,
            ambiguous=False,
            fold=0,
        )

    if len(candidates) == 1:
        inst, fold = candidates[0]
        return LocalizeResult(
            instant=inst,
            kind=DstKind.STANDARD,
            ambiguous=False,
            fold=fold,
        )

    off0 = candidates[0][0].astimezone(tz).utcoffset()
    off1 = candidates[1][0].astimezone(tz).utcoffset()
    if off0 == off1:
        inst, fold = candidates[0]
        return LocalizeResult(
            instant=inst,
            kind=DstKind.STANDARD,
            ambiguous=False,
            fold=fold,
        )

    c0, c1 = candidates[0][0], candidates[1][0]
    if ambiguous == "both":
        return LocalizeResult(
            instant=c0,
            kind=DstKind.FOLD,
            ambiguous=True,
            fold=0,
            both_instants=(c0, c1),
        )
    if ambiguous == "later":
        inst, fold = candidates[1]
    else:
        inst, fold = candidates[0]
    return LocalizeResult(
        instant=inst,
        kind=DstKind.FOLD,
        ambiguous=True,
        fold=fold,
    )


def localize_naive_wall(
    naive: datetime,
    tz: ZoneInfo,
    ambiguous: AmbiguousPolicy = "earlier",
    *,
    reject_gap: bool = False,
) -> LocalizeResult:
    """Localize a naive ISO wall time in tz; optional loud gap rejection."""
    loc = wall_to_instant(
        naive.year,
        naive.month,
        naive.day,
        naive.hour,
        naive.minute,
        naive.second,
        tz,
        ambiguous=ambiguous,
        microsecond=naive.microsecond,
    )
    if reject_gap and loc.kind == DstKind.GAP:
        raise ProofCronError(
            code="E_DST",
            kind="dst",
            message=(
                f"local wall time {naive.isoformat()} does not exist in "
                f"{getattr(tz, 'key', tz)!r} (DST gap)"
            ),
            location="iso wall time",
            hint="use an existing local time or an explicit UTC offset",
            exit_code=EXIT_DATAERR,
        )
    return loc


def instant_to_wall(instant: datetime, tz: ZoneInfo) -> datetime:
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=timezone.utc)
    return instant.astimezone(tz)


def parse_limit_duration(s: str) -> timedelta:
    """Parse --limit: 4y, 8y, 730d etc.; max 8 years."""
    s = s.strip().lower()
    if not s:
        raise ProofCronError(
            code="E_LIMIT",
            kind="limit",
            message="empty limit duration",
            exit_code=EXIT_DATAERR,
        )
    unit = s[-1]
    try:
        n = parse_ascii_int(s[:-1], code="E_LIMIT", kind="limit")
    except ProofCronError:
        raise ProofCronError(
            code="E_LIMIT",
            kind="limit",
            message=f"invalid limit syntax {s!r}",
            hint="use forms like 4y, 8y, 730d",
            exit_code=EXIT_DATAERR,
        )

    max_years = 8
    if n < 1:
        raise ProofCronError(
            code="E_LIMIT",
            kind="limit",
            message=f"limit must be positive, got {s!r}",
            exit_code=EXIT_DATAERR,
        )
    if unit == "y":
        if n > max_years:
            raise ProofCronError(
                code="E_LIMIT",
                kind="limit",
                message=f"year limit must be 1-{max_years}",
                actual=str(n),
                exit_code=EXIT_DATAERR,
            )
        return timedelta(days=365 * n)
    if unit == "d":
        max_days = 365 * max_years
        if n > max_days:
            raise ProofCronError(
                code="E_LIMIT",
                kind="limit",
                message=f"day limit must be 1-{max_days}",
                exit_code=EXIT_DATAERR,
            )
        return timedelta(days=n)
    raise ProofCronError(
        code="E_LIMIT",
        kind="limit",
        message=f"unknown limit unit {unit!r}",
        hint="use y or d",
        exit_code=EXIT_DATAERR,
    )


def format_utc_offset(offset: timedelta | None) -> str:
    """Format a UTC offset as +HH:MM / -HH:MM (never timedelta's '-1 day, ...')."""
    if offset is None:
        return "+00:00"
    total_minutes = int(offset.total_seconds() // 60)
    sign = "+" if total_minutes >= 0 else "-"
    total_minutes = abs(total_minutes)
    return f"{sign}{total_minutes // 60:02d}:{total_minutes % 60:02d}"


def dst_info_for_instant(instant: datetime, tz: ZoneInfo) -> dict:
    wall = instant.astimezone(tz)
    fold = wall.fold
    offset = wall.utcoffset()
    dst_off = wall.dst()
    kind = "daylight" if dst_off and dst_off > timedelta(0) else "standard"
    return {
        "kind": kind,
        "ambiguous": False,
        "fold": fold,
        "offset": format_utc_offset(offset),
    }