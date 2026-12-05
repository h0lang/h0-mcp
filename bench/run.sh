#!/usr/bin/env bash
set -euo pipefail
BENCH_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
exec python3 -I -B "$BENCH_DIR/driver.py" "${1:-./h0-mcp}"
