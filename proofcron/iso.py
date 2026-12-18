"""Strict ISO 8601 subset parsing with position-aware errors."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Optional

from proofcron.digits import parse_ascii_int, require_ascii_digits
from proofcron.errors import ProofCronError, EXIT_DATAERR

# ASCII digits only (\d would accept Unicode decimal digits).
_ISO_RE = re.compile(
    r"^"
    r"(?P<date>"
    r"(?P<y>[0-9]{4})-(?P<m>[0-9]{2})-(?P<d>[0-9]{2})"
    r")"
    r"(?:[T ](?P<time>"
    r"(?P<h>[0-9]{2}):(?P<mi>[0-9]{2})"
    r"(?::(?P<s>[0-9]{2})(?:\.(?P<frac>[0-9]+))?)?"
    r"))?"
    r"(?P<offset>Z|[+-][0-9]{2}:[0-9]{2})?"
    r"$"
)


@dataclass(frozen=True)
class ParsedISO:
    dt: datetime  # aware instant (offset in string) or placeholder UTC for naive wall
    naive_wall: Optional[datetime] = None  # set when ISO has no zone suffix

    @property
    def instant_utc(self) -> datetime:
        return self.dt.astimezone(timezone.utc)

    @property
    def is_naive_wall(self) -> bool:
        return self.naive_wall is not None


def parse_iso(text: str, default_tz=None) -> ParsedISO:
    """Parse ISO 8601; naive wall times use default_tz when provided."""
    from zoneinfo import ZoneInfo

    text = text.strip()
    if not text:
        raise ProofCronError(
            code="E_ISO",
            kind="iso",
            message="empty ISO datetime string",
            location="iso position 0",
            exit_code=EXIT_DATAERR,
        )

    m = _ISO_RE.match(text)
    if not m:
        pos = _first_bad_pos(text)
        raise ProofCronError(
            code="E_ISO",
            kind="iso",
            message=f"invalid ISO 8601 datetime: {text!r}",
            location=f"iso position {pos}",
            exit_code=EXIT_DATAERR,
        )

    y = parse_ascii_int(m.group("y"), code="E_ISO", kind="iso")
    mo = parse_ascii_int(m.group("m"), code="E_ISO", kind="iso")
    d = parse_ascii_int(m.group("d"), code="E_ISO", kind="iso")

    if mo < 1 or mo > 12:
        raise ProofCronError(
            code="E_ISO",
            kind="iso",
            message=f"month out of range: {mo}",
            location="iso position 5",
            expected="01-12",
            actual=str(mo),
            exit_code=EXIT_DATAERR,
        )

    if d < 1 or d > 31:
        raise ProofCronError(
            code="E_ISO",
            kind="iso",
            message=f"day out of range: {d}",
            location="iso position 8",
            exit_code=EXIT_DATAERR,
        )

    try:
        base_date = date(y, mo, d)
    except ValueError as e:
        raise ProofCronError(
            code="E_ISO",
            kind="iso",
            message=str(e),
            location="iso position 0",
            exit_code=EXIT_DATAERR,
        ) from e

    if m.group("time"):
        h = parse_ascii_int(m.group("h"), code="E_ISO", kind="iso")
        mi = parse_ascii_int(m.group("mi"), code="E_ISO", kind="iso")
        s = parse_ascii_int(m.group("s") or "0", code="E_ISO", kind="iso")
        frac = m.group("frac")
        micro = 0
        if frac:
            require_ascii_digits(frac, code="E_ISO", kind="iso")
            micro = int(frac.ljust(6, "0")[:6])
        if h > 23 or mi > 59 or s > 59:
            raise ProofCronError(
                code="E_ISO",
                kind="iso",
                message="time component out of range",
                location="iso position 11",
                exit_code=EXIT_DATAERR,
            )
        tm = time(h, mi, s, micro)
    else:
        tm = time(0, 0, 0)

    naive = datetime.combine(base_date, tm)

    off = m.group("offset")
    if off == "Z" or off:
        if off == "Z":
            aware = naive.replace(tzinfo=timezone.utc)
        else:
            _validate_fixed_offset(off)
            sign = 1 if off[0] == "+" else -1
            oh = parse_ascii_int(off[1:3], code="E_ISO", kind="iso", location="iso offset hours")
            om = parse_ascii_int(off[4:6], code="E_ISO", kind="iso", location="iso offset minutes")
            delta = timedelta(hours=sign * oh, minutes=sign * om)
            tzinfo = timezone(delta)
            aware = naive.replace(tzinfo=tzinfo)
        return ParsedISO(aware)

    if default_tz is not None:
        # Wall intent preserved; callers localize via tzutil (gap/fold aware).
        placeholder = naive.replace(tzinfo=timezone.utc)
        return ParsedISO(placeholder, naive_wall=naive)

    raise ProofCronError(
        code="E_ISO",
        kind="iso",
        message="datetime without offset requires --tz",
        hint="use Z or +00:00, or pass --tz ZONE",
        exit_code=EXIT_DATAERR,
    )


def _validate_fixed_offset(off: str) -> None:
    """Reject offsets outside 00:00..23:59 and total magnitude >= 24h."""
    oh = parse_ascii_int(off[1:3], code="E_ISO", kind="iso", location=f"iso position 17")
    om = parse_ascii_int(off[4:6], code="E_ISO", kind="iso", location=f"iso position 20")
    if oh > 23:
        raise ProofCronError(
            code="E_ISO",
            kind="iso",
            message=f"offset hours out of range: {oh}",
            location="iso position 17",
            expected="00-23",
            actual=str(oh),
            exit_code=EXIT_DATAERR,
        )
    if om > 59:
        raise ProofCronError(
            code="E_ISO",
            kind="iso",
            message=f"offset minutes out of range: {om}",
            location="iso position 20",
            expected="00-59",
            actual=str(om),
            exit_code=EXIT_DATAERR,
        )
    total_min = oh * 60 + om
    if total_min >= 24 * 60:
        raise ProofCronError(
            code="E_ISO",
            kind="iso",
            message=f"offset magnitude must be less than 24 hours, got {off[1:]}",
            location="iso position 17",
            exit_code=EXIT_DATAERR,
        )


def _first_bad_pos(text: str) -> int:
    for i, c in enumerate(text):
        if c not in "0123456789-T:Z+. ":
            return i
    return min(len(text), 10)