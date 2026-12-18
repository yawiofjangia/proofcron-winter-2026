#!/usr/bin/env sh
set -e
cd "$(dirname "$0")/.."
echo "=== validate ==="
python3 -m proofcron validate "0 30 9 * * MON-FRI"
echo "=== next (UTC) ==="
python3 -m proofcron next "0 * * * *" --from 2026-01-01T10:30:00Z --tz UTC
echo "=== next with proof (JSON) ==="
python3 -m proofcron --format json next "0 9 * * *" \
  --from 2026-01-01T00:00:00Z --tz America/New_York --proof
echo "=== verify-proof (pipe) ==="
python3 -m proofcron --format json next "0 9 * * *" \
  --from 2026-01-01T00:00:00Z --tz UTC --proof | python3 -m proofcron verify-proof -
echo "=== explain DST gap ==="
python3 -m proofcron explain "30 2 8 3 *" --tz America/New_York \
  --at "2020-03-08T02:30:00"
echo "=== match ==="
python3 -m proofcron match "0 0 1 1 *" --at 2026-01-01T00:00:00Z --tz UTC