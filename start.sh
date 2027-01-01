#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
if command -v python3 >/dev/null 2>&1; then
  python3 backend/server.py --open
elif command -v python >/dev/null 2>&1; then
  python backend/server.py --open
else
  echo "Python 3 not found. Please install Python 3 first."
  exit 1
fi
