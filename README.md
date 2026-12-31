# auto-pr-social v1.2

Aplikasi lokal untuk mengelola akun & tugas **PR.Social** lewat **Public API v1 resmi** (`api.pr.social/api/v1`), dengan **GUI web modern**, worker multi-mode, auto-registrasi akun, Worker Web (tugas non-Instagram via sesi browser), Alat PR.Social, dan Wallet.

> Core + GUI memakai **Python 3.8+ stdlib saja**. Dependensi tambahan hanya untuk fitur opsional (`playwright`, `rich`).

## Fitur utama

- **GUI modern (`gui`, default)** — server lokal `127.0.0.1` + SPA HTML/CSS/JS tanpa framework. Tema gelap, sidebar desktop & drawer mobile (≤920px), mode ringan hemat resource, toast, modal, tabel responsif, dan pemilih dropdown kustom.
  - **Dashboard** — kontrol worker (pause/resume, mode Batch/Single/Traffic), pusat otomasi (auto scrape, izin live, mulai/hentikan Worker Web, Auto Alat), goal harian, KPI resmi hasil scrape PR.Social, live activity log.
  - **Akun Sosial** — daftar akun API, status/konfirmasi, worker per akun ON/OFF, pilihan mode single, hubungkan akun, perbarui cookie Instagram, import cookie IG, dan daftar akun web PR.Social.
  - **Tugas Saya** — ledger order lokal dengan status jujur: diambil, `on_check`, cair langsung, dilepas, gagal.
  - **Tugas & Layanan** — inventaris layanan PR.Social, reward, stok, filter, sync platform live.
  - **Generate Akun** — auto-registrasi akun PR.Social (email alias/asli/domain/file, IMAP OTP, Turnstile via browser, auto-claim API key) dan akun platform pihak ketiga (Playwright + IMAP, status jujur).
  - **Worker Web (eksperimental)** — tugas non-Instagram (GitHub, X/Twitter, TikTok, Telegram) lewat sesi browser tersimpan; import storage state, katalog read-only, izin live + konfirmasi, auto-run background, auto-check tugas pending. Telegram memakai `localStorage` Web K.
  - **Alat PR.Social (`/tools`)** — ringkasan read-only halaman resmi PR.Social: antrean Jelajah/PR Surf, akun Web Worker Telegram, status aplikasi Android, dan **daftar perangkat terhubung** (model/OS, versi, status, terakhir terlihat, negara, penghasilan). Snapshot di-cache 45 detik, auto-sync tiap ±12 detik saat halaman terbuka (±6 detik saat Auto aktif), dan bisa di-refresh manual.
    - **Auto Alat** (`tools_auto`): membuka halaman resmi PR Surf saat situs berikutnya siap (kunjungan & check tetap manual), auto-resume akun Web Worker `paused` setelah jeda, serta monitor read-only aplikasi/perangkat. Start wajib konfirmasi. Panel **Progres Auto** menampilkan status per bagian (Jelajah/Web Worker/Aplikasi), hitung mundur jadwal berikutnya, error terakhir, dan log aktivitas terbaru (maks 40 tampil, terbaru di atas).
    - Aksi akun Web Worker (pause/resume/disconnect/remove) selalu lewat dialog konfirmasi; password/OTP/sesi Telegram tidak disimpan.
  - **Penarikan / Wallet PR.Social** — saldo total vs bisa ditarik, dana tertahan, gate penarikan, riwayat; pilih metode lewat kartu (min/biaya/status alamat), lalu tambah atau ganti alamat payout langsung dari metode terpilih dengan konfirmasi eksplisit dan kode email. Alamat/email/OTP/kode tidak pernah ditampilkan mentah.
  - **Bantuan & Diagnosa** — panduan, solusi masalah, cek kesiapan setup, dan laporan kesehatan read-only (skor, temuan, perbaikan izin file ke `0600`).
- **TUI legacy (`tui`)** — dashboard terminal full-screen bila `rich` terpasang.
- **Auto-registrasi PR.Social (`register`)** — username unik, password acak, email alias/asli/domain/file, Turnstile 3 strategi (`browser`/`api`/`manual`), verifikasi IMAP, referral, auto-claim API key.
- **Auto-daftar platform (`platform_signup`)** — adapter khusus (Instagram, TikTok, X, GitHub, Reddit, Pinterest, LinkedIn, Facebook, YouTube, Mastodon, Bluesky) + heuristik generik. Status jujur: `terdaftar`, `perlu verifikasi`, `perlu tindakan`, `gagal`, `dibatalkan`.
- **Worker headless (`run`)** — mode `batch`, `single`, `traffic`, atau `all`; strategi `round_robin`, `highest_reward`, `most_orders`; rate limit, backoff, statistik persisten, goal harian, notifikasi Telegram.
- **Executor Instagram asli** — Playwright + sesi login; like/follow diverifikasi di DOM, popup ditutup otomatis, sesi kedaluwarsa menjeda akun & memberi tombol perbaikan di GUI. Import cookie mendukung Playwright, Cookie-Editor/EditThisCookie, header, Netscape, dan exporter multi-akun.

## Batas & aturan yang jujur

- Mode executor `auto` **tidak** melakukan like/follow sungguhan — hanya mencatat & melaporkan order (`on_check`), sehingga belum menghasilkan saldo.
- Akun Instagram wajib **konfirmasi like pertama** sebelum tugas berbayar diproses.
- Tugas API key tampil di `/worker/history`; `/my-tasks` dan `/profile` adalah area profil web yang terpisah.
- Aplikasi **tidak** melewati verifikasi/anti-bot PR.Social atau platform lain. Kunjungan PR Surf, check manusia, tambah akun Telegram, dan pemasangan aplikasi Android tetap manual.
- Data sensitif (token, cookie, password, email/telepon mentah, OTP, worker key, alamat payout lengkap) tidak ditampilkan di UI/log; nilai tampil hanya versi tersamar.
- File sensitif (`config.json`, `state.json`, `external_state.json`, sesi, kredensial) disimpan `0600` dan tidak boleh di-commit.

## Kebutuhan

- Python **3.8+** (stdlib untuk core + GUI).
- Opsional: `playwright` (browser otomasi + jendela Chromium GUI; di desktop Brave yang terpasang dipakai lebih dulu), `rich` (TUI).
- API key `prsa_...` dari https://pr.social/worker/key (tombol **Buat kunci**) atau `claim-key`.
- Android/Termux: gunakan paket Termux `chromium`, `nodejs`, `python-playwright`, bukan wheel PyPI.

## Instalasi cepat

```bash
cd auto-pr-social
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium
cp config.example.json config.json       # isi api_token atau export PR_SOCIAL_API_TOKEN=prsa_...
chmod 600 config.json

python3 -m prsocial health               # cek API
python3 -m prsocial gui                  # buka GUI desktop (default)
# opsi GUI: --web | --no-browser | --host H --port P --mode M
```

Contoh alur CLI:

```bash
python3 -m prsocial register --count 1 --email-mode real --email-base kamu@gmail.com --headed
python3 -m prsocial claim-key --all --headed
python3 -m prsocial ig-login --username akuncontoh        # login IG sekali, simpan sesi 0600
python3 -m prsocial ig-import --username akuncontoh --file cookies.json
python3 -m prsocial bulk-import --file akun.txt --platform tiktok
python3 -m prsocial run --mode all                       # worker headless
python3 -m prsocial stats
```

Format `akun.txt`: baris `platform username`, `@handle`, atau URL profil (platform terdeteksi otomatis); username telanjang memakai `--platform`.

## Termux / Android

Panduan pemula interaktif (berwarna, tombol salin, progres):
- Online: **https://m4sr.github.io/auto-pr-social/**
- Lokal setelah server jalan: `http://127.0.0.1:8765/panduan`
- Teks biasa: [`PANDUAN-TERMUX.txt`](PANDUAN-TERMUX.txt)

```bash
pkg install git python
bash scripts/termux-install.sh           # ikut memasang x11-repo, chromium, nodejs, python-playwright
# opsi ringan: TERMUX_INSTALL_BROWSER=0 bash scripts/termux-install.sh

bash scripts/termux-start.sh             # server 127.0.0.1:8765 + buka browser
# akses jaringan lokal: HOST=0.0.0.0 PORT=8765 bash scripts/termux-start.sh --no-browser
```

- Web UI bisa dipasang ke home screen (PWA shell; `/api/*` selalu live).
- Default bind `127.0.0.1` dan tanpa login — jangan buka `0.0.0.0` di jaringan publik.
- Impor sesi: `bash scripts/termux-import-session.sh /path/session.json` untuk PR.Social, atau menu **Import Cookie IG** / **Import sesi browser** untuk platform lain. Sesi web PR.Social yang kedaluwarsa (banner “Sesi web PR.Social perlu diperbarui” / `NO_SESSION`) bisa diperbarui lewat banner GUI: **Perbarui Sesi PR.Social** (login manual di browser, password tidak disimpan) atau **Import Sesi PR.Social** (storage state Playwright, array cookie, header Cookie, atau Netscape `cookies.txt`).
- `_launch_browser()` otomatis mendeteksi Termux/Chromium; mode headless disarankan. Login tampil butuh termux-x11/VNC.
- Di desktop, browser otomasi/jendela GUI memakai **Brave** bila terpasang (`brave-browser`/`brave`), lalu Chromium/Chrome/Edge sistem, lalu Playwright Chromium bawaan. Override manual dengan `PRSOCIAL_BROWSER=/path/ke/browser` atau `PRSOCIAL_CHROMIUM=...`. Jendela login/login manual tetap memakai profil sementara agar tidak mengganggu Brave yang sedang terbuka.
- Proses background bisa dibunuh Android; `termux-start.sh` mengaktifkan wake-lock dan disarankan menonaktifkan optimasi baterai untuk Termux.

## Perintah CLI

| Perintah | Fungsi |
|---|---|
| `gui` | **Default** — GUI modern + worker (opsi `--web`, `--no-browser`, `--host`, `--port`, `--mode`) |
| `tui` | TUI terminal legacy (butuh `rich`) |
| `run` | Worker headless (`--mode`, `--strategy`, `--once`) |
| `register` | Auto-registrasi PR.Social + verifikasi + ambil API key |
| `claim-key` | Login akun terdaftar & simpan API key ke config |
| `bulk-import` / `add-account` / `unlink-account` | Kelola akun sosial terhubung |
| `accounts` / `services` / `stats` / `tasks` | Lihat akun, layanan, statistik, ledger tugas |
| `confirm` / `limits` | Status konfirmasi & pace limit Instagram |
| `ig-login` / `ig-import` | Login/import cookie Instagram ke sesi `0600` |
| `health` / `test` | Cek API / smoke test |

## Konfigurasi (`config.json`)

Contoh lengkap ada di `config.example.json`. Kunci penting:

```jsonc
{
  "api_token": "prsa_...",              // atau env PR_SOCIAL_API_TOKEN
  "state_file": "state.json",
  "accounts": { "disabled": [] },        // akun worker off
  "batch": { "strategy": "highest_reward", "count": 25, "service_ids": [] },
  "single": { "enabled": true, "accounts": [], "explicit_selection": false },
  "goal": { "daily_usd": 0, "action": "notify" },   // 0 = nonaktif; action: notify|stop
  "executor": {
    "mode": "auto",                      // "instagram" untuk like/follow nyata
    "instagram": { "headless": true, "target_cooldown_seconds": 1800 }
  },
  "registration": {
    "email_mode": "alias",               // alias|real|domain|list
    "email_base": "kamu@gmail.com",
    "email_plus_prefix": "prs",
    "captcha": "browser",                // browser|api|manual
    "verify": "imap",                    // imap|none (Gmail: App Password)
    "claim_api_key": true
  },
  "external": {
    "enabled": true, "mode": "dry_run",
    "allow_live_actions": false,         // true + konfirmasi untuk aksi live
    "state_file": "external_state.json", "session_dir": "sessions"
  },
  "prsocial_scrape": { "enabled": true, "interval_seconds": 60 },
  "tools_auto": {
    "surf_auto_open": true, "surf_poll_seconds": 30, "surf_open_cooldown_seconds": 25,
    "worker_policy": true, "worker_poll_seconds": 120, "worker_resume_after_seconds": 300,
    "app_monitor": true, "app_poll_seconds": 300
  },
  "notify": { "telegram": { "enabled": false, "bot_token": "", "chat_id": "" } }
}
```

Mode worker: `batch` (`/getOrders`+`/report`), `single` (`/getOrder`+`/check`), `traffic` (`/traffic/*`), `all` (ketiganya paralel dengan satu client rate-limited).

## Arsitektur singkat

```
prsocial/
├── api.py / config.py / stats.py / notify.py / accounts.py
├── register.py / accountgen.py / platform_signup.py / platforms.py
├── worker.py / executors.py / instagram_executor.py / cookie_import.py
├── external_worker.py / external_sessions.py / web_tasks.py   # Worker Web
├── prsocial_scrape.py / prsocial_tools.py / tools_auto.py     # scrape + Alat
├── prsocial_wallet.py                                         # Wallet
├── gui.py + web/ (index.html, app.css, app.js, platforms.js)  # GUI
├── tui.py / cli.py
scripts/ (termux-install.sh, termux-start.sh, termux-import-session.sh)
```

## Catatan platform

- Multi-akun dan otomasi harus mengikuti aturan PR.Social; fitur register/bulk-import ditujukan untuk fleet akun yang memang terpisah.
- Like/follow Instagram dibayar setelah verifikasi PR.Social (`on_check`), ditahan 24–48 jam sebelum bisa ditarik.
- Shortcut GUI: `1`–`9` pindah menu (`8` Alat, `9` Penarikan), `/` cari di Bantuan, `Esc` tutup modal/picker.
- Menutup jendela aplikasi atau **Keluar aplikasi** menghentikan worker dan server GUI.
