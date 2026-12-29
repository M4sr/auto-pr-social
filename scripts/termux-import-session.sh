#!/usr/bin/env bash
# Salin file sesi Playwright PR.Social (storage state) ke sessions/ dengan aman.
# Pemakaian: bash scripts/termux-import-session.sh /path/ke/session.json [nama.json]
set -euo pipefail

if [ $# -lt 1 ] || [ $# -gt 2 ]; then
  echo "Pemakaian: bash scripts/termux-import-session.sh <session.json> [nama.json]" >&2
  exit 2
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SRC="$1"
DEST_NAME="${2:-prsocial-android.json}"
case "$DEST_NAME" in
  */*|*..*|"") echo "Nama tujuan tidak valid: $DEST_NAME" >&2; exit 2 ;;
esac

PYTHON_BIN="${PYTHON:-}"
if [ -z "$PYTHON_BIN" ]; then
  if command -v python >/dev/null 2>&1; then PYTHON_BIN="python"; else PYTHON_BIN="python3"; fi
fi

SESSION_DIR="${PRSOCIAL_SESSION_DIR:-$ROOT/sessions}"
export PYTHON_BIN SRC DEST_NAME SESSION_DIR

"$PYTHON_BIN" - <<'PY'
import json
import os
import shutil
import sys
import tempfile

src = os.environ["SRC"]
name = os.environ["DEST_NAME"]
sdir = os.environ["SESSION_DIR"]

try:
    with open(src, "r", encoding="utf-8") as fh:
        data = json.load(fh)
except Exception as exc:
    raise SystemExit("Gagal membaca JSON sesi: %s" % type(exc).__name__)

if not isinstance(data, dict) or not isinstance(data.get("cookies"), list):
    raise SystemExit("File bukan storage state Playwright yang valid (field 'cookies' tidak ada).")

has_token = False
for cookie in data.get("cookies") or []:
    if not isinstance(cookie, dict):
        continue
    domain = str(cookie.get("domain") or "")
    if domain.endswith("pr.social") and str(cookie.get("name") or "") == "token":
        has_token = True
        break
if not has_token:
    raise SystemExit("Cookie token PR.Social tidak ditemukan di file sesi ini.")

os.makedirs(sdir, mode=0o700, exist_ok=True)
try:
    os.chmod(sdir, 0o700)
except OSError:
    pass
dest = os.path.join(sdir, name)
fd, tmp = tempfile.mkstemp(prefix=".import-session-", suffix=".json", dir=sdir)
try:
    os.fchmod(fd, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        json.dump(data, fh)
    os.replace(tmp, dest)
    os.chmod(dest, 0o600)
finally:
    try:
        if os.path.exists(tmp):
            os.unlink(tmp)
    except OSError:
        pass
print("Sesi PR.Social diimpor ke %s (chmod 600, %d cookie, isi tidak ditampilkan)." % (
    dest, len(data.get("cookies") or [])))
PY
