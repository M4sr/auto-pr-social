"""Read-only bridge to PR.Social ``/tools`` + guarded Web Worker actions.

The PR.Social tools page (``https://pr.social/tools``) is a cabinet page with
three earning tools:

* **Jelajah / PR Surf** — visits run in the user's own browser tab and are
  protected by PR.Social anti-automation + picture/human checks. This module
  never tries to run or bypass those checks; it only reports the account's
  real queue/limits and returns a safe link to open the official page.
* **Telegram Web Worker** — PR.Social's servers perform Telegram actions for
  linked accounts. This module reads the real account summary and exposes
  official pause/resume/disconnect/remove actions behind explicit confirmation.
  Adding accounts (phone/2FA or session upload) stays on the official page.
* **Android applications** — read-only version/status/rate summary.

GET endpoints mirror the tools page (``/api/cabinet/tools`` and, as a fallback,
``/api/cabinet/surfing``). Only safe aggregates leave this module: cookies,
tokens, e-mail addresses, phone numbers, session file names, and raw server
messages are never returned or logged.
"""

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

from . import prsocial_scrape as ps

_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

WEB_ACCOUNT_ACTIONS = ("pause", "resume", "disconnect", "remove")
_ACTION_API = {
    "pause": "pause",
    "resume": "resume",
    "disconnect": "withdraw",
    "remove": "remove",
}
_ACTION_DONE = {
    "pause": "Akun dijeda — tugas yang sedang berjalan diselesaikan lebih dulu.",
    "resume": "Akun dilanjutkan — akan kembali mengambil tugas Web Worker.",
    "disconnect": "Sambungan akun diputus.",
    "remove": "Akun dihapus dari daftar Web Worker.",
}
_ACTION_ERRORS = {
    "locked": "Akun masih dalam masa kunci awal — belum bisa dihentikan atau diputus.",
    "not_found": "Akun tidak ditemukan — daftar mungkin sudah berubah.",
    "not_working": "Status akun sudah berubah — muat ulang data.",
    "not_paused": "Akun belum dijeda.",
    "still_working": "Akun masih bekerja — putuskan dulu sebelum menghapus.",
    "already_withdrawn": "Akun sudah diputus sebelumnya.",
    "NO_SESSION": "Sesi PR.Social tidak valid atau kedaluwarsa — klik Perbarui Sesi PR.Social atau Import Sesi PR.Social di GUI.",
}

_WEB_STATUS_ORDER = (
    "needs_login", "live", "warming", "checking", "paused",
    "rejected", "dead", "withdrawn",
)
_KNOWN_STATUSES = {
    "new", "checking", "warming", "live", "working", "paused", "needs_login",
    "rejected", "dead", "withdrawn", "failed", "removed", "unknown",
}
_KNOWN_ACTIONS = {"join", "ads", "bot", "share", "story", "react", "view", "comment"}


class ToolsActionError(RuntimeError):
    """Sanitized error raised by a guarded Web Worker account action."""

    def __init__(self, message, code=""):
        super().__init__(message)
        self.code = code
        self.message = message


class _ApiError(RuntimeError):
    def __init__(self, status, code, message):
        super().__init__(message)
        self.status = int(status or 0)
        self.code = str(code or "")


def _iso_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _tz_offset_minutes():
    """UTC offset east of UTC in minutes (matches website ``z`` parameter)."""
    try:
        is_dst = time.daylight and time.localtime().tm_isdst > 0
        seconds = time.altzone if is_dst else time.timezone
        return int(-seconds / 60)
    except Exception:  # noqa: BLE001
        return 0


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
    if value is True:
        return True
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value != 0
    return str(value or "").strip().lower() in ("1", "true", "yes", "on")


def _clean_text(value, limit=80):
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text[:limit]


def _safe_code(value, limit=40):
    text = re.sub(r"[^a-z0-9_]", "", str(value or "").strip().lower())
    return text[:limit]


def _safe_number(value, default=0.0, digits=6, minimum=None):
    num = _to_float(value, default)
    if minimum is not None and num < minimum:
        num = minimum
    if digits is None:
        return num
    return round(num, digits)


def _safe_url(raw, site=""):
    text = str(raw or "").strip()
    if text.startswith("/") and site:
        text = site.rstrip("/") + text
    if not text:
        return ""
    try:
        parsed = urllib.parse.urlsplit(text)
    except ValueError:
        return ""
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        return ""
    if parsed.username or parsed.password:
        return ""
    return text[:300]


def _safe_error_code_from_body(raw_body):
    """Extract only a short machine error code; never raw human messages."""
    try:
        obj = json.loads(raw_body or "{}")
    except ValueError:
        return ""
    if not isinstance(obj, dict):
        return ""
    for key in ("code", "error"):
        val = obj.get(key)
        if isinstance(val, str) and re.match(r"^[a-zA-Z0-9_]{1,40}$", val.strip()):
            return val.strip()
    return ""


def _friendly_http_error(status, code=""):
    if code in _ACTION_ERRORS:
        return _ACTION_ERRORS[code]
    if status == 401 or code == "NO_SESSION":
        return _ACTION_ERRORS["NO_SESSION"]
    if status == 403:
        return "Akses ditolak PR.Social (HTTP 403)."
    if status == 404:
        return "Endpoint PR.Social tidak ditemukan (HTTP 404)."
    if status == 429:
        return "Terlalu sering meminta data ke PR.Social (HTTP 429) — coba lagi sebentar."
    if status >= 500:
        return "Server PR.Social sedang bermasalah (HTTP %d)." % status
    if status:
        return "Permintaan ke PR.Social gagal (HTTP %d)." % status
    return "Permintaan ke PR.Social gagal."


def _extract_payload_code(data):
    if not isinstance(data, dict):
        return ""
    for key in ("code", "error"):
        val = data.get(key)
        if isinstance(val, str) and re.match(r"^[a-zA-Z0-9_]{1,40}$", val.strip()):
            return val.strip()
    return ""


def _api_request(site, cookie, method, path, params=None, payload=None, timeout=20):
    url = site + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    headers = {
        "User-Agent": _UA,
        "Accept": "application/json",
        "X-Requested-With": "XMLHttpRequest",
        "Referer": site + "/tools",
        "Origin": site,
        "Cookie": cookie,
    }
    body = None
    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(3_000_000).decode("utf-8", "replace")
            status = getattr(resp, "status", 200)
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read(200_000).decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            detail = ""
        code = _safe_error_code_from_body(detail)
        raise _ApiError(exc.code, code, _friendly_http_error(exc.code, code))
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise _ApiError(0, "", "koneksi gagal: %s" % type(exc).__name__)
    try:
        data = json.loads(raw or "{}")
    except ValueError:
        raise _ApiError(status, "", "respons PR.Social bukan JSON.")
    if not isinstance(data, dict):
        raise _ApiError(status, "", "respons PR.Social tidak valid.")
    if data.get("ok") is False:
        code = _extract_payload_code(data)
        raise _ApiError(status, code, _friendly_http_error(status, code))
    return data


# --------------------------------------------------------------------------- #
# safe parsers
# --------------------------------------------------------------------------- #

def _empty_surf():
    return {
        "state": "",
        "kind": "",
        "open": False,
        "known": False,
        "waiting": 0,
        "count": 0,
        "worth": {"sum": 0.0, "seconds": 0},
        "today": {"visits": 0, "earned": 0.0},
        "pending": {"sum": 0.0, "visits": 0, "minutes": 0},
        "limit": {"hour": 0, "used": 0, "reset_at": "", "day": 0, "day_used": 0},
        "held": {"visits": 0, "sum": 0.0, "until": ""},
        "retry_at": "",
        "next": None,
        "upcoming": [],
        "history": {"days": [], "total": {"sum": 0.0, "visits": 0}},
    }


def _safe_surf_item(raw, index=0):
    if not isinstance(raw, dict):
        return None
    domain = _clean_text(raw.get("domain"), 80).lower()
    if not re.match(r"^[a-z0-9.-]{1,80}$", domain):
        domain = ""
    return {
        "order": max(0, _to_int(raw.get("order"), 0)) or (index + 1),
        "domain": domain,
        "seconds": max(0, _to_int(raw.get("seconds"), 0)),
        "reward": _safe_number(raw.get("reward"), 0.0, 6, 0.0),
    }


def _parse_surf(raw):
    out = _empty_surf()
    if not isinstance(raw, dict):
        return out
    out["state"] = _safe_code(raw.get("state"), 24)
    out["kind"] = _safe_code(raw.get("kind"), 24)
    out["open"] = _to_bool(raw.get("open"))
    out["known"] = _to_bool(raw.get("known"))
    out["waiting"] = max(0, _to_int(raw.get("waiting"), 0))
    out["count"] = max(0, _to_int(raw.get("count"), 0))
    worth = raw.get("worth") if isinstance(raw.get("worth"), dict) else {}
    out["worth"] = {
        "sum": _safe_number(worth.get("sum"), 0.0, 6, 0.0),
        "seconds": max(0, _to_int(worth.get("seconds"), 0)),
    }
    today = raw.get("today") if isinstance(raw.get("today"), dict) else {}
    out["today"] = {
        "visits": max(0, _to_int(today.get("visits"), 0)),
        "earned": _safe_number(today.get("earned"), 0.0, 6, 0.0),
    }
    pending = raw.get("pending") if isinstance(raw.get("pending"), dict) else {}
    out["pending"] = {
        "sum": _safe_number(pending.get("sum"), 0.0, 6, 0.0),
        "visits": max(0, _to_int(pending.get("visits"), 0)),
        "minutes": max(0, _to_int(pending.get("minutes"), 0)),
    }
    limit = raw.get("limit") if isinstance(raw.get("limit"), dict) else {}
    out["limit"] = {
        "hour": max(0, _to_int(limit.get("hour"), 0)),
        "used": max(0, _to_int(limit.get("used"), 0)),
        "reset_at": _clean_text(limit.get("reset_at"), 40),
        "day": max(0, _to_int(limit.get("day"), 0)),
        "day_used": max(0, _to_int(limit.get("day_used"), 0)),
    }
    held = raw.get("held") if isinstance(raw.get("held"), dict) else {}
    out["held"] = {
        "visits": max(0, _to_int(held.get("visits"), 0)),
        "sum": _safe_number(held.get("sum"), 0.0, 6, 0.0),
        "until": _clean_text(held.get("until"), 40),
    }
    out["retry_at"] = _clean_text(raw.get("retry_at"), 40)
    if isinstance(raw.get("next"), dict):
        out["next"] = _safe_surf_item(raw.get("next"))
    upcoming = []
    for idx, item in enumerate(raw.get("upcoming") or []):
        if not isinstance(item, dict):
            continue
        safe = _safe_surf_item(item, idx)
        if safe:
            upcoming.append(safe)
        if len(upcoming) >= 5:
            break
    out["upcoming"] = upcoming
    history = raw.get("history") if isinstance(raw.get("history"), dict) else {}
    days = []
    for item in history.get("days") or []:
        if not isinstance(item, dict):
            continue
        days.append({
            "day": _clean_text(item.get("day"), 10),
            "sum": _safe_number(item.get("sum"), 0.0, 6, 0.0),
            "visits": max(0, _to_int(item.get("visits"), 0)),
        })
        if len(days) >= 14:
            break
    total = history.get("total") if isinstance(history.get("total"), dict) else {}
    out["history"] = {
        "days": days,
        "total": {
            "sum": _safe_number(total.get("sum"), 0.0, 6, 0.0),
            "visits": max(0, _to_int(total.get("visits"), 0)),
        },
    }
    return out


def _safe_username(value):
    text = str(value or "").strip().lstrip("@")
    if re.match(r"^[A-Za-z0-9_.-]{1,40}$", text):
        return text
    return ""


def _mask_phone(value):
    digits = re.sub(r"\D", "", str(value or ""))
    if not digits:
        return ""
    if len(digits) >= 4:
        return "••••" + digits[-4:]
    return "•••"


def _parse_account(raw):
    if not isinstance(raw, dict):
        return None
    acc_id = _to_int(raw.get("id"), 0)
    if acc_id <= 0:
        return None
    status = _safe_code(raw.get("status"), 24)
    reason_code = _safe_code(raw.get("reason_code"), 32)
    phone = _mask_phone(raw.get("phone"))
    username = _safe_username(raw.get("username"))
    if phone:
        label = phone
    elif username:
        label = "@" + username
    else:
        label = "Akun #%d" % acc_id
    lock = round(max(0.0, _to_float(raw.get("lock_hours_left"), 0.0)), 2)
    can_stop = status in ("live", "warming") and lock <= 0
    can_resume = status == "paused" and reason_code != "farm_paused"
    can_disconnect = status in ("checking", "live", "warming", "paused", "needs_login") and lock <= 0
    can_remove = status in ("rejected", "dead", "withdrawn")
    return {
        "id": acc_id,
        "label": label,
        "status": status,
        "reason_code": reason_code,
        "lock_hours_left": lock,
        "tasks_total": max(0, _to_int(raw.get("tasks_total"), 0)),
        "earned": _safe_number(raw.get("earned"), 0.0, 6, 0.0),
        "country": _safe_code(raw.get("country"), 8).upper(),
        "can_stop": can_stop,
        "can_resume": can_resume,
        "can_disconnect": can_disconnect,
        "can_remove": can_remove,
    }


def _parse_levels(raw):
    out = []
    for item in raw or []:
        if isinstance(item, (list, tuple)) and len(item) >= 2:
            out.append([max(0, _to_int(item[0], 0)), _safe_number(item[1], 0.0, 2, 0.0)])
        if len(out) >= 20:
            break
    return out


def _parse_rates(raw):
    out = []
    for item in raw or []:
        if not isinstance(item, dict):
            continue
        action = _safe_code(item.get("action"), 24)
        if not action or action not in _KNOWN_ACTIONS:
            continue
        out.append({
            "action": action,
            "min": _safe_number(item.get("min"), 0.0, 6, 0.0),
            "max": _safe_number(item.get("max"), 0.0, 6, 0.0),
        })
        if len(out) >= 30:
            break
    return out


def _parse_float_map(raw):
    out = {}
    if not isinstance(raw, dict):
        return out
    for key, value in raw.items():
        action = _safe_code(key, 24)
        if not action or action not in _KNOWN_ACTIONS or value is None:
            continue
        out[action] = _safe_number(value, 0.0, 6, 0.0)
        if len(out) >= 30:
            break
    return out


def _parse_count_map(raw):
    out = {}
    if not isinstance(raw, dict):
        return out
    for key, value in raw.items():
        status = _safe_code(key, 24)
        if status and status in _KNOWN_STATUSES:
            out[status] = max(0, _to_int(value, 0))
    return out


def _parse_days(raw):
    out = []
    for value in raw or []:
        if isinstance(value, dict):
            value = value.get("sum")
        out.append(_safe_number(value, 0.0, 6, 0.0))
        if len(out) >= 14:
            break
    return out


def _collect_accounts(site, cookie, list_meta, web_raw, timeout=20):
    rows = []
    seen = set()

    def add_rows(items):
        if not isinstance(items, list):
            return
        for raw in items:
            acc = _parse_account(raw)
            if not acc or acc["id"] in seen:
                continue
            seen.add(acc["id"])
            rows.append(acc)

    list_meta = list_meta if isinstance(list_meta, dict) else {}
    add_rows(list_meta.get("rows"))
    if not rows and isinstance(web_raw.get("accounts"), list):
        add_rows(web_raw.get("accounts"))

    pages = max(1, _to_int(list_meta.get("pages"), 1))
    per = max(1, _to_int(list_meta.get("per"), 20))
    sort = _safe_code(list_meta.get("sort"), 16) or "need"
    truncated = False
    if pages > 1 and rows:
        max_pages = min(pages, 10)
        for page in range(2, max_pages + 1):
            try:
                data = _api_request(site, cookie, "GET", "/api/cabinet/tools/web/list", {
                    "f": "", "why": "", "q": "", "sort": sort, "page": page, "per": per,
                }, timeout=timeout)
            except Exception:  # noqa: BLE001
                truncated = True
                break
            page_list = data.get("list") if isinstance(data.get("list"), dict) else {}
            before = len(rows)
            add_rows(page_list.get("rows"))
            if len(rows) == before:
                break
        if pages > max_pages:
            truncated = True
    rows.sort(key=lambda a: (
        _WEB_STATUS_ORDER.index(a["status"]) if a["status"] in _WEB_STATUS_ORDER else len(_WEB_STATUS_ORDER),
        a["id"],
    ))
    return rows, truncated


def _parse_web(site, cookie, raw, timeout=20):
    raw = raw if isinstance(raw, dict) else {}
    list_meta = raw.get("list") if isinstance(raw.get("list"), dict) else {}
    accounts, truncated = _collect_accounts(site, cookie, list_meta, raw, timeout=timeout)
    counts = _parse_count_map(raw.get("counts"))
    if not counts:
        for acc in accounts:
            status = acc["status"] or "unknown"
            counts[status] = counts.get(status, 0) + 1
    days = _parse_days(raw.get("days"))
    rates = _parse_rates(raw.get("rates"))
    paid = _parse_float_map(raw.get("paid"))
    if not paid:
        for rate in rates:
            if rate["max"] or rate["min"]:
                paid[rate["action"]] = rate["max"] or rate["min"]
    return {
        "open": _to_bool(raw.get("open")),
        "allowed": _to_bool(raw.get("allowed")),
        "tasks": max(0, _to_int(raw.get("tasks"), 0)),
        "share": _safe_number(raw.get("share"), 0.0, 2, 0.0),
        "personal": None if raw.get("personal") is None else _safe_number(raw.get("personal"), 0.0, 2, 0.0),
        "levels": _parse_levels(raw.get("levels")),
        "lock_hours": max(0, _to_int(raw.get("lock_hours"), 0)),
        "pay_minutes": max(0, _to_int(raw.get("pay_minutes"), 0)),
        "max": max(0, _to_int(raw.get("max"), 0)),
        "max_mb": max(0, _to_int(raw.get("max_mb"), 0)),
        "login_ttl": max(0, _to_int(raw.get("login_ttl"), 0)),
        "min_tasks": max(0, _to_int(raw.get("min_tasks"), 0)),
        "rates": rates,
        "paid": paid,
        "counts": counts,
        "acts": max(0, _to_int(raw.get("acts"), 0)),
        "counted": max(0, _to_int(raw.get("counted"), 0)),
        "days": days,
        "today_earned": days[0] if days else 0.0,
        "earned": _safe_number(raw.get("earned"), 0.0, 6, 0.0),
        "accounts": accounts,
        "account_count": len(accounts),
        "accounts_truncated": bool(truncated),
        "list_pages": max(1, _to_int(list_meta.get("pages"), 1)),
    }


def _parse_app(raw):
    raw = raw if isinstance(raw, dict) else {}
    phones = raw.get("phones") if isinstance(raw.get("phones"), list) else []
    return {
        "on": _to_bool(raw.get("on")),
        "linked": _to_bool(raw.get("linked")),
        "version": _clean_text(raw.get("version"), 24),
        "url": _safe_url(raw.get("url")),
        "phone_limit": max(0, _to_int(raw.get("phone_limit"), 0)),
        "per_phone": max(0, _to_int(raw.get("per_phone"), 0)),
        "change_days": max(0, _to_int(raw.get("change_days"), 0)),
        "rates": _parse_float_map(raw.get("rates")),
        "phone_count": len(phones),
        "earned": _safe_number(raw.get("earned"), 0.0, 6, 0.0),
        "today": _safe_number(raw.get("today"), 0.0, 6, 0.0),
        "actions": max(0, _to_int(raw.get("actions"), 0)),
        "days": _parse_days(raw.get("days")),
    }


def _safe_device(raw):
    if not isinstance(raw, dict):
        return None
    return {
        "kind": _safe_code(raw.get("kind"), 24),
        "model": _clean_text(raw.get("model"), 48),
        "os": _clean_text(raw.get("os"), 48),
        "version": _clean_text(raw.get("version"), 24),
        "state": _safe_code(raw.get("state"), 24),
        "since": _clean_text(raw.get("since"), 32),
        "seen": _clean_text(raw.get("seen"), 32),
        "country": _safe_code(raw.get("country"), 8).upper(),
        "today": _safe_number(raw.get("today"), 0.0, 6, 0.0),
        "week": _safe_number(raw.get("week"), 0.0, 6, 0.0),
    }


def _parse_surf_app(raw):
    raw = raw if isinstance(raw, dict) else {}
    devices = []
    for item in raw.get("devices") or []:
        safe = _safe_device(item)
        if safe:
            devices.append(safe)
        if len(devices) >= 20:
            break
    return {
        "open": _to_bool(raw.get("open")),
        "allowed": _to_bool(raw.get("allowed")),
        "mini": _to_bool(raw.get("mini")),
        "version": _clean_text(raw.get("version"), 24),
        "url": _safe_url(raw.get("url")),
        "ext_url": _safe_url(raw.get("ext_url")),
        "ext_zip": _safe_url(raw.get("ext_zip")),
        "tasks": max(0, _to_int(raw.get("tasks"), 0)),
        "min_tasks": max(0, _to_int(raw.get("min_tasks"), 0)),
        "max_devices": max(0, _to_int(raw.get("max_devices"), 0)),
        "devices": devices,
        "device_count": len(devices),
    }


# --------------------------------------------------------------------------- #
# public snapshot + guarded action
# --------------------------------------------------------------------------- #

def _empty_snapshot(now, site, offset):
    return {
        "ok": False,
        "source": "prsocial-tools",
        "source_label": "Alat PR.Social (read-only)",
        "read_only": True,
        "fetched_at": round(now, 3),
        "fetched_iso": _iso_now(),
        "session_found": False,
        "site_url": site,
        "tools_url": site + "/tools",
        "surf_url": site + "/surf/view?z=" + str(offset),
        "tz_offset": offset,
        "error": "",
        "warning": "",
        "surf": _empty_surf(),
        "web": _parse_web(site, "", {}, timeout=1),
        "app": _parse_app({}),
        "surf_app": _parse_surf_app({}),
    }


def fetch_tools_snapshot(cfg, timeout=20):
    """Return a sanitized snapshot of the PR.Social ``/tools`` cabinet page."""
    now = time.time()
    site = ps._site_url(cfg)
    offset = _tz_offset_minutes()
    out = _empty_snapshot(now, site, offset)
    session_path = ps.find_session_file(cfg)
    if not session_path:
        out["error"] = ("Sesi web PR.Social belum ditemukan — klik Perbarui Sesi "
                        "PR.Social atau Import Sesi PR.Social di GUI.")
        return out
    cookie = ps._cookie_header(session_path)
    out["session_found"] = True
    if not cookie:
        out["error"] = "Cookie sesi PR.Social tidak ditemukan — klik Perbarui Sesi PR.Social atau Import Sesi PR.Social di GUI."
        return out
    try:
        data = _api_request(site, cookie, "GET", "/api/cabinet/tools", {
            "z": offset, "sort": "need", "page": 1, "per": 100,
        }, timeout=timeout)
    except _ApiError as exc:
        out["error"] = str(exc)
        return out
    except Exception as exc:  # noqa: BLE001
        out["error"] = "Gagal memuat Alat PR.Social: %s" % type(exc).__name__
        return out

    surf_raw = data.get("surf")
    if not isinstance(surf_raw, dict):
        try:
            surf_data = _api_request(site, cookie, "GET", "/api/cabinet/surfing", {
                "z": offset,
            }, timeout=timeout)
            surf_raw = surf_data
        except _ApiError as exc:
            out["warning"] = "Status Jelajah tidak termuat: %s" % str(exc)
            surf_raw = {}
    out["surf"] = _parse_surf(surf_raw)
    out["web"] = _parse_web(site, cookie, data.get("web"), timeout=timeout)
    out["app"] = _parse_app(data.get("app"))
    out["surf_app"] = _parse_surf_app(data.get("surf_app"))
    out["ok"] = True
    return out


def perform_account_action(cfg, account_id, action, confirm=False, timeout=20):
    """Call an official Web Worker account action after explicit confirmation."""
    action = str(action or "").strip().lower()
    if action not in WEB_ACCOUNT_ACTIONS:
        raise ToolsActionError("Aksi akun tidak dikenal.", "bad_action")
    if confirm is not True:
        raise ToolsActionError("Konfirmasi diperlukan sebelum mengubah akun.", "confirm_required")
    acc_id = _to_int(account_id, 0)
    if acc_id <= 0:
        raise ToolsActionError("ID akun tidak valid.", "bad_id")
    session_path = ps.find_session_file(cfg)
    if not session_path:
        raise ToolsActionError(_ACTION_ERRORS["NO_SESSION"] + " (sesi belum ditemukan)", "NO_SESSION")
    cookie = ps._cookie_header(session_path)
    if not cookie:
        raise ToolsActionError(_ACTION_ERRORS["NO_SESSION"] + " (cookie kosong)", "NO_SESSION")
    site = ps._site_url(cfg)
    path = "/api/autoearn/accounts/%d/%s" % (acc_id, _ACTION_API[action])
    try:
        data = _api_request(site, cookie, "POST", path, payload={}, timeout=timeout)
    except _ApiError as exc:
        code = exc.code or ""
        message = _ACTION_ERRORS.get(code)
        if not message:
            message = _friendly_http_error(exc.status, code)
            if code and code not in message:
                message = "%s (kode: %s)" % (message, code)
        raise ToolsActionError(message, code)
    except Exception as exc:  # noqa: BLE001
        raise ToolsActionError("Aksi akun gagal: %s" % type(exc).__name__)
    # Accept only the official success shape; never echo arbitrary fields.
    if data.get("ok") is False:
        code = _extract_payload_code(data)
        raise ToolsActionError(_ACTION_ERRORS.get(code) or "Aksi akun ditolak PR.Social.", code)
    return {
        "ok": True,
        "id": acc_id,
        "action": action,
        "message": _ACTION_DONE[action],
    }
