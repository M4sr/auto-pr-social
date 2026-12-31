"""Read-only task catalog adapter for PR.Social web tasks (non-Instagram).

This is the experimental / unofficial "Worker Web" pathway. It is completely
separate from the official API-key worker: it only performs HTTP GET requests
using the saved PR.Social web session, never starts / submits / cancels /
reports a task, and never returns cookies, tokens, or account credentials to
the caller.

Endpoints mirror the ones used by the PR.Social web page (`/tasks`):

  * GET /api/tasks/available?platform=...&sort=reward&limit=...
  * GET /api/profile/socials

Only safe aggregates and task metadata leave this module. Any HTTP error text
is sanitized (newlines collapsed, secret-looking fragments stripped).
"""

import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from . import prsocial_scrape as ps

SUPPORTED_PLATFORMS = ("github", "twitter", "tiktok", "telegram")
DEFAULT_LIMIT = 0          # 0 = semua tugas (tanpa batas); fetch_available memaginasi endpoint
MAX_LIMIT = 50             # ukuran halaman aman per request GET /api/tasks/available
PAGE_LIMIT = MAX_LIMIT

_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

_ACTION_LABELS = {
    "follow": "Follow",
    "like": "Like",
    "star": "Star",
    "fork": "Fork",
    "retweet": "Retweet",
    "repost": "Repost",
    "comment": "Comment",
    "comment_custom": "Comment",
    "subscribe": "Subscribe",
    "join": "Join",
    "view": "View",
    "share": "Share",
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


def _sanitize_error(message, limit=220):
    text = re.sub(r"\s+", " ", str(message or "")).strip()
    text = re.sub(r"(prsa_)[A-Za-z0-9_-]+", r"\1***", text)
    text = re.sub(r"(?i)(cookie|token|password|session)\s*[:=]\s*[^\s;]+",
                  r"\1=***", text)
    return text[:limit]


def _safe_handle(value):
    """Return a task target handle; redact anything that looks like an email."""
    text = str(value or "").strip().lstrip("@")
    if "@" in text:
        head, domain = text.split("@", 1)
        text = (head[:2] + "…@" + domain) if head else ("…@" + domain)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:80]


def _safe_task(raw, platform):
    if not isinstance(raw, dict):
        return None
    try:
        task_id = int(raw.get("id"))
    except (TypeError, ValueError):
        return None
    plat = str(raw.get("platform") or platform or "").strip().lower()
    if not plat:
        return None
    action = str(raw.get("action") or "").strip().lower()
    total = max(0, _to_int(raw.get("total_count")))
    completed = max(0, _to_int(raw.get("completed_count")))
    reward = _to_float(raw.get("worker_reward"), _to_float(raw.get("cost_per_task")))
    label = re.sub(r"\s+", " ", str(raw.get("label") or "")).strip()
    if not label:
        label = _ACTION_LABELS.get(action, action.title() or "Task") + " on " + plat.title()
    return {
        "id": task_id,
        "platform": plat,
        "action": action,
        "action_label": _ACTION_LABELS.get(action, action.title() if action else "—"),
        "label": label[:120],
        "reward": round(max(0.0, reward), 6),
        "total": total,
        "completed": completed,
        "remaining": max(0, total - completed),
        "target": _safe_handle(raw.get("target_username")),
        "comment_type": str(raw.get("comment_type") or "")[:40] or None,
        "created_at": str(raw.get("created_at") or "")[:32],
        "read_only": True,
    }


def _get_json(site, cookie, path, params=None, timeout=20):
    url = site + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={
        "User-Agent": _UA,
        "Accept": "application/json",
        "X-Requested-With": "XMLHttpRequest",
        "Referer": site + "/tasks",
        "Cookie": cookie,
    })
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(3_000_000).decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            body = exc.read(200_000).decode("utf-8", "replace")
            obj = json.loads(body or "{}")
            if isinstance(obj, dict):
                detail = str(obj.get("error") or obj.get("code") or "")
        except Exception:  # noqa: BLE001
            detail = ""
        msg = "HTTP %d" % exc.code
        if detail:
            msg += " " + detail
        raise RuntimeError(msg)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError("koneksi gagal: %s" % type(exc).__name__)
    try:
        data = json.loads(raw or "{}")
    except ValueError:
        raise RuntimeError("respons bukan JSON")
    if not isinstance(data, dict):
        raise RuntimeError("respons tidak valid")
    if data.get("ok") is False:
        raise RuntimeError(str(data.get("error") or data.get("code") or "permintaan ditolak"))
    return data


def _safe_cap(pair):
    if not isinstance(pair, dict):
        return None
    return {
        "platform": str(pair.get("platform") or "")[:32].lower(),
        "action": str(pair.get("action") or "")[:32].lower(),
        "retry_after_min": max(0, _to_int(pair.get("retry_after_min"))),
        "limit": max(0, _to_int(pair.get("limit"))),
    }


def _safe_slug(value):
    slug = str(value or "").strip().lower()
    if not slug or not re.match(r"^[a-z0-9_]{1,32}$", slug):
        return ""
    return slug


def _safe_network(raw):
    if not isinstance(raw, dict):
        return None
    slug = _safe_slug(raw.get("platform") or raw.get("net"))
    if not slug:
        return None
    return {
        "platform": slug,
        "count": max(0, _to_int(raw.get("count"))),
        "linked": bool(raw.get("linked")),
    }


def fetch_networks(site, cookie, timeout=20):
    """Read the real PR.Social web network list (GET /api/cabinet/tasks).

    Returns the same networks shown by the PR.Social ``/tasks`` page with
    their open-task counts, so the read-only catalog mirrors what is really
    available on the website instead of a hardcoded platform list.
    """
    errors = []
    for path in ("/api/cabinet/tasks", "/api/cabinet/tasks/list"):
        try:
            data = _get_json(site, cookie, path, timeout=timeout)
        except Exception as exc:  # noqa: BLE001
            errors.append("%s: %s" % (path, _sanitize_error(exc, 100)))
            continue
        nets = data.get("networks")
        if not isinstance(nets, list):
            errors.append("%s: data networks tidak ada" % path)
            continue
        out = []
        index = {}
        for raw in nets:
            item = _safe_network(raw)
            if not item:
                continue
            slug = item["platform"]
            if slug in index:
                pos = index[slug]
                if item["count"] > out[pos]["count"]:
                    out[pos] = item
                continue
            index[slug] = len(out)
            out.append(item)
        if out:
            return out
        errors.append("%s: networks kosong" % path)
    raise RuntimeError("; ".join(errors)[:240] or "gagal memuat daftar network")


def fetch_available(site, cookie, platform, limit=DEFAULT_LIMIT, timeout=20):
    """Read the available web task list for one platform (GET only).

    ``limit <= 0`` (default) means unlimited: every page is fetched until the
    endpoint reports no more tasks. A positive value acts as an optional cap.
    """
    target = _to_int(limit, DEFAULT_LIMIT) if limit is not None else DEFAULT_LIMIT
    unlimited = target <= 0
    page_size = PAGE_LIMIT if unlimited else min(PAGE_LIMIT, max(1, target))
    tasks = []
    seen = set()
    action_counts = {}
    caps = []
    cap_index = {}
    offset = 0
    meta_total = 0
    last_left = 0
    last_has_more = False
    max_pages = 10000  # only a runaway-server guard, not a task limit
    pages = 0
    while True:
        pages += 1
        data = _get_json(site, cookie, "/api/tasks/available", {
            "platform": platform,
            "sort": "reward",
            "limit": page_size,
            "offset": offset,
        }, timeout=timeout)
        page_tasks = data.get("tasks") or []
        added = 0
        for raw in page_tasks:
            item = _safe_task(raw, platform)
            if item and item.get("id") not in seen:
                seen.add(item.get("id"))
                tasks.append(item)
                added += 1
        for action, count in (data.get("actionCounts") or {}).items():
            key = str(action)[:32]
            action_counts[key] = max(action_counts.get(key, 0), max(0, _to_int(count)))
        for pair in data.get("exhausted_pairs") or []:
            item = _safe_cap(pair)
            if not item:
                continue
            key = (item.get("platform"), item.get("action"))
            if key not in cap_index:
                cap_index[key] = len(caps)
                caps.append(item)
            else:
                caps[cap_index[key]] = item
        meta_total = max(meta_total, _to_int(data.get("total"), len(tasks)))
        last_left = max(0, _to_int(data.get("left")))
        last_has_more = bool(data.get("has_more"))
        if not unlimited and len(tasks) >= target:
            break
        if not last_has_more or not page_tasks or added == 0:
            break
        offset += len(page_tasks)
        if meta_total > 0 and offset >= meta_total:
            break
        if pages >= max_pages:
            break
    if not unlimited and len(tasks) > target:
        tasks = tasks[:target]
    info = {
        "platform": platform,
        "count": len(tasks),
        "total": max(len(tasks), meta_total),
        "has_more": bool(last_has_more and (unlimited or len(tasks) < target)),
        "left": last_left,
        "action_counts": action_counts,
        "exhausted_pairs": caps,
    }
    return tasks, info


def _empty_socials():
    return {
        "total_accounts": 0,
        "approved_accounts": 0,
        "linked_platforms": [],
        "supported": {},
        "accounts": [],
    }


def fetch_socials(site, cookie, timeout=20):
    """Safe summary of linked PR.Social web social accounts.

    Returns accounts with sanitized public fields only (platform, handle,
    status, counts, timestamps). Cookies/tokens/emails are never returned.
    """
    data = _get_json(site, cookie, "/api/profile/socials", timeout=timeout)
    accounts = [a for a in (data.get("accounts") or []) if isinstance(a, dict)]
    platforms = [p for p in (data.get("platforms") or []) if isinstance(p, dict)]
    by_platform = {}
    fallback_accounts = []
    for entry in platforms:
        plat = str(entry.get("platform") or "").strip().lower()
        if not plat:
            continue
        accs = entry.get("accounts") if isinstance(entry.get("accounts"), list) else []
        approved = 0
        for acc in accs:
            if isinstance(acc, dict) and str(acc.get("status") or "").lower() == "approved":
                approved += 1
            if isinstance(acc, dict) and not accounts:
                fallback_accounts.append(acc)
        by_platform[plat] = {
            "account_count": len(accs),
            "approved": approved,
            "linkable": bool(entry.get("linkable")),
            "is_multi": bool(entry.get("is_multi")),
        }
    if not accounts:
        accounts = fallback_accounts
    accounts_safe = []
    for raw in accounts:
        if not isinstance(raw, dict):
            continue
        plat = str(raw.get("platform") or "").strip().lower()[:32]
        username = _safe_handle(raw.get("username"))
        status = str(raw.get("status") or "").strip().lower()[:32]
        if not plat and not username:
            continue
        followers = raw.get("followers")
        acc_id = _to_int(raw.get("id"), 0)
        profile_raw = str(raw.get("profile_url") or "").strip()
        profile_url = ""
        if profile_raw:
            try:
                parsed = urllib.parse.urlsplit(profile_raw)
                if parsed.scheme in ("http", "https") and parsed.netloc:
                    profile_url = profile_raw[:200]
            except ValueError:
                profile_url = ""
        accounts_safe.append({
            "id": acc_id if acc_id > 0 else None,
            "platform": plat,
            "username": username,
            "profile_url": profile_url,
            "status": status,
            "followers": None if followers is None else max(0, _to_int(followers)),
            "task_count": max(0, _to_int(raw.get("task_count"))),
            "is_default": bool(raw.get("is_default")),
            "verified_at": str(raw.get("verified_at") or "")[:32],
            "submitted_at": str(raw.get("submitted_at") or "")[:32],
        })
    accounts_safe.sort(key=lambda a: (
        0 if a["status"] == "approved" else 1,
        a["platform"],
        a["username"],
    ))
    approved_accounts = [
        a for a in accounts if str(a.get("status") or "").lower() == "approved"
    ]
    supported = {}
    for plat in SUPPORTED_PLATFORMS:
        info = by_platform.get(plat) or {}
        supported[plat] = {
            "account_count": max(0, _to_int(info.get("account_count"))),
            "approved": max(0, _to_int(info.get("approved"))),
            "linkable": bool(info.get("linkable", True)),
            "is_multi": bool(info.get("is_multi", False)),
        }
    linked = sorted([p for p, info in by_platform.items() if info.get("approved", 0) > 0])
    return {
        "total_accounts": len(accounts),
        "approved_accounts": len(approved_accounts),
        "linked_platforms": linked,
        "supported": supported,
        "accounts": accounts_safe,
    }


def fetch_external_socials(cfg, timeout=20):
    """Read-only snapshot of accounts linked to the PR.Social web profile."""
    now = time.time()
    out = {
        "ok": False,
        "source": "prsocial-web-socials",
        "source_label": "Akun web PR.Social (read-only)",
        "experimental": True,
        "unofficial": True,
        "read_only": True,
        "live_actions": False,
        "fetched_at": round(now, 3),
        "fetched_iso": _iso_now(),
        "session_found": False,
        "socials": _empty_socials(),
        "error": "",
    }
    session_path = ps.find_session_file(cfg)
    if not session_path:
        out["error"] = ("Sesi web PR.Social belum ditemukan — klik Perbarui Sesi "
                        "PR.Social atau Import Sesi PR.Social di GUI.")
        return out
    cookie = ps._cookie_header(session_path)
    if not cookie:
        out["session_found"] = True
        out["error"] = "Cookie sesi PR.Social tidak ditemukan — klik Perbarui Sesi PR.Social atau Import Sesi PR.Social di GUI."
        return out
    out["session_found"] = True
    try:
        out["socials"] = fetch_socials(ps._site_url(cfg), cookie, timeout=timeout)
        out["ok"] = True
    except Exception as exc:  # noqa: BLE001
        out["error"] = _sanitize_error(exc)
    return out


def site_url(cfg):
    return ps._site_url(cfg)


def _empty_snapshot(now, error):
    return {
        "ok": False,
        "source": "prsocial-web-tasks",
        "source_label": "Katalog tugas web PR.Social (read-only)",
        "experimental": True,
        "unofficial": True,
        "read_only": True,
        "live_actions": False,
        "fetched_at": round(now, 3),
        "fetched_iso": _iso_now(),
        "platforms": [],
        "networks": [],
        "tasks": [],
        "counts": {"total": 0, "by_platform": {}, "by_action": {}},
        "platform_meta": {},
        "caps": [],
        "session_found": False,
        "socials": _empty_socials(),
        "errors": [],
        "error": error,
        "note": "",
    }


def fetch_external_snapshot(cfg, platforms=None, limit=DEFAULT_LIMIT, timeout=20):
    """Fetch a safe read-only snapshot of PR.Social web tasks.

    ``platforms=None`` mirrors the real PR.Social ``/tasks`` networks list
    (``fetch_networks``) and loads every available network read-only. An
    explicit list limits task fetching to those platforms (used by the
    guarded executor for connected platforms). Never raises for
    network/session problems; returns ``ok: False`` with a sanitized error
    instead. No write requests are made.
    """
    now = time.time()
    session_path = ps.find_session_file(cfg)
    if not session_path:
        return _empty_snapshot(
            now,
            "Sesi web PR.Social belum ditemukan — klik Perbarui Sesi PR.Social atau Import Sesi PR.Social di GUI.",
        )
    cookie = ps._cookie_header(session_path)
    if not cookie:
        out = _empty_snapshot(now, "Cookie sesi PR.Social tidak ditemukan — klik Perbarui Sesi PR.Social atau Import Sesi PR.Social di GUI.")
        out["session_found"] = True
        return out
    site = ps._site_url(cfg)
    networks = []
    network_error = ""
    try:
        networks = fetch_networks(site, cookie, timeout=timeout)
    except Exception as exc:  # noqa: BLE001
        network_error = _sanitize_error(exc)
    if platforms is None:
        source_platforms = [n["platform"] for n in networks] or list(SUPPORTED_PLATFORMS)
    elif isinstance(platforms, (list, tuple, set)):
        source_platforms = list(platforms)
    else:
        source_platforms = [platforms]
    wanted = []
    for item in source_platforms:
        slug = _safe_slug(item)
        if slug and slug not in wanted:
            wanted.append(slug)
    # Explicitly empty list is respected: caller asked for "no connected
    # platforms", so do not fall back to fetching every platform.

    tasks_all = []
    errors = []
    if platforms is None and network_error:
        errors.append("networks: %s" % network_error)
    platform_meta = {}
    caps = []
    loaded_platforms = []
    ok_any = not wanted

    def _load_one(plat):
        try:
            tasks, info = fetch_available(site, cookie, plat, limit=limit, timeout=timeout)
            return plat, tasks, info, None
        except Exception as exc:  # noqa: BLE001
            return plat, [], None, _sanitize_error(exc)

    if wanted:
        workers = min(8, len(wanted))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            loaded = list(pool.map(_load_one, wanted))
        for plat, tasks, info, err in loaded:
            if err:
                errors.append("%s: %s" % (plat, err))
                continue
            ok_any = True
            loaded_platforms.append(plat)
            tasks_all.extend(tasks)
            platform_meta[plat] = {
                "count": info["count"],
                "total": info["total"],
                "has_more": info["has_more"],
                "left": info["left"],
                "action_counts": info["action_counts"],
            }
            caps.extend(info["exhausted_pairs"])

    socials = _empty_socials()
    try:
        socials = fetch_socials(site, cookie, timeout=timeout)
    except Exception as exc:  # noqa: BLE001
        errors.append("socials: %s" % _sanitize_error(exc))

    by_platform = {}
    by_action = {}
    for task in tasks_all:
        by_platform[task["platform"]] = by_platform.get(task["platform"], 0) + 1
        by_action[task["action"]] = by_action.get(task["action"], 0) + 1
    tasks_all.sort(key=lambda t: (-t["reward"], -t["remaining"], t["id"]))

    out = {
        "ok": bool(ok_any),
        "source": "prsocial-web-tasks",
        "source_label": "Katalog tugas web PR.Social (read-only)",
        "experimental": True,
        "unofficial": True,
        "read_only": True,
        "live_actions": False,
        "fetched_at": round(time.time(), 3),
        "fetched_iso": _iso_now(),
        "platforms": loaded_platforms,
        "networks": networks,
        "tasks": tasks_all,
        "counts": {
            "total": len(tasks_all),
            "by_platform": by_platform,
            "by_action": by_action,
        },
        "platform_meta": platform_meta,
        "caps": caps,
        "session_found": True,
        "socials": socials,
        "errors": errors,
        "error": "",
        "note": "",
    }
    if not ok_any:
        out["error"] = errors[0] if errors else "Gagal memuat katalog tugas web."
    elif errors:
        out["note"] = "Sebagian data gagal dimuat: " + "; ".join(errors)[:240]
    return out
