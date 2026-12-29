"""Configuration loading for auto-pr-social.

Defaults live here; a `config.json` file overrides them (deep merge) and the
environment variables PR_SOCIAL_API_TOKEN / PRSOCIAL_API_TOKEN override the
token only — handy for keeping the key out of the file.
"""

import copy
import json
import os

DEFAULTS = {
    # --- connection ---
    "api_token": "",                              # prsa_... key from the Developer area
    "base_url": "https://api.pr.social/api/v1",
    "requests_per_minute": 55,                    # stay under the 60/min per-key limit
    "timeout_seconds": 30,
    "log_level": "INFO",
    # optional X-PR-Program header (only needed for programs sold on Market)
    "program": {"code": "", "version": ""},

    # --- top level ---
    "mode": "all",                                # batch | single | traffic | all
    "state_file": "state.json",                   # persistent stats (all-time + per day)

    # --- akun: sakelar on/off worker (dikelola dari GUI → Akun Sosial) ---
    "accounts": {
        "disabled": [],                           # username dinonaktifkan: tidak dipakai batch/single
    },

    # --- batch mode: /getOrders + /report ---
    "batch": {
        "enabled": True,
        "count": 25,                              # orders per /getOrders call (max 200)
        "poll_interval_seconds": 30,              # pause between cycles
        "service_ids": [],                        # empty = every service with open orders
        "exclude_platforms": [],                  # e.g. ["facebook"]
        "strategy": "round_robin",                # round_robin | highest_reward | most_orders
    },

    # --- single mode: /getOrder + /check ---
    "single": {
        "enabled": True,
        "accounts": [],                           # akun terpilih untuk mode single
        "explicit_selection": False,              # false + accounts kosong = semua akun linked aktif
        "service_ids": [],
        "poll_interval_seconds": 20,
    },

    # --- traffic mode: /traffic/* ---
    "traffic": {
        "enabled": True,
        "service_ids": [],                        # empty = every traffic service
        "max_orders_per_cycle": 5,
        "max_visits_per_order": 100,
        "dwell_extra_seconds": 0,                 # extra seconds on top of the service's dwell time
        "poll_interval_seconds": 60,
    },

    # --- executor: how the actual action gets performed ---
    "executor": {
        "mode": "auto",                           # auto | manual | instagram
        "auto_ack_delay_seconds": 3.0,
        "instagram": {
            "session_dir": "",                     # kosong = ikut registration.session_dir (sessions)
            "headless": True,                     # browser executor tanpa jendela
            "action_timeout_seconds": 25,
            "post_action_delay_seconds": 1.5,
            "user_agent": "",                     # opsional, override UA browser
        },
    },

    # --- daily earnings goal ---
    "goal": {
        "daily_usd": 0.0,                         # 0 = no goal; e.g. 2.0
        "action": "notify",                       # notify | stop (stop worker at goal)
    },

    # --- auto-registration of PR.SOCIAL accounts ---
    "registration": {
        "count": 5,
        "site_url": "https://pr.social",
        "username_prefix": "user",
        "password_length": 16,
        "email_mode": "alias",                    # alias(plus) | real | domain | list
        "email_base": "",                         # e.g. you@gmail.com (alias/real mode)
        "email_plus_prefix": "prs",               # alias -> you+prs001@gmail.com
        "email_domain": "",                       # e.g. catchall.example.com (domain mode)
        "email_list_file": "emails.txt",          # (list mode)
        "referral_code": "",                      # your code — 10% commission on referred tasks
        "captcha": "browser",                     # browser | api | manual
        "cf_token": "",                           # Turnstile token for captcha=api
        "fingerprint": "",                        # optional device fingerprint (captcha=api)
        "browser_headless": True,
        "browser_timeout_seconds": 120,            # wait for captcha + API reply
        "verify": "none",                         # none | imap
        "imap": {"host": "", "port": 993, "user": "", "password": ""},
        "imap_timeout": 180,
        # after a verified registration: sign in, grab the Worker API key and
        # save it to the account record + config.json ("api_token")
        "claim_api_key": True,
        "claim_request_support": False,           # true = auto-send API-key support ticket
        "claim_unverified": True,                 # try even before email is verified (login may refuse)
        "claim_overwrite_config": False,          # true = replace an existing api_token
        "claim_support_message": "",
        "session_dir": "sessions",                # Playwright sessions (cookies, 0600)
        "delay_seconds": 5,
        "output": "registered_accounts.json",
        "platform_output": "generated_platform_accounts.json",  # credential bundles (0600)
    },

    # --- notifications (Telegram bot) ---
    "notify": {
        "telegram": {"enabled": False, "bot_token": "", "chat_id": ""},
        "on_start": True,
        "on_settle_above": 0.0,                   # notify per settlement >= this reward (0 = off)
    },

    # --- GUI dashboard ---
    "gui": {"feed_lines": 200},

    # --- scrape resmi PR.Social (read-only, lewat sesi web tersimpan) ---
    "prsocial_scrape": {
        "enabled": True,
        "interval_seconds": 60,                   # auto-refresh data resmi di background
        "timeout_seconds": 40,
    },

    # --- Worker Web / tugas eksternal non-IG (eksperimental, terpisah dari API key) ---
    "external": {
        "enabled": True,                          # izinkan jalur Worker Web lewat sesi PR.Social
        "mode": "dry_run",                        # dry_run | manual; live efektif jika allow_live_actions=true
        "state_file": "external_state.json",      # ledger terpisah (0600), tidak dicampur state.json
        "session_dir": "sessions",                # sesi browser platform: web_<platform>.json (0600)
        "platforms": ["github", "twitter", "tiktok", "telegram"],
        "max_tasks_per_platform": 0,              # 0 = semua tugas (tanpa batas); angka > 0 opsional
        "min_reward": 0.0,
        "timeout_seconds": 20,
        "allow_live_actions": False,              # pengaman — aktifkan dengan konfirmasi sebelum aksi nyata
        "live_max_tasks_per_run": 0,              # 0 = semua tugas (tanpa batas); angka > 0 opsional
        "live_delay_seconds": 6.0,                # jeda antar tugas (mengikuti cooldown web 5s)
        "live_verify_attempts": 4,                # percobaan api-check per tugas
        "live_verify_max_wait_seconds": 60,       # total tunggu cek ulang per tugas
        "live_action_timeout_seconds": 60,        # batas navigasi/verifikasi DOM per aksi (X hidrasi lambat)
        "live_headless": True,                    # browser aksi berjalan headless
        "live_retry_minutes": 30,                 # tugas gagal/dilewati tidak diulang sebelum jeda ini
        "auto_interval_seconds": 30,              # jeda antar siklus auto eksekusi (saat idle/antar run)
        "auto_error_backoff_seconds": 90,         # jeda auto saat error sementara (offline/auth/server)
        "auto_confirm_pending": True,             # auto konfirmasi tugas pending via api-check (tanpa batalkan)
        "tasks_auto_refresh_seconds": 60,         # auto reload katalog read-only untuk platform terhubung
        "session_login_timeout_seconds": 300,     # batas waktu login manual jendela browser
    },

    # --- Alat PR.Social (/tools): otonomi read-safe + aksi akun terkonfirmasi ---
    "tools_auto": {
        "surf_auto_open": True,                # buka halaman resmi PR Surf saat situs berikutnya siap
        "surf_poll_seconds": 30,               # jeda cek antrean Jelajah
        "surf_open_cooldown_seconds": 25,      # jeda minimal antar buka situs (anti-spam tab)
        "worker_policy": True,                 # kebijakan akun Web Worker otomatis (resume)
        "worker_poll_seconds": 120,            # jeda cek akun Web Worker
        "worker_resume_after_seconds": 300,    # tunggu sebelum auto-resume akun yang paused
        "app_monitor": True,                   # pantau status aplikasi Android / PR Surf app
        "app_poll_seconds": 300,               # jeda cek aplikasi
    },

    # --- TUI dashboard ---
    "tui": {"refresh_per_second": 4, "feed_lines": 12},
}


def _deep_merge(base, override):
    """Recursively merge `override` into `base` (dicts merge, lists/scalars replace)."""
    for key, value in override.items():
        if key in base and isinstance(base[key], dict) and isinstance(value, dict):
            _deep_merge(base[key], value)
        else:
            base[key] = value


class Config:
    """Dot-access configuration with sane defaults."""

    def __init__(self, data):
        self.data = data

    @classmethod
    def load(cls, path=None):
        data = copy.deepcopy(DEFAULTS)
        if path and os.path.exists(path):
            with open(path, encoding="utf-8") as fh:
                _deep_merge(data, json.load(fh))
        token = os.environ.get("PR_SOCIAL_API_TOKEN") or os.environ.get("PRSOCIAL_API_TOKEN")
        if token:
            data["api_token"] = token.strip()
        inst = cls(data)
        inst.path = path
        return inst

    def get(self, dotted, default=None):
        """cfg.get('batch.count') -> nested lookup with fallback."""
        cur = self.data
        for part in dotted.split("."):
            if isinstance(cur, dict) and part in cur:
                cur = cur[part]
            else:
                return default
        return cur

    def section(self, name):
        value = self.data.get(name, {})
        return value if isinstance(value, dict) else {}

    def __getitem__(self, key):
        return self.data[key]

    def __contains__(self, key):
        return key in self.data
