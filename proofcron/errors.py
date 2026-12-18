"""Exception classes and stderr formatting for ProofCron."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from typing import Optional

# Exit codes (DESIGN §1.6)
EXIT_OK = 0
EXIT_USAGE = 2
EXIT_DATAERR = 64
EXIT_NO_MATCH = 65
EXIT_CONFLICT = 66
EXIT_INTERNAL = 70


@dataclass
class ProofCronError(Exception):
    """Structured error for CLI and library use."""

    code: str  # E_PARSE, E_RANGE, E_TZ, E_ISO, E_LIMIT, E_DST, E_USAGE, E_CONFLICT, E_INTERNAL
    kind: str
    message: str
    location: str = ""
    expected: str = ""
    actual: str = ""
    hint: str = ""
    exit_code: int = EXIT_DATAERR

    def format_stderr(self) -> str:
        parts = [f"proofcron: ERROR [{self.code}] {self.kind}: {self.message}"]
        if self.location:
            parts[0] += f" (at {self.location})"
        lines = [parts[0]]
        if self.expected:
            lines.append(f"  expected: {self.expected}")
        if self.actual:
            lines.append(f"  actual: {self.actual}")
        if self.hint:
            lines.append(f"  hint: {self.hint}")
        return "\n".join(lines)


def usage_error(message: str, hint: str = "") -> ProofCronError:
    return ProofCronError(
        code="E_USAGE",
        kind="usage",
        message=message,
        hint=hint,
        exit_code=EXIT_USAGE,
    )


def write_error_and_exit(err: ProofCronError) -> None:
    sys.stderr.write(err.format_stderr() + "\n")
    raise SystemExit(err.exit_code)


def write_error_stderr(err: ProofCronError) -> None:
    sys.stderr.write(err.format_stderr() + "\n")