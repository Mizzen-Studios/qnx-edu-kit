#!/bin/sh
set -eu
cd "$(dirname "$0")"
case "${1-}" in
  ""|--host-only) ;;
  *) echo "usage: verify.sh [--host-only]" >&2; exit 64 ;;
esac
if command -v make >/dev/null 2>&1; then
  make host-check
else
  python3 tools/host_check.py
fi
case "${1-}" in
  "") exec python3 scripts/live_verify.py ;;
  --host-only) echo "SKIP: live QNX checks (explicit host-only); no target acceptance claimed." ;;
esac
