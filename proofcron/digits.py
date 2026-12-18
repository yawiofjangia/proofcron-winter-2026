"""ASCII-decimal parsing helpers (reject Unicode digit classes)."""

from __future__ import annotations

from proofcron.errors import EXIT_DATAERR, ProofCronError


def require_ascii_digits(s: str, *, code: str = "E_PARSE", kind: str = "parse") -> None:
    """Raise if s is non-empty and contains a non-ASCII digit character."""
    for i, c in enumerate(s):
        if c < "0" or c > "9":
            raise ProofCronError(
                code=code,
                kind=kind,
                message=f"non-ASCII digit in {s!r}",
                location=f"char {i}",
                expected="ASCII digits 0-9 only",
                actual=repr(c),
                exit_code=EXIT_DATAERR,
            )


def parse_ascii_int(
    s: str,
    *,
    code: str = "E_PARSE",
    kind: str = "parse",
    location: str = "",
) -> int:
    if not s:
        raise ProofCronError(
            code=code,
            kind=kind,
            message="empty numeric token",
            location=location,
            exit_code=EXIT_DATAERR,
        )
    require_ascii_digits(s, code=code, kind=kind)
    return int(s)