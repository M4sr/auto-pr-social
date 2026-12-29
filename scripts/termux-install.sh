#!/usr/bin/env bash
# Siapkan Termux untuk menjalankan Web UI + worker auto-pr-social.
# Jalankan: bash scripts/termux-install.sh
# Lewati pemasangan browser (lebih ringan): TERMUX_INSTALL_BROWSER=0 bash scripts/termux-install.sh
set -euo pipefail

if ! command -v pkg >/dev/null 2>&1 || [ "${PREFIX:-}" = "" ] || [[ "${PREFIX:-}" != *com.termux* ]]; then
  echo "Script ini untuk Termux Android (jalankan di dalam aplikasi Termux)." >&2
  exit 1
fi

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

echo "==> Memasang Python + Termux API (opsional untuk buka URL/wake-lock)…"
pkg update -y
pkg install -y python termux-api

PYTHON_BIN="${PYTHON:-python}"
if ! command -v "$PYTHON_BIN" >/dev/null 2>&1; then
  echo "Python tidak ditemukan setelah instalasi." >&2
  exit 1
fi
"$PYTHON_BIN" - <<'PY'
import sys
print("Python:", sys.version.split()[0])
if sys.version_info < (3, 8):
    raise SystemExit("Butuh Python 3.8+")
PY

echo "==> Memasang rich (opsional, untuk TUI legacy)…"
"$PYTHON_BIN" -m pip install --quiet --disable-pip-version-check rich || \
  echo "Peringatan: rich gagal dipasang; GUI tetap jalan tanpa rich."

if [ "${TERMUX_INSTALL_BROWSER:-1}" != "0" ]; then
  echo "==> Memasang Chromium + Node.js + Playwright Termux (untuk aksi Instagram & Worker Web live)…"
  if pkg install -y x11-repo; then
    # x11-repo baru menambahkan repo; indeks paket harus di-refresh dulu sebelum
    # chromium/python-playwright bisa ditemukan.
    pkg update -y || true
    if ! pkg install -y chromium nodejs python-playwright; then
      echo "Peringatan: paket browser belum lengkap. Coba manual:"
      echo "  pkg update -y && pkg install -y x11-repo && pkg update -y && pkg install -y chromium nodejs python-playwright"
    fi
  else
    echo "Peringatan: x11-repo gagal dipasang; browser otomatis dilewati."
  fi
else
  echo "Melewati pemasangan Chromium/Playwright (TERMUX_INSTALL_BROWSER=0)."
fi

browser_ready=0
if "$PYTHON_BIN" -c "import playwright.sync_api" >/dev/null 2>&1; then
  if command -v chromium-browser >/dev/null 2>&1 || command -v chromium >/dev/null 2>&1; then
    echo "Browser otomatis ditemukan: Playwright Termux + Chromium. Menguji mode headless…"
    if PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}" "$PYTHON_BIN" - <<'PY'
import sys
try:
    from playwright.sync_api import sync_playwright
    from prsocial.platform_signup import _launch_browser
    with sync_playwright() as p:
        browser = _launch_browser(p, headless=True, log=None)
        try:
            page = browser.new_page()
            page.goto("about:blank", timeout=15000)
        finally:
            browser.close()
except Exception as exc:
    print("Detail: %s" % str(exc)[:500], file=sys.stderr)
    raise SystemExit(1)
PY
    then
      browser_ready=1
      echo "Uji browser headless: OK."
    else
      echo "Peringatan: Chromium/Playwright terpasang tetapi uji headless gagal (lihat Detail di atas)."
      echo "           Coba pasang ulang: pkg update -y && pkg install -y chromium nodejs python-playwright"
    fi
  else
    echo "Catatan: Playwright ada tetapi Chromium belum ditemukan. Jalankan:"
    echo "  pkg update -y && pkg install -y x11-repo && pkg update -y && pkg install -y chromium nodejs python-playwright"
  fi
else
  echo "Catatan: Playwright Termux belum terpasang; aksi Instagram & Worker Web live belum aktif."
  echo "         Pasang dengan: pkg update -y && pkg install -y x11-repo && pkg update -y && pkg install -y chromium nodejs python-playwright"
fi
if [ "$browser_ready" != "1" ] && [ "${TERMUX_INSTALL_BROWSER:-1}" != "0" ]; then
  echo "Catatan: browser otomatis (headless) belum siap; GUI & import sesi tetap bisa dipakai."
fi

if [ -d "$ROOT/.venv" ]; then
  echo "Catatan: folder .venv dari Linux tidak dipakai di Termux; gunakan Python Termux."
fi
if [ ! -f "$ROOT/config.json" ]; then
  echo "Catatan: config.json belum ada — salin dari PC/backup ke $ROOT/config.json (chmod 600)."
fi

cat <<EOF

Selesai. Langkah berikutnya:
  1. Salin config.json, state.json (opsional), dan sessions/*.json dari PC bila perlu.
     PR.Social: bash scripts/termux-import-session.sh /path/ke/session.json
     Instagram / Worker Web: buka GUI → Import Cookie IG / Import sesi browser.
  2. Jalankan server:
       bash scripts/termux-start.sh
  3. Buka URL yang tercetak di Chrome Android, lalu menu ⋮ → Add to Home screen.
  4. Tombol "Perbarui Cookie" membuka jendela browser tampil, jadi butuh layar X
     (Termux:X11/VNC). Tanpa itu, gunakan "Import Cookie IG" di halaman Akun Sosial.
     Aksi otomatis/headless & import sesi tetap jalan tanpa layar tambahan.
EOF
