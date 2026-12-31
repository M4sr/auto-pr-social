"""Live executor engine for the experimental Worker Web pathway (non-IG).

See ``external_sessions.py`` for session storage/login and
``external_adapters.py`` for the per-platform DOM actions.  This module wires
them to the PR.Social web task API, enforces the confirmation gate, verifies
every outcome and records counters only through the separate external ledger.
"""

import base64
import hashlib
import json
import logging
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timezone

from . import prsocial_scrape as ps
from .external_adapters import ADAPTERS, get_adapter, supported_actions
from .external_sessions import (
    DEFAULT_UA,
    PLATFORM_LABELS,
    PLATFORM_SPECS,
    SessionStore,
    has_auth_cookies,
    state_has_auth,
)
from .web_tasks import (
    DEFAULT_LIMIT,
    SUPPORTED_PLATFORMS,
    _get_json,
    _sanitize_error as _sanitize,
    fetch_external_snapshot,
    fetch_socials,
    site_url,
)

log = logging.getLogger("prsocial.external.executor")


_SHOT_MAX = 440 * 1024
_PREP_SHOT_JS = r"""
async (b64) => {
  const SHOT_LONGEST = 1920, SHOT_Q = 0.82, SHOT_MAX = 440 * 1024;
  const bare = async (blob) => {
    const b = new Uint8Array(await blob.arrayBuffer());
    if (b.length < 4 || b[0] !== 0xFF || b[1] !== 0xD8) return blob;
    const keep = [b.subarray(0, 2)];
    let i = 2, cut = false;
    while (i + 4 <= b.length && b[i] === 0xFF && b[i + 1] !== 0xDA) {
      const len = (b[i + 2] << 8) | b[i + 3];
      if (len < 2 || i + 2 + len > b.length) return blob;
      if (b[i + 1] === 0xE1 || b[i + 1] === 0xED || b[i + 1] === 0xFE) cut = true;
      else keep.push(b.subarray(i, i + 2 + len));
      i += 2 + len;
    }
    if (!cut) return blob;
    keep.push(b.subarray(i));
    return new Blob(keep, {type: 'image/jpeg'});
  };
  try {
    const img = new Image();
    img.src = 'data:image/png;base64,' + b64;
    await img.decode();
    const w0 = img.naturalWidth, h0 = img.naturalHeight;
    if (!(w0 > 0 && h0 > 0)) return null;
    const k = Math.min(1, SHOT_LONGEST / Math.max(w0, h0));
    const w = Math.max(1, Math.round(w0 * k)), h = Math.max(1, Math.round(h0 * k));
    const cv = document.createElement('canvas');
    cv.width = w; cv.height = h;
    const g = cv.getContext('2d');
    if (!g) return null;
    g.imageSmoothingEnabled = true;
    g.imageSmoothingQuality = 'high';
    g.fillStyle = '#fff';
    g.fillRect(0, 0, w, h);
    g.drawImage(img, 0, 0, w, h);
    const blobOf = (type) => new Promise((ok) => {
      try { cv.toBlob(ok, type, SHOT_Q); } catch (e) { ok(null); }
    });
    let blob = await blobOf('image/webp');
    if (!blob || blob.type !== 'image/webp') {
      blob = await blobOf('image/jpeg');
      if (blob && blob.type === 'image/jpeg') blob = await bare(blob);
    }
    cv.width = cv.height = 0;
    if (!blob || !/^image\/(webp|jpeg)$/.test(blob.type) || blob.size < 100 || blob.size > SHOT_MAX) return null;
    const buf = new Uint8Array(await blob.arrayBuffer());
    let bin = '';
    for (let i = 0; i < buf.length; i += 0x8000) {
      bin += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000));
    }
    return {ok: true, mime: blob.type, data: btoa(bin)};
  } catch (e) {
    return null;
  }
}
"""


def _is_comment_action(action):
    text = str(action or "").strip().lower()
    return text.startswith("comment") and text != "comment_like"


def _first_text(*values, limit=1000):
    for value in values:
        if value is None:
            continue
        text = str(value).strip()
        if text:
            return text[:limit]
    return ""


def _flag_true(value):
    """Normalize PR.Social boolean-ish flags (bool/int/string)."""
    if isinstance(value, bool):
        return value
    if isinstance(value, (int, float)):
        return value != 0
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on")
    return False


class ExternalExecutorError(Exception):
    """Safe user-facing executor error."""


class ExecutorAuthError(ExternalExecutorError):
    """Session missing/rejected for a platform browser."""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


_STOP_START_CODES = {
    "TASK_IN_PROGRESS": "Masih ada tugas aktif di PR.Social — selesaikan atau hentikan dulu.",
    "COOLDOWN": "PR.Social memberi jeda sebelum tugas berikutnya bisa dimulai.",
    "SLOTS_TAKEN": "Slot tugas web sedang penuh di PR.Social — coba lagi nanti.",
    "DRIP_COOLDOWN": "Jeda drip tugas web PR.Social masih aktif — coba lagi nanti.",
    "DAILY_LIMIT": "Batas harian tugas web PR.Social tercapai.",
    "KIND_DAILY_LIMIT": "Batas harian untuk jenis tugas ini tercapai.",
    "KIND_HOURLY_LIMIT": "Batas per jam untuk jenis tugas ini tercapai.",
    "HOURLY_LIMIT": "Batas per jam tugas web PR.Social tercapai.",
    "NO_SOCIAL_ACCOUNT": "Belum ada akun platform yang tertaut/approved di PR.Social.",
    "INVALID_ACCOUNT": "Akun platform tertaut ditolak PR.Social (belum approved atau bukan milikmu).",
    "NOT_MAIN_ACCOUNT": "PR.Social meminta akun utama untuk tugas ini.",
    "TASKS_PAUSED": "Tugas web PR.Social sedang dijeda.",
    "NETWORK_PAUSED": "Tugas untuk jaringan ini sedang dijeda PR.Social.",
    "SUSPICIOUS": "PR.Social membatasi akun ini sementara karena aktivitas mencurigakan.",
    "PICK_ACCOUNT_REQUIRED": "PR.Social meminta pilih akun platform — muat ulang akun web lalu coba lagi.",
}
# Rate-limit / pause replies from PR.Social start are not executor failures.
# The order stays untouched except for its retry cooldown, and the run ends
# cleanly instead of being reported as GAGAL.
_SOFT_STOP_START_CODES = {
    "DAILY_LIMIT", "HOURLY_LIMIT", "COOLDOWN", "DRIP_COOLDOWN",
    "SLOTS_TAKEN", "TASKS_PAUSED", "NETWORK_PAUSED",
}
# Per-kind limits (e.g. X comments 1/hour, X follows 3/day): only that
# platform+action is paused. The task is marked blocked/skipped (non-fatal)
# and other action kinds continue in the same run.
_KIND_LIMIT_REASONS = {
    "KIND_DAILY_LIMIT": "kind_daily_limit",
    "KIND_HOURLY_LIMIT": "kind_hourly_limit",
}
_START_SKIP_CODES = {
    "NOT_FOUND": "Tugas sudah tidak ditemukan di PR.Social.",
    "ALREADY_CLAIMED": "Tugas sudah diambil orang lain.",
    "MAX_ATTEMPTS": "Batas percobaan tugas ini sudah habis.",
    "NO_COMMENTS": "Tugas komentar sedang tidak tersedia.",
    "OWN_ORDER": "Tugas ini milikmu sendiri.",
    "LEVEL_REQUIRED": "Level akun belum memenuhi syarat tugas.",
    "LEVEL_C": "Level akun belum memenuhi syarat tugas.",
}
# PR.Social's own web UI treats these codes as soft "try again" states
# (too_fast / busy / rechecking / not_found ...), never as a reason to cancel
# a task.  A follow may already be saved on the platform even when the first
# api-check cannot see it yet, so we keep the task pending and recheck it.
_VERIFY_RETRY_CODES = {
    "too_fast", "busy", "rechecking", "rechecking_gh", "checking",
    "not_found", "comment_not_found", "yt_not_found",
}
_VERIFY_KEEP_PENDING = {
    "too_fast", "busy", "rechecking", "rechecking_gh", "checking",
    "not_found", "comment_not_found", "yt_not_found",
    "private", "cooldown", "attempts_exhausted", "yt_hidden", "yt_gone",
}
_VERIFY_REJECT_CODES = {
    "unlinked", "comment_rejected",
}
_VERIFY_DEFAULT_WAIT = {
    "too_fast": 2.0,
    "busy": 3.0,
    "rechecking": 15.0,
    "rechecking_gh": 15.0,
    "checking": 15.0,
    "not_found": 30.0,
    "comment_not_found": 30.0,
    "yt_not_found": 30.0,
    "private": 60.0,
    "yt_hidden": 60.0,
    "yt_gone": 60.0,
    "cooldown": 300.0,
    "attempts_exhausted": 15.0,
}
_VERIFY_REJECT_MESSAGES = {
    "private": "Daftar following akun tertutup/private menurut PR.Social.",
    "cooldown": "PR.Social menahan verifikasi akun ini sementara waktu.",
    "unlinked": "Akun platform dilepas PR.Social karena aksi tidak tersimpan.",
    "attempts_exhausted": "PR.Social tidak bisa memverifikasi aksi setelah beberapa percobaan.",
    "comment_rejected": "Aksi/komentar ditolak verifikasi PR.Social.",
    "not_found": "PR.Social tidak menemukan aksi follow dari akun tertaut.",
    "comment_not_found": "PR.Social tidak menemukan komentar dari akun tertaut.",
    "yt_not_found": "PR.Social tidak menemukan langganan dari akun tertaut.",
    "yt_hidden": "Daftar langganan akun tersembunyi dari PR.Social.",
    "yt_gone": "Channel YouTube akun tertaut tidak ditemukan.",
}
_ACTION_LABELS = {
    "follow": "Follow", "like": "Like", "star": "Star", "fork": "Fork",
    "retweet": "Retweet", "repost": "Repost", "comment": "Comment",
    "comment_custom": "Comment",
    "subscribe": "Subscribe", "join": "Join", "view": "View", "share": "Share",
}


def _iso_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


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


def _normalize_limit(value, default=0):
    """Normalize an execution limit. 0 (or empty/invalid) means unlimited."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return max(0, _to_int(default, 0))
    try:
        number = int(float(value))
    except (TypeError, ValueError):
        return max(0, _to_int(default, 0))
    return max(0, number)


def _normalize_task(raw):
    if not isinstance(raw, dict):
        return None
    try:
        task_id = int(raw.get("id"))
    except (TypeError, ValueError):
        return None
    platform = str(raw.get("platform") or "").strip().lower()
    action = str(raw.get("action") or "").strip().lower()
    if not platform or not action or platform not in PLATFORM_SPECS:
        return None
    target = str(raw.get("target") or raw.get("target_username") or "").strip()[:120]
    label = re.sub(r"\s+", " ", str(raw.get("label") or "")).strip()[:120]
    if not label:
        label = _ACTION_LABELS.get(action, action.title()) + " di " + PLATFORM_LABELS.get(platform, platform)
    return {
        "id": task_id,
        "platform": platform,
        "action": action,
        "label": label,
        "reward": round(max(0.0, _to_float(raw.get("reward"), _to_float(raw.get("worker_reward")))), 6),
        "remaining": max(0, _to_int(raw.get("remaining"))),
        "target": target,
    }


def _choose_account(accounts, platform):
    matches = []
    for acc in accounts or []:
        if not isinstance(acc, dict):
            continue
        if str(acc.get("platform") or "").strip().lower() != platform:
            continue
        if str(acc.get("status") or "").strip().lower() != "approved":
            continue
        matches.append(acc)
    if not matches:
        return None
    defaults = [a for a in matches if a.get("is_default")]
    return (defaults or matches)[0]


class ExecClient:
    """Tiny HTTP client for PR.Social web task endpoints (uses saved session)."""

    def __init__(self, cfg, timeout=20.0, session_path=None):
        self.cfg = cfg
        self.timeout = max(5.0, min(60.0, _to_float(timeout, 20.0)))
        self.site = site_url(cfg)
        path = session_path or ps.find_session_file(cfg)
        if not path:
            raise ExternalExecutorError(
                "Sesi web PR.Social belum ditemukan — klik Perbarui Sesi PR.Social atau Import Sesi PR.Social di GUI.")
        cookie = ps._cookie_header(path)
        if not cookie:
            raise ExternalExecutorError("Cookie sesi PR.Social tidak ditemukan.")
        self._cookie = cookie

    def get_socials(self):
        return fetch_socials(self.site, self._cookie, timeout=self.timeout)

    def snapshot(self, platforms, limit):
        return fetch_external_snapshot(self.cfg, platforms=platforms, limit=limit,
                                       timeout=self.timeout)

    def post_task(self, order_id, endpoint, payload=None):
        if endpoint not in ("start", "api-check", "cancel"):
            raise ExternalExecutorError("Endpoint tugas tidak dikenal.")
        oid = _to_int(order_id, 0)
        if oid <= 0:
            raise ExternalExecutorError("ID tugas tidak valid.")
        path = "/api/tasks/%d/%s" % (oid, endpoint)
        body = json.dumps(payload if isinstance(payload, dict) else {},
                          ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(self.site + path, data=body, method="POST", headers={
            "User-Agent": DEFAULT_UA,
            "Accept": "application/json",
            "Content-Type": "application/json; charset=utf-8",
            "X-Requested-With": "XMLHttpRequest",
            "Origin": self.site.rstrip("/"),
            "Referer": self.site + "/tasks",
            "Cookie": self._cookie,
        })
        status = 0
        raw = b""
        transport_error = False
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                status = int(resp.status)
                raw = resp.read(500_000)
        except urllib.error.HTTPError as exc:
            status = int(exc.code)
            try:
                raw = exc.read(500_000)
            except Exception:  # noqa: BLE001
                raw = b""
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            transport_error = True
            code = "TIMEOUT" if isinstance(exc, TimeoutError) else "OFFLINE"
            return {"ok": False, "status": 0, "code": code, "data": {},
                    "auth": False, "transport_error": True}
        data = {}
        try:
            parsed = json.loads((raw or b"{}").decode("utf-8", "replace"))
            if isinstance(parsed, dict):
                data = parsed
        except ValueError:
            data = {}
        code = str(data.get("code") or data.get("error") or "").strip()
        auth = status in (401, 403) or code in ("NO_SESSION", "BANNED") or (
            status == 401)
        if status >= 300 and code:
            code = _sanitize(code, 80)
        ok = 200 <= status < 300
        return {"ok": ok, "status": status, "code": code[:80], "data": data,
                "auth": auth, "transport_error": transport_error}


    def _parse_http(self, status, raw, transport_error=False, require_data=False):
        data = {}
        try:
            parsed = json.loads((raw or b"{}").decode("utf-8", "replace"))
            if isinstance(parsed, dict):
                data = parsed
        except ValueError:
            data = {}
        code = str(data.get("code") or data.get("error") or "").strip()
        auth = status in (401, 403) or code.upper() in ("NO_SESSION", "BANNED")
        if status >= 300 and code:
            code = _sanitize(code, 80)
        ok = 200 <= status < 300
        if require_data:
            ok = ok and bool(data)
        if 200 <= status < 300 and not data:
            code = "SERVER"
        return {"ok": ok, "status": status, "code": code[:80], "data": data,
                "auth": auth, "transport_error": transport_error}

    def submit_screenshot(self, order_id, data, filename="screenshot.webp",
                          content_type="image/webp", prepared=True, orig_hash=None):
        """Upload a fresh screenshot for a PR.Social web task (multipart)."""
        oid = _to_int(order_id, 0)
        if oid <= 0:
            raise ExternalExecutorError("ID tugas tidak valid.")
        if not isinstance(data, (bytes, bytearray)) or not data:
            return {"ok": False, "status": 0, "code": "NO_FILE", "data": {},
                    "auth": False, "transport_error": False}
        boundary = "----prsocialExt%s" % uuid.uuid4().hex
        safe_name = re.sub(r"[^A-Za-z0-9_.-]", "_",
                           os.path.basename(str(filename or "screenshot.webp"))) or "screenshot.webp"
        safe_type = str(content_type or "image/webp").strip().lower()
        if safe_type not in ("image/webp", "image/jpeg", "image/png"):
            safe_type = "image/webp"
        parts = []
        if prepared and orig_hash:
            for name, value in (("prepared", "1"), ("orig_hash", str(orig_hash))):
                parts.append(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n"
                              % (boundary, name, value)).encode("utf-8"))
        parts.append(("--%s\r\nContent-Disposition: form-data; name=\"screenshot\"; filename=\"%s\"\r\n"
                      "Content-Type: %s\r\n\r\n" % (boundary, safe_name, safe_type)).encode("utf-8"))
        parts.append(bytes(data))
        parts.append(("\r\n--%s--\r\n" % boundary).encode("ascii"))
        body = b"".join(parts)
        path = "/api/tasks/%d/submit" % oid
        req = urllib.request.Request(self.site + path, data=body, method="POST", headers={
            "User-Agent": DEFAULT_UA,
            "Accept": "application/json",
            "Content-Type": "multipart/form-data; boundary=%s" % boundary,
            "Content-Length": str(len(body)),
            "X-Requested-With": "XMLHttpRequest",
            "Origin": self.site.rstrip("/"),
            "Referer": self.site + "/tasks",
            "Cookie": self._cookie,
        })
        status = 0
        raw = b""
        try:
            with urllib.request.urlopen(req, timeout=max(self.timeout, 60.0)) as resp:
                status = int(resp.status)
                raw = resp.read(500_000)
        except urllib.error.HTTPError as exc:
            status = int(exc.code)
            try:
                raw = exc.read(500_000)
            except Exception:  # noqa: BLE001
                raw = b""
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            code = "TIMEOUT" if isinstance(exc, TimeoutError) else "OFFLINE"
            return {"ok": False, "status": 0, "code": code, "data": {},
                    "auth": False, "transport_error": True}
        res = self._parse_http(status, raw, transport_error=False, require_data=True)
        if status == 413:
            res["code"] = "TOO_LARGE"
        return res

    def list_my_tasks(self, status=None, net=None, before=None, src="manual"):
        """Read-only GET /api/cabinet/my-tasks/list for review status polling."""
        params = {"src": str(src or "manual")}
        if status:
            params["st"] = str(status)
        if str(src or "manual") == "manual" and net:
            params["net"] = str(net)
        if before:
            params["before"] = str(before)
        url = self.site + "/api/cabinet/my-tasks/list?" + urllib.parse.urlencode(params)
        req = urllib.request.Request(url, method="GET", headers={
            "User-Agent": DEFAULT_UA,
            "Accept": "application/json",
            "X-Requested-With": "XMLHttpRequest",
            "Referer": self.site + "/my-tasks",
            "Cookie": self._cookie,
        })
        status_code = 0
        raw = b""
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                status_code = int(resp.status)
                raw = resp.read(1_500_000)
        except urllib.error.HTTPError as exc:
            status_code = int(exc.code)
            try:
                raw = exc.read(500_000)
            except Exception:  # noqa: BLE001
                raw = b""
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            code = "TIMEOUT" if isinstance(exc, TimeoutError) else "OFFLINE"
            return {"ok": False, "status": 0, "code": code, "data": {},
                    "auth": False, "transport_error": True}
        return self._parse_http(status_code, raw, transport_error=False, require_data=True)

    def find_my_task(self, order_id, platform=None):
        """Locate one order row in PR.Social My Tasks across review statuses."""
        oid = _to_int(order_id, 0)
        if oid <= 0:
            return {"ok": False, "status": 400, "code": "BAD_ORDER", "data": {},
                    "auth": False, "transport_error": False, "row": None}
        last_data = {}
        for st in ("pending_review", "in_progress", "approved", "rejected"):
            res = self.list_my_tasks(status=st, net=platform)
            if not res.get("ok"):
                out = dict(res)
                out["row"] = None
                return out
            last_data = res.get("data") or {}
            rows = last_data.get("rows") if isinstance(last_data, dict) else []
            for row in (rows or []):
                if not isinstance(row, dict):
                    continue
                if _to_int(row.get("order_id"), 0) == oid:
                    out = dict(res)
                    out["row"] = row
                    out["my_status"] = st
                    return out
        return {"ok": True, "status": 200, "code": "", "data": last_data,
                "auth": False, "transport_error": False, "row": None}


class ExternalWebExecutor:
    """Preview + live execute PR.Social web tasks with browser verification."""

    def __init__(self, cfg, ledger, adapters=None, store=None,
                 client_factory=None, sleep=None):
        self.cfg = cfg
        self.ledger = ledger
        self.adapters = dict(adapters) if adapters is not None else dict(ADAPTERS)
        self.store = store or SessionStore(cfg)
        self._client_factory = client_factory
        self._sleep = sleep or time.sleep
        self._lock = threading.RLock()
        self._recheck_lock = threading.RLock()
        self._pw = None
        self._browser = None
        self._contexts = {}

    # ------------------------------------------------------------------ #
    # config helpers
    # ------------------------------------------------------------------ #
    def _cfg_raw(self, key, default=None):
        try:
            return self.cfg.get(key, default)
        except Exception:  # noqa: BLE001
            return default

    def _cfg_float(self, key, default, lo, hi):
        return max(lo, min(hi, _to_float(self._cfg_raw(key, default), default)))

    def _cfg_int(self, key, default, lo, hi):
        return max(lo, min(hi, _to_int(self._cfg_raw(key, default), default)))

    def _timeout(self):
        return self._cfg_float("external.timeout_seconds", 20.0, 5.0, 60.0)

    def _live_limit(self):
        # 0 = tanpa batas (unlimited); tidak ada clamp atas ke 20 lagi.
        return _normalize_limit(self._cfg_raw("external.live_max_tasks_per_run", 0), 0)

    def _per_platform_limit(self):
        # 0 = semua tugas per platform (tanpa batas); angka > 0 opsional.
        return _normalize_limit(self._cfg_raw("external.max_tasks_per_platform", DEFAULT_LIMIT), DEFAULT_LIMIT)

    def _verify_attempts(self):
        return self._cfg_int("external.live_verify_attempts", 4, 1, 8)

    def _verify_max_seconds(self):
        return self._cfg_float("external.live_verify_max_wait_seconds", 60.0, 2.0, 300.0)

    def _retry_minutes(self):
        return self._cfg_float("external.live_retry_minutes", 30.0, 0.0, 1440.0)

    def _delay_seconds(self):
        return self._cfg_float("external.live_delay_seconds", 6.0, 0.0, 120.0)

    def _action_timeout(self):
        return self._cfg_float("external.live_action_timeout_seconds", 60.0, 5.0, 120.0)

    def _headless(self):
        return bool(self._cfg_raw("external.live_headless", True))

    def _auto_confirm_pending(self):
        return bool(self._cfg_raw("external.auto_confirm_pending", True))

    def configured_platforms(self):
        raw = self._cfg_raw("external.platforms", list(SUPPORTED_PLATFORMS))
        out = []
        if isinstance(raw, (list, tuple)):
            for item in raw:
                slug = str(item or "").strip().lower()
                if slug in self.adapters and slug not in out:
                    out.append(slug)
        return out or [p for p in SUPPORTED_PLATFORMS if p in self.adapters]

    def allow_live_actions(self):
        return bool(self._cfg_raw("external.allow_live_actions", False))

    def enabled(self):
        return bool(self._cfg_raw("external.enabled", True))

    def effective_mode(self):
        if not self.enabled():
            return "off"
        if self.allow_live_actions():
            return "live"
        mode = str(self._cfg_raw("external.mode", "dry_run") or "dry_run").strip().lower()
        return "manual" if mode == "manual" else "dry_run"

    def sessions_status(self, platforms=None):
        wanted = platforms or list(self.adapters.keys())
        out = {}
        for plat in wanted:
            if plat in PLATFORM_SPECS:
                out[plat] = self.store.info(plat)
        return out

    def connected_platforms(self, sessions=None):
        """Configured platforms that currently have a valid browser session."""
        sessions = sessions if isinstance(sessions, dict) else self.sessions_status()
        out = []
        for plat in self.configured_platforms():
            info = sessions.get(plat) or {}
            if isinstance(info, dict) and info.get("valid"):
                out.append(plat)
        return out

    def _emit(self, progress, kind, message, **extra):
        if callable(progress):
            try:
                progress({"kind": kind, "message": str(message)[:300], **extra})
            except Exception:  # noqa: BLE001
                pass

    # ------------------------------------------------------------------ #
    # preview / selection (read-only)
    # ------------------------------------------------------------------ #
    def _platform_filter(self, payload):
        platform = str(payload.get("platform") or "all").strip().lower()
        if platform in ("", "all"):
            return "all"
        if platform not in self.adapters:
            raise ExternalExecutorError("Platform tidak didukung eksekutor Worker Web.")
        return platform

    def _action_filter(self, payload):
        action = str(payload.get("action") or "all").strip().lower()
        return action if action and action != "" else "all"

    def _skip_reason(self, meta, accounts, sessions):
        plat = meta["platform"]
        action = meta["action"]
        adapter = self.adapters.get(plat)
        if adapter is None:
            return "unsupported_platform", "Platform belum didukung eksekutor.", None
        if plat not in self.configured_platforms():
            return "platform_disabled", "Platform dinonaktifkan di config external.platforms.", None
        if action not in adapter.actions:
            return "unsupported_action", "Aksi '%s' belum didukung eksekutor (hanya: %s)." % (
                action, ", ".join(adapter.actions)), None
        if _to_int(meta.get("remaining")) <= 0:
            return "no_remaining", "Kuota tugas sudah habis (sisa 0).", None
        account = _choose_account(accounts, plat)
        label = PLATFORM_LABELS.get(plat, plat)
        if not account:
            return "no_account", "Belum ada akun %s approved di profil web PR.Social." % label, None
        if not account.get("id"):
            return "no_account_id", "ID akun %s tidak ditemukan — muat ulang akun web." % label, account
        sinfo = sessions.get(plat) or self.store.info(plat)
        if not sinfo.get("valid"):
            return "no_session", "Sesi browser %s belum terhubung/valid — hubungkan sesi dulu." % label, account
        url = adapter.build_url(meta)
        if not url and action not in getattr(adapter, "deferred_target_actions", ()):
            return "bad_target", "Target tugas tidak valid untuk aksi %s." % action, account
        rec = self.ledger.task_record(meta["id"])
        if isinstance(rec, dict):
            status = str(rec.get("status") or "")
            if status in ("started", "dom_verified"):
                return "already_active", "Tugas sudah dimulai sebelumnya — cek status sebelum ulang.", account
            if status in ("approved",):
                return "already_approved", "Tugas sudah approved/settled di ledger eksternal.", account
            if status in ("pending_review",):
                return "already_pending", "Tugas sudah dikirim dan menunggu review PR.Social.", account
            if status in ("verify_pending",):
                return "already_pending", "Tugas menunggu pengecekan ulang PR.Social.", account
            last_ts = _to_float(rec.get("last_attempt_ts"), 0.0)
            if last_ts > 0 and (time.time() - last_ts) < self._retry_minutes() * 60.0:
                wait_m = max(1, int(self._retry_minutes() - (time.time() - last_ts) / 60.0))
                return "retry_wait", "Baru diproses/dilewati — tunggu ±%d menit sebelum coba lagi." % wait_m, account
        return "", "", account

    def _evaluate(self, tasks, payload, accounts, sessions, limit):
        action_filter = self._action_filter(payload)
        chosen = []
        skipped = []
        counts = {}
        for raw in tasks or []:
            meta = _normalize_task(raw)
            if not meta:
                continue
            if action_filter != "all" and meta["action"] != action_filter:
                continue
            code, text, account = self._skip_reason(meta, accounts, sessions)
            adapter = self.adapters.get(meta["platform"])
            url = adapter.build_url(meta) if adapter else ""
            item = {
                "task": meta,
                "id": meta["id"],
                "platform": meta["platform"],
                "action": meta["action"],
                "label": meta["label"],
                "reward": meta["reward"],
                "remaining": meta["remaining"],
                "target": meta["target"],
                "url": url,
                "account": str((account or {}).get("username") or ""),
                "account_id": _to_int((account or {}).get("id"), 0) or None,
                "eligible": not code,
                "skip_code": code,
                "skip_reason": text,
            }
            if code:
                skipped.append(item)
                counts[code] = counts.get(code, 0) + 1
            else:
                chosen.append(item)
        chosen.sort(key=lambda it: (-it["reward"], -it["remaining"], it["id"]))
        limit = _normalize_limit(limit, 0)
        if limit > 0:
            picked = chosen[:limit]
            for item in chosen[limit:]:
                item["eligible"] = False
                item["skip_code"] = "limit"
                item["skip_reason"] = "Melewati batas opsional %d tugas per run." % limit
                skipped.append(item)
                counts["limit"] = counts.get("limit", 0) + 1
        else:
            picked = list(chosen)
        skipped.sort(key=lambda it: (it["skip_code"], it["id"]))
        return picked + skipped, picked, counts

    def preview(self, payload):
        if not self.enabled():
            raise ExternalExecutorError("Jalur Worker Web dinonaktifkan (external.enabled=false).")
        payload = payload if isinstance(payload, dict) else {}
        platform = self._platform_filter(payload)
        limit = _normalize_limit(payload.get("limit"), self._live_limit())
        action_filter = self._action_filter(payload)
        sessions = self.sessions_status()
        if platform != "all":
            platforms = [platform]
        else:
            # Only load tasks for platforms whose browser session is connected.
            platforms = self.connected_platforms(sessions)
        snap = fetch_external_snapshot(self.cfg, platforms=platforms,
                                       limit=self._per_platform_limit(),
                                       timeout=self._timeout())
        accounts = list(((snap.get("socials") or {}).get("accounts")) or [])
        out = {
            "ok": bool(snap.get("ok")),
            "mode": self.effective_mode(),
            "live_allowed": bool(self.allow_live_actions()),
            "platform": platform,
            "action": action_filter,
            "limit": limit,
            "filters": {"platform": platform, "action": action_filter, "limit": limit},
            "fetched_at": snap.get("fetched_at"),
            "fetched_iso": snap.get("fetched_iso") or "",
            "items": [],
            "eligible_count": 0,
            "skipped_count": 0,
            "skip_counts": {},
            "pending": self.ledger.pending_summary(
                platform=platform if platform != "all" else None,
                now=time.time()),
            "limits": {
                "live_max_tasks_per_run": self._live_limit(),
                "max_tasks_per_platform": self._per_platform_limit(),
            },
            "sessions": sessions,
            "error": "",
            "message": "",
        }
        if not snap.get("ok"):
            out["error"] = str(snap.get("error") or "Gagal memuat katalog web (read-only).")[:240]
            out["message"] = "Preview gagal memuat katalog web."
            return out
        items, picked, counts = self._evaluate(snap.get("tasks") or [], payload,
                                               accounts, sessions, limit)
        out["items"] = items
        out["eligible_count"] = len(picked)
        out["skipped_count"] = len(items) - len(picked)
        out["skip_counts"] = counts
        out["accounts"] = {
            plat: {
                "username": str(acc.get("username") or ""),
                "id": acc.get("id"),
                "status": str(acc.get("status") or ""),
            }
            for plat in platforms
            for acc in [_choose_account(accounts, plat)] if acc
        }
        if picked:
            out["message"] = ("Preview: %d tugas siap dieksekusi (dari %d dipindai). "
                              "Belum ada aksi yang dikirim.") % (len(picked), len(snap.get("tasks") or []))
        else:
            out["message"] = ("Preview: tidak ada tugas yang bisa dieksekusi saat ini "
                              "(%d tugas dilewati).") % (len(items),)
        return out

    # ------------------------------------------------------------------ #
    # browser management (live)
    # ------------------------------------------------------------------ #
    def _ensure_browser_locked(self):
        if self._browser is not None:
            try:
                if self._browser.is_connected():
                    return self._pw, self._browser
            except Exception:  # noqa: BLE001
                pass
            self._close_browser_locked()
        try:
            from playwright.sync_api import sync_playwright
            from .platform_signup import _launch_browser
        except Exception as exc:  # noqa: BLE001
            raise ExternalExecutorError("Playwright belum terpasang: %s" % _sanitize(exc, 120))
        try:
            pw = sync_playwright().start()
        except Exception as exc:  # noqa: BLE001
            raise ExternalExecutorError("Gagal memulai Playwright: %s" % _sanitize(exc, 120))
        try:
            browser = _launch_browser(pw, self._headless(), log=None)
        except Exception as exc:  # noqa: BLE001
            try:
                pw.stop()
            except Exception:  # noqa: BLE001
                pass
            raise ExternalExecutorError("Browser otomatis gagal dijalankan: %s" % _sanitize(exc, 140))
        self._pw = pw
        self._browser = browser
        return pw, browser

    def _page_for(self, platform):
        adapter = self.adapters.get(platform)
        if adapter is None:
            raise ExecutorAuthError("unsupported_platform", "Platform tidak didukung.")
        try:
            state = self.store.load_state(platform)
        except Exception as exc:  # noqa: BLE001
            raise ExecutorAuthError("session_missing",
                                    "Sesi %s belum ada/tidak valid." % PLATFORM_LABELS.get(platform, platform))
        if not state_has_auth(platform, state):
            label = PLATFORM_LABELS.get(platform, platform)
            if PLATFORM_SPECS.get(platform, {}).get("auth_storage"):
                raise ExecutorAuthError("session_invalid",
                                        "Sesi %s tidak berisi login localStorage." % label)
            raise ExecutorAuthError("session_invalid",
                                    "Sesi %s tidak berisi cookie login." % label)
        path = self.store.session_path(platform)
        try:
            mtime = os.path.getmtime(path)
        except OSError:
            mtime = 0.0
        with self._lock:
            cached = self._contexts.get(platform)
            if cached and cached.get("mtime") == mtime:
                try:
                    if not cached["page"].is_closed():
                        return cached["page"]
                except Exception:  # noqa: BLE001
                    pass
            if cached:
                self._close_context_locked(platform)
            pw, browser = self._ensure_browser_locked()
            try:
                context = browser.new_context(
                    storage_state=state,
                    viewport={"width": 1366, "height": 900},
                    locale="en-US",
                    user_agent=DEFAULT_UA,
                    extra_http_headers={"Accept-Language": "en-US,en;q=0.9"},
                )
                page = context.new_page()
                page.set_default_timeout(int(self._action_timeout() * 1000))
            except Exception as exc:  # noqa: BLE001
                raise ExternalExecutorError("Gagal membuka halaman browser: %s" % _sanitize(exc, 130))
            self._contexts[platform] = {"context": context, "page": page, "mtime": mtime}
            return page

    def _close_context_locked(self, platform):
        cached = self._contexts.pop(platform, None)
        if not cached:
            return
        for key in ("page", "context"):
            try:
                cached[key].close()
            except Exception:  # noqa: BLE001
                pass

    def _close_browser_locked(self):
        for plat in list(self._contexts.keys()):
            self._close_context_locked(plat)
        for attr in ("browser", "pw"):
            obj = getattr(self, "_" + attr, None)
            setattr(self, "_" + attr, None)
            if obj is not None:
                try:
                    (obj.close if attr == "browser" else obj.stop)()
                except Exception:  # noqa: BLE001
                    pass

    def close(self):
        with self._lock:
            self._close_browser_locked()

    def _wait(self, seconds, should_stop=None):
        deadline = time.monotonic() + max(0.0, float(seconds or 0.0))
        while time.monotonic() < deadline:
            if callable(should_stop) and should_stop():
                return False
            left = deadline - time.monotonic()
            self._sleep(min(0.25, max(0.0, left)))
        return not (callable(should_stop) and should_stop())

    # ------------------------------------------------------------------ #
    # live execution
    # ------------------------------------------------------------------ #
    def _client(self):
        if callable(self._client_factory):
            return self._client_factory(self.cfg)
        return ExecClient(self.cfg, timeout=self._timeout())

    def _cancel(self, client, order_id, why):
        # PR.Social's own UI cancels a stuck/abandoned task with an empty JSON
        # body (``{}``); only the YouTube "already subscribed" shortcut sends
        # ``{"why": "already"}``. Sending arbitrary ``why`` values can be
        # ignored/rejected, leaving the order in_progress and blocking the
        # single active-task slot.
        payload = {"why": "already"} if str(why or "") == "already" else {}
        for _ in range(2):
            try:
                res = client.post_task(order_id, "cancel", payload)
                if res.get("ok") or str(res.get("code") or "").upper() == "NOT_ACTIVE":
                    return True
            except Exception:  # noqa: BLE001
                pass
        return False

    def _capture_screenshot(self, page):
        return page.screenshot(type="png")

    def _prepare_screenshot(self, page, raw):
        """Prepare a genuine browser screenshot like PR.Social's web UI.

        Longest side <=1920, WebP q=0.82 (JPEG q=0.82 fallback with metadata
        stripped if WebP is unavailable), must be 100 bytes..440KiB; original
        PNG bytes hashed with SHA-256 as ``orig_hash``. Falls back to the raw
        PNG when canvas conversion is not available or fails the size limits
        (the PR.Social UI does the same if shotPrepare fails).
        """
        if not raw:
            return None
        raw = bytes(raw)
        orig_hash = hashlib.sha256(raw).hexdigest()
        try:
            b64 = base64.b64encode(raw).decode("ascii")
            out = page.evaluate(_PREP_SHOT_JS, b64)
            if isinstance(out, dict) and out.get("ok") and out.get("data"):
                blob = base64.b64decode(out.get("data"))
                mime = str(out.get("mime") or "").lower()
                if mime in ("image/webp", "image/jpeg") and 100 <= len(blob) <= _SHOT_MAX:
                    ext = "webp" if mime == "image/webp" else "jpg"
                    return {
                        "data": blob,
                        "filename": "screenshot.%s" % ext,
                        "content_type": mime,
                        "prepared": True,
                        "orig_hash": orig_hash,
                    }
        except Exception as exc:  # noqa: BLE001
            log.warning("[external] screenshot prepare fallback: %s", _sanitize(exc, 120))
        if len(raw) <= 5 * 1024 * 1024:
            return {
                "data": raw,
                "filename": "screenshot.png",
                "content_type": "image/png",
                "prepared": False,
                "orig_hash": "",
            }
        return None

    def _wait_submit_after(self, meta, started_perf, progress, order_id):
        delay = max(0.0, _to_float(meta.get("submit_after_sec"), 0.0))
        if delay <= 0 or not started_perf:
            return
        remaining = (float(started_perf) + delay) - time.monotonic()
        if remaining > 0.5:
            self._emit(progress, "submit_wait",
                       "Menunggu %.0fs sebelum verifikasi/upload PR.Social…" % remaining,
                       order_id=order_id)
            # The real action is already done; finish this active step even if
            # stop was requested, so the order is not left half-submitted.
            self._wait(remaining)

    def _check_my_task(self, client, order_id, meta, stop, progress):
        """Poll PR.Social My Tasks for a screenshot-review outcome.

        Screenshot tasks are reviewed server-side; api-check does not apply.
        Only an explicit ``approved`` row settles reward, only ``rejected``
        closes as rejected, and pending/in_progress stays pending.
        """
        reward = _to_float(meta.get("reward"), 0.0)
        rec = self.ledger.task_record(order_id) or {}
        submitted = bool(rec.get("screenshot_submitted"))

        def keep_pending(reason, wait_s, message, fatal=False, fatal_kind=""):
            wait_s = max(15, min(3600, int(wait_s)))
            if submitted:
                wait_min = max(1, int((wait_s + 59) / 60))
                self.ledger.record_live_pending_review(
                    order_id, meta=meta, reward=reward, wait_min=wait_min,
                    reason=reason, review_kind="screenshot", message=message,
                    screenshot_submitted=True)
                status = "pending_review"
            else:
                self.ledger.record_live_verify_pending(
                    order_id, meta=meta, reason=reason, wait_seconds=wait_s,
                    verified=False, review_kind="screenshot", screenshot_submitted=False,
                    message=message)
                status = "verify_pending"
            return {"status": status, "reason": reason, "message": message,
                    "fatal": fatal, "fatal_kind": fatal_kind}

        if callable(stop) and stop():
            return keep_pending("stopped", 60,
                                "Dihentikan — status review screenshot dicek ulang nanti.")
        finder = getattr(client, "find_my_task", None)
        if not callable(finder):
            return keep_pending("my_tasks_unavailable", 60,
                                "Klien PR.Social tidak mendukung cek My Tasks — order tetap aktif.",
                                fatal=True, fatal_kind="server")
        try:
            res = finder(order_id, platform=meta.get("platform"))
        except Exception as exc:  # noqa: BLE001
            return keep_pending("offline", 30,
                                "Koneksi gagal saat cek My Tasks: %s" % _sanitize(exc, 100),
                                fatal=True, fatal_kind="offline")
        if not isinstance(res, dict):
            res = {}
        if res.get("auth"):
            return keep_pending("auth", 60,
                                "Sesi web PR.Social kedaluwarsa saat cek My Tasks — simpan ulang sesi.",
                                fatal=True, fatal_kind="auth")
        if res.get("transport_error") or int(res.get("status") or 0) == 0:
            return keep_pending("offline", 30,
                                "Koneksi ke PR.Social terputus saat cek My Tasks.",
                                fatal=True, fatal_kind="offline")
        http_status = int(res.get("status") or 0)
        if http_status >= 500:
            return keep_pending("server", 60,
                                "Server PR.Social error (%d) saat cek My Tasks — dicoba ulang nanti." % http_status,
                                fatal=True, fatal_kind="server")
        if not res.get("ok"):
            code = str(res.get("code") or "").strip().lower()
            if code == "not_active":
                self.ledger.record_live_rejected(
                    order_id, status="not_active", reason="not_active", meta=meta,
                    message="Tugas sudah tidak aktif di PR.Social.")
                return {"status": "rejected", "reason": "not_active",
                        "message": "Tugas sudah tidak aktif di PR.Social.",
                        "fatal": False, "fatal_kind": ""}
            return keep_pending(code or "review_check_failed", 60,
                                "Cek My Tasks gagal (%s) — order tetap aktif, coba lagi nanti."
                                % (code or "error"))
        row = res.get("row") if isinstance(res.get("row"), dict) else None
        if not row:
            # No My Tasks row. Confirm status with PR.Social before assuming
            # the order is still active: stale verify_pending records (e.g.
            # screenshot_upload_failed) would otherwise block every new run
            # forever even after PR.Social closed/expired the order.
            checker = getattr(client, "post_task", None)
            if callable(checker):
                try:
                    chk = checker(order_id, "api-check", {})
                except Exception:  # noqa: BLE001
                    chk = None
                if isinstance(chk, dict):
                    if chk.get("auth"):
                        return keep_pending("auth", 60,
                                            "Sesi web PR.Social kedaluwarsa saat cek status — simpan ulang sesi.",
                                            fatal=True, fatal_kind="auth")
                    chk_status = int(chk.get("status") or 0)
                    if chk.get("transport_error") or chk_status == 0 or chk_status >= 500:
                        return keep_pending("offline" if chk_status == 0 else "server", 30,
                                            "PR.Social belum bisa dicek saat ini — order tetap dicek ulang nanti.",
                                            fatal=True,
                                            fatal_kind="offline" if chk_status == 0 else "server")
                    chk_data = chk.get("data") if isinstance(chk.get("data"), dict) else {}
                    chk_code = str(chk.get("code") or chk_data.get("code") or "").strip().lower()
                    if not chk.get("ok"):
                        if chk_code in ("not_active", "not_found", "state_changed"):
                            self.ledger.record_live_rejected(
                                order_id, status="not_active", reason="not_active", meta=meta,
                                message="Tugas sudah tidak aktif di PR.Social.")
                            return {"status": "rejected", "reason": "not_active",
                                    "message": "Tugas sudah tidak aktif di PR.Social.",
                                    "fatal": False, "fatal_kind": ""}
                    else:
                        if chk_data.get("approved") is True:
                            reward_val = reward
                            if reward_val <= 0:
                                reward_val = _to_float(chk_data.get("reward"), 0.0)
                            self.ledger.record_live_approved(order_id, meta=meta,
                                                             reward=reward_val, verified=True)
                            return {"status": "approved", "reason": "approved",
                                    "message": "Terverifikasi PR.Social (status approved) — reward tercatat di ledger eksternal.",
                                    "fatal": False, "fatal_kind": ""}
                        if chk_data.get("final") is True:
                            self.ledger.record_live_rejected(
                                order_id, status="final", reason="final", meta=meta,
                                message="Tugas ditutup final oleh PR.Social tanpa reward.")
                            return {"status": "rejected", "reason": "final",
                                    "message": "Tugas ditutup final oleh PR.Social tanpa reward.",
                                    "fatal": False, "fatal_kind": ""}
            if submitted:
                return keep_pending("review_pending", 60,
                                    "Screenshot sudah terkirim; PR.Social belum menampilkan status review — dicek ulang otomatis.")
            return keep_pending("screenshot_upload_failed", 60,
                                "Screenshot belum terkirim dan order masih aktif — perlu tindakan manual/ulang.")
        rstatus = str(row.get("status") or "").strip().lower()
        if rstatus == "approved":
            reward_val = reward
            if reward_val <= 0:
                reward_val = _to_float(row.get("reward"), 0.0)
            self.ledger.record_live_approved(order_id, meta=meta, reward=reward_val,
                                             verified=True)
            return {"status": "approved", "reason": "approved",
                    "message": "Terverifikasi PR.Social (My Tasks approved) — reward tercatat di ledger eksternal.",
                    "fatal": False, "fatal_kind": ""}
        if rstatus in ("rejected", "rejected-check", "dead"):
            raw_code = str(row.get("code") or row.get("note") or "screenshot_rejected").lower()
            safe_code = (re.sub(r"[^A-Za-z0-9_.-]", "_", raw_code).strip("_") or "screenshot_rejected")[:64]
            note = str(row.get("note") or row.get("code") or "").strip()
            msg = "Screenshot ditolak review PR.Social"
            if note:
                msg += ": " + _sanitize(note, 140)
            self.ledger.record_live_rejected(order_id, status="rejected",
                                             reason=safe_code, meta=meta, message=msg)
            return {"status": "rejected", "reason": safe_code, "message": msg,
                    "fatal": False, "fatal_kind": ""}
        # pending_review / in_progress / checking
        if not submitted:
            return keep_pending("screenshot_upload_failed", 60,
                                "Aksi sudah dilakukan tetapi screenshot belum terkirim — order tetap aktif.")
        wait_min = 1
        try:
            raw_wait = row.get("check_min")
            if raw_wait is None:
                raw_wait = row.get("wait_min")
            if raw_wait is not None and float(raw_wait) > 0:
                wait_min = max(1, int(round(float(raw_wait))))
        except (TypeError, ValueError):
            wait_min = 1
        msg = ("PR.Social masih meninjau screenshot (status: %s) — cek ulang otomatis."
               % (rstatus or "pending"))
        self.ledger.record_live_pending_review(
            order_id, meta=meta, reward=reward, wait_min=wait_min,
            reason="screenshot_review", review_kind="screenshot", message=msg,
            screenshot_submitted=True)
        return {"status": "pending_review", "reason": "screenshot_review",
                "message": msg, "fatal": False, "fatal_kind": ""}

    def _submit_screenshot_flow(self, client, order_id, meta, shot, stop, progress,
                                started_perf, expires_at=0.0):
        reward = _to_float(meta.get("reward"), 0.0)
        self._wait_submit_after(meta, started_perf, progress, order_id)

        def is_expired():
            return bool(expires_at) and time.monotonic() > float(expires_at)

        def reject_expired():
            msg = "Waktu tugas habis sebelum screenshot terkirim — order tidak dibatalkan otomatis."
            self.ledger.record_live_rejected(
                order_id, status="expired", reason="expired", meta=meta, message=msg)
            return {"status": "rejected", "reason": "expired", "message": msg,
                    "fatal": False, "fatal_kind": ""}

        def wait_retry(seconds):
            """Wait before a submit retry without crossing the task deadline."""
            wait_s = max(0.0, float(seconds or 0.0))
            if expires_at:
                left = float(expires_at) - time.monotonic()
                if left <= 0:
                    return False
                wait_s = min(wait_s, left)
            self._wait(wait_s)
            return not is_expired()

        if is_expired():
            return reject_expired()
        max_tries = 4
        last_res = {}
        submitter = getattr(client, "submit_screenshot", None)
        if not callable(submitter):
            self.ledger.record_live_verify_pending(
                order_id, meta=meta, reason="screenshot_unsupported", wait_seconds=60,
                verified=False, review_kind="screenshot", screenshot_submitted=False,
                message="Klien PR.Social tidak mendukung upload screenshot — order tetap aktif.")
            return {"status": "verify_pending", "reason": "screenshot_unsupported",
                    "message": "Klien PR.Social tidak mendukung upload screenshot — order tetap aktif.",
                    "fatal": True, "fatal_kind": "server"}
        for attempt in range(1, max_tries + 1):
            try:
                res = submitter(
                    order_id, shot.get("data"),
                    filename=shot.get("filename") or "screenshot.webp",
                    content_type=shot.get("content_type") or "image/webp",
                    prepared=bool(shot.get("prepared", True)),
                    orig_hash=shot.get("orig_hash") or None,
                )
            except Exception as exc:  # noqa: BLE001
                res = {"ok": False, "status": 0, "code": "OFFLINE", "data": {},
                       "auth": False, "transport_error": True,
                       "error": _sanitize(exc, 100)}
            if not isinstance(res, dict):
                res = {}
            last_res = res
            if res.get("auth"):
                self.ledger.record_live_verify_pending(
                    order_id, meta=meta, reason="auth", wait_seconds=60,
                    verified=False, review_kind="screenshot", screenshot_submitted=False,
                    message="Sesi web PR.Social ditolak saat upload screenshot — order tetap aktif.")
                return {"status": "verify_pending", "reason": "auth",
                        "message": "Sesi web PR.Social ditolak saat upload screenshot — order tetap aktif, simpan ulang sesi.",
                        "fatal": True, "fatal_kind": "auth"}
            data = res.get("data") if isinstance(res.get("data"), dict) else {}
            raw_code = str(data.get("code") or res.get("code") or "").strip()
            code = raw_code.lower()
            http_status = int(res.get("status") or 0)
            if res.get("transport_error") or http_status == 0 or http_status >= 500:
                if attempt < max_tries:
                    wait_s = 2.0 * attempt
                    self._emit(progress, "submit_retry",
                               "Upload screenshot gagal sementara (%s) — coba lagi %.0fs…"
                               % (raw_code or "koneksi", wait_s),
                               order_id=order_id)
                    if not wait_retry(wait_s):
                        return reject_expired()
                    continue
                self.ledger.record_live_verify_pending(
                    order_id, meta=meta, reason="screenshot_upload_failed",
                    wait_seconds=30, verified=False, review_kind="screenshot",
                    screenshot_submitted=False,
                    message="Screenshot belum terkirim (koneksi/server gagal) — order tetap aktif.")
                return {"status": "verify_pending", "reason": "screenshot_upload_failed",
                        "message": "Screenshot belum terkirim (koneksi/server gagal) — order tetap aktif.",
                        "fatal": True,
                        "fatal_kind": "server" if http_status >= 500 else "offline"}
            if res.get("ok"):
                if data.get("approved") is True:
                    self.ledger.record_live_approved(order_id, meta=meta, reward=reward,
                                                     verified=True)
                    return {"status": "approved", "reason": "screenshot_approved",
                            "message": "Screenshot terverifikasi PR.Social — reward tercatat di ledger eksternal.",
                            "fatal": False, "fatal_kind": ""}
                wait_min = max(1, _to_int(data.get("wait_min"), 1))
                self.ledger.record_live_pending_review(
                    order_id, meta=meta, reward=reward, wait_min=wait_min,
                    reason="screenshot_submitted", review_kind="screenshot",
                    screenshot_submitted=True,
                    message="Screenshot terkirim — menunggu review PR.Social (±%d menit)." % wait_min)
                return {"status": "pending_review", "reason": "screenshot_submitted",
                        "message": "Screenshot terkirim — menunggu review PR.Social (±%d menit); auto konfirmasi akan cek status My Tasks." % wait_min,
                        "fatal": False, "fatal_kind": ""}
            if code == "too_early":
                wait_sec = max(1, min(300, _to_int(data.get("wait_sec"), 1)))
                if attempt < max_tries:
                    self._emit(progress, "submit_wait",
                               "PR.Social meminta tunggu %ds sebelum screenshot dikirim ulang…" % wait_sec,
                               order_id=order_id)
                    if not wait_retry(wait_sec):
                        return reject_expired()
                    continue
                self.ledger.record_live_verify_pending(
                    order_id, meta=meta, reason="too_early",
                    wait_seconds=60, verified=False, review_kind="screenshot",
                    screenshot_submitted=False,
                    message="Screenshot belum terkirim (TOO_EARLY) — order tetap aktif.")
                return {"status": "verify_pending", "reason": "too_early",
                        "message": "PR.Social meminta jeda sebelum screenshot dikirim — order tetap aktif, cek ulang nanti.",
                        "fatal": False, "fatal_kind": ""}
            if code in ("not_active", "state_changed"):
                self.ledger.record_live_rejected(
                    order_id, status=code, reason=code, meta=meta,
                    message="Screenshot tidak dikirim: %s." % raw_code)
                msg = ("Tugas sudah tidak aktif di PR.Social." if code == "not_active"
                       else "Status tugas berubah di PR.Social (order tidak dibatalkan otomatis).")
                return {"status": "rejected", "reason": code, "message": msg,
                        "fatal": False, "fatal_kind": ""}
            if code == "duplicate_screenshot":
                outcome = self._check_my_task(client, order_id, meta, stop, progress)
                if outcome.get("status") in ("approved", "pending_review", "rejected"):
                    return outcome
                if attempt < max_tries:
                    if not wait_retry(3.0):
                        return reject_expired()
                    continue
                self.ledger.record_live_verify_pending(
                    order_id, meta=meta, reason="duplicate_screenshot",
                    wait_seconds=30, verified=False, review_kind="screenshot",
                    screenshot_submitted=False,
                    message="PR.Social menolak screenshot duplikat — order tetap aktif.")
                return {"status": "verify_pending", "reason": "duplicate_screenshot",
                        "message": "PR.Social menolak screenshot duplikat — order tetap aktif, cek ulang My Tasks.",
                        "fatal": False, "fatal_kind": ""}
            if code == "verifyerr" and attempt < max_tries:
                if not wait_retry(3.0 * attempt):
                    return reject_expired()
                continue
            if code in ("verifyerr", "no_file"):
                self.ledger.record_live_verify_pending(
                    order_id, meta=meta, reason="screenshot_%s" % code,
                    wait_seconds=30, verified=False, review_kind="screenshot",
                    screenshot_submitted=False,
                    message="Upload screenshot belum berhasil (%s) — order tetap aktif." % raw_code)
                return {"status": "verify_pending", "reason": code,
                        "message": "Upload screenshot belum berhasil (%s) — order tetap aktif, cek manual/ulangi." % raw_code,
                        "fatal": False, "fatal_kind": ""}
            if code in ("too_large", "bad_type"):
                self.ledger.record_live_rejected(
                    order_id, status="failed", reason=code, meta=meta,
                    message="Screenshot ditolak PR.Social (%s)." % raw_code)
                return {"status": "rejected", "reason": code,
                        "message": "Screenshot ditolak PR.Social (%s) — order tidak dibatalkan otomatis." % raw_code,
                        "fatal": False, "fatal_kind": ""}
            if attempt < max_tries:
                if not wait_retry(3.0):
                    return reject_expired()
                continue
            self.ledger.record_live_verify_pending(
                order_id, meta=meta, reason=code or "screenshot_error",
                wait_seconds=30, verified=False, review_kind="screenshot",
                screenshot_submitted=False,
                message="Status upload screenshot belum jelas (%s) — order tetap aktif." % (raw_code or "unknown"))
            return {"status": "verify_pending", "reason": code or "screenshot_error",
                    "message": "Status upload screenshot belum jelas (%s) — order tetap aktif, dicek ulang nanti." % (raw_code or "unknown"),
                    "fatal": False, "fatal_kind": ""}
        self.ledger.record_live_verify_pending(
            order_id, meta=meta, reason="screenshot_retry_exhausted",
            wait_seconds=30, verified=False, review_kind="screenshot",
            screenshot_submitted=False,
            message="Upload screenshot belum berhasil setelah beberapa percobaan — order tetap aktif.")
        return {"status": "verify_pending", "reason": "screenshot_retry_exhausted",
                "message": "Upload screenshot belum berhasil setelah beberapa percobaan — order tetap aktif.",
                "fatal": False, "fatal_kind": ""}

    def _verify_loop(self, client, order_id, meta, stop, progress, phase="live",
                     attempts_override=None):
        attempts = max(1, _to_int(attempts_override, self._verify_attempts())) \
            if attempts_override is not None else self._verify_attempts()
        max_wait = self._verify_max_seconds()
        waited = 0.0
        attempt = 0
        reward = _to_float(meta.get("reward"), 0.0)
        while attempt < attempts:
            if callable(stop) and stop():
                self.ledger.record_live_verify_pending(order_id, meta=meta, reason="stopped",
                                                       wait_seconds=30, verified=False)
                return {"status": "verify_pending", "reason": "stopped",
                        "message": "Dihentikan — verifikasi PR.Social ditunda (order tidak dibatalkan).",
                        "fatal": False, "fatal_kind": ""}
            attempt += 1
            try:
                res = client.post_task(order_id, "api-check", {})
            except Exception as exc:  # noqa: BLE001
                self.ledger.record_live_verify_pending(order_id, meta=meta, reason="offline",
                                                       wait_seconds=30, verified=False)
                return {"status": "verify_pending", "reason": "offline",
                        "message": "Koneksi terputus saat verifikasi: %s" % _sanitize(exc, 100),
                        "fatal": True, "fatal_kind": "offline"}
            if res.get("auth"):
                self.ledger.record_live_verify_pending(order_id, meta=meta, reason="auth",
                                                       wait_seconds=30, verified=False)
                return {"status": "verify_pending", "reason": "auth",
                        "message": "Sesi web PR.Social kedaluwarsa saat verifikasi — simpan ulang sesi.",
                        "fatal": True, "fatal_kind": "auth"}
            if res.get("transport_error") or int(res.get("status") or 0) == 0:
                self.ledger.record_live_verify_pending(order_id, meta=meta, reason="offline",
                                                       wait_seconds=30, verified=False)
                return {"status": "verify_pending", "reason": "offline",
                        "message": "Koneksi ke PR.Social terputus saat verifikasi.",
                        "fatal": True, "fatal_kind": "offline"}
            status = int(res.get("status") or 0)
            if status >= 500:
                self.ledger.record_live_verify_pending(order_id, meta=meta, reason="server",
                                                       wait_seconds=30, verified=False)
                return {"status": "verify_pending", "reason": "server",
                        "message": "Server PR.Social error (%d) saat verifikasi — dicoba ulang nanti." % status,
                        "fatal": True, "fatal_kind": "server"}
            data = res.get("data") if isinstance(res.get("data"), dict) else {}
            raw_code = str(data.get("code") or res.get("code") or "").strip().lower()
            if res.get("ok"):
                if data.get("approved") is True:
                    self.ledger.record_live_approved(order_id, meta=meta, reward=reward,
                                                     verified=True)
                    return {"status": "approved", "reason": "approved",
                            "message": "Terverifikasi PR.Social — reward tercatat di ledger eksternal.",
                            "fatal": False, "fatal_kind": ""}
                if raw_code == "queued":
                    wait_min = max(1, _to_int(data.get("wait_min"), 1))
                    self.ledger.record_live_pending_review(order_id, meta=meta, reward=reward,
                                                           wait_min=wait_min, reason="queued",
                                                           verified=False)
                    return {"status": "pending_review", "reason": "queued",
                            "message": "Terkirim untuk review PR.Social (±%d menit) — auto konfirmasi akan cek ulang." % wait_min,
                            "fatal": False, "fatal_kind": ""}
                if data.get("final") is True:
                    self.ledger.record_live_rejected(order_id, status="final", reason="final",
                                                     meta=meta)
                    return {"status": "rejected", "reason": "final",
                            "message": "Tugas ditutup final oleh PR.Social tanpa reward (order tidak dibatalkan).",
                            "fatal": False, "fatal_kind": ""}
                if data.get("eligible") is False:
                    # Never cancel an order that may already have been followed;
                    # the official web UI just asks for another action/screenshot.
                    self.ledger.record_live_rejected(order_id, status="not_eligible",
                                                     reason="not_eligible", meta=meta)
                    return {"status": "rejected", "reason": "not_eligible",
                            "message": "api-check PR.Social tidak aktif untuk tugas ini — order tetap tidak dibatalkan.",
                            "fatal": False, "fatal_kind": ""}
                code = raw_code or "pending"
            else:
                code = raw_code or "error"
                if code == "not_active":
                    self.ledger.record_live_rejected(order_id, status="not_active",
                                                     reason="not_active", meta=meta)
                    return {"status": "rejected", "reason": "not_active",
                            "message": "Tugas sudah tidak aktif di PR.Social.",
                            "fatal": False, "fatal_kind": ""}
                if code == "state_changed":
                    self.ledger.record_live_rejected(order_id, status="state_changed",
                                                     reason="state_changed", meta=meta)
                    return {"status": "rejected", "reason": "state_changed",
                            "message": "Status tugas berubah di PR.Social (order tidak dibatalkan otomatis).",
                            "fatal": False, "fatal_kind": ""}
            if code in _VERIFY_RETRY_CODES and attempt < attempts:
                default_wait = _VERIFY_DEFAULT_WAIT.get(code, 5.0)
                raw_wait = data.get("wait")
                wait_s = _to_float(raw_wait, default_wait) if raw_wait is not None else default_wait
                if wait_s <= 0:
                    wait_s = default_wait
                wait_s = max(0.5, min(wait_s, 120.0))
                if waited + wait_s > max_wait:
                    next_wait = max(15, min(3600, int(max(default_wait, 15.0))))
                    self.ledger.record_live_verify_pending(order_id, meta=meta, reason=code,
                                                           wait_seconds=next_wait, verified=False)
                    return {"status": "verify_pending", "reason": code,
                            "message": "PR.Social belum selesai memeriksa (%s) — auto konfirmasi akan cek ulang." % code,
                            "fatal": False, "fatal_kind": ""}
                self._emit(progress, "verify_wait",
                           "PR.Social: %s — cek ulang dalam %.0fs…" % (code, wait_s),
                           order_id=order_id, attempt=attempt)
                if not self._wait(wait_s, stop):
                    self.ledger.record_live_verify_pending(order_id, meta=meta, reason="stopped",
                                                           wait_seconds=30, verified=False)
                    return {"status": "verify_pending", "reason": "stopped",
                            "message": "Dihentikan saat menunggu verifikasi.",
                            "fatal": False, "fatal_kind": ""}
                waited += wait_s
                continue
            if code in _VERIFY_KEEP_PENDING:
                default_wait = _VERIFY_DEFAULT_WAIT.get(code, 30.0)
                raw_wait = data.get("wait")
                pend_wait = _to_float(raw_wait, default_wait) if raw_wait is not None else default_wait
                if pend_wait <= 0:
                    pend_wait = default_wait
                pend_wait = max(5.0, min(3600.0, pend_wait))
                self.ledger.record_live_verify_pending(order_id, meta=meta, reason=code,
                                                       wait_seconds=int(pend_wait), verified=False)
                return {"status": "verify_pending", "reason": code,
                        "message": "PR.Social belum selesai memeriksa (%s) — order tetap aktif, auto konfirmasi akan cek ulang nanti." % code,
                        "fatal": False, "fatal_kind": ""}
            if code in _VERIFY_REJECT_CODES:
                # Do not cancel here: the platform action may already be saved.
                self.ledger.record_live_rejected(order_id, status="rejected", reason=code,
                                                 meta=meta)
                return {"status": "rejected", "reason": code,
                        "message": _VERIFY_REJECT_MESSAGES.get(
                            code, "Verifikasi PR.Social menolak (%s)." % code),
                        "fatal": False, "fatal_kind": ""}
            self.ledger.record_live_verify_pending(order_id, meta=meta, reason=code or "unknown",
                                                   wait_seconds=30, verified=False)
            return {"status": "verify_pending", "reason": code or "unknown",
                    "message": "Status verifikasi PR.Social belum jelas (%s) — dicek ulang nanti." % (code or "unknown"),
                    "fatal": False, "fatal_kind": ""}
        self.ledger.record_live_verify_pending(order_id, meta=meta, reason="retry_exhausted",
                                               wait_seconds=30, verified=False)
        return {"status": "verify_pending", "reason": "retry_exhausted",
                "message": "Verifikasi belum selesai setelah %d percobaan — dicek ulang nanti." % attempts,
                "fatal": False, "fatal_kind": ""}

    def _execute_task(self, client, item, stop, progress):
        meta = dict(item["task"])
        order_id = meta["id"]
        platform = meta["platform"]
        label = PLATFORM_LABELS.get(platform, platform)
        adapter = self.adapters.get(platform)
        account_id = item.get("account_id")
        note = ""
        self._emit(progress, "task_start",
                   "#%d %s %s (hadiah $%s)" % (order_id, label, meta["action"],
                                               ("%.4f" % meta["reward"])),
                   order_id=order_id, platform=platform, action=meta["action"])

        def result(status, reason="", message="", fatal=False, fatal_kind="", skipped=False):
            return {
                "ok": status in ("approved", "pending_review", "verify_pending", "skipped"),
                "status": status, "reason": reason, "message": message,
                "id": order_id, "original_id": item["id"], "platform": platform,
                "action": meta["action"], "label": meta["label"],
                "reward": meta["reward"], "target": meta["target"],
                "already": False, "note": note, "skipped": skipped,
                "fatal": fatal, "fatal_kind": fatal_kind,
            }

        if not account_id:
            self.ledger.record_live_skip(order_id, reason="no_account_id", meta=meta)
            return result("skipped", "no_account_id", "ID akun platform tidak ditemukan.", skipped=True)

        # 1) Start the task on PR.Social (first outward write).
        try:
            res = client.post_task(order_id, "start", {"social_account_id": int(account_id)})
        except ExternalExecutorError as exc:
            self.ledger.record_live_failed(order_id, reason="offline", meta=meta)
            return result("failed", "offline", _sanitize(exc, 140), fatal=True, fatal_kind="offline")
        if not res.get("ok"):
            code = str(res.get("code") or ("HTTP_%d" % int(res.get("status") or 0))).strip()
            upper = code.upper()
            res_data = res.get("data") if isinstance(res.get("data"), dict) else {}
            res_code = str(res_data.get("code") or "").upper()
            blocked_code = next((c for c in (upper, res_code) if c in _STOP_START_CODES), "")
            if res.get("auth"):
                self.ledger.record_live_failed(order_id, reason="auth", meta=meta)
                return result("failed", "auth",
                              "Sesi web PR.Social ditolak — Perbarui Sesi PR.Social atau Import Sesi PR.Social lewat GUI.",
                              fatal=True, fatal_kind="auth")
            if blocked_code == "TASK_IN_PROGRESS":
                # PR.Social only allows one active web task. Another task (often
                # the previous order still waiting for api-check) owns the slot;
                # do not mark this order skipped/rejected and do not abort the
                # whole run as failed. Leave it untouched for the next cycle.
                out = result("blocked", "task_in_progress",
                             _STOP_START_CODES["TASK_IN_PROGRESS"], skipped=False)
                out["ok"] = False
                out["halt"] = True
                return out
            if blocked_code in _KIND_LIMIT_REASONS:
                # Per-kind cap (daily/hourly): skip this task and keep running
                # other action kinds (e.g. likes still work when comments are
                # capped). NEVER fatal / NEVER reported as GAGAL.
                reason = _KIND_LIMIT_REASONS[blocked_code]
                msg = _STOP_START_CODES[blocked_code]
                self.ledger.record_live_skip(order_id, reason=reason,
                                             meta=meta, blocked=True, message=msg)
                out = result("skipped", reason, msg, skipped=True)
                out["ok"] = True
                out["soft_kind_limit"] = {
                    "platform": platform, "action": meta["action"],
                    "reason": reason, "code": blocked_code, "message": msg,
                }
                return out
            if blocked_code in _SOFT_STOP_START_CODES:
                msg = _STOP_START_CODES[blocked_code]
                self.ledger.record_live_skip(order_id, reason=blocked_code.lower(),
                                             meta=meta, blocked=True, message=msg)
                out = result("skipped", blocked_code.lower(), msg, skipped=True)
                out["ok"] = True
                out["halt"] = True
                return out
            if blocked_code:
                self.ledger.record_live_skip(order_id, reason=blocked_code.lower(),
                                             meta=meta, blocked=True)
                return result("skipped", blocked_code.lower(),
                              _STOP_START_CODES[blocked_code],
                              fatal=True, fatal_kind="blocked")
            if upper in _START_SKIP_CODES:
                self.ledger.record_live_skip(order_id, reason=upper.lower(), meta=meta)
                return result("skipped", upper.lower(), _START_SKIP_CODES[upper], skipped=True)
            if res.get("transport_error") or int(res.get("status") or 0) >= 500:
                self.ledger.record_live_failed(order_id, reason=upper.lower(), meta=meta)
                return result("failed", upper.lower(),
                              "Gagal memulai tugas di PR.Social (%s)." % (upper or "server"),
                              fatal=True, fatal_kind="server")
            self.ledger.record_live_skip(order_id, reason=upper.lower(), meta=meta)
            return result("skipped", upper.lower(),
                          "PR.Social menolak start tugas (%s)." % (upper or "ditolak"), skipped=True)

        data = res.get("data") if isinstance(res.get("data"), dict) else {}
        given = data.get("given") if (data.get("instead_of") and isinstance(data.get("given"), dict)) else None
        if given and _to_int(given.get("id"), 0) > 0:
            new_id = _to_int(given.get("id"))
            note = "Tugas diganti PR.Social menjadi #%d." % new_id
            meta = {
                "id": new_id,
                "platform": str(given.get("platform") or platform).lower(),
                "action": str(given.get("action") or meta["action"]).lower(),
                "label": str(given.get("label") or meta["label"])[:120],
                "reward": round(max(0.0, _to_float(given.get("reward"), meta["reward"])), 6),
                "remaining": meta["remaining"],
                "target": str(given.get("target") or meta["target"])[:120],
            }
            order_id = new_id
            platform = meta["platform"]
            adapter = self.adapters.get(platform) or adapter
        label = PLATFORM_LABELS.get(platform, platform)
        task_info = data.get("task") if isinstance(data.get("task"), dict) else {}
        completion = data.get("completion") if isinstance(data.get("completion"), dict) else {}
        # PR.Social start response drives the proof path: api_check_enabled
        # true -> api-check loop; false/absent -> screenshot upload + review.
        api_check_enabled = _flag_true(data.get("api_check_enabled"))
        screenshot_required = not api_check_enabled
        meta["review_kind"] = "screenshot" if screenshot_required else ""
        comment = ""
        if _is_comment_action(meta["action"]):
            comment = _first_text(
                completion.get("assigned_comment"),
                data.get("assigned_comment"),
                data.get("comment"),
                task_info.get("assigned_comment"),
                task_info.get("comment"),
                meta.get("comment"),
                limit=2000,
            )
            if comment:
                meta["comment"] = comment
        started_perf = time.monotonic()
        raw_submit_after = data.get("submit_after_sec")
        if raw_submit_after is None:
            raw_submit_after = completion.get("submit_after_sec")
        submit_after_sec = max(0.0, _to_float(raw_submit_after, 0.0))
        raw_expires = data.get("expires_in_sec")
        if raw_expires is None:
            raw_expires = completion.get("expires_in_sec")
        expires_in_sec = max(0.0, _to_float(raw_expires, 0.0))
        expires_at = (started_perf + expires_in_sec) if expires_in_sec > 0 else 0.0

        self.ledger.record_live_claim(order_id, meta=meta, account_id=account_id)
        self._emit(progress, "task_started", "Tugas #%d dimulai di PR.Social." % order_id,
                   order_id=order_id)

        target_url = _first_text(
            task_info.get("target_url"),
            data.get("target_url"),
            completion.get("target_url"),
            task_info.get("url"),
            data.get("url"),
            limit=2000,
        )
        if not target_url and adapter is not None:
            target_url = adapter.build_url(meta)
        if not target_url:
            self._cancel(client, order_id, "bad_target")
            self.ledger.record_live_rejected(order_id, status="failed", reason="bad_target", meta=meta)
            return result("rejected", "bad_target", "Target URL tugas tidak valid — dibatalkan.")
        if not str(meta.get("target") or "").strip():
            # Deferred actions (like/comment) get the tweet URL only from the
            # start response; keep it for ledger/result audit and debugging.
            meta["target"] = str(target_url)[:120]
        if _is_comment_action(meta["action"]) and not comment:
            self._cancel(client, order_id, "missing_comment")
            self.ledger.record_live_rejected(order_id, status="failed",
                                             reason="missing_comment", meta=meta)
            return result("rejected", "missing_comment",
                          "Teks komentar tugas tidak ditemukan di respons PR.Social — dibatalkan.")
        if expires_at and time.monotonic() > expires_at:
            self._cancel(client, order_id, "expired")
            msg = "Waktu tugas (expires_in_sec) sudah habis sebelum aksi dijalankan."
            self.ledger.record_live_rejected(order_id, status="expired",
                                             reason="expired", meta=meta, message=msg)
            return result("rejected", "expired", msg)
        if not screenshot_required and submit_after_sec > 0:
            meta["submit_after_sec"] = submit_after_sec
        else:
            meta["submit_after_sec"] = submit_after_sec

        # 2) Real browser action with saved platform session.
        try:
            page = self._page_for(platform)
        except ExecutorAuthError as exc:
            self._cancel(client, order_id, "session")
            self.ledger.record_live_rejected(order_id, status="cancelled_session",
                                             reason=exc.code, meta=meta)
            return result("rejected", exc.code,
                          "Sesi browser %s belum tersambung — hubungkan sesi di Worker Web. %s" % (
                              label, str(exc)[:100]),
                          fatal=True, fatal_kind="auth")
        except Exception as exc:  # noqa: BLE001
            self._cancel(client, order_id, "browser_error")
            self.ledger.record_live_rejected(order_id, status="failed",
                                             reason="browser_error", meta=meta)
            return result("rejected", "browser_error",
                          "Browser otomatis gagal: %s" % _sanitize(exc, 140),
                          fatal=True, fatal_kind="browser")
        if adapter is None:
            self._cancel(client, order_id, "unsupported")
            self.ledger.record_live_rejected(order_id, status="failed",
                                             reason="unsupported_platform", meta=meta)
            return result("rejected", "unsupported_platform", "Platform belum didukung eksekutor.")
        try:
            act = adapter.perform(page, meta, target_url=target_url,
                                  timeout=self._action_timeout())
            if not isinstance(act, dict):
                act = {"ok": False, "reason": "perform_error"}
        except Exception as exc:  # noqa: BLE001
            log.warning("[external] perform %s #%d error: %s", platform, order_id, _sanitize(exc, 140))
            act = {"ok": False, "reason": "perform_error"}
        already = bool(act.get("already"))
        if act.get("ok"):
            self.ledger.record_live_dom(order_id, meta=meta, already=already)
            self._emit(progress, "task_verified",
                       "Aksi %s di %s terverifikasi di halaman%s." % (
                           meta["action"], label, " (sudah dilakukan sebelumnya)" if already else ""),
                       order_id=order_id, already=already)
        else:
            reason = str(act.get("reason") or "failed")
            clicked = bool(act.get("clicked")) or reason == "not_verified"
            if clicked:
                # The click happened but the page DOM has not shown the new
                # state yet. Never cancel the PR.Social order here: the action
                # may already be saved. Keep it pending for verification and
                # automatic rechecks.
                self.ledger.record_live_verify_pending(
                    order_id, meta=meta, reason="dom_%s" % reason,
                    wait_seconds=15, verified=False, clicked=True,
                    review_kind=meta.get("review_kind") or None,
                    screenshot_submitted=False if screenshot_required else None,
                    message=("Aksi di %s sudah diklik tetapi DOM belum konfirmasi (%s) — order tetap aktif, dicek ulang nanti." % (label, reason)))
                self._emit(progress, "task_dom_unverified",
                           "Aksi di %s sudah diklik tetapi DOM belum konfirmasi (%s) — %s." % (
                               label, reason,
                               "screenshot belum dikirim, order tetap aktif" if screenshot_required
                               else "lanjut api-check, order tidak dibatalkan"),
                           order_id=order_id, reason=reason)
                if screenshot_required:
                    msg = ("Aksi di %s sudah diklik tetapi belum terverifikasi di halaman (%s) — "
                           "screenshot tidak dikirim; order tetap aktif." % (label, reason))
                    out = result("verify_pending", "dom_%s" % reason, msg)
                    out["ok"] = True
                    self._emit(progress, "task_done",
                               "#%d verify_pending: %s" % (order_id, msg),
                               order_id=order_id, status="verify_pending")
                    return out
            elif reason in ("login_required", "challenge_required"):
                self._cancel(client, order_id, "session")
                self.ledger.record_live_rejected(order_id, status="cancelled_session",
                                                 reason=reason, meta=meta)
                return result("rejected", reason,
                              "Sesi %s diminta login/verifikasi ulang — hubungkan ulang sesi di Worker Web." % label,
                              fatal=True, fatal_kind="auth")
            else:
                self._cancel(client, order_id, reason)
                msg = {
                    "target_unavailable": "Target sudah tidak tersedia di %s." % label,
                    "navigation_failed": "Halaman target gagal dibuka di browser.",
                    "control_not_found": "Tombol aksi tidak ditemukan di halaman %s." % label,
                    "click_failed": "Klik tombol aksi gagal di halaman.",
                    "bad_target": "Target URL tidak valid untuk %s." % label,
                    "missing_comment": "Teks komentar tugas tidak ditemukan di respons PR.Social.",
                    "perform_error": "Adapter %s mengalami error saat menjalankan aksi." % label,
                    "tweet_not_loaded": "Postingan target X belum termuat di browser.",
                    "compose_not_found": "Editor balasan X tidak muncul di browser.",
                    "comment_not_typed": "Komentar gagal diketik ke editor balasan X.",
                    "submit_not_enabled": "Tombol kirim balasan X tidak aktif setelah komentar diketik.",
                    "not_persisted": "Aksi tidak bertahan setelah halaman dimuat ulang.",
                }.get(reason, "Aksi browser gagal (%s) — tugas dibatalkan." % reason)
                self.ledger.record_live_rejected(order_id, status="cancelled", reason=reason,
                                                 meta=meta, message=msg)
                return result("rejected", reason, msg)

        if screenshot_required:
            # 3a) Screenshot task: prove the real page state with a fresh,
            # full-viewport screenshot, then upload it for PR.Social review.
            if expires_at and time.monotonic() > expires_at:
                msg = "Waktu tugas habis setelah aksi berhasil — screenshot terlambat."
                self.ledger.record_live_rejected(order_id, status="expired",
                                                 reason="expired", meta=meta, message=msg)
                out = result("rejected", "expired", msg)
                out["already"] = already
                self._emit(progress, "task_done",
                           "#%d rejected: %s" % (order_id, msg),
                           order_id=order_id, status="rejected")
                return out
            try:
                adapter.prepare_proof(page, meta)
            except Exception:  # noqa: BLE001
                pass
            # Let the verified state paint before capturing the fresh viewport.
            self._wait(0.35)
            raw_shot = None
            try:
                raw_shot = self._capture_screenshot(page)
            except Exception as exc:  # noqa: BLE001
                log.warning("[external] screenshot capture #%d gagal: %s", order_id, _sanitize(exc, 120))
            shot = None
            if raw_shot:
                try:
                    shot = self._prepare_screenshot(page, raw_shot)
                except Exception as exc:  # noqa: BLE001
                    log.warning("[external] screenshot prepare #%d gagal: %s", order_id, _sanitize(exc, 120))
            if not shot:
                msg = ("Aksi sudah terverifikasi di halaman, tetapi screenshot gagal dibuat — "
                       "order tetap aktif, coba tangani manual di Worker Web.")
                self.ledger.record_live_verify_pending(
                    order_id, meta=meta, reason="screenshot_capture_failed",
                    wait_seconds=30, verified=False, review_kind="screenshot",
                    screenshot_submitted=False, message=msg)
                out = result("verify_pending", "screenshot_capture_failed", msg)
                out["already"] = already
                self._emit(progress, "task_done",
                           "#%d verify_pending: %s" % (order_id, msg),
                           order_id=order_id, status="verify_pending")
                return out
            outcome = self._submit_screenshot_flow(
                client, order_id, meta, shot, stop, progress, started_perf,
                expires_at=expires_at)
        else:
            # 3b) Ask PR.Social to verify (api-check) with server-provided waits.
            outcome = self._verify_loop(client, order_id, meta, stop, progress, phase="live")
        res = result(outcome["status"], outcome["reason"], outcome["message"],
                     fatal=bool(outcome.get("fatal")), fatal_kind=outcome.get("fatal_kind") or "")
        res["ok"] = outcome["status"] in ("approved", "pending_review", "verify_pending")
        res["already"] = already
        self._emit(progress, "task_done",
                   "#%d %s: %s" % (order_id, outcome["status"], outcome["message"]),
                   order_id=order_id, status=outcome["status"])
        return res

    def _recheck_one(self, client, rec, stop, progress, single=False):
        order_id = _to_int(rec.get("order_id") or rec.get("id"), 0)
        if order_id <= 0:
            return None
        meta = {
            "id": _to_int(rec.get("id"), order_id),
            "platform": str(rec.get("platform") or "").lower(),
            "action": str(rec.get("action") or "").lower(),
            "label": str(rec.get("label") or ""),
            "reward": _to_float(rec.get("reward"), 0.0),
            "remaining": _to_int(rec.get("remaining"), 0),
            "target": str(rec.get("target") or ""),
            "order_id": order_id,
            "review_kind": str(rec.get("review_kind") or ""),
            "screenshot_submitted": bool(rec.get("screenshot_submitted")),
        }
        with self._recheck_lock:
            current = self.ledger.task_record(order_id) or rec
            status_now = str(current.get("status") or "")
            if status_now == "approved":
                return {
                    "ok": True, "status": "approved", "reason": "already_approved",
                    "message": "Tugas sudah approved di ledger eksternal.",
                    "id": meta["id"], "order_id": order_id, "original_id": meta["id"],
                    "platform": meta["platform"], "action": meta["action"],
                    "label": meta["label"], "reward": meta["reward"], "target": meta["target"],
                    "already": True, "note": "sudah approved", "recheck": True, "skipped": False,
                    "fatal": False, "fatal_kind": "",
                }
            if status_now not in ("verify_pending", "pending_review"):
                return {
                    "ok": False, "status": status_now or "skipped",
                    "reason": str(current.get("reason") or "not_pending"),
                    "message": "Status tugas sudah final (%s) — tidak dicek ulang." % (status_now or "?"),
                    "id": meta["id"], "order_id": order_id, "original_id": meta["id"],
                    "platform": meta["platform"], "action": meta["action"],
                    "label": meta["label"], "reward": meta["reward"], "target": meta["target"],
                    "already": True, "note": "status final", "recheck": True, "skipped": False,
                    "fatal": False, "fatal_kind": "",
                }
            if current.get("reward") is not None:
                meta["reward"] = _to_float(current.get("reward"), meta["reward"])
            if current.get("target"):
                meta["target"] = str(current.get("target"))
            if current.get("platform"):
                meta["platform"] = str(current.get("platform")).lower()
            if current.get("action"):
                meta["action"] = str(current.get("action")).lower()
            if current.get("review_kind"):
                meta["review_kind"] = str(current.get("review_kind"))
            meta["screenshot_submitted"] = bool(current.get("screenshot_submitted"))
            self._emit(progress, "recheck_start",
                       "Cek ulang #%d (%s %s)…" % (order_id, meta["platform"], meta["action"]),
                       order_id=order_id)
            if str(current.get("review_kind") or "") == "screenshot":
                outcome = self._check_my_task(client, order_id, meta, stop, progress)
            else:
                outcome = self._verify_loop(
                    client, order_id, meta, stop, progress, phase="recheck",
                    attempts_override=1 if single else None)
            self._emit(progress, "recheck_done",
                       "Cek ulang #%d: %s — %s" % (order_id, outcome["status"], outcome["message"]),
                       order_id=order_id, status=outcome["status"])
            return {
                "ok": outcome["status"] in ("approved", "pending_review", "verify_pending"),
                "status": outcome["status"], "reason": outcome["reason"],
                "message": outcome["message"], "id": meta["id"], "order_id": order_id,
                "original_id": meta["id"], "platform": meta["platform"], "action": meta["action"],
                "label": meta["label"], "reward": meta["reward"], "target": meta["target"],
                "already": True, "note": "cek ulang", "recheck": True, "skipped": False,
                "fatal": bool(outcome.get("fatal")), "fatal_kind": outcome.get("fatal_kind") or "",
            }

    def recheck_pending(self, payload=None, progress=None, should_stop=None):
        """Run one api-check pass for every due pending order (no new tasks).

        Used by the background auto-confirm watcher after a manual live run,
        so pending follows keep getting checked (and approved) even without
        Auto mode or another manual run.
        """
        if not self.enabled():
            raise ExternalExecutorError("Jalur Worker Web dinonaktifkan (external.enabled=false).")
        if not self.allow_live_actions():
            raise ExternalExecutorError("Aksi live terkunci.")
        payload = payload if isinstance(payload, dict) else {}
        platform = self._platform_filter(payload)
        stop = should_stop if callable(should_stop) else (lambda: False)
        due = self.ledger.pending_rechecks(
            platform=platform if platform != "all" else None,
            now=time.time(), limit=0) if self._auto_confirm_pending() else []
        out = {
            "ok": True, "platform": platform, "rechecked": 0,
            "results": [], "fatal": False, "fatal_kind": "",
        }
        if not due:
            return out
        client = self._client()
        results = []
        fatal = False
        fatal_kind = ""
        for rec in due:
            if stop():
                break
            res = self._recheck_one(client, rec, stop, progress, single=True)
            if not res:
                continue
            results.append(res)
            if res.get("fatal"):
                fatal = True
                fatal_kind = str(res.get("fatal_kind") or "blocked")[:40]
                break
        out.update({
            "ok": not fatal, "rechecked": len(results), "results": results,
            "fatal": fatal, "fatal_kind": fatal_kind,
        })
        return out

    def run(self, payload, progress=None, should_stop=None):
        """Execute selected tasks live.  Requires config gate + confirm flag."""
        payload = payload if isinstance(payload, dict) else {}
        if not self.enabled():
            raise ExternalExecutorError("Jalur Worker Web dinonaktifkan (external.enabled=false).")
        if not self.allow_live_actions():
            raise ExternalExecutorError(
                "Aksi live terkunci — aktifkan izin aksi live di halaman Worker Web dulu.")
        confirm = payload.get("confirm")
        if confirm is not True and str(confirm).lower() not in ("true", "1", "yes", "live"):
            raise ExternalExecutorError("Konfirmasi live diperlukan sebelum mengirim aksi nyata.")
        stop = should_stop if callable(should_stop) else (lambda: False)
        platform = self._platform_filter(payload)
        action = self._action_filter(payload)
        limit = _normalize_limit(payload.get("limit"), self._live_limit())
        started_iso = _iso_now()
        before_counts = dict(self.ledger.summary().get("all_time") or {})
        try:
            client = self._client()
        except ExternalExecutorError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise ExternalExecutorError("Gagal menyiapkan sesi web PR.Social: %s" % _sanitize(exc, 140))

        sessions = self.sessions_status()
        if platform != "all":
            platforms = [platform]
        else:
            # Only load tasks for connected platforms (never unconnected ones).
            platforms = self.connected_platforms(sessions)
        due = []
        if self._auto_confirm_pending():
            due = self.ledger.pending_rechecks(
                platform=platform if platform != "all" else None,
                now=time.time(), limit=0)
        snap = None
        snap_error = ""
        try:
            snap = client.snapshot(platforms, self._per_platform_limit())
        except Exception as exc:  # noqa: BLE001
            snap_error = "Gagal memuat katalog web (read-only): %s" % _sanitize(exc, 140)
        if snap is not None and not snap.get("ok"):
            snap_error = str(snap.get("error") or "Katalog web gagal dimuat.")[:220]
        if snap is None or not snap.get("ok"):
            if not due:
                raise ExternalExecutorError(
                    snap_error or "Katalog web gagal dimuat.")
            # Auto konfirmasi pending tidak bergantung pada katalog: tetap
            # jalankan api-check untuk order yang sudah berjalan.
            snap = {"ok": True, "tasks": [], "socials": {"accounts": []}}
        accounts = list(((snap.get("socials") or {}).get("accounts")) or [])
        items, picked, skip_counts = self._evaluate(snap.get("tasks") or [], payload,
                                                    accounts, sessions, limit)
        results = []
        aborted_reason = ""
        halt_reason = ""
        fatal_kind = ""
        kind_limit_notes = []
        self._emit(progress, "run_start",
                   "Executor live mulai: %d tugas dipilih, %d cek ulang tertunda." % (len(picked), len(due)),
                   total=len(picked), recheck=len(due))
        try:
            for rec in due:
                if stop():
                    aborted_reason = "dihentikan pengguna"
                    break
                res = self._recheck_one(client, rec, stop, progress)
                if not res:
                    continue
                results.append(res)
                if res.get("fatal"):
                    fatal_kind = res.get("fatal_kind") or "blocked"
                    aborted_reason = res.get("message") or "Cek ulang terhenti."
                    break
            if not fatal_kind and not aborted_reason and picked:
                pending_left = self.ledger.pending_summary(
                    platform=platform if platform != "all" else None,
                    now=time.time())
                pending_total = int(pending_left.get("total") or 0)
                if pending_total > 0:
                    halt_reason = (
                        "Menunggu konfirmasi %d tugas aktif PR.Social — sisa tugas tetap tersedia."
                        % pending_total)
            if not fatal_kind and not aborted_reason and not halt_reason:
                limited_kinds = {}
                for idx, item in enumerate(picked):
                    if stop():
                        aborted_reason = "dihentikan pengguna"
                        break
                    _meta = item.get("task") or {}
                    _kind = (str(item.get("platform") or "").lower(),
                             str(item.get("action") or "").lower())
                    if _kind in limited_kinds:
                        # Same platform+action already hit a per-kind limit this
                        # run (daily/hourly); skip locally without hitting
                        # PR.Social again.
                        _reason, _msg = limited_kinds[_kind]
                        self.ledger.record_live_skip(
                            item.get("id") or _meta.get("id"),
                            reason=_reason, meta=_meta,
                            blocked=True, message=_msg)
                        results.append({
                            "ok": True, "status": "skipped",
                            "reason": _reason, "message": _msg,
                            "id": _meta.get("id"), "original_id": item.get("id"),
                            "platform": item.get("platform"),
                            "action": item.get("action"),
                            "label": item.get("label"),
                            "reward": item.get("reward"),
                            "target": item.get("target"),
                            "already": False, "note": "batas jenis tugas",
                            "skipped": True, "fatal": False, "fatal_kind": "",
                        })
                        continue
                    res = self._execute_task(client, item, stop, progress)
                    if res.get("halt"):
                        halt_reason = str(
                            res.get("message") or _STOP_START_CODES["TASK_IN_PROGRESS"])
                        break
                    if res.get("soft_kind_limit"):
                        _lim = res.get("soft_kind_limit") or {}
                        _lim_kind = (str(_lim.get("platform") or "").lower(),
                                     str(_lim.get("action") or "").lower())
                        _lim_reason = str(_lim.get("reason") or "kind_daily_limit")
                        _lim_msg = str(_lim.get("message")
                                       or _STOP_START_CODES["KIND_DAILY_LIMIT"])
                        limited_kinds[_lim_kind] = (_lim_reason, _lim_msg)
                        if _lim_msg and _lim_msg not in kind_limit_notes:
                            kind_limit_notes.append(_lim_msg)
                    results.append(res)
                    if res.get("fatal"):
                        fatal_kind = res.get("fatal_kind") or "blocked"
                        aborted_reason = res.get("message") or res.get("reason") or "Run terhenti."
                        break
                    if str(res.get("status") or "") in ("verify_pending", "pending_review") \
                            and idx < len(picked) - 1:
                        halt_reason = (
                            "Tugas #%d menunggu verifikasi PR.Social — sisa tugas menunggu giliran."
                            % _to_int(res.get("order_id") or res.get("id"), 0))
                        break
                    if idx < len(picked) - 1:
                        delay = self._delay_seconds()
                        if delay > 0 and not self._wait(delay, stop):
                            aborted_reason = "dihentikan pengguna"
                            break
        finally:
            self.close()
        after = self.ledger.summary().get("all_time") or {}

        def _delta_int(key):
            return _to_int(after.get(key)) - _to_int(before_counts.get(key))

        delta = {
            "executed": _delta_int("executed"),
            "submitted": _delta_int("submitted"),
            "settled": _delta_int("settled"),
            "rejected": _delta_int("rejected"),
            "errors": _delta_int("errors"),
            "skipped": _delta_int("skipped"),
            "earned": round(_to_float(after.get("earned")) - _to_float(before_counts.get("earned")), 6),
        }
        finished_iso = _iso_now()
        compact = [{
            "id": r.get("id"), "order_id": r.get("order_id") or r.get("id"),
            "platform": r.get("platform"), "action": r.get("action"),
            "label": r.get("label"), "reward": r.get("reward"),
            "target": r.get("target"), "status": r.get("status"),
            "reason": r.get("reason"), "message": r.get("message"),
            "already": bool(r.get("already")), "recheck": bool(r.get("recheck")),
            "note": r.get("note") or "",
        } for r in results]
        soft_note = (" · ".join(kind_limit_notes)) if kind_limit_notes else ""
        summary_text = ("Selesai: %d tugas diproses · %d cek ulang%s%s%s%s" % (
            max(0, len(results) - len(due)), len(due),
            (" · " + snap_error) if snap_error and due else "",
            (" — " + soft_note) if soft_note and not (aborted_reason or halt_reason) else "",
            (" — " + aborted_reason) if aborted_reason else "",
            (" — " + halt_reason) if halt_reason else ""))
        run_rec = self.ledger.record_live_run({
            "kind": "live", "mode": "live",
            "platform": platform, "action": action, "limit": limit,
            "requested": len(picked), "rechecked": len(due),
            "processed": len(results), "eligible": len(picked),
            "skip_counts": skip_counts, "results": compact,
            "aborted_reason": aborted_reason, "halt_reason": halt_reason,
            "message": summary_text[:300],
            "started_at": started_iso, "finished_at": finished_iso,
            "counts": delta,
        })
        ok = not fatal_kind
        return {
            "ok": ok, "mode": "live", "confirm": True,
            "platform": platform, "action": action, "limit": limit,
            "selected": len(picked), "rechecked": len(due),
            "processed": len(results), "results": compact,
            "skip_counts": skip_counts, "counts": delta,
            "aborted_reason": aborted_reason, "halt_reason": halt_reason,
            "fatal_kind": fatal_kind,
            "pending": self.ledger.pending_summary(
                platform=platform if platform != "all" else None,
                now=time.time()),
            "auto_confirm_pending": bool(self._auto_confirm_pending()),
            "message": summary_text, "started_at": started_iso,
            "finished_at": finished_iso, "run": run_rec,
        }


def is_auth_reason(reason):
    return str(reason or "") in ("login_required", "challenge_required", "session_expired")
