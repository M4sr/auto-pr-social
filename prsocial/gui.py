"""Modern local GUI for auto-pr-social.

The GUI is a small single-page web application (HTML/CSS/JS shipped in
``prsocial/web/``) served by the Python standard library on 127.0.0.1.  By
default it opens in a dedicated Chromium app window (when Playwright's Chromium
is available); otherwise it opens in the default browser.

The backend wraps the same ``Worker``/``PrSocialClient`` used by the TUI, so
earnings, live logs, accounts, services and account generation all share one
state.  No third-party server framework is required.
"""

import collections
import copy
import glob
import json
import logging
import math
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

from . import __version__
from .accounts import KNOWN_PLATFORMS, detect_platform, normalize_token
from .accountgen import generate_batch as generate_platform_batch
from .accountgen import load_records as load_platform_records
from .accountgen import save_records as save_platform_records
from .keyflow import update_config_token
from .register import normalize_email_mode, sanitize_plus_tag
from .platforms import (
    PLATFORMS,
    catalog as platform_catalog,
    normalize_platform,
    platform_info,
    signup_url as platform_signup_url,
)
from .platform_signup import (
    STATUS_CANCELLED,
    STATUS_FAILED,
    STATUS_GENERATED,
    STATUS_LABELS,
    STATUS_QUEUED,
    STATUS_REGISTERED,
    STATUS_RUNNING,
    adapter_info as platform_signup_adapter,
    browser_candidates as automatable_browsers,
    browser_runtime_info,
    is_termux,
    playwright_available,
    run_batch as run_platform_signup,
    termux_browser_hint,
    termux_browser_install_command,
)
from .worker import STRATEGIES, Worker
from .external_worker import ExternalError, ExternalWorker
from . import prsocial_session as pss
from .web_tasks import _sanitize_error, fetch_external_socials
from .prsocial_tools import (
    ToolsActionError,
    fetch_tools_snapshot,
    perform_account_action,
)
from .tools_auto import ToolsAutoController
from .prsocial_wallet import (
    WalletActionError,
    cancel_address as wallet_cancel_address,
    confirm_address as wallet_confirm_address,
    fetch_wallet_snapshot,
    perform_withdraw as wallet_perform_withdraw,
    save_address as wallet_save_address,
)

WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
STATIC_FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/static/app.css": ("app.css", "text/css; charset=utf-8"),
    "/static/app.js": ("app.js", "application/javascript; charset=utf-8"),
    "/static/platforms.js": ("platforms.js", "application/javascript; charset=utf-8"),
    "/panduan": ("panduan-termux.html", "text/html; charset=utf-8"),
    "/panduan-termux": ("panduan-termux.html", "text/html; charset=utf-8"),
    "/manifest.webmanifest": ("manifest.webmanifest", "application/manifest+json; charset=utf-8"),
    "/sw.js": ("sw.js", "application/javascript; charset=utf-8"),
    "/static/icon-192.png": ("icon-192.png", "image/png"),
    "/static/icon-512.png": ("icon-512.png", "image/png"),
    "/static/icon-maskable-512.png": ("icon-maskable-512.png", "image/png"),
}


def _mask(token):
    token = str(token or "")
    if not token:
        return ""
    return token[:9] + "…" + token[-4:] if len(token) > 14 else token


class FeedHandler(logging.Handler):
    """Collect log records in a bounded deque for the GUI activity feed."""

    def __init__(self, maxlen=200):
        super().__init__()
        self.lines = collections.deque(maxlen=maxlen)
        self._lines_lock = threading.Lock()

    def emit(self, record):
        try:
            stamp = datetime.fromtimestamp(record.created).strftime("%H:%M:%S")
            line = "%s %-7s %s" % (stamp, record.levelname, record.getMessage())
            with self._lines_lock:
                self.lines.append(line)
        except Exception:  # noqa: BLE001
            self.handleError(record)

    def snapshot(self):
        with self._lines_lock:
            return list(self.lines)


class GuiError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.message = message
        self.status = status


def _parse_usernames(raw, default_platform):
    """Parse textarea/list input into {platform: [usernames]}."""
    if isinstance(raw, (list, tuple)):
        parts = [str(x) for x in raw]
    else:
        parts = []
        for chunk in str(raw or "").replace("\r", "\n").split("\n"):
            parts.extend(chunk.replace(";", ",").split(","))
    tokens = []
    for part in parts:
        tokens.extend(part.split())
    groups = {}
    for tok in tokens:
        detected = detect_platform(tok) or default_platform
        name = normalize_token(tok)
        if not name:
            continue
        if not detected:
            continue
        groups.setdefault(detected, []).append(name)
    return groups


class GuiBackend:
    """Thread-safe state + actions behind the local GUI HTTP server."""

    def __init__(self, worker, feed, mode="all", client=None):
        self.worker = worker
        self.feed = feed
        self.mode = mode
        self.cfg = worker.cfg
        self.client = client or worker.client
        self.external = ExternalWorker(self.cfg)
        self.shutdown_event = threading.Event()
        self.worker_thread = None

        self._state_lock = threading.RLock()
        self._accounts_fetch_lock = threading.Lock()
        self._ig_refresh_lock = threading.Lock()
        self._ig_refresh_cancel = threading.Event()
        self._ig_refresh = {
            "running": False, "username": "", "message": "", "ok": None,
            "error": "", "cancelled": False, "started_at": 0.0,
            "finished_at": 0.0, "session_file": "", "linked": None,
        }
        self._prsocial_refresh_lock = threading.Lock()
        self._prsocial_refresh_cancel = threading.Event()
        self._prsocial_refresh = {
            "running": False, "mode": "", "message": "", "ok": None,
            "error": "", "cancelled": False, "started_at": 0.0,
            "finished_at": 0.0, "session_file": "", "cookie_count": 0,
        }
        self._accounts = []
        self._accounts_loaded = False
        self._accounts_loading = False
        self._accounts_error = None
        self._accounts_updated_at = 0.0

        self._services_error = None
        self._services_loading = False

        self._platforms_lock = threading.RLock()
        self._platforms_fetch_lock = threading.Lock()
        self._platforms_live = []
        self._platforms_fetched_at = 0.0
        self._platforms_error = None
        self._platforms_source = "catalog"
        self._platforms_loading = False

        self._pgen_lock = threading.RLock()
        self._pgen_records = None
        self._pgen_run = None
        self._pgen_stop = None
        self._pgen_seq = 0

        self._gen_lock = threading.RLock()
        self._gen_state = None
        self._gen_records = []
        self._history_records = []
        self._health_badge_cache = None

        # data resmi hasil scrape PR.Social (read-only, cache di memori)
        self._official_lock = threading.RLock()
        self._official_running = False
        self._official_loading = False
        self._official_data = None
        self._official_error = ""
        self._official_fetched_at = 0.0
        self._official_started_at = 0.0
        self._official_last_log = ""
        self._official_thread = None
        self._official_wake = threading.Event()

        # Alat PR.Social /tools (snapshot read-only + aksi Web Worker terkonfirmasi)
        self._tools_lock = threading.RLock()
        self._tools_fetch_lock = threading.Lock()
        self._tools_data = None
        self._tools_fetched_at = 0.0
        # otonomi Alat: buka PR Surf otomatis, kebijakan akun Web Worker,
        # dan monitor aplikasi (semua aksi akun lewat konfirmasi yang sama)
        self.tools_auto = ToolsAutoController(
            self.cfg, emit=self.emit, on_snapshot=self._tools_cache_from_auto)

        # Wallet PR.Social: snapshot read-only + penarikan/alamat terkonfirmasi
        self._wallet_lock = threading.RLock()
        self._wallet_fetch_lock = threading.Lock()
        self._wallet_data = None
        self._wallet_fetched_at = 0.0

    # ------------------------------------------------------------------ #
    # scrape data resmi PR.Social (read-only, cache + refresh background)
    # ------------------------------------------------------------------ #

    def _official_interval(self):
        try:
            value = float(self.cfg.get("prsocial_scrape.interval_seconds", 60) or 60)
        except (TypeError, ValueError):
            value = 60.0
        return max(20.0, value)

    def official_payload(self):
        """Snapshot aman untuk UI — hanya angka ringkasan, tanpa token/cookie."""
        interval = self._official_interval()
        with self._official_lock:
            data = dict(self._official_data) if isinstance(self._official_data, dict) else None
            meta = {
                "enabled": bool(self.cfg.get("prsocial_scrape.enabled", True)),
                "available": bool(data and data.get("ok")),
                "ok": bool(data and data.get("ok")),
                "loading": bool(self._official_loading),
                "running": bool(self._official_running),
                "fetched_at": float(self._official_fetched_at or 0),
                "started_at": float(self._official_started_at or 0),
                "error": str(self._official_error or ""),
                "interval_seconds": interval,
                "source": "scrape-prsocial",
            }
            stale = bool(data and self._official_fetched_at
                         and (time.time() - self._official_fetched_at) > interval * 2.5)
            meta["stale"] = stale
            if data:
                out = dict(data)
                out.update(meta)
                return out
            out = {
                "source": "scrape-prsocial",
                "source_label": "Scrape Worker PR.Social",
                "today": {},
                "under_review": None,
                "balance": None,
                "frozen": None,
                "hold": {"total": 0.0, "days": []},
                "withdrawable_now": None,
                "next_withdrawable": None,
                "total_earned": None,
                "total_tasks": None,
                "accounts": {},
            }
            out.update(meta)
            return out

    def _do_refresh_official(self):
        from .prsocial_scrape import scrape_official

        try:
            result = scrape_official(self.cfg, timeout_s=float(
                self.cfg.get("prsocial_scrape.timeout_seconds", 40) or 40))
        except Exception as exc:  # noqa: BLE001
            result = {
                "ok": False,
                "source": "scrape-prsocial",
                "error": str(exc)[:240],
                "fetched_at": time.time(),
            }
        with self._official_lock:
            if result.get("ok"):
                self._official_data = result
                self._official_fetched_at = float(result.get("fetched_at") or time.time())
                self._official_error = ""
                hold = result.get("hold") or {}
                looks = (
                    "hari ini $%.4f (%s tugas) · on_check %s · saldo $%.4f · ditahan $%.4f · "
                    "bisa ditarik $%.4f" % (
                        float((result.get("today") or {}).get("earned") or 0),
                        (result.get("today") or {}).get("tasks", 0),
                        (str((result.get("under_review") or {}).get("tasks")) + " tugas"
                         if isinstance(result.get("under_review"), dict)
                         else "—"),
                        float(result.get("balance") or 0),
                        float(result.get("frozen") or hold.get("total") or 0),
                        float(result.get("withdrawable_now") or 0),
                    )
                )
                source = str(result.get("source_label") or "scrape PR.Social")
                if looks != self._official_last_log:
                    self._official_last_log = looks
                    self.emit(logging.INFO, "%s: %s" % (source, looks))
            else:
                err = str(result.get("error") or "gagal scrape PR.Social")[:300]
                changed = err != self._official_error
                self._official_error = err
                if changed and self._official_data is None:
                    self.emit(logging.WARNING, "scrape PR.Social belum berhasil: %s" % err)
            self._official_loading = False
            self._official_running = False
        return self.official_payload()

    def refresh_official(self, force=False, blocking=False, manual=False):
        """Jalankan scrape resmi di background (default) atau tunggu hasilnya.

        ``manual=True`` dipakai tombol Refresh scrape: tetap boleh jalan saat
        auto scrape dimatikan. Loop background memakai ``manual=False`` sehingga
        menghormati saklar ``prsocial_scrape.enabled``.
        """
        if not manual and not bool(self.cfg.get("prsocial_scrape.enabled", True)):
            return self.official_payload()
        interval = self._official_interval()
        with self._official_lock:
            if not force and self._official_data and self._official_fetched_at:
                if (time.time() - self._official_fetched_at) < interval:
                    return self.official_payload()
            if self._official_running:
                return self.official_payload()
            self._official_running = True
            self._official_loading = True
            self._official_started_at = time.time()
        if blocking:
            return self._do_refresh_official()
        threading.Thread(target=self._do_refresh_official, daemon=True,
                         name="gui-official-scrape").start()
        return self.official_payload()

    def start_official_loop(self):
        """Thread daemon scrape resmi: jalan saat auto aktif, menunggu saat off.

        Loop selalu hidup agar saklar Auto scrape bisa menyalakan kembali tanpa
        restart aplikasi. Saat ``prsocial_scrape.enabled`` false, tidak ada
        scrape otomatis yang dijalankan; thread hanya menunggu event.
        """
        if self._official_thread is not None and self._official_thread.is_alive():
            return

        def _enabled():
            return bool(self.cfg.get("prsocial_scrape.enabled", True))

        def _wait(seconds):
            """Tidur interruptible: wake event, toggle off, atau shutdown."""
            deadline = time.monotonic() + max(0.0, float(seconds or 0.0))
            while not self.shutdown_event.is_set():
                if not _enabled():
                    return False
                left = deadline - time.monotonic()
                if left <= 0:
                    return True
                if self._official_wake.wait(min(left, 0.5)):
                    self._official_wake.clear()
                    return _enabled()
            return False

        def loop():
            while not self.shutdown_event.is_set():
                if not _enabled():
                    self._official_wake.wait(0.5)
                    self._official_wake.clear()
                    continue
                try:
                    self.refresh_official(force=True, blocking=True, manual=False)
                except Exception as exc:  # noqa: BLE001
                    self.emit(logging.WARNING, "scrape PR.Social error: %s" % str(exc)[:160])
                if not _wait(self._official_interval()):
                    continue

        self._official_thread = threading.Thread(target=loop, daemon=True,
                                                  name="gui-official-loop")
        self._official_thread.start()

    def set_official_auto(self, payload):
        """Saklar Auto scrape PR.Social on/off (persisted ke config.json 0600)."""
        payload = payload if isinstance(payload, dict) else {}
        raw = payload.get("enabled")
        if isinstance(raw, str):
            enabled = raw.strip().lower() not in ("0", "false", "off", "no", "")
        else:
            enabled = bool(raw)
        self._set_config_flag("prsocial_scrape", "enabled", enabled)
        if enabled:
            self.start_official_loop()
            self.refresh_official(force=True, blocking=False, manual=False)
            self._official_wake.set()
            self.emit(logging.INFO, "auto scrape PR.Social diaktifkan lewat GUI "
                      "(tersimpan di config.json)")
        else:
            self._official_wake.set()
            self.emit(logging.INFO, "auto scrape PR.Social dinonaktifkan lewat GUI — "
                      "Refresh scrape manual tetap tersedia (tersimpan di config.json)")
        return {
            "ok": True,
            "enabled": enabled,
            "message": ("Auto scrape PR.Social ON — scrape berkala aktif."
                        if enabled else
                        "Auto scrape PR.Social OFF — scrape berkala berhenti; refresh manual tetap bisa."),
            "official": self.official_payload(),
        }

    # ------------------------------------------------------------------ #
    # Worker Web / tugas eksternal non-IG (eksperimental, terpisah)
    # ------------------------------------------------------------------ #

    def external_summary(self):
        try:
            return self.external.summary()
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False, "experimental": True, "unofficial": True,
                "read_only": True, "live_actions": False,
                "error": str(exc)[:200], "loaded": False,
            }

    def external_snapshot(self):
        try:
            return self.external.full_snapshot()
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False, "experimental": True, "unofficial": True,
                "read_only": True, "live_actions": False,
                "loaded": False, "tasks": [], "plans": [],
                "counts": {"total": 0, "by_platform": {}, "by_action": {}},
                "error": str(exc)[:200],
            }

    def refresh_external(self):
        try:
            return self.external.refresh(force=True)
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False, "experimental": True, "unofficial": True,
                "read_only": True, "live_actions": False,
                "loaded": False, "tasks": [], "plans": [],
                "counts": {"total": 0, "by_platform": {}, "by_action": {}},
                "error": ("Gagal memuat katalog web: %s" % str(exc))[:220],
            }

    def plan_external(self, payload):
        try:
            return self.external.plan(payload or {})
        except ExternalError as exc:
            raise GuiError(str(exc), 400)
        except Exception as exc:  # noqa: BLE001
            raise GuiError(("Gagal menyusun rencana dry-run: %s" % str(exc))[:220], 500)

    def external_preview(self, payload):
        try:
            preview = self.external.preview(payload or {})
            return {"ok": True, "preview": preview}
        except ExternalError as exc:
            raise GuiError(str(exc), 400)
        except Exception as exc:  # noqa: BLE001
            raise GuiError(("Preview gagal: %s" % str(exc))[:220], 500)

    def external_run(self, payload):
        try:
            live = self.external.start_run(payload or {})
        except ExternalError as exc:
            raise GuiError(str(exc), 400)
        except Exception as exc:  # noqa: BLE001
            raise GuiError(("Gagal memulai run live: %s" % str(exc))[:220], 500)
        self.emit(logging.INFO, "Worker Web: run live dimulai (run %s)" % live.get("run_id", "?"))
        return {"ok": True, "live": live}

    def external_stop(self, payload):
        try:
            live = self.external.stop_run()
        except Exception as exc:  # noqa: BLE001
            raise GuiError(("Gagal menghentikan run live: %s" % str(exc))[:220], 500)
        return {"ok": True, "live": live}

    def external_auto_start(self, payload):
        try:
            auto = self.external.start_auto(payload or {})
        except ExternalError as exc:
            raise GuiError(str(exc), 400)
        except Exception as exc:  # noqa: BLE001
            raise GuiError(("Gagal memulai auto eksekusi: %s" % str(exc))[:220], 500)
        self.emit(logging.INFO, "Worker Web: auto eksekusi dimulai (job %s, interval %.0fs)" %
                  (auto.get("job_id", "?"), float(auto.get("interval_seconds") or 0)))
        return {"ok": True, "auto": auto,
                "message": "Auto eksekusi aktif — konfirmasi tercatat, hentikan kapan saja."}

    def external_auto_stop(self, payload):
        try:
            auto = self.external.stop_auto()
        except Exception as exc:  # noqa: BLE001
            raise GuiError(("Gagal menghentikan auto eksekusi: %s" % str(exc))[:220], 500)
        if auto.get("stopping") or auto.get("running"):
            self.emit(logging.INFO, "Worker Web: permintaan berhenti auto eksekusi dikirim")
        return {"ok": True, "auto": auto}

    def external_set_live(self, payload):
        payload = payload if isinstance(payload, dict) else {}
        want = payload.get("enabled")
        enabled = want is True or str(want).lower() in ("true", "1", "on", "yes")
        if enabled:
            confirm = payload.get("confirm")
            if not (confirm is True or str(confirm).lower() in ("true", "1", "yes")):
                raise GuiError("Konfirmasi diperlukan untuk mengaktifkan aksi live.", 400)
        updates = {"allow_live_actions": bool(enabled),
                   "mode": "live" if enabled else "dry_run"}
        try:
            self._write_config_section("external", updates)
        except GuiError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise GuiError(("Gagal menyimpan izin live: %s" % str(exc))[:220], 500)
        self.emit(logging.INFO, "Worker Web: izin aksi live %s" % (
            "diaktifkan (konfirmasi pengguna)" if enabled else "dikunci kembali"))
        auto_stopped = False
        if not enabled:
            try:
                with_auto = self.external.auto_state()
                if with_auto.get("running") or with_auto.get("stopping"):
                    auto_stopped = True
                self.external.stop_auto("izin live dikunci")
                self.external.stop_pending_watch()
            except Exception:  # noqa: BLE001
                pass
        return {
            "ok": True,
            "enabled": bool(enabled),
            "message": ("Izin aksi live diaktifkan — tetap butuh konfirmasi tiap run."
                        if enabled else "Aksi live dikunci kembali (dry-run/manual)."),
            "external": self.external_summary(),
            "auto_stopped": auto_stopped,
        }

    def external_session_connect(self, payload):
        try:
            state = self.external.start_session_connect(payload or {})
        except ExternalError as exc:
            raise GuiError(str(exc), 400)
        except Exception as exc:  # noqa: BLE001
            raise GuiError(("Gagal memulai login browser: %s" % str(exc))[:220], 500)
        self.emit(logging.INFO, "Worker Web: login sesi %s dimulai" %
                  str(state.get("platform") or "?"))
        return {"ok": True, "session_connect": state}

    def external_session_cancel(self, payload):
        try:
            state = self.external.cancel_session_connect()
        except Exception as exc:  # noqa: BLE001
            raise GuiError(("Gagal membatalkan login: %s" % str(exc))[:220], 500)
        return {"ok": True, "session_connect": state}

    def external_session_clear(self, payload):
        try:
            result = self.external.clear_session(payload or {})
        except ExternalError as exc:
            raise GuiError(str(exc), 400)
        except Exception as exc:  # noqa: BLE001
            raise GuiError(("Gagal memutus sesi browser: %s" % str(exc))[:220], 500)
        self.emit(logging.INFO, "Worker Web: sesi browser %s dihapus" %
                  str(result.get("platform") or "?"))
        return result

    def external_session_import(self, payload):
        """Import cookies/session from a normal logged-in browser (0600)."""
        from .external_sessions import PLATFORM_SPECS, import_session

        payload = payload if isinstance(payload, dict) else {}
        platform = str(payload.get("platform") or "").strip().lower()
        if platform not in PLATFORM_SPECS:
            raise GuiError("Platform sesi tidak dikenal.", 400)
        raw = payload.get("raw")
        if raw is None:
            raw = payload.get("cookies")
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            raise GuiError("Tempel JSON sesi/cookie atau pilih file ekspor dulu.", 400)
        try:
            job = self.external.session_connect_state()
            if job.get("running") and job.get("platform") == platform:
                raise GuiError("Proses login browser untuk platform ini masih berjalan — "
                               "batalkan dulu sebelum import.", 400)
            result = import_session(self.cfg, platform, raw)
        except GuiError:
            raise
        except ValueError as exc:
            raise GuiError(str(exc)[:240], 400)
        except Exception as exc:  # noqa: BLE001
            raise GuiError(("Gagal mengimpor sesi: %s" % str(exc)[:200]), 500)
        label = PLATFORM_SPECS[platform]["label"]
        cookie_count = int(result.get("cookie_count") or 0)
        origin_count = int(result.get("origin_count") or 0)
        self.emit(logging.INFO,
                  "Worker Web: sesi %s diimpor dari browser (%d cookie, %d origin, 0600)" %
                  (platform, cookie_count, origin_count))
        if cookie_count:
            message = "Sesi %s diimpor (%d cookie, 0600)." % (label, cookie_count)
        else:
            message = "Sesi %s diimpor (0600)." % label
        return {
            "ok": True,
            "platform": platform,
            "cookie_count": cookie_count,
            "origin_count": origin_count,
            "message": message,
            "session": result.get("session"),
            "sessions": self.external.sessions_snapshot(),
        }

    def external_socials(self):
        """Read-only list of accounts linked to the PR.Social web profile."""
        try:
            return fetch_external_socials(
                self.cfg, timeout=self.external.timeout_seconds())
        except Exception as exc:  # noqa: BLE001
            return {
                "ok": False,
                "source": "prsocial-web-socials",
                "source_label": "Akun web PR.Social (read-only)",
                "experimental": True,
                "unofficial": True,
                "read_only": True,
                "live_actions": False,
                "fetched_at": round(time.time(), 3),
                "fetched_iso": "",
                "session_found": False,
                "socials": {
                    "total_accounts": 0, "approved_accounts": 0,
                    "linked_platforms": [], "supported": {}, "accounts": [],
                },
                "error": _sanitize_error("Gagal memuat akun web: %s" % exc),
            }

    # ------------------------------------------------------------------ #
    # Alat PR.Social (/tools): snapshot read-only + aksi Web Worker
    # ------------------------------------------------------------------ #

    def _tools_with_auto(self, snap):
        """Attach the sanitized auto-controller state to a tools snapshot."""
        out = snap if isinstance(snap, dict) else {}
        out["auto"] = self.tools_auto_state()
        return out

    def _tools_cache_from_auto(self, snap):
        """Share a successful background auto fetch with the GUI tools cache."""
        if not isinstance(snap, dict) or not snap.get("ok"):
            return
        stored = copy.deepcopy(snap)
        now = time.time()
        if not isinstance(stored.get("fetched_at"), (int, float)):
            stored["fetched_at"] = round(now, 3)
        if not isinstance(stored.get("fetched_iso"), str) or not stored.get("fetched_iso"):
            stored["fetched_iso"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
        stored["stale"] = False
        if not isinstance(stored.get("warning"), str):
            stored["warning"] = ""
        if not isinstance(stored.get("error"), str):
            stored["error"] = ""
        with self._tools_lock:
            self._tools_data = stored
            self._tools_fetched_at = now

    def tools_snapshot(self, refresh=False):
        cache_ttl = 45.0
        with self._tools_lock:
            cached = self._tools_data
            if (cached is not None and not refresh
                    and (time.time() - self._tools_fetched_at) < cache_ttl):
                return self._tools_with_auto(copy.deepcopy(cached))
        if not self._tools_fetch_lock.acquire(timeout=25):
            with self._tools_lock:
                if self._tools_data is not None:
                    return self._tools_with_auto(copy.deepcopy(self._tools_data))
            raise GuiError("Permintaan Alat PR.Social masih berjalan — coba lagi sebentar.", 503)
        try:
            with self._tools_lock:
                cached = self._tools_data
                if (cached is not None and not refresh
                        and (time.time() - self._tools_fetched_at) < cache_ttl):
                    return self._tools_with_auto(copy.deepcopy(cached))
            try:
                snap = fetch_tools_snapshot(self.cfg, timeout=20)
                if not isinstance(snap, dict):
                    snap = {
                        "ok": False,
                        "error": "Gagal memuat Alat PR.Social (format data tidak dikenal).",
                    }
            except Exception as exc:  # noqa: BLE001
                snap = {
                    "ok": False,
                    "source": "prsocial-tools",
                    "source_label": "Alat PR.Social (read-only)",
                    "read_only": True,
                    "session_found": False,
                    "error": "Gagal memuat Alat PR.Social (%s)." % type(exc).__name__,
                    "warning": "",
                }
            now_ts = time.time()
            if not isinstance(snap.get("fetched_at"), (int, float)):
                snap["fetched_at"] = round(now_ts, 3)
            if not isinstance(snap.get("fetched_iso"), str) or not snap.get("fetched_iso"):
                snap["fetched_iso"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now_ts))
            if not isinstance(snap.get("warning"), str):
                snap["warning"] = ""
            if not isinstance(snap.get("error"), str):
                snap["error"] = ""
            if not snap.get("ok") and cached is not None:
                stale = copy.deepcopy(cached)
                stale["stale"] = True
                stale["warning"] = snap.get("error") or "Refresh gagal — menampilkan data terakhir."
                return self._tools_with_auto(stale)
            with self._tools_lock:
                self._tools_data = snap
                self._tools_fetched_at = time.time()
            out = copy.deepcopy(snap)
            out["stale"] = False
            return self._tools_with_auto(out)
        finally:
            try:
                self._tools_fetch_lock.release()
            except RuntimeError:
                pass

    def tools_account_action(self, payload):
        payload = payload if isinstance(payload, dict) else {}
        action = str(payload.get("action") or "").strip().lower()
        if payload.get("confirm") is not True:
            raise GuiError("Konfirmasi diperlukan sebelum mengubah akun PR.Social.", 400)
        account_id = payload.get("id")
        if account_id is None:
            account_id = payload.get("account_id")
        try:
            result = perform_account_action(
                self.cfg, account_id, action, confirm=True, timeout=20)
        except ToolsActionError as exc:
            status = 401 if exc.code == "NO_SESSION" else 400
            raise GuiError(exc.message, status)
        except Exception as exc:  # noqa: BLE001
            raise GuiError("Aksi akun Alat PR.Social gagal (%s)." % type(exc).__name__, 500)
        with self._tools_lock:
            self._tools_data = None
            self._tools_fetched_at = 0.0
        self.emit(logging.INFO, "Alat PR.Social: aksi Web Worker %s untuk akun #%s lewat GUI" % (
            result.get("action") or action, result.get("id") or account_id))
        return result

    # ------------------------------------------------------------------ #
    # Alat PR.Social: otonomi (PR Surf buka otomatis + kebijakan akun)
    # ------------------------------------------------------------------ #

    def tools_auto_start(self, payload):
        payload = payload if isinstance(payload, dict) else {}
        try:
            state = self.tools_auto.start(payload)
        except Exception as exc:  # noqa: BLE001
            raise GuiError("Gagal menyalakan auto Alat PR.Social: %s" % str(exc)[:200], 400)
        opts = state.get("options") or {}
        self.emit(logging.INFO, "Alat PR.Social: auto aktif — PR Surf buka otomatis=%s, "
                  "kebijakan akun=%s, monitor aplikasi=%s" % (
                      bool(opts.get("surf_auto_open", True)),
                      bool(opts.get("worker_policy", True)),
                      bool(opts.get("app_monitor", True))))
        return {
            "ok": True,
            "auto": state,
            "message": "Auto Alat PR.Social aktif — antrean, akun Web Worker & aplikasi dipantau.",
        }

    def tools_auto_stop(self, payload=None):
        try:
            state = self.tools_auto.stop()
        except Exception as exc:  # noqa: BLE001
            raise GuiError("Gagal menghentikan auto Alat PR.Social: %s" % str(exc)[:200], 500)
        self.emit(logging.INFO, "Alat PR.Social: auto dihentikan lewat GUI")
        return {"ok": True, "auto": state, "message": "Auto Alat PR.Social dihentikan."}

    def tools_auto_state(self):
        try:
            return self.tools_auto.state()
        except Exception as exc:  # noqa: BLE001
            return {
                "running": False, "stopping": False, "message": "",
                "last_error": str(exc)[:200], "sections": {}, "events": [],
                "options": {}, "policy": {},
            }

    # ------------------------------------------------------------------ #
    # Wallet PR.Social: snapshot read-only + aksi terkonfirmasi
    # ------------------------------------------------------------------ #

    def _invalidate_wallet_cache(self):
        with self._wallet_lock:
            self._wallet_data = None
            self._wallet_fetched_at = 0.0

    def wallet_snapshot(self, refresh=False):
        cache_ttl = 20.0
        with self._wallet_lock:
            cached = self._wallet_data
            if (cached is not None and not refresh
                    and (time.time() - self._wallet_fetched_at) < cache_ttl):
                return copy.deepcopy(cached)
        if not self._wallet_fetch_lock.acquire(timeout=25):
            with self._wallet_lock:
                if self._wallet_data is not None:
                    return copy.deepcopy(self._wallet_data)
            raise GuiError("Permintaan Wallet PR.Social masih berjalan — coba lagi sebentar.", 503)
        try:
            with self._wallet_lock:
                cached = self._wallet_data
                if (cached is not None and not refresh
                        and (time.time() - self._wallet_fetched_at) < cache_ttl):
                    return copy.deepcopy(cached)
            try:
                snap = fetch_wallet_snapshot(self.cfg, timeout=20)
                if not isinstance(snap, dict):
                    snap = {
                        "ok": False,
                        "source": "prsocial-wallet",
                        "error": "Gagal memuat Wallet PR.Social (format data tidak dikenal).",
                    }
            except Exception as exc:  # noqa: BLE001
                snap = {
                    "ok": False,
                    "source": "prsocial-wallet",
                    "source_label": "Wallet PR.Social",
                    "read_only": True,
                    "session_found": False,
                    "error": "Gagal memuat Wallet PR.Social (%s)." % type(exc).__name__,
                    "warning": "",
                }
            now_ts = time.time()
            if not isinstance(snap.get("fetched_at"), (int, float)):
                snap["fetched_at"] = round(now_ts, 3)
            if not isinstance(snap.get("fetched_iso"), str) or not snap.get("fetched_iso"):
                snap["fetched_iso"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now_ts))
            if not isinstance(snap.get("warning"), str):
                snap["warning"] = ""
            if not isinstance(snap.get("error"), str):
                snap["error"] = ""
            if not snap.get("ok") and cached is not None:
                stale = copy.deepcopy(cached)
                stale["stale"] = True
                stale["warning"] = snap.get("error") or "Refresh gagal — menampilkan data terakhir."
                return stale
            with self._wallet_lock:
                self._wallet_data = snap
                self._wallet_fetched_at = time.time()
            out = copy.deepcopy(snap)
            out["stale"] = False
            return out
        finally:
            try:
                self._wallet_fetch_lock.release()
            except RuntimeError:
                pass

    def wallet_withdraw(self, payload):
        payload = payload if isinstance(payload, dict) else {}
        if payload.get("confirm") is not True:
            raise GuiError("Konfirmasi diperlukan sebelum membuat penarikan nyata di PR.Social.", 400)
        method = str(payload.get("method") or "").strip().lower()
        amount = payload.get("amount")
        wallet_address = payload.get("wallet_address")
        if not isinstance(wallet_address, str):
            wallet_address = ""
        key = str(payload.get("key") or "").strip().lower()
        use_saved = payload.get("use_saved") is True
        use_last = payload.get("use_last") is True
        try:
            result = wallet_perform_withdraw(
                self.cfg, amount, method, wallet_address=wallet_address, key=key,
                use_saved=use_saved, use_last=use_last, confirm=True, timeout=25)
        except WalletActionError as exc:
            status = 401 if exc.code == "NO_SESSION" else 400
            error = GuiError(exc.message, status)
            error.code = exc.code
            error.details = getattr(exc, "details", {})
            raise error
        except Exception as exc:  # noqa: BLE001
            raise GuiError("Permintaan penarikan gagal (%s)." % type(exc).__name__, 500)
        self._invalidate_wallet_cache()
        self.emit(logging.INFO, "Wallet PR.Social: permintaan penarikan %s via %s dikirim lewat GUI (ID %s)" % (
            result.get("requestedAmount"), method, result.get("withdrawalId") or "—"))
        return result

    def wallet_address_save(self, payload):
        payload = payload if isinstance(payload, dict) else {}
        if payload.get("confirm") is not True:
            raise GuiError("Konfirmasi diperlukan sebelum mengubah alamat payout PR.Social.", 400)
        method = str(payload.get("method") or "").strip().lower()
        address = payload.get("address")
        if not isinstance(address, str):
            address = ""
        try:
            result = wallet_save_address(self.cfg, method, address, confirm=True, timeout=25)
        except WalletActionError as exc:
            status = 401 if exc.code == "NO_SESSION" else 400
            error = GuiError(exc.message, status)
            error.code = exc.code
            error.details = getattr(exc, "details", {})
            raise error
        except Exception as exc:  # noqa: BLE001
            raise GuiError("Alamat payout gagal disimpan (%s)." % type(exc).__name__, 500)
        self._invalidate_wallet_cache()
        self.emit(logging.INFO, "Wallet PR.Social: alamat payout %s disimpan/diperbarui lewat GUI" % method)
        return result

    def wallet_address_confirm(self, payload):
        payload = payload if isinstance(payload, dict) else {}
        if payload.get("confirm") is not True:
            raise GuiError("Konfirmasi diperlukan sebelum memverifikasi alamat payout PR.Social.", 400)
        method = str(payload.get("method") or "").strip().lower()
        address = payload.get("address")
        if not isinstance(address, str):
            address = ""
        code = payload.get("code")
        try:
            result = wallet_confirm_address(self.cfg, method, address, code, confirm=True, timeout=25)
        except WalletActionError as exc:
            status = 401 if exc.code == "NO_SESSION" else 400
            error = GuiError(exc.message, status)
            error.code = exc.code
            error.details = getattr(exc, "details", {})
            raise error
        except Exception as exc:  # noqa: BLE001
            raise GuiError("Kode verifikasi gagal diproses (%s)." % type(exc).__name__, 500)
        self._invalidate_wallet_cache()
        self.emit(logging.INFO, "Wallet PR.Social: alamat payout %s diverifikasi lewat GUI" % method)
        return result

    def wallet_address_cancel(self, payload):
        payload = payload if isinstance(payload, dict) else {}
        if payload.get("confirm") is not True:
            raise GuiError("Konfirmasi diperlukan sebelum membatalkan perubahan alamat payout PR.Social.", 400)
        method = str(payload.get("method") or "").strip().lower()
        try:
            result = wallet_cancel_address(self.cfg, method, confirm=True, timeout=25)
        except WalletActionError as exc:
            status = 401 if exc.code == "NO_SESSION" else 400
            error = GuiError(exc.message, status)
            error.code = exc.code
            error.details = getattr(exc, "details", {})
            raise error
        except Exception as exc:  # noqa: BLE001
            raise GuiError("Perubahan alamat gagal dibatalkan (%s)." % type(exc).__name__, 500)
        self._invalidate_wallet_cache()
        self.emit(logging.INFO, "Wallet PR.Social: perubahan alamat payout %s dibatalkan lewat GUI" % method)
        return result

    # ------------------------------------------------------------------ #
    # logging / helpers
    # ------------------------------------------------------------------ #

    def emit(self, level, message):
        self.feed.emit(logging.LogRecord("prsocial.gui", level, __file__, 0, message, None, None))

    def reload_history(self):
        path = self.cfg.get("registration.output", "registered_accounts.json")
        records = []
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, list):
                records = [r for r in data if isinstance(r, dict)]
        except (OSError, ValueError):
            records = []
        with self._gen_lock:
            self._history_records = records[-60:]
        return list(self._history_records)

    def _platform_list(self):
        seen = []
        with self._platforms_lock:
            live_ids = [x.get("id") for x in self._platforms_live]
        for plat in live_ids:
            if plat and plat not in seen:
                seen.append(plat)
        for svc in self._services():
            plat = str(svc.get("platform") or "").strip().lower()
            if plat and plat not in seen:
                seen.append(plat)
        for plat in sorted(KNOWN_PLATFORMS):
            if plat not in seen:
                seen.append(plat)
        for plat in sorted(PLATFORMS):
            if plat not in seen:
                seen.append(plat)
        return seen

    def _services(self):
        cached = list(getattr(self.worker, "_services_cache", []) or [])
        if cached:
            return cached
        try:
            return list(self.worker.peek_services(500) or [])
        except Exception:  # noqa: BLE001
            return []

    def _norm_account_name(self, username):
        return str(username or "").strip().lstrip("@").lower()

    def _disabled_accounts(self):
        raw = self.cfg.get("accounts.disabled", []) or []
        if not isinstance(raw, (list, tuple, set)):
            return []
        out = []
        for item in raw:
            key = self._norm_account_name(item)
            if key and key not in out:
                out.append(key)
        return out

    def _single_accounts_raw(self):
        raw = self.cfg.get("single.accounts", []) or []
        if not isinstance(raw, (list, tuple, set)):
            return []
        out = []
        for item in raw:
            key = self._norm_account_name(item)
            if key and key not in out:
                out.append(key)
        return out

    def _single_explicit(self):
        return bool(self.cfg.get("single.explicit_selection", False))

    def _accounts_snapshot(self):
        disabled = self._disabled_accounts()
        disabled_set = set(disabled)
        single_raw = self._single_accounts_raw()
        single_set = set(single_raw)
        single_explicit = self._single_explicit()
        single_use_all = (not single_explicit and not single_raw)
        with self._state_lock:
            accounts = []
            for a in self._accounts:
                item = dict(a)
                key = self._norm_account_name(item.get("username"))
                status = str(item.get("status") or "active").lower()
                worker_enabled = bool(key) and key not in disabled_set
                if single_use_all:
                    selected = status == "active"
                else:
                    selected = key in single_set
                item["worker_enabled"] = worker_enabled
                item["single_selected"] = bool(selected)
                item["single_effective"] = bool(selected and worker_enabled and status == "active")
                accounts.append(item)
            return {
                "accounts": accounts,
                "loaded": bool(self._accounts_loaded),
                "loading": bool(self._accounts_loading),
                "error": self._accounts_error,
                "updated_at": self._accounts_updated_at,
                "worker_disabled": disabled,
                "single_accounts": single_raw,
                "single_explicit": single_explicit,
                "single_use_all": single_use_all,
            }

    # ------------------------------------------------------------------ #
    # accounts + services data
    # ------------------------------------------------------------------ #

    def refresh_accounts(self, force=True):
        with self._state_lock:
            if self._accounts_loading:
                snapshot = self._accounts_snapshot()
            else:
                self._accounts_loading = True
                snapshot = None
        if snapshot is not None:
            return snapshot
        if not hasattr(self.client, "list_accounts"):
            with self._state_lock:
                self._accounts_loading = False
                self._accounts_loaded = True
                self._accounts_error = "Client tidak mendukung daftar akun."
            return self._accounts_snapshot()
        with self._accounts_fetch_lock:
            payload = None
            error = None
            try:
                payload = self.client.list_accounts(limit=500)
            except Exception as exc:  # noqa: BLE001
                error = str(exc)[:400]
            with self._state_lock:
                if error is not None:
                    self._accounts_error = error
                    self._accounts_loading = False
                    self.emit(logging.WARNING, "gagal memuat akun: %s" % error)
                    return self._accounts_snapshot()
                data = payload if isinstance(payload, dict) else {}
                self._accounts = list(data.get("accounts") or [])
                self._accounts_loaded = True
                self._accounts_updated_at = time.time()
                self._accounts_error = None
                self._accounts_loading = False
                return self._accounts_snapshot()

    def refresh_services(self):
        with self._state_lock:
            self._services_loading = True
        try:
            payload = self.client.services()
        except Exception as exc:  # noqa: BLE001
            msg = str(exc)[:300]
            with self._state_lock:
                self._services_error = msg
                self._services_loading = False
            self.emit(logging.WARNING, "services fetch failed: %s" % msg)
            return {"ok": False, "error": msg, "services": self._services()}
        cache = payload.get("services", []) if isinstance(payload, dict) else []
        if not isinstance(cache, list):
            cache = []
        try:
            self.worker._services_cache = cache
            self.worker._services_cached_at = time.monotonic()
        except Exception:  # noqa: BLE001
            pass
        with self._state_lock:
            self._services_error = None
            self._services_loading = False
        threading.Thread(target=self.refresh_platforms, kwargs={"force": False},
                         daemon=True, name="gui-platforms").start()
        return {"ok": True, "services": cache}

    def initial_load(self):
        """Warm the UI caches without blocking server startup."""
        try:
            self.refresh_accounts(force=True)
        except Exception as exc:  # noqa: BLE001
            self.emit(logging.WARNING, "initial accounts load failed: %s" % exc)
        try:
            self.refresh_services()
        except Exception as exc:  # noqa: BLE001
            self.emit(logging.WARNING, "initial services load failed: %s" % exc)
        try:
            self.refresh_platforms(force=True)
        except Exception as exc:  # noqa: BLE001
            self.emit(logging.WARNING, "initial platform load failed: %s" % exc)

    # ------------------------------------------------------------------ #
    # platform catalog + live PR.Social networks
    # ------------------------------------------------------------------ #

    def _site_url(self):
        site = str(self.cfg.get("registration.site_url", "") or "").strip().rstrip("/")
        if site.startswith(("http://", "https://")):
            return site
        base = str(self.cfg.get("base_url", "") or "https://api.pr.social/api/v1")
        try:
            parsed = urlparse(base)
            host = parsed.netloc or "pr.social"
            if host.startswith("api."):
                host = host[4:]
            return "%s://%s" % (parsed.scheme or "https", host)
        except Exception:  # noqa: BLE001
            return "https://pr.social"

    def _session_cookie_header(self):
        """Build a Cookie header from the saved PR.Social Playwright session.

        Returns ``(cookie_header, session_filename)``; never logs cookie values.
        """
        reg = self.cfg.section("registration")
        sdir = str(reg.get("session_dir") or "sessions")
        if not os.path.isabs(sdir):
            cfg_path = getattr(self.cfg, "path", None)
            if cfg_path:
                sdir = os.path.join(os.path.dirname(os.path.abspath(cfg_path)), sdir)
        candidates = []
        if os.path.isdir(sdir):
            for name in os.listdir(sdir):
                if not name.endswith(".json"):
                    continue
                path = os.path.join(sdir, name)
                try:
                    candidates.append((os.path.getmtime(path), path))
                except OSError:
                    continue
        candidates.sort(reverse=True)
        for _mtime, path in candidates:
            try:
                with open(path, encoding="utf-8") as fh:
                    state = json.load(fh)
            except (OSError, ValueError):
                continue
            cookies = []
            for cookie in state.get("cookies") or []:
                if not isinstance(cookie, dict):
                    continue
                domain = str(cookie.get("domain") or "")
                name = str(cookie.get("name") or "")
                value = cookie.get("value")
                if name and value is not None and domain.endswith("pr.social"):
                    cookies.append("%s=%s" % (name, value))
            if cookies and any(c.startswith("token=") for c in cookies):
                return "; ".join(cookies), os.path.basename(path)
        return "", ""

    def _fetch_live_networks(self):
        """Fetch the live network list shown in PR.Social's cabinet tasks page."""
        cookie, session_name = self._session_cookie_header()
        if not cookie:
            raise RuntimeError(
                "Sesi web PR.Social belum ditemukan — klik Perbarui Sesi PR.Social "
                "atau Import Sesi PR.Social di GUI agar daftar platform live bisa disinkronkan.")
        try:
            info = pss.inspect_session(self.cfg)
            if info.get("expired"):
                raise RuntimeError(
                    info.get("error") or (
                        "Sesi web PR.Social kedaluwarsa — klik Perbarui Sesi PR.Social "
                        "atau Import Sesi PR.Social di GUI agar daftar platform live bisa disinkronkan."))
        except RuntimeError:
            raise
        except Exception:  # noqa: BLE001
            pass
        site = self._site_url()
        headers = {
            "User-Agent": ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                           "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"),
            "Accept": "application/json",
            "X-Requested-With": "XMLHttpRequest",
            "Referer": site + "/tasks",
            "Cookie": cookie,
        }
        errors = []
        for path in ("/api/cabinet/tasks", "/api/cabinet/tasks/list"):
            try:
                req = urllib.request.Request(site + path, headers=headers)
                with urllib.request.urlopen(req, timeout=15) as resp:
                    raw = resp.read(2_000_000).decode("utf-8", "replace")
                data = json.loads(raw or "{}")
            except urllib.error.HTTPError as exc:
                if exc.code == 401:
                    errors.append("%s: sesi PR.Social kedaluwarsa/ditolak (HTTP 401)" % path)
                else:
                    errors.append("%s: HTTP %s" % (path, exc.code))
                continue
            except Exception as exc:  # noqa: BLE001
                errors.append("%s: %s" % (path, str(exc)[:120]))
                continue
            if isinstance(data, dict) and data.get("ok") is False:
                errors.append("%s: %s" % (path, str(data.get("error") or "ok=false")[:120]))
                continue
            nets = data.get("networks") if isinstance(data, dict) else None
            if not isinstance(nets, list):
                errors.append("%s: tidak ada data networks" % path)
                continue
            seen = {}
            for item in nets:
                if not isinstance(item, dict):
                    continue
                slug = normalize_platform(item.get("platform") or item.get("net") or "")
                if not slug:
                    continue
                info = platform_info(slug)
                try:
                    count = int(item.get("count") or 0)
                except (TypeError, ValueError):
                    count = 0
                entry = {
                    "id": slug,
                    "name": info["name"],
                    "color": info["color"],
                    "count": count,
                    "linked": bool(item.get("linked")),
                }
                if slug not in seen or count > seen[slug]["count"]:
                    seen[slug] = entry
            if seen:
                return sorted(seen.values(), key=lambda x: (-x["count"], x["name"].lower()))
            errors.append("%s: networks kosong" % path)
        raise RuntimeError("; ".join(errors)[:400] or "gagal memuat network")

    def refresh_platforms(self, force=False):
        """Refresh live PR.Social network list from the saved cabinet session."""
        with self._platforms_lock:
            if self._platforms_loading:
                return self.platforms_payload()
            if (not force and self._platforms_live
                    and time.time() - self._platforms_fetched_at < 300):
                return self.platforms_payload()
            self._platforms_loading = True
            self._platforms_error = None
        try:
            live = self._fetch_live_networks()
        except Exception as exc:  # noqa: BLE001
            msg = str(exc)[:400]
            with self._platforms_lock:
                self._platforms_loading = False
                self._platforms_error = msg
                if not self._platforms_live:
                    self._platforms_source = "catalog"
            self.emit(logging.WARNING, "daftar platform live gagal dimuat: %s" % msg)
            return self.platforms_payload()
        with self._platforms_lock:
            self._platforms_live = live
            self._platforms_fetched_at = time.time()
            self._platforms_error = None
            self._platforms_source = "prsocial-cabinet"
            self._platforms_loading = False
        self.emit(logging.INFO, "platform PR.Social dimuat: %d live + %d katalog"
                  % (len(live), len(PLATFORMS)))
        return self.platforms_payload()

    def platforms_meta(self):
        with self._platforms_lock:
            return {
                "catalog_count": len(PLATFORMS),
                "live": [dict(x) for x in self._platforms_live],
                "live_count": len(self._platforms_live),
                "fetched_at": self._platforms_fetched_at,
                "source": self._platforms_source,
                "error": self._platforms_error,
                "loading": self._platforms_loading,
            }

    def platforms_payload(self):
        with self._platforms_lock:
            live = [dict(x) for x in self._platforms_live]
            meta = {
                "fetched_at": self._platforms_fetched_at,
                "source": self._platforms_source,
                "error": self._platforms_error,
                "loading": self._platforms_loading,
            }
        return {
            "ok": True,
            "catalog": platform_catalog(),
            "catalog_count": len(PLATFORMS),
            "live": live,
            "live_count": len(live),
            **meta,
        }

    # ------------------------------------------------------------------ #
    # platform account generator + automated signup (browser automation)
    # ------------------------------------------------------------------ #

    def _platform_output(self):
        reg = self.cfg.section("registration")
        return str(reg.get("platform_output") or "generated_platform_accounts.json")

    def _platformgen_records(self):
        with self._pgen_lock:
            if self._pgen_records is None:
                self._pgen_records = load_platform_records(self._platform_output())
            return list(self._pgen_records)

    @staticmethod
    def _pgen_status_counts(records):
        counts = {}
        for rec in records or []:
            status = str(rec.get("status") or STATUS_GENERATED)
            counts[status] = counts.get(status, 0) + 1
        return counts

    def _pgen_public_run(self, include_log=False):
        with self._pgen_lock:
            run = dict(self._pgen_run) if self._pgen_run else None
            if run is not None:
                run["log"] = list(run.get("log") or [])
                run["current"] = dict(run["current"]) if run.get("current") else None
                run["summary"] = dict(run["summary"]) if run.get("summary") else None
                run["seq"] = self._pgen_seq
        if run is None:
            return None
        if run.get("running"):
            run["elapsed"] = round(max(0.0, time.time() - float(run.get("started") or time.time())), 1)
        if not include_log:
            run.pop("log", None)
        return run

    def platformgen_snapshot(self):
        records = self._platformgen_records()
        by_platform = {}
        for rec in records:
            key = str(rec.get("platform") or "?")
            by_platform[key] = by_platform.get(key, 0) + 1
        run = self._pgen_public_run()
        statuses = self._pgen_status_counts(records)
        with self._pgen_lock:
            seq = self._pgen_seq
        return {
            "total": len(records),
            "output": self._platform_output(),
            "by_platform": by_platform,
            "counts": statuses,
            "registered": statuses.get(STATUS_REGISTERED, 0),
            "running": bool(run and run.get("running")),
            "seq": seq,
            "run": run,
        }

    def platformgen_view(self):
        records = self._platformgen_records()
        items = []
        for rec in reversed(records[-200:]):
            item = dict(rec)
            info = platform_info(item.get("platform"))
            slug = normalize_platform(item.get("platform")) or info["id"]
            item["platform"] = slug
            item["platform_name"] = item.get("platform_name") or info["name"]
            item["platform_color"] = info["color"]
            if not item.get("signup_url"):
                item["signup_url"] = platform_signup_url(slug)
            status = str(item.get("status") or STATUS_GENERATED)
            item["status"] = status
            item["status_label"] = STATUS_LABELS.get(status, status)
            if item.get("signup_logs"):
                item["signup_logs"] = list(item["signup_logs"])[-12:]
            items.append(item)
        by_platform = {}
        for rec in records:
            key = str(rec.get("platform") or "?")
            by_platform[key] = by_platform.get(key, 0) + 1
        capabilities = {}
        for slug in PLATFORMS:
            capabilities[slug] = platform_signup_adapter(slug)
        with self._pgen_lock:
            seq = self._pgen_seq
        return {
            "ok": True,
            "records": items,
            "total": len(records),
            "output": self._platform_output(),
            "by_platform": by_platform,
            "counts": self._pgen_status_counts(records),
            "statuses": dict(STATUS_LABELS),
            "state": self._pgen_public_run(include_log=True),
            "seq": seq,
            "capabilities": capabilities,
            "playwright": playwright_available(),
        }

    def _parse_pgen_signup_options(self, payload):
        payload = payload if isinstance(payload, dict) else {}
        headed = bool(payload.get("headed", True))
        reg = self.cfg.section("registration")
        existing_imap = dict(reg.get("imap") or {})
        verify = str(payload.get("verify") or "").strip().lower()
        if not verify:
            verify = "imap" if (existing_imap.get("host") and existing_imap.get("password")) else "none"
        if verify not in ("none", "imap"):
            raise GuiError("Mode verifikasi tidak dikenal.")
        imap_cfg = {}
        if verify == "imap":
            host = str(payload.get("imap_host") or "").strip() or str(existing_imap.get("host") or "")
            user = str(payload.get("imap_user") or "").strip() or str(existing_imap.get("user") or "")
            password = str(payload.get("imap_password") or "") or str(existing_imap.get("password") or "")
            port = payload.get("imap_port", existing_imap.get("port", 993))
            try:
                port = int(str(port).strip() or "993")
            except (TypeError, ValueError):
                raise GuiError("Port IMAP harus berupa angka.")
            if not host or not user or not password:
                raise GuiError("IMAP host, user, dan password wajib diisi untuk verifikasi imap.")
            imap_cfg = {"host": host, "port": port, "user": user, "password": password}
            reg_data = self.cfg.data.setdefault("registration", {})
            reg_data.setdefault("imap", {}).update(imap_cfg)
            reg_data["verify"] = "imap"
        options = {"headed": headed, "verify": verify, "imap": imap_cfg}
        for key, label, minimum in (
            ("timeout_seconds", "Timeout halaman", 5),
            ("otp_timeout_seconds", "Timeout kode OTP", 5),
            ("manual_wait_seconds", "Waktu tunggu manual", 0),
        ):
            if key in payload and payload.get(key) not in (None, ""):
                try:
                    options[key] = max(minimum, int(float(payload.get(key))))
                except (TypeError, ValueError):
                    raise GuiError("%s harus berupa angka." % label)
        if "delay_seconds" in payload and payload.get("delay_seconds") not in (None, ""):
            try:
                options["delay_seconds"] = max(0.0, min(30.0, float(payload.get("delay_seconds"))))
            except (TypeError, ValueError):
                raise GuiError("Jeda antar akun harus berupa angka.")
        if "birth_date" in payload and payload.get("birth_date"):
            options["birth_date"] = str(payload.get("birth_date"))
        return options

    def _pgen_record_update(self, record, changes):
        changes = changes if isinstance(changes, dict) else {}
        key_platform = normalize_platform(record.get("platform"))
        key_user = str(record.get("username") or "")
        with self._pgen_lock:
            if self._pgen_records is None:
                self._pgen_records = load_platform_records(self._platform_output())
            target = None
            for item in self._pgen_records:
                if (normalize_platform(item.get("platform")) == key_platform
                        and str(item.get("username") or "") == key_user):
                    target = item
                    break
            if target is None:
                return
            target.update(changes)
            self._pgen_seq += 1
            try:
                save_platform_records(self._platform_output(), self._pgen_records)
            except OSError as exc:
                self.emit(logging.WARNING, "gagal menyimpan status kredensial: %s" % str(exc)[:160])

    def _pgen_event(self, kind, message, extra=None):
        extra = extra if isinstance(extra, dict) else {}
        text = str(message or "")[:320]
        with self._pgen_lock:
            state = self._pgen_run
            if state is None:
                return
            self._pgen_seq += 1
            log = state.setdefault("log", [])
            if kind == "log":
                log.append(text)
                if len(log) > 160:
                    del log[:-160]
                return
            if not text.startswith(time.strftime("%H:%M:%S")):
                text = "%s %s" % (time.strftime("%H:%M:%S"), text)
            log.append(text)
            if len(log) > 160:
                del log[:-160]
            if kind == "account_start":
                state["current"] = {
                    "platform": normalize_platform(extra.get("platform")),
                    "username": str(extra.get("username") or ""),
                    "status": STATUS_RUNNING,
                }
            if kind == "account_done":
                state["current"] = None
                state["completed"] = min(int(state.get("total") or 0),
                                         int(state.get("completed") or 0) + 1)
            if kind == "progress":
                try:
                    state["completed"] = int(extra.get("index") or state.get("completed") or 0)
                except (TypeError, ValueError):
                    pass
                try:
                    state["total"] = int(extra.get("total") or state.get("total") or 0)
                except (TypeError, ValueError):
                    pass
                state["current"] = None
            if isinstance(extra.get("summary"), dict):
                summary = extra["summary"]
                state["summary"] = {
                    key: summary.get(key)
                    for key in ("total", "registered", "failed", "manual_required",
                                "verification_pending", "cancelled", "error")
                }
        if kind in ("account_start", "account_done", "done", "cancelled"):
            level = logging.INFO
            if kind in ("cancelled",) or extra.get("status") in (
                    STATUS_FAILED, STATUS_MANUAL_REQUIRED, STATUS_VERIFICATION_PENDING):
                level = logging.WARNING
            self.emit(level, "auto daftar: %s" % text[:250])

    def _start_pgen_job(self, targets, options, mode="auto"):
        stop_event = threading.Event()
        state = {
            "running": True,
            "done": False,
            "stopping": False,
            "started": time.time(),
            "elapsed": 0.0,
            "mode": mode,
            "headed": bool(options.get("headed", True)),
            "verify": str(options.get("verify") or "none"),
            "total": len(targets),
            "completed": 0,
            "current": None,
            "summary": None,
            "error": None,
            "log": [],
        }
        with self._pgen_lock:
            if self._pgen_run and self._pgen_run.get("running"):
                raise GuiError("Auto daftar masih berjalan — tunggu atau hentikan dulu.", 409)
            self._pgen_run = state
            self._pgen_stop = stop_event
            self._pgen_seq += 1
        self.emit(logging.INFO,
                  "auto daftar %d akun platform — verifikasi=%s, browser=%s"
                  % (len(targets), state["verify"], "tampil" if state["headed"] else "headless"))

        def runner():
            summary = None
            err = None
            try:
                summary = run_platform_signup(
                    targets, options,
                    on_update=self._pgen_record_update,
                    on_event=self._pgen_event,
                    stop_event=stop_event,
                )
                if isinstance(summary, dict):
                    err = summary.get("error")
            except Exception as exc:  # noqa: BLE001
                err = str(exc)[:400]
                self.emit(logging.ERROR, "auto daftar error: %s" % err)
            finally:
                self._finish_pgen_job(summary, err, stop_event)

        thread = threading.Thread(target=runner, daemon=True, name="gui-platform-signup")
        thread.start()
        return state

    def _finish_pgen_job(self, summary, err, stop_event=None):
        path = self._platform_output()
        with self._pgen_lock:
            state = self._pgen_run
            if state is None:
                return
            state["running"] = False
            state["done"] = True
            state["stopping"] = False
            state["current"] = None
            self._pgen_seq += 1
            state["elapsed"] = round(max(0.0, time.time() - float(state.get("started") or time.time())), 1)
            if isinstance(summary, dict):
                state["summary"] = {
                    key: summary.get(key)
                    for key in ("total", "registered", "failed", "manual_required",
                                "verification_pending", "cancelled", "error")
                }
            if err:
                state["error"] = str(err)[:400]
            # Safety net: no record may stay stuck as queued/running after the job ends.
            records = self._pgen_records or []
            changed = False
            cancelled = bool(stop_event is not None and stop_event.is_set())
            for item in records:
                status = str(item.get("status") or "")
                if status == STATUS_QUEUED:
                    item["status"] = STATUS_GENERATED
                    changed = True
                elif status == STATUS_RUNNING:
                    item["status"] = STATUS_CANCELLED if cancelled else STATUS_FAILED
                    item["signup_error"] = ("Dihentikan oleh pengguna." if cancelled
                                            else (err or "Proses auto daftar berhenti tak terduga."))
                    changed = True
            if changed:
                try:
                    save_platform_records(path, records)
                except OSError:
                    pass
            summary = state.get("summary") or {}
        if err:
            self.emit(logging.ERROR, "auto daftar selesai dengan error: %s" % str(err)[:250])
        else:
            self.emit(logging.INFO,
                      "auto daftar selesai: %d terdaftar, %d perlu verifikasi, %d perlu tindakan, %d gagal (%.1fs)"
                      % (int(summary.get("registered") or 0),
                         int(summary.get("verification_pending") or 0),
                         int(summary.get("manual_required") or 0),
                         int(summary.get("failed") or 0),
                         float(state.get("elapsed") or 0)))

    def start_platform_generate(self, payload):
        payload = payload if isinstance(payload, dict) else {}
        platform = normalize_platform(payload.get("platform"))
        if platform not in PLATFORMS:
            raise GuiError("Pilih platform yang tersedia di PR.Social.")
        exec_mode = str(payload.get("mode") or "bundle").strip().lower()
        if exec_mode in ("auto", "signup", "signup_auto", "browser"):
            exec_mode = "auto"
        elif exec_mode in ("", "bundle", "credentials", "manual"):
            exec_mode = "bundle"
        else:
            raise GuiError("Mode generate tidak dikenal.")
        try:
            count = int(str(payload.get("count", "1")).strip())
        except (TypeError, ValueError):
            raise GuiError("Jumlah akun harus berupa angka 1–50.")
        if count < 1 or count > 50:
            raise GuiError("Jumlah akun harus 1–50.")
        mode = normalize_email_mode(payload.get("email_mode") or "alias")
        if mode not in ("alias", "real", "domain", "list"):
            raise GuiError("Mode email tidak dikenal.")
        source = str(payload.get("email_source") or "").strip()
        if mode in ("alias", "real") and "@" not in source:
            raise GuiError("Email dasar wajib diisi, contoh: nama@gmail.com.")
        if mode == "real" and count > 1:
            raise GuiError("Mode email asli hanya untuk 1 akun — pilih Plus addressing untuk banyak akun.")
        plus_tag = sanitize_plus_tag(payload.get("email_tag") or payload.get("plus_tag") or "prs")
        if mode == "domain":
            source = source.lstrip("@").strip()
            if not source:
                raise GuiError("Domain catch-all wajib diisi, contoh: mail.domainmu.com.")
        if mode == "list":
            if not source:
                source = "emails.txt"
            if not os.path.exists(source):
                raise GuiError("File daftar email tidak ditemukan: %s" % source)
        try:
            password_length = int(str(payload.get("password_length", "16")).strip())
        except (TypeError, ValueError):
            raise GuiError("Panjang password harus berupa angka 8–64.")
        prefix = str(payload.get("prefix") or "user").strip() or "user"
        signup_options = None
        if exec_mode == "auto":
            with self._pgen_lock:
                if self._pgen_run and self._pgen_run.get("running"):
                    raise GuiError("Auto daftar masih berjalan — tunggu atau hentikan dulu.", 409)
            signup_options = self._parse_pgen_signup_options(payload)
        path = self._platform_output()
        with self._pgen_lock:
            existing = load_platform_records(path)
            try:
                fresh = generate_platform_batch(
                    platform, count=count, prefix=prefix, email_mode=mode,
                    email_source=source, password_length=password_length,
                    existing=existing, start_index=len(existing),
                    plus_prefix=plus_tag,
                )
            except ValueError as exc:
                raise GuiError(str(exc))
            if exec_mode == "auto":
                for rec in fresh:
                    rec["status"] = STATUS_QUEUED
                    rec["verified"] = False
            records = existing + fresh
            try:
                save_platform_records(path, records)
            except OSError as exc:
                raise GuiError("Gagal menyimpan file kredensial: %s" % str(exc)[:200], 500)
            self._pgen_records = records
            self._pgen_seq += 1
        info = platform_info(platform)
        self.emit(logging.INFO, "generate %d kredensial %s → %s (%s, mode=%s)"
                  % (len(fresh), info["name"], path, mode, exec_mode))
        if exec_mode == "auto":
            try:
                self._start_pgen_job(fresh, signup_options, mode="auto")
            except GuiError:
                # Roll back queued state if another batch started in between.
                with self._pgen_lock:
                    for rec in fresh:
                        if rec.get("status") == STATUS_QUEUED:
                            rec["status"] = STATUS_GENERATED
                    try:
                        save_platform_records(path, self._pgen_records)
                    except OSError:
                        pass
                raise
            return {"ok": True, "created": fresh, "async": True,
                    "view": self.platformgen_view()}
        return {"ok": True, "created": fresh, "view": self.platformgen_view()}

    def stop_platform_generate(self, payload=None):
        with self._pgen_lock:
            state = self._pgen_run
            if not state or not state.get("running"):
                return {"ok": True, "stopping": False,
                        "message": "Tidak ada proses auto daftar yang berjalan.",
                        "view": self.platformgen_view()}
            state["stopping"] = True
            self._pgen_seq += 1
            stop_event = self._pgen_stop
        if stop_event is not None:
            stop_event.set()
        self.emit(logging.WARNING, "auto daftar: permintaan berhenti diterima")
        return {"ok": True, "stopping": True, "message": "Menghentikan auto daftar…",
                "view": self.platformgen_view()}

    def signup_platform_generate(self, payload):
        """Run automated signup for existing credential bundles (retry / pending)."""
        payload = payload if isinstance(payload, dict) else {}
        platform = normalize_platform(payload.get("platform"))
        username = str(payload.get("username") or "").strip()
        with self._pgen_lock:
            if self._pgen_run and self._pgen_run.get("running"):
                raise GuiError("Auto daftar masih berjalan — tunggu atau hentikan dulu.", 409)
        options = self._parse_pgen_signup_options(payload)
        path = self._platform_output()
        with self._pgen_lock:
            records = load_platform_records(path)
            if platform and username:
                targets = [r for r in records
                           if normalize_platform(r.get("platform")) == platform
                           and str(r.get("username") or "") == username]
                if not targets:
                    raise GuiError("Kredensial tidak ditemukan.", 404)
            else:
                targets = [r for r in records
                           if str(r.get("status") or STATUS_GENERATED) != STATUS_REGISTERED]
                if not targets:
                    raise GuiError("Semua akun sudah terdaftar — tidak ada yang perlu dijalankan.")
            for rec in targets:
                rec["status"] = STATUS_QUEUED
                rec["verified"] = False
                rec["signup_error"] = None
                rec["signup_message"] = None
                if not rec.get("signup_url"):
                    rec["signup_url"] = platform_signup_url(normalize_platform(rec.get("platform")))
            try:
                save_platform_records(path, records)
            except OSError as exc:
                raise GuiError("Gagal menyimpan file kredensial: %s" % str(exc)[:200], 500)
            self._pgen_records = records
            self._pgen_seq += 1
        try:
            self._start_pgen_job(targets, options, mode="signup")
        except GuiError:
            with self._pgen_lock:
                for rec in targets:
                    if rec.get("status") == STATUS_QUEUED:
                        rec["status"] = STATUS_GENERATED
                try:
                    save_platform_records(path, self._pgen_records)
                except OSError:
                    pass
            raise
        return {"ok": True, "queued": len(targets), "async": True,
                "view": self.platformgen_view()}

    def delete_platform_generate(self, payload):
        payload = payload if isinstance(payload, dict) else {}
        path = self._platform_output()
        with self._pgen_lock:
            existing = load_platform_records(path)
            if payload.get("all"):
                kept = []
            else:
                platform = normalize_platform(payload.get("platform"))
                username = str(payload.get("username") or "").strip()
                if not username:
                    raise GuiError("Username kredensial wajib diisi.")
                kept = [r for r in existing
                        if not (normalize_platform(r.get("platform")) == platform
                                and r.get("username") == username)]
                if len(kept) == len(existing):
                    raise GuiError("Kredensial tidak ditemukan.", 404)
            try:
                save_platform_records(path, kept)
            except OSError as exc:
                raise GuiError("Gagal menyimpan file kredensial: %s" % str(exc)[:200], 500)
            self._pgen_records = kept
            self._pgen_seq += 1
        self.emit(logging.INFO, "kredensial platform dihapus (%d tersisa)" % len(kept))
        return {"ok": True, "view": self.platformgen_view()}

    # ------------------------------------------------------------------ #
    # generation
    # ------------------------------------------------------------------ #

    def _public_record(self, rec, active_token):
        tok = str(rec.get("api_token") or "")
        return {
            "username": rec.get("username") or "",
            "email": rec.get("email") or "",
            "status": rec.get("status") or "?",
            "verified": bool(rec.get("verified")),
            "captcha": rec.get("captcha") or "",
            "registered_at": rec.get("registered_at") or "",
            "api_key_status": rec.get("api_key_status") or "",
            "api_token_masked": _mask(tok),
            "has_token": bool(tok),
            "is_active": bool(tok and tok == active_token),
        }

    def generate_view(self):
        active_token = str(self.cfg.get("api_token", "") or "")
        with self._gen_lock:
            st = dict(self._gen_state) if self._gen_state else None
            records = list(self._gen_records) if self._gen_records else list(self._history_records)
            if st is not None:
                st.pop("records", None)
                if st.get("running"):
                    st["elapsed"] = max(0.0, time.time() - float(st.get("started", time.time())))
                st["token_msg"] = st.get("token_msg")
        public_records = [self._public_record(r, active_token) for r in records][-60:]
        public_records.reverse()
        return {"state": st, "records": public_records,
                "history_count": len(self._history_records)}

    def start_generate(self, payload):
        payload = payload if isinstance(payload, dict) else {}
        try:
            count = int(str(payload.get("count", "1")).strip())
        except (TypeError, ValueError):
            raise GuiError("Jumlah akun harus berupa angka 1–50.")
        if count < 1 or count > 50:
            raise GuiError("Jumlah akun harus 1–50.")
        mode = normalize_email_mode(payload.get("email_mode") or "alias")
        if mode not in ("alias", "real", "domain", "list"):
            raise GuiError("Mode email tidak dikenal.")
        source = str(payload.get("email_source") or "").strip()
        plus_tag = sanitize_plus_tag(payload.get("email_tag") or payload.get("plus_tag") or "prs")
        if mode in ("alias", "real"):
            if not source or "@" not in source:
                raise GuiError("Email dasar wajib diisi, contoh: nama@gmail.com.")
            if mode == "real" and count > 1:
                raise GuiError("Mode email asli hanya untuk 1 akun — pilih Plus addressing untuk banyak akun.")
        elif mode == "domain":
            source = source.lstrip("@").strip()
            if not source:
                raise GuiError("Domain catch-all wajib diisi, contoh: mail.domainmu.com.")
        else:
            if not source:
                source = "emails.txt"
            if not os.path.exists(source):
                raise GuiError("File daftar email tidak ditemukan: %s" % source)
        verify = str(payload.get("verify") or "none").strip().lower()
        if verify not in ("none", "imap"):
            raise GuiError("Mode verifikasi tidak dikenal.")
        prefix = str(payload.get("prefix") or "user").strip() or "user"
        referral = str(payload.get("referral") or "").strip()
        headed = bool(payload.get("headed", True))
        claim = bool(payload.get("claim_api_key", True))

        imap_cfg = self.cfg.section("registration").get("imap") or {}
        imap_update = None
        if verify == "imap":
            host = str(payload.get("imap_host") or "").strip()
            user = str(payload.get("imap_user") or "").strip()
            password = str(payload.get("imap_password") or "")
            port = payload.get("imap_port", 993)
            try:
                port = int(str(port).strip() or "993")
            except ValueError:
                raise GuiError("Port IMAP harus berupa angka.")
            if not host or not user or not (password or imap_cfg.get("password")):
                raise GuiError("IMAP host, user, dan password wajib diisi untuk verifikasi imap.")
            if not password:
                password = str(imap_cfg.get("password") or "")
            imap_update = {"host": host, "port": port, "user": user, "password": password}

        with self._gen_lock:
            if self._gen_state and self._gen_state.get("running"):
                raise GuiError("Generate masih berjalan — tunggu hingga selesai.", 409)
        try:
            import playwright.sync_api  # noqa: F401
        except ImportError:
            raise GuiError("Playwright belum terpasang: pip install playwright && playwright install chromium")
        if not os.path.isdir(WEB_DIR):
            raise GuiError("Aset GUI tidak ditemukan: %s" % WEB_DIR)

        reg = self.cfg.data.setdefault("registration", {})
        reg["count"] = count
        reg["username_prefix"] = prefix
        reg["email_mode"] = mode
        reg["email_plus_prefix"] = plus_tag
        if mode in ("alias", "real"):
            reg["email_base"] = source
        elif mode == "domain":
            reg["email_domain"] = source
        else:
            reg["email_list_file"] = source
        reg["referral_code"] = referral
        reg["verify"] = verify
        reg["captcha"] = "browser"
        reg["browser_headless"] = not headed
        reg["claim_api_key"] = claim
        if imap_update:
            imap = reg.setdefault("imap", {"host": "", "port": 993, "user": "", "password": ""})
            imap.update(imap_update)

        state = {
            "running": True,
            "started": time.time(),
            "elapsed": 0.0,
            "error": None,
            "done": False,
            "token_msg": None,
            "last_token": None,
            "headed": headed,
            "count": count,
        }
        with self._gen_lock:
            if self._gen_state and self._gen_state.get("running"):
                raise GuiError("Generate masih berjalan — tunggu hingga selesai.", 409)
            self._gen_state = state
            self._gen_records = []
        self.emit(logging.INFO,
                  "generate %d akun — email=%s, verifikasi=%s, browser=%s"
                  % (count, mode, verify, "tampil" if headed else "headless"))

        def runner():
            records = None
            err = None
            try:
                from .register import run_registration
                records = run_registration(self.cfg, dry_run=False)
            except Exception as exc:  # noqa: BLE001
                err = exc
            self._finish_generate(records, err)

        threading.Thread(target=runner, daemon=True, name="gui-generate").start()
        return self.generate_view()

    def _sync_token_from_config(self):
        path = getattr(self.cfg, "path", None)
        if not path or not os.path.exists(path):
            return None
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return None
        token = str((data or {}).get("api_token") or "").strip()
        if token and token != self.cfg.get("api_token", ""):
            self.cfg.data["api_token"] = token
            try:
                self.client.token = token
            except Exception:  # noqa: BLE001
                pass
            return token
        return None

    def _finish_generate(self, records, err):
        with self._gen_lock:
            state = self._gen_state
            if state is None:
                return
            state["running"] = False
            state["elapsed"] = time.time() - float(state.get("started", time.time()))
            if err is not None:
                state["error"] = str(err)[:600]
                self.emit(logging.ERROR, "generate gagal: %s" % state["error"])
                state["done"] = True
                return
            records = list(records or [])
            self._gen_records = records
            ok = sum(1 for r in records if r.get("status") == "registered")
            failed = sum(1 for r in records if r.get("status") == "failed")
            self.emit(logging.INFO, "generate selesai: %d berhasil, %d gagal (%.1fs)"
                      % (ok, failed, state["elapsed"]))
            try:
                self._sync_token_from_config()
            except Exception:  # noqa: BLE001
                pass
            token_recs = [r for r in records if r.get("api_token")]
            if token_recs:
                tok = token_recs[-1]["api_token"]
                state["last_token"] = tok
                active = self.cfg.get("api_token", "")
                if active == tok:
                    state["token_msg"] = (
                        "API key baru aktif & tersimpan di config.json (%s)" % _mask(tok))
                else:
                    state["token_msg"] = (
                        "API key akun baru: %s — token aktif di config.json tetap; "
                        "klik 'Pakai token' untuk mengganti." % _mask(tok))
                self.emit(logging.INFO, state["token_msg"])
            else:
                pending = [r for r in records if r.get("api_key_status")]
                if pending:
                    state["token_msg"] = ("API key belum terbit untuk akun baru (%s)"
                                          % pending[-1].get("api_key_status"))
            state["done"] = True
        self.reload_history()

    def activate_token(self, payload):
        payload = payload if isinstance(payload, dict) else {}
        username = str(payload.get("username") or "").strip()
        with self._gen_lock:
            pool = list(self._gen_records) + list(self._history_records)
        rec = None
        if username:
            for item in pool:
                if item.get("username") == username:
                    rec = item
                    break
        else:
            for item in reversed(pool):
                if item.get("api_token"):
                    rec = item
                    break
        if not rec or not rec.get("api_token"):
            raise GuiError("API key tidak ditemukan untuk akun tersebut.")
        token = str(rec["api_token"])
        path = getattr(self.cfg, "path", None) or "config.json"
        status = update_config_token(path, token, overwrite=True)
        if status != "updated":
            raise GuiError("Gagal menyimpan token: %s" % status, 500)
        self.cfg.data["api_token"] = token
        try:
            self.client.token = token
        except Exception:  # noqa: BLE001
            pass
        msg = "Token aktif sekarang: %s (%s)" % (_mask(token), path)
        self.emit(logging.INFO, msg)
        with self._gen_lock:
            if self._gen_state:
                self._gen_state["token_msg"] = msg
        return {"ok": True, "message": msg, "api_token_masked": _mask(token)}

    # ------------------------------------------------------------------ #
    # per-account worker on/off + single-mode selection
    # ------------------------------------------------------------------ #
    @staticmethod
    def _as_bool(raw, default=True):
        if raw is None:
            return bool(default)
        if isinstance(raw, str):
            return raw.strip().lower() not in ("0", "false", "off", "no", "")
        return bool(raw)

    def set_account_worker(self, payload):
        payload = payload if isinstance(payload, dict) else {}
        raw_user = str(payload.get("username") or "").strip().lstrip("@")
        if not raw_user:
            raise GuiError("Username wajib diisi.")
        key = self._norm_account_name(raw_user)
        enabled = self._as_bool(payload.get("enabled"), True)
        disabled = self._disabled_accounts()
        if enabled:
            disabled = [u for u in disabled if u != key]
        elif key not in disabled:
            disabled.append(key)
        self._write_config_section("accounts", {"disabled": disabled})
        reset = getattr(self.worker, "reset_account_notices", None)
        if callable(reset):
            reset()
        self.emit(logging.INFO, "akun @%s %s untuk worker lewat GUI (config.json)" % (
            raw_user, "diaktifkan" if enabled else "dinonaktifkan — dilewati batch/single"))
        return {"ok": True, "username": raw_user, "enabled": enabled,
                "accounts": self._accounts_snapshot()}

    def set_account_single(self, payload):
        payload = payload if isinstance(payload, dict) else {}
        raw_user = str(payload.get("username") or "").strip().lstrip("@")
        if not raw_user:
            raise GuiError("Username wajib diisi.")
        key = self._norm_account_name(raw_user)
        selected = self._as_bool(payload.get("selected"), True)
        raw_accounts = self._single_accounts_raw()
        explicit = self._single_explicit()
        if raw_accounts or explicit:
            current = list(raw_accounts)
        else:
            # warisan lama: daftar kosong + belum eksplisit = semua akun aktif terpilih
            current = []
            with self._state_lock:
                for a in self._accounts:
                    if str(a.get("status") or "active").lower() != "active":
                        continue
                    name = self._norm_account_name(a.get("username"))
                    if name and name not in current:
                        current.append(name)
        if selected:
            if key not in current:
                current.append(key)
        else:
            current = [u for u in current if u != key]
        self._write_config_section("single", {
            "accounts": current,
            "explicit_selection": True,
        })
        reset = getattr(self.worker, "reset_account_notices", None)
        if callable(reset):
            reset()
        self.emit(logging.INFO, "@%s %s untuk mode single lewat GUI (config.json)" % (
            raw_user, "dipilih" if selected else "dihapus dari pilihan"))
        return {"ok": True, "username": raw_user, "selected": selected,
                "single_accounts": current, "single_explicit": True,
                "accounts": self._accounts_snapshot()}

    # ------------------------------------------------------------------ #
    # social account actions
    # ------------------------------------------------------------------ #

    def add_accounts(self, payload):
        payload = payload if isinstance(payload, dict) else {}
        platform = str(payload.get("platform") or "instagram").strip().lower()
        groups = _parse_usernames(payload.get("usernames"), platform)
        if not groups:
            raise GuiError("Masukkan minimal satu username atau URL profil yang valid.")
        if not hasattr(self.client, "add_accounts"):
            raise GuiError("Client tidak mendukung penambahan akun.", 500)
        results = {}
        errors = []
        total = sum(len(v) for v in groups.values())
        self.emit(logging.INFO, "menghubungkan %d akun: %s" % (
            total, ", ".join("%s×%d" % (p, len(n)) for p, n in groups.items())))
        for plat, names in groups.items():
            try:
                res = self.client.add_accounts(plat, names)
                results[plat] = res if isinstance(res, dict) else {}
            except Exception as exc:  # noqa: BLE001
                errors.append("%s: %s" % (plat, str(exc)[:200]))
                self.emit(logging.ERROR, "link akun gagal (%s): %s" % (plat, exc))
        # refresh the cached list so the table updates immediately
        snapshot = self.refresh_accounts(force=True)
        linked = 0
        on_site = []
        for res in results.values():
            linked += sum(int(res.get(k, 0) or 0)
                          for k in ("added", "reactivated", "already_yours"))
            for name in res.get("on_site") or []:
                on_site.append(str(name))
        if on_site:
            self.emit(logging.WARNING,
                      "akun terhubung ke profil web PR.SOCIAL (bukan API key): %s"
                      % ", ".join(on_site))
        ok = bool(results) and not errors and linked > 0
        if results:
            self.emit(logging.INFO, "link selesai: %s" % ", ".join(
                "%s +%s" % (p, r.get("added", 0)) for p, r in results.items()))
        return {"ok": ok, "results": results, "errors": errors,
                "linked": linked, "on_site": on_site,
                "accounts": snapshot, "groups": groups, "total": total}

    def ig_refresh_state(self):
        with self._ig_refresh_lock:
            return dict(self._ig_refresh)

    def _set_ig_refresh(self, **fields):
        with self._ig_refresh_lock:
            self._ig_refresh.update(fields)

    def refresh_instagram_cookie(self, payload):
        """Start/cancel a GUI-driven headed browser login to refresh IG cookies."""
        from .cookie_import import CookieImportError, normalize_username

        payload = payload if isinstance(payload, dict) else {}
        action = str(payload.get("action") or "start").strip().lower()
        if action == "cancel":
            self._ig_refresh_cancel.set()
            with self._ig_refresh_lock:
                if self._ig_refresh.get("running"):
                    self._ig_refresh["message"] = "Membatalkan login ulang…"
            return {"ok": True, "cancelled": True,
                    "ig_refresh": self.ig_refresh_state()}
        if action != "start":
            raise GuiError("Aksi refresh cookie tidak dikenal.")
        try:
            username = normalize_username(payload.get("username") or "")
        except CookieImportError as exc:
            raise GuiError(str(exc))
        try:
            timeout = max(30, min(int(payload.get("timeout") or 300), 900))
        except (TypeError, ValueError):
            timeout = 300
        with self._ig_refresh_lock:
            if self._ig_refresh.get("running"):
                raise GuiError("Login ulang @%s masih berjalan — selesaikan atau batalkan dulu."
                               % self._ig_refresh.get("username"))
            if is_termux():
                info = browser_runtime_info()
                if not info.get("playwright") or not info.get("chromium"):
                    raise GuiError(
                        "Browser otomatis Termux belum lengkap. Jalankan: %s, lalu restart server."
                        % termux_browser_install_command())
                if not info.get("display"):
                    raise GuiError(
                        "Di Termux, login browser tampil butuh layar X (Termux:X11/VNC) dan "
                        "DISPLAY belum aktif. Alternatif tanpa layar: gunakan Import Cookie IG.")
            self._ig_refresh = {
                "running": True, "username": username,
                "message": "Membuka jendela browser login Instagram…",
                "ok": None, "error": "", "cancelled": False,
                "started_at": time.time(), "finished_at": 0.0,
                "session_file": "", "linked": None,
            }
        self._ig_refresh_cancel.clear()
        thread = threading.Thread(target=self._run_cookie_refresh, args=(username, timeout),
                                  name="ig-cookie-refresh", daemon=True)
        thread.start()
        self.emit(logging.INFO, "login ulang Instagram @%s dimulai — selesaikan login di "
                  "jendela browser yang terbuka" % username)
        return {"ok": True, "started": True, "username": username,
                "ig_refresh": self.ig_refresh_state()}

    def _run_cookie_refresh(self, username, timeout):
        from .cookie_import import (
            ensure_single_account,
            interactive_instagram_login,
            link_instagram_account,
        )

        result = {}
        try:
            result = interactive_instagram_login(
                self.cfg, username, timeout=timeout,
                progress=lambda msg: self._set_ig_refresh(message=msg),
                should_cancel=self._ig_refresh_cancel.is_set)
        except Exception as exc:  # noqa: BLE001
            result = {"ok": False, "error": "login ulang gagal: %s" % str(exc)[:360]}
        if result.get("ok"):
            self._set_ig_refresh(message="Login berhasil — menautkan ke PR.Social…")
            link_res = None
            try:
                if self.client is not None:
                    link_res = link_instagram_account(self.client, username)
                    if link_res.get("linked"):
                        ensure_single_account(self.cfg, username, persist=True)
            except Exception as exc:  # noqa: BLE001
                link_res = {"linked": False, "error": str(exc)[:160]}
            try:
                self.worker.clear_session_issue(username)
            except Exception:  # noqa: BLE001
                pass
            self._health_badge_cache = None
            link_note = ""
            if link_res and link_res.get("linked"):
                link_note = "; PR.Social: %s" % (link_res.get("status") or "tertaut")
            elif link_res and link_res.get("error"):
                link_note = "; PR.Social belum tertaut: %s" % link_res["error"]
            msg = "Sesi @%s diperbarui — worker otomatis melanjutkan akun ini." % username
            if result.get("note"):
                msg += " (%s)" % result["note"]
            self._set_ig_refresh(
                running=False, ok=True, message=msg, finished_at=time.time(),
                session_file=result.get("session_file") or "",
                linked=(link_res or {}).get("linked") if link_res else None,
                error="" if not link_res or link_res.get("linked") or not link_res.get("error")
                else str(link_res.get("error")))
            self.emit(logging.INFO, "login ulang @%s berhasil — cookie diperbarui (%s)%s"
                      % (username, result.get("session_file"), link_note))
        else:
            error = result.get("error") or "login ulang gagal"
            cancelled = bool(result.get("cancelled"))
            self._set_ig_refresh(running=False, ok=False, cancelled=cancelled,
                                 message=error, error=("" if cancelled else error),
                                 finished_at=time.time())
            self.emit(logging.INFO if cancelled else logging.WARNING,
                      "login ulang @%s %s%s" % (username,
                      "dibatalkan" if cancelled else "gagal",
                      "" if cancelled else ": " + error))

    def import_instagram_cookie(self, payload):
        """Import Instagram browser cookies → session 0600 + link + config."""
        from .cookie_import import import_instagram_cookies

        payload = payload if isinstance(payload, dict) else {}
        raw = payload.get("cookies")
        if raw is None:
            raw = payload.get("cookie")
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            raise GuiError("Tempel JSON cookie atau pilih file ekspor terlebih dahulu.")
        username = str(payload.get("username") or "").strip() or None
        verify = str(payload.get("verify", True)).strip().lower() not in (
            "0", "false", "off", "no")
        link = str(payload.get("link", True)).strip().lower() not in (
            "0", "false", "off", "no")
        self.emit(logging.INFO, "import cookie Instagram%s dimulai…" % (
            " @" + username.lstrip("@") if username else ""))
        report = import_instagram_cookies(
            self.client, self.cfg, raw, username=username,
            verify=verify, link=link)
        for item in report.get("results") or []:
            name = item.get("username") or "?"
            if item.get("session_file"):
                try:
                    self.worker.clear_session_issue(name)
                except Exception:  # noqa: BLE001
                    pass
                self._health_badge_cache = None
            if item.get("ok"):
                self.emit(logging.INFO, "import @%s selesai — sesi tersimpan, %s" % (
                    name, "tertaut PR.Social" if item.get("linked") else "belum ditautkan"))
            else:
                self.emit(logging.WARNING, "import @%s gagal: %s" % (
                    name, item.get("error") or "lihat detail"))
        snapshot = self.refresh_accounts(force=True)
        report["accounts"] = snapshot
        return report

    # ------------------------------------------------------------------ #
    # Sesi web PR.Social: deteksi kedaluwarsa, login manual, import aman
    # ------------------------------------------------------------------ #

    def prsocial_session_status(self):
        """Safe PR.Social session status (never includes cookie/token values)."""
        try:
            return pss.inspect_session(self.cfg)
        except Exception as exc:  # noqa: BLE001
            return {
                "found": False, "valid": False, "expired": False,
                "status": "error", "session_file": "", "updated_at": "",
                "updated_ts": 0.0, "expires_at": "", "expires_ts": 0.0,
                "expired_at": "", "expired_since_seconds": None,
                "seconds_remaining": None, "cookie_count": 0,
                "error": "Gagal memeriksa sesi PR.Social (%s)." % type(exc).__name__,
            }

    def prsocial_refresh_state(self):
        with self._prsocial_refresh_lock:
            return dict(self._prsocial_refresh)

    def _set_prsocial_refresh(self, **fields):
        with self._prsocial_refresh_lock:
            self._prsocial_refresh.update(fields)

    def _invalidate_prsocial_caches(self):
        """Drop cached Tools/Wallet/platform/official data after a session renewal."""
        with self._wallet_lock:
            self._wallet_data = None
            self._wallet_fetched_at = 0.0
        with self._tools_lock:
            self._tools_data = None
            self._tools_fetched_at = 0.0
        with self._platforms_lock:
            self._platforms_live = []
            self._platforms_fetched_at = 0.0
            self._platforms_error = None
            self._platforms_source = "catalog"
            self._platforms_loading = False
        with self._official_lock:
            self._official_data = None
            self._official_fetched_at = 0.0
            self._official_error = ""
            self._official_last_log = ""
        try:
            lock = getattr(self.external, "_lock", None)
            if lock is not None:
                with lock:
                    self.external._snapshot = None
                    self.external._snapshot_requested_platforms = None
                    self.external._error = ""
            else:
                self.external._snapshot = None
                self.external._snapshot_requested_platforms = None
        except Exception:  # noqa: BLE001
            pass

    def _refresh_prsocial_dependents(self):
        """Re-fetch live platform, official, and external data after renewal."""
        try:
            self.refresh_platforms(force=True)
        except Exception as exc:  # noqa: BLE001
            self.emit(logging.WARNING, "refresh platform setelah sesi PR.Social gagal: %s"
                      % str(exc)[:160])
        try:
            self.refresh_external()
        except Exception as exc:  # noqa: BLE001
            self.emit(logging.WARNING, "refresh data web setelah sesi PR.Social gagal: %s"
                      % str(exc)[:160])
        try:
            self.refresh_official(force=True, blocking=False, manual=True)
        except Exception as exc:  # noqa: BLE001
            self.emit(logging.WARNING, "refresh scrape setelah sesi PR.Social gagal: %s"
                      % str(exc)[:160])

    def _on_prsocial_session_updated(self, result):
        """Invalidate caches and refresh dependent data in the background."""
        self._invalidate_prsocial_caches()
        self._health_badge_cache = None
        status = self.prsocial_session_status()
        self.emit(logging.INFO,
                  "Sesi PR.Social diperbarui (%s, %d cookie, 0600) — memuat ulang data Tools/Wallet/Worker Web."
                  % (status.get("session_file") or "-",
                     int((result or {}).get("cookie_count") or status.get("cookie_count") or 0)))
        threading.Thread(target=self._refresh_prsocial_dependents, daemon=True,
                         name="prsocial-session-refresh").start()

    def refresh_prsocial_session(self, payload):
        """Start/cancel a GUI-driven headed browser login for PR.Social."""
        payload = payload if isinstance(payload, dict) else {}
        action = str(payload.get("action") or "start").strip().lower()
        if action == "cancel":
            self._prsocial_refresh_cancel.set()
            with self._prsocial_refresh_lock:
                if self._prsocial_refresh.get("running"):
                    self._prsocial_refresh["message"] = "Membatalkan login PR.Social…"
            return {"ok": True, "cancelled": True,
                    "prsocial_refresh": self.prsocial_refresh_state()}
        if action not in ("start", "login", "refresh"):
            raise GuiError("Aksi refresh sesi PR.Social tidak dikenal.")
        try:
            timeout = max(30, min(int(payload.get("timeout") or 300), 900))
        except (TypeError, ValueError):
            timeout = 300
        with self._prsocial_refresh_lock:
            if self._prsocial_refresh.get("running"):
                raise GuiError(
                    "Login PR.Social masih berjalan — selesaikan atau batalkan dulu.")
            if is_termux():
                info = browser_runtime_info()
                if not info.get("playwright") or not info.get("chromium"):
                    raise GuiError(
                        "Browser otomatis Termux belum lengkap. Jalankan: %s, lalu restart server."
                        % termux_browser_install_command())
                if not info.get("display"):
                    raise GuiError(
                        "Di Termux, login browser tampil butuh layar X (Termux:X11/VNC) dan "
                        "DISPLAY belum aktif. Alternatif tanpa layar: gunakan Import Sesi PR.Social.")
            self._prsocial_refresh = {
                "running": True, "mode": "login",
                "message": "Membuka jendela browser login PR.Social…",
                "ok": None, "error": "", "cancelled": False,
                "started_at": time.time(), "finished_at": 0.0,
                "session_file": "", "cookie_count": 0,
            }
        self._prsocial_refresh_cancel.clear()
        thread = threading.Thread(target=self._run_prsocial_refresh,
                                  args=(timeout,), name="prsocial-session-login",
                                  daemon=True)
        thread.start()
        self.emit(logging.INFO,
                  "login ulang sesi web PR.Social dimulai — selesaikan login di jendela browser yang terbuka")
        return {"ok": True, "started": True,
                "prsocial_refresh": self.prsocial_refresh_state()}

    def _run_prsocial_refresh(self, timeout):
        result = {}
        try:
            result = pss.interactive_prsocial_login(
                self.cfg, timeout=timeout,
                progress=lambda msg: self._set_prsocial_refresh(message=msg),
                should_cancel=self._prsocial_refresh_cancel.is_set)
        except Exception as exc:  # noqa: BLE001
            result = {"ok": False, "error": "login PR.Social gagal: %s" % str(exc)[:360]}
        if result.get("ok"):
            self._on_prsocial_session_updated(result)
            status = self.prsocial_session_status()
            msg = ("Sesi PR.Social diperbarui — Tools, Wallet, Worker Web & platform live siap dimuat ulang.")
            if result.get("note"):
                msg += " (%s)" % result["note"]
            self._set_prsocial_refresh(
                running=False, ok=True, mode="login", message=msg,
                finished_at=time.time(),
                session_file=result.get("session_file") or status.get("session_file") or "",
                cookie_count=int(result.get("cookie_count") or status.get("cookie_count") or 0),
                error="")
            self.emit(logging.INFO, "login ulang sesi PR.Social berhasil (%s)"
                      % (result.get("session_file") or status.get("session_file") or "-"))
        else:
            error = result.get("error") or "login PR.Social gagal"
            cancelled = bool(result.get("cancelled"))
            self._set_prsocial_refresh(
                running=False, ok=False, mode="login", cancelled=cancelled,
                message=error, error=("" if cancelled else error),
                finished_at=time.time())
            self.emit(logging.INFO if cancelled else logging.WARNING,
                      "login ulang sesi PR.Social %s%s" % (
                          "dibatalkan" if cancelled else "gagal",
                          "" if cancelled else ": " + error))

    def import_prsocial_session(self, payload):
        """Import PR.Social browser session (storage state/cookie header 0600)."""
        payload = payload if isinstance(payload, dict) else {}
        raw = None
        for key in ("cookies", "cookie", "session", "state", "raw", "text"):
            if payload.get(key) is not None:
                raw = payload.get(key)
                break
        if raw is None or (isinstance(raw, str) and not raw.strip()):
            raise GuiError("Tempel JSON sesi/cookie PR.Social atau pilih file ekspor dulu.")
        with self._prsocial_refresh_lock:
            if self._prsocial_refresh.get("running"):
                raise GuiError(
                    "Login browser PR.Social masih berjalan — batalkan dulu sebelum import.")
        try:
            result = pss.import_prsocial_session(self.cfg, raw)
        except pss.PrsocialSessionError as exc:
            raise GuiError(str(exc)[:260], 400)
        except ValueError as exc:
            raise GuiError(str(exc)[:260], 400)
        except Exception as exc:  # noqa: BLE001
            raise GuiError(("Gagal mengimpor sesi PR.Social: %s" % str(exc)[:200]), 500)
        self._on_prsocial_session_updated(result)
        status = self.prsocial_session_status()
        result["prsocial_session"] = status
        result["prsocial_refresh"] = {
            "running": False, "mode": "import",
            "message": result.get("message") or "Sesi PR.Social diimpor.",
            "ok": True, "error": "", "cancelled": False,
            "started_at": 0.0, "finished_at": time.time(),
            "session_file": result.get("session_file") or "",
            "cookie_count": int(result.get("cookie_count") or 0),
        }
        return result

    def unlink_account(self, payload):
        payload = payload if isinstance(payload, dict) else {}
        platform = str(payload.get("platform") or "").strip().lower()
        username = str(payload.get("username") or "").strip()
        if not platform or not username:
            raise GuiError("Platform dan username wajib diisi.")
        if not hasattr(self.client, "unlink_accounts"):
            raise GuiError("Client tidak mendukung pelepasan akun.", 500)
        self.emit(logging.INFO, "melepas akun @%s (%s)" % (username, platform))
        try:
            res = self.client.unlink_accounts(platform, [username])
        except Exception as exc:  # noqa: BLE001
            self.emit(logging.ERROR, "unlink @%s gagal: %s" % (username, exc))
            raise GuiError("Gagal melepas @%s: %s" % (username, str(exc)[:250]), 502)
        snapshot = self.refresh_accounts(force=True)
        self.emit(logging.INFO, "akun @%s (%s) dilepas" % (username, platform))
        return {"ok": True, "result": res if isinstance(res, dict) else {},
                "accounts": snapshot}

    # ------------------------------------------------------------------ #
    # worker controls + state snapshot
    # ------------------------------------------------------------------ #

    def _write_config_section(self, section, updates):
        """Persist several keys of one config section atomically (0600)."""
        path = getattr(self.cfg, "path", None)
        if not path:
            raise GuiError("Path config.json tidak diketahui — pengaturan tidak disimpan.")
        path = os.path.abspath(path)
        try:
            data = {}
            if os.path.exists(path):
                with open(path, encoding="utf-8") as fh:
                    data = json.load(fh)
                if not isinstance(data, dict):
                    raise ValueError("config.json bukan objek JSON")
            sec = data.get(section)
            if not isinstance(sec, dict):
                sec = {}
                data[section] = sec
            sec.update(updates)
            directory = os.path.dirname(path) or "."
            os.makedirs(directory, exist_ok=True)
            fd, tmp = tempfile.mkstemp(prefix=".config-", dir=directory)
            try:
                os.chmod(tmp, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump(data, fh, indent=2, ensure_ascii=False)
                    fh.write("\n")
                os.replace(tmp, path)
                try:
                    os.chmod(path, 0o600)
                except OSError:
                    pass
            finally:
                if os.path.exists(tmp):
                    try:
                        os.unlink(tmp)
                    except OSError:
                        pass
        except GuiError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise GuiError("Gagal menyimpan config.json: %s" % str(exc)[:200])
        section_data = self.cfg.data.get(section)
        if not isinstance(section_data, dict):
            section_data = {}
            self.cfg.data[section] = section_data
        section_data.update(updates)

    def _set_config_flag(self, section, key, value):
        """Persist one nested config flag to config.json atomically (0600)."""
        self._write_config_section(section, {key: value})

    def control(self, payload):
        payload = payload if isinstance(payload, dict) else {}
        action = str(payload.get("action") or "").strip().lower()
        if action in ("toggle_pause", "pause", "resume"):
            if action == "pause" and not self.worker.is_paused():
                self.worker.toggle_pause()
            elif action == "resume" and self.worker.is_paused():
                self.worker.toggle_pause()
            elif action == "toggle_pause":
                self.worker.toggle_pause()
            return {"ok": True, "paused": self.worker.is_paused()}
        if action == "set_mode":
            name = str(payload.get("mode") or "").strip().lower()
            if name not in ("batch", "single", "traffic"):
                raise GuiError("Mode tidak dikenal: %s" % name)
            raw = payload.get("enabled")
            if isinstance(raw, str):
                enabled = raw.strip().lower() not in ("0", "false", "off", "no", "")
            else:
                enabled = bool(raw)
            self._set_config_flag(name, "enabled", enabled)
            self.emit(logging.INFO, "mode '%s' %s lewat GUI (tersimpan di config.json)" % (
                name, "diaktifkan" if enabled else "dinonaktifkan"))
            return {"ok": True, "mode": name, "enabled": enabled}
        if action == "set_strategy":
            strategy = str(payload.get("strategy") or "").strip().lower()
            if strategy not in STRATEGIES:
                raise GuiError("Strategi tidak dikenal.")
            self.cfg.data.setdefault("batch", {})["strategy"] = strategy
            self.emit(logging.INFO, "service strategy → %s" % strategy)
            return {"ok": True, "strategy": strategy}
        if action == "set_goal":
            raw = payload.get("daily_usd")
            if isinstance(raw, str):
                raw = raw.strip().replace(",", ".")
            try:
                daily = float(raw)
            except (TypeError, ValueError):
                raise GuiError("Target goal harus berupa angka (USD).")
            if not math.isfinite(daily) or daily < 0 or daily > 1000000:
                raise GuiError("Target goal harus di antara 0 dan 1.000.000 USD.")
            daily = round(daily, 4)
            goal_action = str(payload.get("goal_action") or self.cfg.get("goal.action", "notify") or "notify").strip().lower()
            if goal_action not in ("notify", "stop"):
                raise GuiError("Aksi goal tidak dikenal (pakai notify atau stop).")
            self._set_config_flag("goal", "daily_usd", daily)
            self._set_config_flag("goal", "action", goal_action)
            if hasattr(self.worker, "reset_goal_tracking"):
                self.worker.reset_goal_tracking()
            self.emit(logging.INFO, "goal harian %s lewat GUI (aksi: %s, tersimpan di config.json)" % (
                ("diatur ke $%.4f" % daily) if daily > 0 else "dinonaktifkan", goal_action))
            return {"ok": True, "goal": {"daily_usd": daily, "action": goal_action}}
        if action == "cycle_strategy":
            return {"ok": True, "strategy": self.worker.cycle_strategy()}
        if action == "refresh_services":
            return self.refresh_services()
        if action == "refresh_platforms":
            return self.refresh_platforms(force=True)
        raise GuiError("Aksi tidak dikenal: %s" % action)

    def state_snapshot(self):
        w = self.worker
        stats = w.stats
        store = w.store
        with stats.lock:
            session = {
                "earnings": round(stats.earnings, 6),
                "orders_executed": stats.orders_executed,
                "orders_settled": stats.orders_settled,
                "orders_ignored": stats.orders_ignored,
                "orders_on_check": stats.orders_on_check,
                "visits_delivered": stats.visits_delivered,
                "errors": stats.errors,
                "pending_earnings": round(getattr(stats, "pending_earnings", 0.0), 6),
                "by_platform": dict(stats.by_platform),
                "by_account": {k: dict(v) for k, v in stats.by_account.items()},
            }
        today = store.today() if store else {"earned": stats.earnings, "settled": stats.orders_settled}
        all_time = store.all_time() if store else {"earned": stats.earnings}
        tasks = store.list_tasks(300) if store and hasattr(store, "list_tasks") else []
        top_accounts = []
        if store:
            # Gabungkan settlement resmi-lokal (all_time.by_account) dengan tugas
            # on_check yang masih menunggu verifikasi PR.Social. Semua dihitung
            # ulang dari ledger setiap snapshot agar kartu "Kontribusi akun"
            # ikut berubah otomatis saat worker menyelesaikan/mengambil tugas.
            contrib = {}
            with store.lock:
                raw_by_account = ((store.data or {}).get("all_time") or {}).get("by_account") or {}
                for account, info in raw_by_account.items():
                    if not isinstance(info, dict):
                        continue
                    try:
                        earned = float(info.get("earned", 0.0) or 0.0)
                    except (TypeError, ValueError):
                        earned = 0.0
                    contrib[str(account or "?")] = {
                        "account": str(account or "?"),
                        "settled": int(info.get("settled", 0) or 0),
                        "earned": round(earned, 6),
                        "on_check": 0,
                        "pending": 0.0,
                    }
                raw_tasks = list((store.data or {}).get("tasks") or [])
            for task in raw_tasks:
                if not isinstance(task, dict):
                    continue
                if str(task.get("status") or "").lower() != "on_check":
                    continue
                account = str(task.get("account") or "?")
                entry = contrib.setdefault(account, {
                    "account": account, "settled": 0, "earned": 0.0,
                    "on_check": 0, "pending": 0.0,
                })
                entry["on_check"] += 1
                try:
                    reward = float(task.get("reward") or task.get("earned") or 0.0)
                except (TypeError, ValueError):
                    reward = 0.0
                entry["pending"] += reward
            for entry in contrib.values():
                entry["pending"] = round(entry["pending"], 6)
                entry["tasks"] = entry["settled"] + entry["on_check"]
                entry["total"] = round(entry["earned"] + entry["pending"], 6)
            ranked = sorted(
                contrib.values(),
                key=lambda x: (-x["total"], -x["settled"], x["account"]),
            )
            top_accounts = ranked[:8]
        else:
            with stats.lock:
                for account, info in stats.by_account.items():
                    earned = round(float(info.get("earned", 0.0) or 0.0), 6)
                    settled = int(info.get("settled", 0) or 0)
                    top_accounts.append({
                        "account": account, "settled": settled, "earned": earned,
                        "on_check": 0, "pending": 0.0,
                        "tasks": settled, "total": earned,
                    })
            top_accounts.sort(key=lambda x: (-x["total"], -x["settled"], x["account"]))
            top_accounts = top_accounts[:8]
        modes = []
        paused = w.is_paused()
        now = time.time()
        for name in ("batch", "single", "traffic"):
            last = float(w.mode_last.get(name, 0) or 0)
            modes.append({
                "name": name,
                "enabled": bool(self.cfg.get("%s.enabled" % name, True)),
                "cycles": int(w.mode_cycles.get(name, 0) or 0),
                "last": last,
                "ago": (round(now - last, 1) if last else None),
                "paused": paused,
            })
        reg = self.cfg.section("registration")
        imap = reg.get("imap") or {}
        services = self._services()
        with self._state_lock:
            services_error = self._services_error
            services_loading = self._services_loading
        token = str(self.cfg.get("api_token", "") or "")
        worker_alive = self.worker_thread.is_alive() if self.worker_thread else True
        snapshot = {
            "now": now,
            "version": __version__,
            "worker": {
                "alive": bool(worker_alive),
                "paused": paused,
                "mode": self.mode,
                "strategy": str(self.cfg.get("batch.strategy", "round_robin")),
                "uptime": round(stats.uptime(), 1),
                "busy": bool(self._gen_state and self._gen_state.get("running")),
            },
            "stats": {
                "session": session,
                "today": today,
                "all_time": all_time,
                "top_accounts": top_accounts,
                "goal": float(self.cfg.get("goal.daily_usd", 0) or 0),
                "goal_action": str(self.cfg.get("goal.action", "notify") or "notify").lower(),
            },
            "official": self.official_payload(),
            "external": self.external_summary(),
            "tools_auto": self.tools_auto_state(),
            "modes": modes,
            "session_issues": (self.worker.session_issues()
                               if hasattr(self.worker, "session_issues") else []),
            "ig_refresh": self.ig_refresh_state(),
            "prsocial_session": self.prsocial_session_status(),
            "prsocial_refresh": self.prsocial_refresh_state(),
            "browser": browser_runtime_info(),
            "feed": self.feed.snapshot()[-120:],
            "tasks": tasks,
            "services": services,
            "services_error": services_error,
            "services_loading": services_loading,
            "platforms": self.platforms_meta(),
            "accounts": self._accounts_snapshot(),
            "generate": self.generate_view(),
            "platformgen": self.platformgen_snapshot(),
            "config": {
                "path": getattr(self.cfg, "path", None) or "config.json",
                "base_url": self.cfg.get("base_url", ""),
                "state_file": self.cfg.get("state_file", "state.json"),
                "executor_mode": str(self.cfg.get("executor.mode", "auto") or "auto").lower(),
                "token_present": bool(token),
                "api_token_masked": _mask(token),
                "known_platforms": self._platform_list(),
                "registration": {
                    "count": int(reg.get("count", 1) or 1),
                    "username_prefix": str(reg.get("username_prefix", "user") or "user"),
                    "email_mode": str(reg.get("email_mode", "alias") or "alias"),
                    "email_base": str(reg.get("email_base", "") or ""),
                    "email_plus_prefix": str(reg.get("email_plus_prefix", "prs") or "prs"),
                    "email_domain": str(reg.get("email_domain", "") or ""),
                    "email_list_file": str(reg.get("email_list_file", "emails.txt") or "emails.txt"),
                    "referral_code": str(reg.get("referral_code", "") or ""),
                    "verify": str(reg.get("verify", "none") or "none"),
                    "browser_headless": bool(reg.get("browser_headless", True)),
                    "claim_api_key": bool(reg.get("claim_api_key", True)),
                    "output": str(reg.get("output", "registered_accounts.json") or "registered_accounts.json"),
                    "platform_output": str(reg.get("platform_output", "generated_platform_accounts.json") or "generated_platform_accounts.json"),
                    "session_dir": str(reg.get("session_dir", "sessions") or "sessions"),
                    "imap": {
                        "host": str(imap.get("host", "") or ""),
                        "port": int(imap.get("port", 993) or 993),
                        "user": str(imap.get("user", "") or ""),
                        "password_set": bool(imap.get("password")),
                    },
                },
            },
        }
        return snapshot

    def diagnose_health(self):
        """Analisa kesehatan sistem, worker, akun, layanan & keamanan (read-only)."""
        from .instagram_executor import instagram_session_path, load_storage_state, resolve_session_dir

        snap = self.state_snapshot()
        now = float(snap.get("now") or time.time())
        cfg_snap = snap.get("config") or {}
        reg = cfg_snap.get("registration") or {}
        imap = reg.get("imap") or {}
        worker = snap.get("worker") or {}
        modes = list(snap.get("modes") or [])
        accounts_wrap = snap.get("accounts") or {}
        accounts = list(accounts_wrap.get("accounts") or [])
        session_issues = list(snap.get("session_issues") or [])
        issue_map = {}
        for issue in session_issues:
            key = str(issue.get("username") or "").lower()
            if key:
                issue_map[key] = issue
        executor = str(cfg_snap.get("executor_mode") or "auto").lower()

        def mode_of(path):
            try:
                return os.stat(path).st_mode & 0o777
            except OSError:
                return None

        def age_text(seconds):
            seconds = max(0, int(seconds or 0))
            if seconds < 60:
                return "%ds lalu" % seconds
            if seconds < 3600:
                return "%dm lalu" % (seconds // 60)
            if seconds < 86400:
                return "%.1f jam lalu" % (seconds / 3600.0)
            return "%d hari lalu" % (seconds // 86400)

        def add_check(cid, title, state, detail, hint="", fix=None):
            item = {"id": cid, "title": title, "state": state, "detail": detail}
            if hint:
                item["hint"] = hint
            if fix:
                if isinstance(fix, dict):
                    item["fix"] = dict(fix)
                elif len(fix) > 2 and fix[2]:
                    item["fix"] = {"label": fix[0], "view": fix[1], "action": fix[2][0],
                                   "target": fix[2][1]}
                else:
                    item["fix"] = {"label": fix[0], "view": fix[1]}
            return item

        groups = []

        # ------------------------------ sistem ------------------------------ #
        system_checks = []
        token_present = bool(cfg_snap.get("token_present"))
        if token_present:
            system_checks.append(add_check(
                "token", "Token PR.Social", "ok",
                "Aktif dan tersimpan: %s" % (cfg_snap.get("api_token_masked") or "••••")))
        else:
            system_checks.append(add_check(
                "token", "Token PR.Social", "bad",
                "Token belum diatur — GUI/worker tidak bisa memanggil API PR.Social.",
                "Generate akun PR.SOCIAL atau tempel API key di config.json.",
                ("Buka Generate Akun", "generate")))
        ps_sess = snap.get("prsocial_session") or {}
        if ps_sess.get("valid"):
            system_checks.append(add_check(
                "prsocial_session", "Sesi web PR.Social", "ok",
                "Aktif%s." % (
                    (" · berakhir " + str(ps_sess.get("expires_at")))
                    if ps_sess.get("expires_at") else "")))
        elif ps_sess.get("expired"):
            system_checks.append(add_check(
                "prsocial_session", "Sesi web PR.Social", "bad",
                "Kedaluwarsa sejak %s — Tools, Wallet, Worker Web & sinkron platform gagal dimuat."
                % (ps_sess.get("expired_at") or ps_sess.get("expires_at") or "sebelumnya"),
                "Klik Perbarui Sesi PR.Social (login manual di browser) atau Import Sesi PR.Social di banner atas."))
        else:
            system_checks.append(add_check(
                "prsocial_session", "Sesi web PR.Social", "bad",
                ps_sess.get("error") or "Sesi web PR.Social belum ditemukan.",
                "Klik Perbarui Sesi PR.Social atau Import Sesi PR.Social di banner atas."))
        base_url = str(cfg_snap.get("base_url") or "").strip()
        if base_url:
            secure = base_url.lower().startswith("https://")
            system_checks.append(add_check(
                "base_url", "Endpoint API", "ok" if secure else "warn",
                base_url,
                "" if secure else "Gunakan URL HTTPS agar token tidak lewat koneksi polos."))
        browser_info = browser_runtime_info()
        pw_ok = bool(browser_info.get("playwright"))
        termux = bool(browser_info.get("termux"))
        if pw_ok:
            if termux and not browser_info.get("chromium"):
                system_checks.append(add_check(
                    "playwright", "Playwright", "bad" if executor == "instagram" else "warn",
                    "Playwright Termux terpasang, tetapi Chromium Termux belum ditemukan.",
                    termux_browser_hint()))
            else:
                detail = "Siap dipakai untuk aksi Instagram & browser otomatis."
                if termux:
                    detail = ("Termux: Playwright + %s siap untuk aksi Instagram & "
                              "Worker Web live." % os.path.basename(browser_info.get("chromium") or "Chromium"))
                system_checks.append(add_check(
                    "playwright", "Playwright", "ok", detail))
        else:
            need = executor == "instagram"
            if termux:
                detail = ("Playwright Termux belum terpasang — aksi Instagram & "
                          "Worker Web live belum bisa berjalan.")
                hint = termux_browser_hint()
            else:
                detail = ("Playwright tidak tersedia — aksi like/follow & browser otomatis "
                          "tidak bisa berjalan.")
                hint = "Jalankan: pip install playwright && python -m playwright install chromium"
            system_checks.append(add_check(
                "playwright", "Playwright", "bad" if need else "warn",
                detail, hint))
        if executor == "instagram":
            system_checks.append(add_check(
                "executor", "Executor", "ok",
                "instagram — like/follow dijalankan nyata lewat browser + sesi IG tersimpan."))
        elif executor == "manual":
            system_checks.append(add_check(
                "executor", "Executor", "warn",
                "manual — worker tidak mengeksekusi like/follow otomatis.",
                "Set executor.mode = instagram di config.json lalu restart GUI."))
        else:
            system_checks.append(add_check(
                "executor", "Executor", "warn",
                "auto — order hanya dicatat & dilaporkan sehingga pembayaran $0.00.",
                "Set executor.mode = instagram di config.json lalu restart GUI."))
        if imap.get("password_set"):
            system_checks.append(add_check(
                "imap", "Verifikasi email (IMAP)", "ok",
                "Aktif — %s@%s:%s" % (imap.get("user") or "akun", imap.get("host") or "-",
                                      imap.get("port") or 993)))
        else:
            system_checks.append(add_check(
                "imap", "Verifikasi email (IMAP)", "info",
                "Belum diatur — opsional, hanya perlu bila generate akun butuh OTP email.",
                "Isi pengaturan IMAP di halaman Generate Akun bila diperlukan.",
                ("Buka Generate Akun", "generate")))
        groups.append({"id": "sistem", "label": "Sistem & Koneksi", "icon": "i-server",
                       "checks": system_checks})

        # ------------------------------ worker ------------------------------ #
        worker_checks = []
        alive = bool(worker.get("alive"))
        paused = bool(worker.get("paused"))
        uptime = float(worker.get("uptime") or 0)
        strategy = str(worker.get("strategy") or "").replace("_", " ")
        if alive:
            up_h = int(uptime // 3600)
            up_m = int((uptime % 3600) // 60)
            up_s = int(uptime % 60)
            worker_checks.append(add_check(
                "alive", "Proses worker", "ok",
                "Aktif · uptime %02d:%02d:%02d · strategi %s." % (up_h, up_m, up_s, strategy)))
        else:
            worker_checks.append(add_check(
                "alive", "Proses worker", "bad",
                "Worker berhenti — tidak ada order yang diproses.",
                "Mulai ulang GUI atau tekan Lanjutkan di Dashboard.",
                ("Buka Dashboard", "dashboard")))
        if alive and paused:
            worker_checks.append(add_check(
                "state", "Status worker", "info",
                "Dijeda — tidak mengambil order baru sampai dilanjutkan.",
                "Tekan tombol play di topbar atau Lanjutkan di Dashboard.",
                ("Buka Dashboard", "dashboard")))
        elif alive:
            worker_checks.append(add_check(
                "state", "Status worker", "ok",
                "Berjalan — siap mengambil & mengeksekusi order."))
        enabled_modes = [str(m.get("name") or "") for m in modes if m.get("enabled")]
        if enabled_modes:
            worker_checks.append(add_check(
                "modes", "Mode aktif", "ok",
                ", ".join(x.capitalize() for x in enabled_modes) + " aktif."))
        else:
            worker_checks.append(add_check(
                "modes", "Mode aktif", "warn",
                "Tidak ada mode (Batch/Single/Traffic) yang aktif — worker tidak akan mengambil order.",
                "Aktifkan minimal satu mode di Dashboard.",
                ("Buka Dashboard", "dashboard")))
        if "single" in enabled_modes:
            effective = [a for a in accounts if a.get("single_effective")]
            if effective:
                worker_checks.append(add_check(
                    "single_accounts", "Akun mode single", "ok",
                    "%d akun efektif: %s." % (
                        len(effective),
                        ", ".join("@" + str(a.get("username") or "?") for a in effective[:6]))))
            else:
                worker_checks.append(add_check(
                    "single_accounts", "Akun mode single", "warn",
                    "Mode single aktif tetapi tidak ada akun efektif (belum dipilih / worker akun dimatikan / status bukan active).",
                    "Pilih akun di halaman Akun Sosial dan pastikan sakelar worker-nya aktif.",
                    ("Buka Akun Sosial", "accounts")))
        if session_issues:
            worker_checks.append(add_check(
                "sessions", "Sesi Instagram", "bad",
                "%d sesi ditolak: %s." % (
                    len(session_issues),
                    "; ".join("@%s — %s" % (i.get("username") or "?", i.get("reason") or "kedaluwarsa")
                              for i in session_issues[:5])),
                "Selesaikan verifikasi di Instagram lalu Perbarui Cookie / Import Cookie IG.",
                ("Perbaiki Sesi", "accounts")))
        else:
            worker_checks.append(add_check(
                "sessions", "Sesi Instagram", "ok",
                "Tidak ada sesi Instagram yang ditolak worker."))
        if alive and not paused and enabled_modes:
            stalled = []
            last_bits = []
            for mode in modes:
                if not mode.get("enabled"):
                    continue
                name = str(mode.get("name") or "")
                interval = self.cfg.get("%s.poll_interval_seconds" % name,
                                        30 if name == "batch" else 20 if name == "single" else 60)
                try:
                    interval = max(5, int(interval or 20))
                except (TypeError, ValueError):
                    interval = 20
                cycles = int(mode.get("cycles") or 0)
                ago = mode.get("ago")
                if cycles and ago is not None and float(ago) > max(120, interval * 4):
                    stalled.append("%s terakhir %s" % (name, age_text(ago)))
                elif not cycles and uptime > max(120, interval * 4):
                    stalled.append("%s belum ada siklus" % name)
                if ago is not None:
                    last_bits.append("%s %s" % (name, age_text(ago)))
            if stalled:
                worker_checks.append(add_check(
                    "cycles", "Aktivitas siklus", "warn",
                    "Mode tampak tertunda: " + "; ".join(stalled) + ".",
                    "Cek log di Dashboard / pastikan koneksi & layanan tersedia.",
                    ("Buka Dashboard", "dashboard")))
            elif last_bits:
                worker_checks.append(add_check(
                    "cycles", "Aktivitas siklus", "ok",
                    "Siklus terakhir: " + ", ".join(last_bits) + "."))
        groups.append({"id": "worker", "label": "Worker", "icon": "i-activity",
                       "checks": worker_checks})

        # ------------------------------ akun & sesi ------------------------------ #
        account_cards = []
        for acc in accounts:
            username = str(acc.get("username") or "")
            key = username.lower()
            status = str(acc.get("status") or "active").lower()
            enabled = bool(acc.get("worker_enabled", True))
            check_status = str(acc.get("check_status") or "").lower()
            notes = []
            has_bad = False
            has_warn = False

            if status != "active":
                notes.append({"tone": "bad", "text": "Status akun di PR.Social: %s." % status})
                has_bad = True
            if not enabled:
                notes.append({"tone": "info", "text": "Dinonaktifkan dari worker (disengaja lewat sakelar akun)."})
            if check_status == "failed":
                reason = str(acc.get("check_reason") or "tidak diketahui")
                if enabled:
                    notes.append({"tone": "bad", "text": "Pemeriksaan PR.Social gagal (%s) — akun kemungkinan tidak tersedia di Instagram." % reason})
                    has_bad = True
                else:
                    notes.append({"tone": "warn", "text": "Pemeriksaan PR.Social gagal (%s) — akun sedang nonaktif di worker." % reason})
                    has_warn = True
            elif check_status in ("ok", "verified", "active", "pass", "passed"):
                notes.append({"tone": "ok", "text": "Pemeriksaan PR.Social: %s." % check_status})
            elif check_status == "none":
                notes.append({"tone": "info", "text": "Pemeriksaan PR.Social belum dijalankan (none)."})
            elif check_status:
                notes.append({"tone": "info", "text": "Status pemeriksaan PR.Social: %s." % check_status})

            issue = issue_map.get(key)
            if issue:
                notes.append({"tone": "bad", "text": "Sesi Instagram ditolak worker: %s." % (issue.get("reason") or "perlu perbarui cookie")})
                has_bad = True

            if executor == "instagram":
                path = instagram_session_path(self.cfg, username)
                try:
                    st = os.stat(path)
                except OSError:
                    st = None
                if st is None:
                    if enabled:
                        notes.append({"tone": "bad", "text": "File sesi Instagram belum ada — impor/perbarui cookie."})
                        has_bad = True
                    else:
                        notes.append({"tone": "info", "text": "File sesi Instagram belum ada (akun nonaktif)."})
                else:
                    fmode = st.st_mode & 0o777
                    if fmode & 0o077:
                        notes.append({"tone": "warn", "text": "Izin file sesi longgar (%04o); disarankan 0600." % fmode})
                        has_warn = True
                    if st.st_size == 0:
                        notes.append({"tone": "bad", "text": "File sesi Instagram kosong (0 byte) — perbarui cookie."})
                        has_bad = True
                    else:
                        try:
                            state = load_storage_state(path, username=username)
                        except Exception as exc:  # noqa: BLE001
                            notes.append({"tone": "bad", "text": "File sesi Instagram tidak valid: %s." % str(exc)[:110]})
                            has_bad = True
                        else:
                            cookies = [c for c in (state.get("cookies") or []) if isinstance(c, dict)]
                            sid = [c for c in cookies if c.get("name") == "sessionid" and c.get("value")]
                            if not sid:
                                notes.append({"tone": "bad", "text": "Cookie sessionid Instagram tidak ditemukan — impor ulang cookie."})
                                has_bad = True
                            else:
                                exp = sid[0].get("expires")
                                try:
                                    exp = float(exp) if exp not in (None, "") else -1.0
                                except (TypeError, ValueError):
                                    exp = -1.0
                                updated = age_text(now - st.st_mtime)
                                if exp > 0 and exp <= now:
                                    notes.append({"tone": "bad", "text": "Cookie sessionid sudah kedaluwarsa — perbarui cookie."})
                                    has_bad = True
                                elif exp > 0 and exp <= now + 3 * 86400:
                                    notes.append({"tone": "warn", "text": "Cookie sessionid akan kedaluwarsa kurang dari 3 hari lagi."})
                                    has_warn = True
                                else:
                                    notes.append({"tone": "ok", "text": "Sesi Instagram valid (%d cookie, diperbarui %s)." % (len(cookies), updated)})

            if not notes:
                notes.append({"tone": "ok", "text": "Tidak ada masalah terdeteksi untuk akun ini."})
            notes.sort(key=lambda n: {"bad": 0, "warn": 1, "info": 2, "ok": 3}.get(n["tone"], 9))
            if has_bad:
                card_state, card_label = "bad", "Bermasalah"
            elif has_warn:
                card_state, card_label = "warn", "Perlu perhatian"
            elif not enabled:
                card_state, card_label = "off", "Nonaktif"
            else:
                card_state, card_label = "ok", "Sehat"
            account_cards.append({
                "username": username,
                "platform": str(acc.get("platform") or ""),
                "state": card_state,
                "label": card_label,
                "status": status,
                "worker_enabled": enabled,
                "single_selected": bool(acc.get("single_selected")),
                "single_effective": bool(acc.get("single_effective")),
                "check_status": check_status,
                "tasks_completed": int(acc.get("tasks_completed") or 0),
                "notes": notes,
            })

        account_checks = []
        has_acc_error = accounts_wrap.get("error")
        if has_acc_error:
            account_checks.append(add_check(
                "accounts_load", "Data akun", "bad",
                "Gagal memuat akun dari PR.Social: %s" % has_acc_error,
                "Buka Akun Sosial lalu muat ulang / periksa token & koneksi.",
                ("Buka Akun Sosial", "accounts")))
        elif not accounts_wrap.get("loaded"):
            account_checks.append(add_check(
                "accounts_load", "Data akun", "warn",
                "Data akun belum dimuat (masih memuat atau belum tersinkron).",
                "Buka halaman Akun Sosial untuk memuat data terbaru.",
                ("Buka Akun Sosial", "accounts")))
        elif not accounts:
            account_checks.append(add_check(
                "accounts_load", "Data akun", "bad",
                "Belum ada akun yang terhubung ke PR.Social.",
                "Hubungkan akun lewat halaman Akun Sosial.",
                ("Buka Akun Sosial", "accounts")))
        else:
            active_n = len([a for a in accounts if str(a.get("status") or "active") == "active"])
            disabled_n = len(account_cards) - len([c for c in account_cards if c["worker_enabled"]])
            updated_at = float(accounts_wrap.get("updated_at") or 0)
            extra = " · data diperbarui %s" % age_text(now - updated_at) if updated_at else ""
            account_checks.append(add_check(
                "accounts_load", "Data akun", "ok" if active_n else "bad",
                "%d akun terhubung · %d aktif · %d nonaktif worker%s." % (
                    len(accounts), active_n, disabled_n, extra),
                "" if active_n else "Tidak ada akun aktif — periksa status akun di PR.Social.",
                None if active_n else ("Buka Akun Sosial", "accounts")))
        bad_cards = [c for c in account_cards if c["state"] == "bad"]
        warn_cards = [c for c in account_cards if c["state"] == "warn"]
        if bad_cards:
            account_checks.append(add_check(
                "accounts_health", "Kesehatan akun", "bad",
                "%d akun bermasalah: %s." % (
                    len(bad_cards), ", ".join("@" + c["username"] for c in bad_cards)),
                "Perbaiki sesi/akun yang bermasalah di halaman Akun Sosial.",
                ("Buka Akun Sosial", "accounts")))
        elif warn_cards:
            account_checks.append(add_check(
                "accounts_health", "Kesehatan akun", "warn",
                "%d akun perlu perhatian: %s." % (
                    len(warn_cards), ", ".join("@" + c["username"] for c in warn_cards)),
                "Lihat detail akun di bawah / halaman Akun Sosial.",
                ("Buka Akun Sosial", "accounts")))
        elif account_cards:
            account_checks.append(add_check(
                "accounts_health", "Kesehatan akun", "ok",
                "Semua %d akun dalam kondisi baik." % len(account_cards)))
        groups.append({"id": "akun", "label": "Akun & Sesi", "icon": "i-users",
                       "checks": account_checks})

        # ------------------------------ layanan & platform ------------------------------ #
        service_checks = []
        services = list(snap.get("services") or [])
        svc_error = snap.get("services_error")
        if svc_error:
            service_checks.append(add_check(
                "services", "Layanan API", "warn" if services else "bad",
                "Gagal memuat layanan: %s" % svc_error,
                "Klik refresh di halaman Tugas & Layanan untuk mencoba lagi.",
                ("Buka Tugas & Layanan", "services")))
        elif not services:
            service_checks.append(add_check(
                "services", "Layanan API", "warn",
                "Daftar layanan kosong — belum ada layanan yang bisa diambil worker.",
                "Muat ulang layanan di halaman Tugas & Layanan.",
                ("Buka Tugas & Layanan", "services")))
        else:
            service_checks.append(add_check(
                "services", "Layanan API", "ok",
                "%d layanan tersedia untuk worker." % len(services)))
        meta = snap.get("platforms") or {}
        live_n = int(meta.get("live_count") or 0)
        catalog_n = int(meta.get("catalog_count") or 0)
        p_err = meta.get("error")
        fetched = float(meta.get("fetched_at") or 0)
        if p_err and live_n == 0:
            service_checks.append(add_check(
                "platforms", "Platform live", "warn",
                "Sinkronisasi live gagal: %s" % p_err,
                "Perbarui Sesi PR.Social atau Import Sesi PR.Social di banner atas, lalu klik Sync platform."))
        elif live_n > 0:
            bits = "%d platform live · katalog %d" % (live_n, catalog_n)
            stale = fetched and (now - fetched) > 6 * 3600
            service_checks.append(add_check(
                "platforms", "Platform live",
                "info" if stale else "ok",
                bits + (" · sinkron %s" % age_text(now - fetched) if fetched else ""),
                "Data live sudah lama; klik Sync platform untuk memperbarui." if stale else ""))
        else:
            service_checks.append(add_check(
                "platforms", "Platform live", "info",
                "Memakai katalog bawaan (%d platform); data live PR.Social belum tersinkron." % catalog_n,
                "Klik Sync platform di topbar; bila sesi PR.Social kedaluwarsa, Perbarui/Import Sesi PR.Social di banner atas."))
        groups.append({"id": "layanan", "label": "Layanan & Platform", "icon": "i-globe",
                       "checks": service_checks})

        # ------------------------------ aktivitas & pembayaran ------------------------------ #
        activity_checks = []
        stats = snap.get("stats") or {}
        session = stats.get("session") or {}
        today = stats.get("today") or {}
        settled = int(session.get("orders_settled") or 0)
        on_check = int(session.get("orders_on_check") or 0)
        ignored = int(session.get("orders_ignored") or 0)
        errors = int(session.get("errors") or 0)
        detail = "Sesi ini: %d settled · %d on_check · %d ignored · %d error · pendapatan %s." % (
            settled, on_check, ignored, errors, "$%.4f" % float(session.get("earnings") or 0))
        state = "warn" if (errors > 0 and settled == 0) else "info"
        hint = ""
        if ignored > 0 and settled == 0:
            hint = "Banyak order ignored/on_check — cek Tugas Saya & status akun."
        elif errors > 0:
            hint = "Ada error saat memproses order — cek log Dashboard / Tugas Saya."
        activity_checks.append(add_check(
            "orders", "Ringkasan order", state, detail, hint,
            ("Lihat Tugas Saya", "tasks")))
        goal = float(stats.get("goal") or 0)
        if goal > 0:
            earned_today = float(today.get("earned") or 0)
            pct = min(100.0, max(0.0, earned_today / goal * 100.0)) if goal else 0.0
            activity_checks.append(add_check(
                "goal", "Goal harian", "info",
                "Target $%.4f · hari ini $%.4f (%.1f%%) · aksi saat tercapai: %s." % (
                    goal, earned_today, pct, stats.get("goal_action") or "notify")))
        else:
            activity_checks.append(add_check(
                "goal", "Goal harian", "info",
                "Target harian nonaktif (0). Atur lewat kartu Goal di Dashboard."))
        groups.append({"id": "aktivitas", "label": "Aktivitas & Pembayaran", "icon": "i-tasks",
                       "checks": activity_checks})

        # ------------------------------ keamanan & penyimpanan ------------------------------ #
        security_checks = []
        cfg_path = str(cfg_snap.get("path") or "config.json")
        cfg_mode = mode_of(cfg_path)
        if cfg_mode is None:
            security_checks.append(add_check(
                "config_file", "File config", "warn",
                "File config tidak ditemukan di %s." % cfg_path,
                "Pastikan GUI dijalankan dari folder proyek atau path config benar."))
        elif cfg_mode & 0o077:
            security_checks.append(add_check(
                "config_file", "File config", "warn",
                "Izin longgar (%04o) — file berisi token & password." % cfg_mode,
                "Klik Perbaiki izin untuk chmod 0600 otomatis, atau jalankan manual: chmod 600 %s" % cfg_path,
                ("Perbaiki izin (0600)", None, ("chmod600", "config"))))
        else:
            security_checks.append(add_check(
                "config_file", "File config", "ok",
                "Izin aman (%04o) · %s." % (cfg_mode, cfg_path)))
        session_dir = resolve_session_dir(self.cfg)
        session_files = []
        session_loose = []
        try:
            for name in sorted(os.listdir(session_dir)):
                if not name.endswith(".json"):
                    continue
                spath = os.path.join(session_dir, name)
                if not os.path.isfile(spath):
                    continue
                smode = mode_of(spath)
                session_files.append(name)
                if smode is not None and smode & 0o077:
                    session_loose.append("%s (%04o)" % (name, smode))
        except OSError:
            session_files = []
        if session_loose:
            security_checks.append(add_check(
                "session_files", "File sesi browser", "warn",
                "Izin longgar: %s." % ", ".join(session_loose[:6]),
                "Klik Perbaiki izin untuk mengubah semua file sesi ke 0600 secara otomatis.",
                ("Perbaiki izin (0600)", None, ("chmod600", "sessions"))))
        elif session_files:
            security_checks.append(add_check(
                "session_files", "File sesi browser", "ok",
                "%d file sesi tersimpan dengan izin 0600." % len(session_files)))
        else:
            security_checks.append(add_check(
                "session_files", "File sesi browser", "info",
                "Belum ada file sesi browser di folder sesi."))
        state_path = str(cfg_snap.get("state_file") or "state.json")
        state_mode = mode_of(state_path)
        if state_mode is None:
            security_checks.append(add_check(
                "state_file", "File state", "info",
                "Belum ada file state (%s) — akan dibuat saat worker berjalan." % state_path))
        elif state_mode & 0o077:
            security_checks.append(add_check(
                "state_file", "File state", "warn",
                "Izin longgar (%04o) — berisi riwayat order & earnings." % state_mode,
                "Klik Perbaiki izin untuk chmod 0600 otomatis, atau jalankan manual: chmod 600 %s" % state_path,
                ("Perbaiki izin (0600)", None, ("chmod600", "state"))))
        else:
            security_checks.append(add_check(
                "state_file", "File state", "ok",
                "Izin aman (%04o) · %s." % (state_mode, state_path)))
        cred_existing = []
        cred_loose = []
        for label, rel in (("kredensial platform", reg.get("platform_output")),
                           ("akun PR.Social terdaftar", reg.get("output"))):
            rel = str(rel or "").strip()
            if not rel:
                continue
            cm = mode_of(rel)
            if cm is None:
                continue
            cred_existing.append(label)
            if cm & 0o077:
                cred_loose.append("%s (%04o)" % (rel, cm))
        if cred_loose:
            security_checks.append(add_check(
                "cred_files", "File kredensial", "warn",
                "Izin longgar: %s." % ", ".join(cred_loose),
                "Klik Perbaiki izin untuk mengubah file kredensial ke 0600 secara otomatis.",
                ("Perbaiki izin (0600)", None, ("chmod600", "creds"))))
        elif cred_existing:
            security_checks.append(add_check(
                "cred_files", "File kredensial", "ok",
                "Tersimpan aman (0600): %s." % ", ".join(cred_existing)))
        else:
            security_checks.append(add_check(
                "cred_files", "File kredensial", "info",
                "Belum ada file kredensial tersimpan."))
        groups.append({"id": "keamanan", "label": "Keamanan & Penyimpanan", "icon": "i-shield",
                       "checks": security_checks})

        # ------------------------------ ringkasan ------------------------------ #
        summary = {"ok": 0, "warn": 0, "bad": 0, "info": 0, "checks": 0}
        for group in groups:
            states = []
            for c in group["checks"]:
                st = c.get("state")
                if st in summary:
                    summary[st] += 1
                summary["checks"] += 1
                states.append(st)
            if "bad" in states:
                worst = "bad"
            elif "warn" in states:
                worst = "warn"
            elif "ok" in states:
                worst = "ok"
            else:
                worst = "info"
            group["state"] = worst
        if summary["bad"]:
            overall, overall_label = "bad", "Bermasalah"
        elif summary["warn"]:
            overall, overall_label = "warn", "Ada peringatan"
        else:
            overall, overall_label = "ok", "Sistem sehat"
        score = max(0, min(100, 100 - summary["bad"] * 15 - summary["warn"] * 5))
        pieces = []
        if summary["bad"]:
            pieces.append("%d masalah" % summary["bad"])
        if summary["warn"]:
            pieces.append("%d peringatan" % summary["warn"])
        if not pieces:
            pieces.append("tidak ada masalah")
        overall_message = "%s · %d pemeriksaan lulus dari %d." % (
            ", ".join(pieces), summary["ok"], summary["checks"])
        account_summary = {"total": len(account_cards), "ok": 0, "warn": 0, "bad": 0, "off": 0}
        for c in account_cards:
            account_summary[c["state"]] = account_summary.get(c["state"], 0) + 1
        return {
            "ok": True,
            "generated_at": now,
            "version": __version__,
            "overall": overall,
            "overall_label": overall_label,
            "overall_message": overall_message,
            "score": score,
            "summary": summary,
            "groups": groups,
            "accounts": account_cards,
            "account_summary": account_summary,
        }

    def health_badge(self):
        """Ringkasan ringan diagnosa untuk dot peringatan di tombol Diagnosa."""
        now = time.time()
        cached = self._health_badge_cache
        if cached and (now - cached[0]) < 1.5:
            return dict(cached[1])
        try:
            diag = self.diagnose_health()
        except Exception as exc:  # noqa: BLE001
            badge = {"score": None, "overall": "info",
                     "overall_label": "Diagnosa tidak tersedia",
                     "warn": 0, "bad": 0, "issues": 0, "error": str(exc)[:160]}
        else:
            summary = diag.get("summary") or {}
            badge = {
                "score": diag.get("score"),
                "overall": diag.get("overall"),
                "overall_label": diag.get("overall_label"),
                "warn": int(summary.get("warn") or 0),
                "bad": int(summary.get("bad") or 0),
                "issues": len(diag.get("issues") or []),
            }
        self._health_badge_cache = (now, badge)
        return dict(badge)

    def fix_diagnose(self, payload):
        """Perbaiki temuan diagnosa yang aman dilakukan otomatis (chmod 0600)."""
        from .instagram_executor import resolve_session_dir

        action = str((payload or {}).get("action") or "").strip().lower()
        target = str((payload or {}).get("target") or "").strip().lower()
        if action != "chmod600":
            raise GuiError("Aksi diagnosa tidak dikenal.")
        if target not in ("config", "state", "sessions", "creds", "all"):
            raise GuiError("Target diagnosa tidak dikenal.")
        reg = self.cfg.section("registration")
        candidates = []
        if target in ("config", "all"):
            candidates.append(str(getattr(self.cfg, "path", None) or "config.json"))
        if target in ("state", "all"):
            candidates.append(str(self.cfg.get("state_file", "state.json") or "state.json"))
        if target in ("sessions", "all"):
            session_dir = resolve_session_dir(self.cfg)
            try:
                for name in sorted(os.listdir(session_dir)):
                    spath = os.path.join(session_dir, name)
                    if name.endswith(".json") and os.path.isfile(spath):
                        candidates.append(spath)
            except OSError:
                pass
        if target in ("creds", "all"):
            for rel in (reg.get("platform_output"), reg.get("output")):
                rel = str(rel or "").strip()
                if rel:
                    candidates.append(rel)
        fixed = []
        failed = []
        seen = set()
        for path in candidates:
            if path in seen:
                continue
            seen.add(path)
            if not os.path.isfile(path):
                continue
            try:
                before = os.stat(path).st_mode & 0o777
                os.chmod(path, 0o600)
                after = os.stat(path).st_mode & 0o777
                if after & 0o077:
                    failed.append({"file": os.path.basename(path), "error": "izin masih %04o" % after})
                else:
                    fixed.append({"file": os.path.basename(path),
                                  "before": "%04o" % before, "after": "%04o" % after})
            except OSError as exc:
                failed.append({"file": os.path.basename(path), "error": str(exc)[:120]})
        if not fixed and not failed:
            return {"ok": False, "error": "File tidak ditemukan — tidak ada yang diperbaiki.",
                    "fixed": [], "failed": []}
        message = "%d file diubah ke izin 0600." % len(fixed)
        if failed:
            message += " %d file gagal diubah." % len(failed)
        self._health_badge_cache = None
        return {"ok": not failed, "message": message, "fixed": fixed, "failed": failed}

    def request_shutdown(self):
        self._ig_refresh_cancel.set()
        self._prsocial_refresh_cancel.set()
        self.shutdown_event.set()
        self._official_wake.set()
        try:
            self.external.shutdown()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.tools_auto.stop()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.worker.stop()
        except Exception:  # noqa: BLE001
            pass


class GuiServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class GuiHandler(BaseHTTPRequestHandler):
    server_version = "PRSocialGUI/" + __version__

    def log_message(self, fmt, *args):
        # keep terminal clean; logs go to the GUI feed
        return

    @property
    def backend(self):
        return self.server.backend

    def _send_json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False, default=str).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def _send_static(self, filename, content_type):
        path = os.path.join(WEB_DIR, filename)
        try:
            with open(path, "rb") as fh:
                body = fh.read()
        except OSError:
            self._send_json({"ok": False, "error": "asset missing: %s" % filename}, 404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _read_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        if length > 1_000_000:
            raise GuiError("Payload terlalu besar.", 413)
        raw = self.rfile.read(length)
        try:
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise GuiError("JSON tidak valid.")
        if not isinstance(data, dict):
            raise GuiError("Payload harus JSON object.")
        return data

    def do_GET(self):
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            if path in STATIC_FILES:
                filename, content_type = STATIC_FILES[path]
                self._send_static(filename, content_type)
                return
            if path == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
                return
            if path == "/api/state":
                snap = self.backend.state_snapshot()
                snap["health"] = self.backend.health_badge()
                self._send_json(snap)
                return
            if path == "/api/prsocial-session":
                self._send_json({
                    "ok": True,
                    "prsocial_session": self.backend.prsocial_session_status(),
                    "prsocial_refresh": self.backend.prsocial_refresh_state(),
                })
                return
            if path == "/api/diagnose":
                self._send_json(self.backend.diagnose_health())
                return
            if path == "/api/accounts":
                query = parse_qs(parsed.query)
                snapshot = self.backend._accounts_snapshot()
                if query.get("refresh") or not snapshot["loaded"]:
                    snapshot = self.backend.refresh_accounts(force=True)
                self._send_json(snapshot)
                return
            if path == "/api/services":
                query = parse_qs(parsed.query)
                if query.get("refresh"):
                    result = self.backend.refresh_services()
                    self._send_json(result)
                else:
                    self._send_json({"ok": True, "services": self.backend._services()})
                return
            if path == "/api/platforms":
                query = parse_qs(parsed.query)
                if query.get("refresh"):
                    self._send_json(self.backend.refresh_platforms(force=True))
                else:
                    self._send_json(self.backend.platforms_payload())
                return
            if path == "/api/platformgen/history":
                self._send_json(self.backend.platformgen_view())
                return
            if path == "/api/generate/history":
                self.backend.reload_history()
                self._send_json(self.backend.generate_view())
                return
            if path == "/api/external/socials":
                self._send_json({"ok": True, "web_socials": self.backend.external_socials()})
                return
            if path == "/api/external/tasks":
                self._send_json({"ok": True, "external": self.backend.external_snapshot()})
                return
            if path == "/api/tools/snapshot":
                query = parse_qs(parsed.query)
                refresh = bool(query.get("refresh"))
                self._send_json({"ok": True, "tools": self.backend.tools_snapshot(refresh=refresh)})
                return
            if path == "/api/tools/auto":
                self._send_json({"ok": True, "auto": self.backend.tools_auto_state()})
                return
            if path == "/api/wallet/snapshot":
                query = parse_qs(parsed.query)
                refresh = bool(query.get("refresh"))
                self._send_json({"ok": True, "wallet": self.backend.wallet_snapshot(refresh=refresh)})
                return
            self._send_json({"ok": False, "error": "not found"}, 404)
        except BrokenPipeError:
            pass
        except Exception as exc:  # noqa: BLE001
            logging.getLogger("prsocial.gui").exception("GET %s failed", path)
            self._send_json({"ok": False, "error": str(exc)[:300]}, 500)

    def do_POST(self):
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            payload = self._read_json()
            if path == "/api/control":
                result = self.backend.control(payload)
            elif path == "/api/diagnose/fix":
                result = self.backend.fix_diagnose(payload)
            elif path == "/api/accounts/add":
                result = self.backend.add_accounts(payload)
            elif path == "/api/accounts/import-cookie":
                result = self.backend.import_instagram_cookie(payload)
            elif path == "/api/accounts/refresh-cookie":
                result = self.backend.refresh_instagram_cookie(payload)
            elif path == "/api/accounts/unlink":
                result = self.backend.unlink_account(payload)
            elif path == "/api/accounts/toggle":
                result = self.backend.set_account_worker(payload)
            elif path == "/api/accounts/single":
                result = self.backend.set_account_single(payload)
            elif path == "/api/generate/start":
                result = self.backend.start_generate(payload)
            elif path == "/api/generate/activate":
                result = self.backend.activate_token(payload)
            elif path == "/api/platformgen/start":
                result = self.backend.start_platform_generate(payload)
            elif path == "/api/platformgen/delete":
                result = self.backend.delete_platform_generate(payload)
            elif path == "/api/platformgen/stop":
                result = self.backend.stop_platform_generate(payload)
            elif path == "/api/platformgen/signup":
                result = self.backend.signup_platform_generate(payload)
            elif path in ("/api/prsocial-session/start", "/api/prsocial-session/refresh"):
                result = self.backend.refresh_prsocial_session(payload)
            elif path == "/api/prsocial-session/cancel":
                payload = dict(payload or {})
                payload["action"] = "cancel"
                result = self.backend.refresh_prsocial_session(payload)
            elif path == "/api/prsocial-session/import":
                result = self.backend.import_prsocial_session(payload)
            elif path == "/api/prsocial/refresh":
                official = self.backend.refresh_official(force=True, blocking=False, manual=True)
                result = {"ok": True, "official": official}
            elif path == "/api/prsocial/auto":
                result = self.backend.set_official_auto(payload)
            elif path == "/api/external/refresh":
                result = {"ok": True,
                          "external": self.backend.refresh_external()}
            elif path == "/api/external/plan":
                result = self.backend.plan_external(payload)
            elif path == "/api/external/preview":
                result = self.backend.external_preview(payload)
            elif path == "/api/external/run":
                result = self.backend.external_run(payload)
            elif path == "/api/external/stop":
                result = self.backend.external_stop(payload)
            elif path == "/api/external/auto/start":
                result = self.backend.external_auto_start(payload)
            elif path == "/api/external/auto/stop":
                result = self.backend.external_auto_stop(payload)
            elif path == "/api/external/live":
                result = self.backend.external_set_live(payload)
            elif path == "/api/external/session/connect":
                result = self.backend.external_session_connect(payload)
            elif path == "/api/external/session/cancel":
                result = self.backend.external_session_cancel(payload)
            elif path == "/api/external/session/clear":
                result = self.backend.external_session_clear(payload)
            elif path == "/api/external/session/import":
                result = self.backend.external_session_import(payload)
            elif path == "/api/tools/account-action":
                result = self.backend.tools_account_action(payload)
            elif path == "/api/tools/auto/start":
                result = self.backend.tools_auto_start(payload)
            elif path == "/api/tools/auto/stop":
                result = self.backend.tools_auto_stop(payload)
            elif path == "/api/wallet/withdraw":
                result = self.backend.wallet_withdraw(payload)
            elif path == "/api/wallet/address":
                result = self.backend.wallet_address_save(payload)
            elif path == "/api/wallet/address/confirm":
                result = self.backend.wallet_address_confirm(payload)
            elif path == "/api/wallet/address/cancel":
                result = self.backend.wallet_address_cancel(payload)
            elif path == "/api/shutdown":
                self.backend.request_shutdown()
                result = {"ok": True, "message": "Mematikan aplikasi…"}
            else:
                self._send_json({"ok": False, "error": "not found"}, 404)
                return
            self._send_json(result)
        except GuiError as exc:
            extra = {"ok": False, "error": exc.message}
            code = getattr(exc, "code", "")
            if code:
                extra["code"] = code
            details = getattr(exc, "details", None)
            if isinstance(details, dict) and details:
                extra["details"] = details
            self._send_json(extra, exc.status)
        except BrokenPipeError:
            pass
        except Exception as exc:  # noqa: BLE001
            logging.getLogger("prsocial.gui").exception("POST %s failed", path)
            self._send_json({"ok": False, "error": str(exc)[:400]}, 500)


# --------------------------------------------------------------------------- #
# launcher
# --------------------------------------------------------------------------- #

def find_chromium():
    """Locate a Chromium/Brave/Chrome executable for the dedicated app window."""
    env_path = os.environ.get("PRSOCIAL_CHROMIUM")
    if env_path and os.path.isfile(env_path):
        return env_path
    patterns = [
        os.path.expanduser("~/.cache/ms-playwright/chromium-*/chrome-linux*/chrome"),
        os.path.expanduser("~/.cache/ms-playwright/chromium-*/chrome-linux*/chrome-linux*/chrome"),
    ]
    candidates = []
    for pattern in patterns:
        candidates.extend(glob.glob(pattern))
    candidates = [p for p in candidates if os.path.isfile(p) and os.access(p, os.X_OK)]
    if candidates:
        candidates.sort(key=lambda p: os.path.getmtime(p), reverse=True)
        return candidates[0]
    for _label, exe in automatable_browsers():
        if exe and os.path.isfile(exe) and os.access(exe, os.X_OK):
            return exe
    return None


def launch_ui(url, app_window=True):
    """Open the GUI. Returns a Popen handle when an app window is launched."""
    if is_termux():
        opener = shutil.which("termux-open-url")
        if opener:
            try:
                subprocess.Popen([opener, url], stdout=subprocess.DEVNULL,
                                 stderr=subprocess.DEVNULL, start_new_session=True)
                return None
            except OSError:
                pass
        try:
            webbrowser.open(url, new=2)
        except Exception:  # noqa: BLE001
            pass
        return None
    if not app_window:
        try:
            webbrowser.open(url, new=2)
        except Exception:  # noqa: BLE001
            pass
        return None
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        try:
            webbrowser.open(url, new=2)
        except Exception:  # noqa: BLE001
            pass
        return None
    chromium = find_chromium()
    if not chromium:
        try:
            webbrowser.open(url, new=2)
        except Exception:  # noqa: BLE001
            pass
        return None
    profile_dir = tempfile.mkdtemp(prefix="prsocial-gui-")
    args = [
        chromium,
        "--app=" + url,
        "--user-data-dir=" + profile_dir,
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        "--disable-sync",
        "--disable-features=Translate,MediaRouter",
        "--window-size=1380,900",
        "--class=prsocial-gui",
    ]
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        args.append("--no-sandbox")
    try:
        return subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True)
    except OSError:
        try:
            webbrowser.open(url, new=2)
        except Exception:  # noqa: BLE001
            pass
        return None


def run_gui(cfg, client=None, mode=None, host="127.0.0.1", port=0,
            open_browser=True, app_window=True):
    """Run the worker + local GUI server until the window/app is closed."""
    if client is None:
        from .api import PrSocialClient
        client = PrSocialClient(
            cfg.get("api_token", ""),
            base_url=cfg.get("base_url"),
            rpm=cfg.get("requests_per_minute", 55),
            timeout=cfg.get("timeout_seconds", 30),
        )
    mode = (mode or cfg.get("mode", "all")).lower()
    worker = Worker(client, cfg)
    feed = FeedHandler(max(200, int(cfg.get("gui.feed_lines", 200) or 200)))
    root = logging.getLogger()
    old_handlers = root.handlers[:]
    root.handlers = [feed]

    backend = GuiBackend(worker, feed, mode, client=client)
    backend.reload_history()
    server = GuiServer((host, port), GuiHandler)
    server.backend = backend
    actual_host = host if host not in ("0.0.0.0", "::") else "127.0.0.1"
    actual_port = server.server_address[1]
    url = "http://%s:%d/" % (actual_host, actual_port)

    worker_thread = threading.Thread(target=worker.run, args=(mode, False),
                                     daemon=True, name="gui-worker")
    backend.worker_thread = worker_thread
    server_thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.2},
                                     daemon=True, name="gui-http")

    def monitor_shutdown():
        backend.shutdown_event.wait()
        try:
            server.shutdown()
        except Exception:  # noqa: BLE001
            pass

    threading.Thread(target=monitor_shutdown, daemon=True, name="gui-shutdown").start()
    threading.Thread(target=backend.initial_load, daemon=True, name="gui-prewarm").start()
    backend.start_official_loop()
    worker_thread.start()
    server_thread.start()

    print("auto-pr-social GUI  →  %s" % url)
    if not cfg.get("api_token"):
        print("  (API token belum diatur — daftar/generate akun atau isi config.json)")
    if not open_browser:
        print("  Buka URL di atas di browser; tekan Ctrl+C untuk berhenti.")
    else:
        print("  Tutup jendela aplikasi atau tekan Ctrl+C untuk berhenti.")

    proc = None
    try:
        if open_browser:
            proc = launch_ui(url, app_window=app_window)
        while not backend.shutdown_event.wait(0.3):
            if proc is not None and proc.poll() is not None:
                backend.request_shutdown()
                break
    except KeyboardInterrupt:
        pass
    finally:
        backend.request_shutdown()
        try:
            server.shutdown()
        except Exception:  # noqa: BLE001
            pass
        server.server_close()
        worker_thread.join(timeout=5)
        server_thread.join(timeout=2)
        root.handlers = old_handlers
        try:
            print()
            print(worker.stats.summary())
        except Exception:  # noqa: BLE001
            pass
