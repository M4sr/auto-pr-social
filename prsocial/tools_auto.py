"""Autonomous controller for the PR.Social ``/tools`` cabinet (Alat PR.Social).

Three autonomous sections, each respecting the PR.Social rules (work may be
automated only with the tools of the Tools section; programs must not answer
the task checks for the user):

* **Jelajah / PR Surf** — polls the official queue read-only, tracks progress
  and limits, and opens the *official* PR Surf page in the user's own default
  browser when the next site is ready (``surf_auto_open``).  The visit itself
  and every human/anti-bot check are still done by the user; this controller
  never automates or bypasses those checks.
* **Web Worker Telegram** — applies one small guarded policy to linked
  accounts through the same confirmed official account actions the Tools page
  uses: auto-resume accounts stuck in ``paused`` once ``worker_resume_after_seconds``
  has elapsed.  Nothing else is modified automatically.
* **Aplikasi Android / PR Surf app** — read-only monitor: version changes,
  device-count limits and "app off" states are detected and logged, never
  changed from here.

Sanitization: only whitelisted aggregates, domains and short messages leave
this module.  Tokens, cookies, e-mail addresses, phone numbers and raw server
messages are never stored in state or events.
"""

import copy
import logging
import re
import threading
import time
import webbrowser

from .prsocial_tools import fetch_tools_snapshot, perform_account_action

log = logging.getLogger("prsocial.tools_auto")

SECTION_SURF = "surf"
SECTION_WORKER = "worker"
SECTION_APP = "app"

_EVENT_LIMIT = 60
_DOMAIN_RE = re.compile(r"^[a-z0-9.-]{1,80}$")


class ToolsAutoError(RuntimeError):
    """Raised when the auto controller cannot start or is already running."""


def _clean_domain(value):
    text = str(value or "").strip().lstrip("@").lower()
    if not text:
        return ""
    if not _DOMAIN_RE.match(text):
        return ""
    return text[:80]


def _to_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _to_float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _to_bool(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    return str(value or "").strip().lower() in ("1", "true", "yes", "on")


def _iso_now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


class ToolsAutoController:
    """Background autonomy for the three PR.Social tools (read-safe actions)."""

    def __init__(self, cfg, emit=None, fetch=None, action=None, opener=None,
                 on_snapshot=None):
        self.cfg = cfg
        self._emit = emit if callable(emit) else (lambda level, msg: None)
        self._fetch = fetch or self._default_fetch
        self._action = action or self._default_action
        self._opener = opener or webbrowser.open
        self._on_snapshot = on_snapshot if callable(on_snapshot) else None
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread = None
        self._paused_since = {}
        self._state = self._fresh_state()

    # ------------------------------------------------------------------ #
    # dependencies / options
    # ------------------------------------------------------------------ #

    def _default_fetch(self, cfg, timeout=20):
        return fetch_tools_snapshot(cfg, timeout=timeout)

    def _default_action(self, cfg, account_id, action, confirm=False, timeout=20):
        return perform_account_action(
            cfg, account_id, action, confirm=confirm, timeout=timeout)

    def _num_option(self, key, default, minimum, maximum):
        try:
            value = float(self.cfg.get("tools_auto." + key, default))
        except (TypeError, ValueError):
            value = float(default)
        return max(minimum, min(maximum, value))

    def options(self):
        return {
            "surf_auto_open": _to_bool(self.cfg.get("tools_auto.surf_auto_open", True)),
            "surf_poll_seconds": self._num_option("surf_poll_seconds", 30, 10, 3600),
            "surf_open_cooldown_seconds": self._num_option(
                "surf_open_cooldown_seconds", 25, 5, 3600),
            "worker_policy": _to_bool(self.cfg.get("tools_auto.worker_policy", True)),
            "worker_poll_seconds": self._num_option("worker_poll_seconds", 120, 20, 3600),
            "worker_resume_after_seconds": self._num_option(
                "worker_resume_after_seconds", 300, 30, 86400),
            "app_monitor": _to_bool(self.cfg.get("tools_auto.app_monitor", True)),
            "app_poll_seconds": self._num_option("app_poll_seconds", 300, 30, 86400),
        }

    # ------------------------------------------------------------------ #
    # state
    # ------------------------------------------------------------------ #

    def _fresh_state(self):
        return {
            "running": False,
            "stopping": False,
            "started_at": 0.0,
            "started_iso": "",
            "finished_at": 0.0,
            "cycles": 0,
            "message": "Auto Alat PR.Social belum aktif.",
            "last_error": "",
            "next_run_at": 0.0,
            "options": {},
            "sections": {
                SECTION_SURF: {
                    "enabled": True, "poll_seconds": 30, "opened": 0,
                    "last_open_domain": "", "last_open_at": 0.0, "last_run_at": 0.0,
                    "queue_state": "", "next_domain": "", "seen_domain": "",
                    "today_visits": 0, "today_earned": 0.0, "hour_used": 0,
                    "hour_limit": 0, "last_error": "",
                },
                SECTION_WORKER: {
                    "enabled": True, "poll_seconds": 120, "resume_after_seconds": 300,
                    "resumed": 0, "accounts": 0, "paused": 0, "needs_login": 0,
                    "last_run_at": 0.0, "flag": "", "last_error": "",
                },
                SECTION_APP: {
                    "enabled": True, "poll_seconds": 300, "checked": 0,
                    "version": "", "devices": 0, "max_devices": 0,
                    "today_earned": 0.0, "last_run_at": 0.0, "flag": "",
                    "last_error": "",
                },
            },
            "events": [],
            "policy": {
                "sites_auto_opened": True,
                "checks_auto_answered": False,
                "worker_actions_auto": True,
                "app_actions_auto": False,
                "notes": [
                    "Kunjungan PR Surf dan setiap check manusia tetap dikerjakan pengguna sendiri.",
                    "Hanya aksi akun resmi Web Worker (resume) yang boleh otomatis.",
                    "Status aplikasi Android dipantau read-only, tidak diubah otomatis.",
                ],
            },
        }

    def _event(self, section, kind, message):
        with self._lock:
            events = self._state.setdefault("events", [])
            events.append({
                "ts": round(time.time(), 3),
                "iso": _iso_now(),
                "section": str(section or "")[:16],
                "kind": str(kind or "")[:24],
                "message": str(message or "")[:220],
            })
            if len(events) > _EVENT_LIMIT:
                del events[:-_EVENT_LIMIT]

    def _note_error(self, section, message):
        text = str(message or "")[:220]
        with self._lock:
            sec = self._state["sections"].setdefault(section, {})
            sec["last_error"] = text
            self._state["last_error"] = text
        self._event(section, "error", text)

    def state(self):
        with self._lock:
            out = copy.deepcopy(self._state)
        out["running"] = bool(out.get("running"))
        out["stopping"] = bool(out.get("stopping"))
        return out

    # ------------------------------------------------------------------ #
    # lifecycle
    # ------------------------------------------------------------------ #

    def start(self, payload=None):
        payload = payload if isinstance(payload, dict) else {}
        confirm = payload.get("confirm")
        if not (confirm is True
                or str(confirm).lower() in ("true", "1", "yes", "live")):
            raise ToolsAutoError(
                "Konfirmasi diperlukan sebelum menyalakan auto Alat PR.Social.")
        opts = self.options()
        with self._lock:
            alive = bool(self._thread is not None and self._thread.is_alive())
            if self._state.get("running") or self._state.get("stopping") or alive:
                raise ToolsAutoError(
                    "Auto Alat PR.Social masih berjalan — hentikan dulu.")
            self._stop.clear()
            self._paused_since = {}
            fresh = self._fresh_state()
            fresh["running"] = True
            fresh["started_at"] = round(time.time(), 3)
            fresh["started_iso"] = _iso_now()
            fresh["message"] = "Auto Alat PR.Social aktif — antrean, akun & aplikasi dipantau."
            fresh["options"] = opts
            for name, poll in ((SECTION_SURF, opts["surf_poll_seconds"]),
                               (SECTION_WORKER, opts["worker_poll_seconds"]),
                               (SECTION_APP, opts["app_poll_seconds"])):
                fresh["sections"][name]["poll_seconds"] = poll
            fresh["sections"][SECTION_WORKER]["resume_after_seconds"] = \
                opts["worker_resume_after_seconds"]
            fresh["sections"][SECTION_APP]["enabled"] = bool(opts["app_monitor"])
            fresh["sections"][SECTION_SURF]["enabled"] = True
            fresh["sections"][SECTION_WORKER]["enabled"] = True
            self._state = fresh
            thread = threading.Thread(
                target=self._loop, args=(opts,), daemon=True, name="tools-auto")
            self._thread = thread
        thread.start()
        log.info("tools auto: aktif (surf buka otomatis=%s, worker policy=%s, app monitor=%s)",
                 opts["surf_auto_open"], opts["worker_policy"], opts["app_monitor"])
        return self.state()

    def stop(self):
        with self._lock:
            thread = self._thread
            was_running = bool(self._state.get("running")
                               or (thread is not None and thread.is_alive()))
            self._state["stopping"] = True
            self._state["message"] = "Menghentikan auto Alat PR.Social…"
            self._stop.set()
        if thread is not None:
            thread.join(timeout=6.0)
        with self._lock:
            self._state["stopping"] = False
            self._state["running"] = False
            self._state["finished_at"] = round(time.time(), 3)
            self._state["message"] = "Auto Alat PR.Social berhenti."
            self._thread = None
        if was_running:
            log.info("tools auto: berhenti atas permintaan pengguna")
        return self.state()

    # ------------------------------------------------------------------ #
    # loop
    # ------------------------------------------------------------------ #

    def _loop(self, opts):
        stop = self._stop
        try:
            while not stop.is_set():
                now = time.time()
                due = []
                for name in (SECTION_SURF, SECTION_WORKER, SECTION_APP):
                    with self._lock:
                        sec = self._state["sections"][name]
                        if not sec.get("enabled", True):
                            continue
                        last = float(sec.get("last_run_at") or 0)
                        poll = float(sec.get("poll_seconds") or 30)
                    if (now - last) >= poll:
                        due.append(name)
                if due:
                    snap = self._fetch_safe()
                    if snap.get("ok") and self._on_snapshot is not None:
                        try:
                            self._on_snapshot(copy.deepcopy(snap))
                        except Exception:  # noqa: BLE001
                            log.debug("tools auto: callback snapshot gagal", exc_info=True)
                    handlers = {
                        SECTION_SURF: self._surf_cycle,
                        SECTION_WORKER: self._worker_cycle,
                        SECTION_APP: self._app_cycle,
                    }
                    for name in due:
                        try:
                            handlers[name](snap, opts)
                        except Exception as exc:  # noqa: BLE001
                            self._note_error(name, "Siklus %s gagal: %s" % (
                                name, type(exc).__name__))
                    with self._lock:
                        self._state["cycles"] = int(self._state.get("cycles") or 0) + 1
                        if not self._state.get("last_error"):
                            self._state["message"] = (
                                "Auto aktif — siklus #%d selesai."
                                % int(self._state.get("cycles") or 0))
                        polls = [float(s.get("poll_seconds") or 30)
                                 for s in self._state["sections"].values()
                                 if s.get("enabled", True)]
                        self._state["next_run_at"] = round(
                            now + (min(polls) if polls else 30.0), 3)
                if stop.wait(1.0):
                    break
        except Exception as exc:  # noqa: BLE001
            self._note_error(SECTION_SURF, "Auto Alat error: %s" % type(exc).__name__)
        finally:
            with self._lock:
                self._state["running"] = False
                self._state["stopping"] = False
                self._state["finished_at"] = round(time.time(), 3)
                self._state["next_run_at"] = 0.0
                if not self._state.get("message"):
                    self._state["message"] = "Auto Alat PR.Social berhenti."

    def _fetch_safe(self):
        try:
            snap = self._fetch(self.cfg, 20)
        except Exception as exc:  # noqa: BLE001
            snap = {"ok": False, "error": "Gagal memuat Alat PR.Social (%s)."
                    % type(exc).__name__}
        if not isinstance(snap, dict):
            snap = {"ok": False, "error": "Format snapshot Alat tidak dikenal."}
        return snap

    # ------------------------------------------------------------------ #
    # section: Jelajah / PR Surf
    # ------------------------------------------------------------------ #

    def _surf_cycle(self, snap, opts):
        with self._lock:
            sec = self._state["sections"][SECTION_SURF]
            sec["last_run_at"] = round(time.time(), 3)
        if not snap.get("ok"):
            return
        surf = snap.get("surf") if isinstance(snap.get("surf"), dict) else {}
        today = surf.get("today") if isinstance(surf.get("today"), dict) else {}
        limit = surf.get("limit") if isinstance(surf.get("limit"), dict) else {}
        nxt = surf.get("next") if isinstance(surf.get("next"), dict) else {}
        domain = _clean_domain(nxt.get("domain"))
        with self._lock:
            sec["queue_state"] = str(surf.get("state") or "")[:24]
            sec["next_domain"] = domain
            sec["today_visits"] = _to_int(today.get("visits"), 0)
            sec["today_earned"] = _to_float(today.get("earned"), 0.0)
            sec["hour_used"] = _to_int(limit.get("used"), 0)
            sec["hour_limit"] = _to_int(limit.get("hour"), 0)
            prev_domain = str(sec.get("seen_domain") or "")
            if domain and prev_domain and domain != prev_domain:
                sec["seen_domain"] = domain
                moved = True
            elif domain:
                sec["seen_domain"] = domain
                moved = False
            else:
                moved = False
        if moved:
            self._event(SECTION_SURF, "queue_moved",
                        "Antrean PR Surf maju → situs berikutnya: %s." % domain)
        if not opts.get("surf_auto_open", True):
            return
        if not _to_bool(surf.get("open")):
            return
        url = str(snap.get("surf_url") or "").strip()
        if not url.startswith("http"):
            return
        now = time.time()
        cooldown = float(opts.get("surf_open_cooldown_seconds") or 25)
        with self._lock:
            sec = self._state["sections"][SECTION_SURF]
            last_open = float(sec.get("last_open_at") or 0)
            last_domain = str(sec.get("last_open_domain") or "")
        if (now - last_open) < cooldown:
            return
        reopen_after = max(cooldown * 3.0, 120.0)
        if domain and domain == last_domain and (now - last_open) < reopen_after:
            return
        try:
            self._opener(url)
        except Exception as exc:  # noqa: BLE001
            self._note_error(SECTION_SURF, "Gagal membuka PR Surf: %s" % type(exc).__name__)
            return
        with self._lock:
            sec = self._state["sections"][SECTION_SURF]
            sec["opened"] = int(sec.get("opened") or 0) + 1
            sec["last_open_at"] = round(now, 3)
            sec["last_open_domain"] = domain
        self._event(SECTION_SURF, "site_opened",
                    "Buka resmi PR Surf otomatis — antrean berikutnya: %s."
                    % (domain or "situs resmi PR.Social"))

    # ------------------------------------------------------------------ #
    # section: Web Worker Telegram
    # ------------------------------------------------------------------ #

    def _worker_cycle(self, snap, opts):
        with self._lock:
            sec = self._state["sections"][SECTION_WORKER]
            sec["last_run_at"] = round(time.time(), 3)
        if not snap.get("ok"):
            return
        web = snap.get("web") if isinstance(snap.get("web"), dict) else {}
        accounts = web.get("accounts") if isinstance(web.get("accounts"), list) else []
        now = time.time()
        paused_ids = []
        needs_login = 0
        for acc in accounts:
            if not isinstance(acc, dict):
                continue
            acc_id = _to_int(acc.get("id"), 0)
            if acc_id <= 0:
                continue
            status = str(acc.get("status") or "")[:24]
            if status == "needs_login":
                needs_login += 1
            if status == "paused" and _to_bool(acc.get("can_resume")):
                paused_ids.append(acc_id)
        with self._lock:
            sec["accounts"] = len(accounts)
            sec["paused"] = len(paused_ids)
            sec["needs_login"] = needs_login
            for acc_id in list(self._paused_since):
                if acc_id not in paused_ids:
                    self._paused_since.pop(acc_id, None)
            for acc_id in paused_ids:
                self._paused_since.setdefault(acc_id, now)
            flag = "needs_login" if needs_login else "ok"
            changed = sec.get("flag") != flag
            sec["flag"] = flag
        if changed and needs_login:
            self._event(SECTION_WORKER, "needs_login",
                        "%d akun Web Worker butuh login ulang di PR.Social." % needs_login)
        if not opts.get("worker_policy", True):
            return
        resume_after = float(opts.get("worker_resume_after_seconds") or 300)
        for acc_id in paused_ids:
            first = self._paused_since.get(acc_id, now)
            if (now - first) < resume_after:
                continue
            try:
                self._action(self.cfg, acc_id, "resume", confirm=True, timeout=20)
            except Exception as exc:  # noqa: BLE001
                self._note_error(SECTION_WORKER,
                                 "Auto-resume akun #%d gagal: %s" % (acc_id, type(exc).__name__))
                continue
            with self._lock:
                sec = self._state["sections"][SECTION_WORKER]
                sec["resumed"] = int(sec.get("resumed") or 0) + 1
                self._paused_since.pop(acc_id, None)
            self._event(SECTION_WORKER, "resumed",
                        "Auto-resume akun #%d (paused ≥ %.0f detik)."
                        % (acc_id, resume_after))

    # ------------------------------------------------------------------ #
    # section: Aplikasi Android / PR Surf app (read-only monitor)
    # ------------------------------------------------------------------ #

    def _app_cycle(self, snap, opts):
        with self._lock:
            sec = self._state["sections"][SECTION_APP]
            sec["last_run_at"] = round(time.time(), 3)
        if not snap.get("ok"):
            return
        app = snap.get("surf_app") if isinstance(snap.get("surf_app"), dict) else {}
        devices = app.get("devices") if isinstance(app.get("devices"), list) else []
        version = str(app.get("version") or "")[:24]
        max_devices = _to_int(app.get("max_devices"), 0)
        with self._lock:
            sec["checked"] = int(sec.get("checked") or 0) + 1
            sec["devices"] = len(devices)
            sec["max_devices"] = max_devices
            sec["today_earned"] = _to_float(app.get("today"), 0.0)
            prev_version = str(sec.get("version") or "")
            sec["version"] = version
            if not _to_bool(app.get("on")):
                flag = "off"
            elif max_devices > 0 and len(devices) >= max_devices:
                flag = "device_limit"
            else:
                flag = "ok"
            changed = sec.get("flag") != flag
            sec["flag"] = flag
            version_changed = bool(version and prev_version and version != prev_version)
        if version_changed:
            self._event(SECTION_APP, "version_change",
                        "Versi PR Surf app berubah: v%s → v%s." % (prev_version, version))
        if changed and flag == "off":
            self._event(SECTION_APP, "app_off",
                        "Aplikasi PR Worker / PR Surf app sedang nonaktif di PR.Social.")
        if changed and flag == "device_limit":
            self._event(SECTION_APP, "device_limit",
                        "Perangkat PR Surf app mencapai batas (%d perangkat)." % len(devices))
