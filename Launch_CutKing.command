#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")"

if ! command -v ffmpeg >/dev/null 2>&1; then
  echo "[CutKing] Warning: ffmpeg was not found on PATH."
  echo "[CutKing] On macOS, install it with Homebrew: brew install ffmpeg"
fi

if [ -x ".venv/bin/python" ]; then
  exec ".venv/bin/python" "cutking.pyw" "$@"
fi

if command -v python3 >/dev/null 2>&1; then
  echo "[CutKing] Warning: .venv was not found. Falling back to system python3."
  echo "[CutKing] To set up the local virtual environment, run:"
  echo "  python3 -m venv .venv"
  echo "  .venv/bin/pip install -r requirements.txt"
  exec python3 "cutking.pyw" "$@"
fi

echo "[CutKing] Error: python3 was not found on PATH."
echo "[CutKing] Install Python 3.11+ and ffmpeg (e.g. brew install python ffmpeg), then run:"
echo "  python3 -m venv .venv"
echo "  .venv/bin/pip install -r requirements.txt"
exit 1
