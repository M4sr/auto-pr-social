#!/usr/bin/env bash
# Jalankan Web UI auto-pr-social di Termux.
# Pemakaian: bash scripts/termux-start.sh [opsi gui lain]
# Contoh: HOST=0.0.0.0 PORT=8765 bash scripts/termux-start.sh --no-browser
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PYTHON_BIN="${PYTHON:-}"
if [ -z "$PYTHON_BIN" ]; then
  if command -v python >/dev/null 2>&1; then
    PYTHON_BIN="python"
  elif command -v python3 >/dev/null 2>&1; then
    PYTHON_BIN="python3"
  else
    echo "Python tidak ditemukan. Jalankan dulu: bash scripts/termux-install.sh" >&2
    exit 1
  fi
fi

# Jangan biarkan CLI berpindah ke .venv Linux yang tidak kompatibel dengan Termux.
export PRSOCIAL_NO_REEXEC="${PRSOCIAL_NO_REEXEC:-1}"

# Pakai Node + Chromium bawaan Termux, bukan binary glibc bawaan Playwright.
if [ -n "${PREFIX:-}" ] && [ -x "$PREFIX/bin/node" ]; then
  export PLAYWRIGHT_NODEJS_PATH="${PLAYWRIGHT_NODEJS_PATH:-$PREFIX/bin/node}"
fi
export PLAYWRIGHT_BROWSERS_PATH="${PLAYWRIGHT_BROWSERS_PATH:-0}"

WAKE_LOCK="${TERMUX_WAKE_LOCK:-1}"
if [ "$WAKE_LOCK" != "0" ] && command -v termux-wake-lock >/dev/null 2>&1; then
  if termux-wake-lock >/dev/null 2>&1; then
    trap 'termux-wake-unlock >/dev/null 2>&1 || true' EXIT
    echo "Wake lock Termux aktif (set TERMUX_WAKE_LOCK=0 untuk mematikan)."
  fi
fi

HOST="${HOST:-127.0.0.1}"
PORT="${PORT:-8765}"
"$PYTHON_BIN" -m prsocial gui --host "$HOST" --port "$PORT" "$@"
