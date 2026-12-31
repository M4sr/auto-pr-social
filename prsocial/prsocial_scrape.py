"""Scrape data resmi worker PR.Social lewat sesi web yang tersimpan.

Modul ini hanya membaca (GET) halaman Worker PR.Social dan endpoint cabinet
yang sama dengan yang dipakai halaman tersebut. Tidak ada aksi tulis, tidak
mengubah akun, dan tidak pernah mengembalikan token, cookie, atau API key ke
pemanggil — hanya angka ringkasan yang aman ditampilkan di GUI/log.

Jalur utama memakai Playwright (opsional) untuk membaca data JSON yang
ditempel server di halaman /worker; jika Playwright/browser tidak tersedia,
modul mencoba fallback HTTP murni ke endpoint /api/cabinet/tasks, /wallet,
dan /dashboard memakai cookie sesi yang sama.
"""

import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone


def _session_dir(cfg):
    reg = cfg.section("registration") if hasattr(cfg, "section") else {}
    sdir = str((reg or {}).get("session_dir") or "sessions")
    if not os.path.isabs(sdir):
        cfg_path = getattr(cfg, "path", None)
        if cfg_path:
            sdir = os.path.join(os.path.dirname(os.path.abspath(cfg_path)), sdir)
    return sdir


def _site_url(cfg):
    reg = cfg.section("registration") if hasattr(cfg, "section") else {}
    site = str((reg or {}).get("site_url") or "https://pr.social").strip().rstrip("/")
    if site.startswith(("http://", "https://")):
        return site
    return "https://pr.social"


def find_session_file(cfg):
    """Return the newest Playwright storage-state file with a PR.Social token."""
    sdir = _session_dir(cfg)
    if not os.path.isdir(sdir):
        return None
    candidates = []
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
        cookies = state.get("cookies") if isinstance(state, dict) else None
        if not isinstance(cookies, list):
            continue
        names = {str(c.get("name")) for c in cookies if isinstance(c, dict)
                 and str(c.get("domain") or "").endswith("pr.social")}
        if "token" in names:
            return path
    return None


def _cookie_header(session_path):
    try:
        with open(session_path, encoding="utf-8") as fh:
            state = json.load(fh)
    except (OSError, ValueError):
        return ""
    cookies = []
    for cookie in state.get("cookies") or []:
        if not isinstance(cookie, dict):
            continue
        domain = str(cookie.get("domain") or "")
        name = str(cookie.get("name") or "")
        value = cookie.get("value")
        if name and value is not None and domain.endswith("pr.social"):
            cookies.append("%s=%s" % (name, value))
    return "; ".join(cookies)


def _to_float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _to_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _iso_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(value):
    text = str(value or "").strip()
    if not text:
        return None
    try:
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def _clean_hold(hold):
    raw_days = hold.get("days") if isinstance(hold, dict) else None
    days = []
    if isinstance(raw_days, list):
        for item in raw_days:
            if not isinstance(item, dict):
                continue
            days.append({
                "day": str(item.get("day") or ""),
                "amount": round(_to_float(item.get("amount")), 6),
                "free_at": str(item.get("free_at") or ""),
            })
    return {
        "total": round(_to_float(hold.get("total") if isinstance(hold, dict) else 0), 6),
        "days": days,
    }


def _withdraw_summary(balance, hold):
    now = datetime.now(timezone.utc)
    future_total = 0.0
    days = []
    for item in hold.get("days") or []:
        free_dt = _parse_iso(item.get("free_at"))
        amount = _to_float(item.get("amount"))
        if amount <= 0:
            continue
        if free_dt is not None and free_dt > now:
            future_total += amount
        days.append((free_dt, amount, item.get("free_at") or ""))
    withdrawable = max(0.0, round(_to_float(balance) - future_total, 6))
    upcoming = [d for d in days if d[0] is not None and d[0] > now]
    next_one = None
    if upcoming:
        upcoming.sort(key=lambda x: x[0])
        free_dt, amount, free_at = upcoming[0]
        next_one = {"amount": round(amount, 6), "free_at": free_at}
    return withdrawable, next_one


def parse_worker_payloads(scripts):
    """Extract the safe summary from inline ``application/json`` page payloads."""
    page = None
    for raw in scripts or []:
        if isinstance(raw, (dict, list)):
            obj = raw
        else:
            try:
                obj = json.loads(str(raw))
            except (ValueError, TypeError):
                continue
        if isinstance(obj, dict) and isinstance(obj.get("page"), dict):
            page = obj["page"]
            break
    if not isinstance(page, dict):
        return None

    me = page.get("me") if isinstance(page.get("me"), dict) else {}
    user = me.get("user") if isinstance(me.get("user"), dict) else {}
    overview = page.get("overview") if isinstance(page.get("overview"), dict) else {}
    stats = page.get("stats") if isinstance(page.get("stats"), dict) else {}
    software = page.get("software") if isinstance(page.get("software"), dict) else {}
    today_stats = stats.get("today") if isinstance(stats.get("today"), dict) else {}
    total_stats = stats.get("total") if isinstance(stats.get("total"), dict) else {}
    me_stats = me.get("stats") if isinstance(me.get("stats"), dict) else {}
    accounts = overview.get("accounts") if isinstance(overview.get("accounts"), dict) else {}

    hold = _clean_hold(software.get("hold") if isinstance(software.get("hold"), dict) else {})
    balance = round(_to_float(user.get("balance")), 6)
    withdrawable, next_withdrawable = _withdraw_summary(balance, hold)

    on_check = software.get("on_check") if isinstance(software.get("on_check"), dict) else None
    under_review = None
    if isinstance(on_check, dict):
        under_review = {
            "tasks": _to_int(on_check.get("tasks")),
            "sum": round(_to_float(on_check.get("sum")), 6),
        }

    today_tasks = _to_int(me_stats.get("today_tasks"))
    if not today_tasks:
        today_tasks = _to_int(today_stats.get("tasks"))
    today_earned = _to_float(me_stats.get("today_earned"))
    if not today_earned:
        today_earned = _to_float(today_stats.get("earned"))
    total_earned = _to_float(total_stats.get("earned"))
    if not total_earned:
        total_earned = _to_float(me_stats.get("total_earned"))

    data = {
        "ok": True,
        "source": "scrape-prsocial",
        "source_label": "Scrape Worker PR.Social",
        "account": str(user.get("username") or "") or None,
        "today": {
            "earned": round(today_earned, 6),
            "tasks": today_tasks,
        },
        "under_review": under_review,
        "balance": balance,
        "total_earned": round(total_earned, 6),
        "total_tasks": _to_int(total_stats.get("tasks")),
        "frozen": hold["total"],
        "hold": hold,
        "withdrawable_now": withdrawable,
        "next_withdrawable": next_withdrawable,
        "accounts": {
            "total": _to_int(accounts.get("total")),
            "active": _to_int(accounts.get("active")),
            "working_today": _to_int(accounts.get("working_today")),
            "check_failed": _to_int(accounts.get("check_failed")),
            "check_passed": _to_int(accounts.get("check_passed")),
        },
    }
    return data


def _extract_from_http(site, cookie):
    headers = {
        "User-Agent": ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
                       "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"),
        "Accept": "application/json",
        "X-Requested-With": "XMLHttpRequest",
        "Referer": site + "/worker",
        "Cookie": cookie,
    }

    def get_json(path):
        req = urllib.request.Request(site + path, headers=headers)
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read(2_000_000).decode("utf-8", "replace")
        data = json.loads(raw or "{}")
        if not isinstance(data, dict) or data.get("ok") is False:
            raise RuntimeError(str((data or {}).get("error") or "respons tidak valid")[:160])
        return data

    tasks = get_json("/api/cabinet/tasks")
    wallet = get_json("/api/cabinet/wallet")
    dashboard = get_json("/api/cabinet/dashboard")

    today_raw = dashboard.get("today") if isinstance(dashboard.get("today"), dict) else {}
    if not today_raw:
        raw = tasks.get("today") if isinstance(tasks.get("today"), dict) else {}
        today_raw = {"earned": raw.get("sum"), "tasks": raw.get("tasks")}
    withdraw = wallet.get("withdraw") if isinstance(wallet.get("withdraw"), dict) else {}
    hold = _clean_hold(withdraw.get("sw_hold") if isinstance(withdraw.get("sw_hold"), dict) else {
        "total": withdraw.get("sw_held") or 0,
        "days": [],
    })
    balance = round(_to_float(wallet.get("balance")), 6)
    withdrawable, next_withdrawable = _withdraw_summary(balance, hold)
    accepted_tasks = _to_int(today_raw.get("tasks"))
    accepted_earned = round(_to_float(today_raw.get("earned")), 6)
    return {
        "ok": True,
        "source": "cabinet-api-fallback",
        "source_label": "Cabinet API PR.Social (fallback tanpa browser)",
        "account": None,
        "today": {
            "earned": accepted_earned,
            "tasks": accepted_tasks,
        },
        "under_review": None,
        "balance": balance,
        "total_earned": None,
        "total_tasks": None,
        "frozen": hold["total"],
        "hold": hold,
        "withdrawable_now": withdrawable,
        "next_withdrawable": next_withdrawable,
        "accounts": {
            "total": 0, "active": 0, "working_today": 0,
            "check_failed": 0, "check_passed": 0,
        },
    }


def _scrape_with_playwright(site, session_path, timeout_s):
    from playwright.sync_api import sync_playwright  # lazy optional import
    from .platform_signup import _launch_browser

    timeout_ms = max(5, int(timeout_s)) * 1000
    with sync_playwright() as playwright:
        browser = _launch_browser(playwright, headless=True)
        context = None
        try:
            context = browser.new_context(
                storage_state=session_path,
                viewport={"width": 1366, "height": 900},
                locale="id-ID",
            )
            # Data resmi ada di HTML/JSON inline; blokir aset berat agar scrape ringan.
            context.route("**/*", lambda route: route.abort()
                          if route.request.resource_type in
                          ("image", "stylesheet", "font", "media", "script")
                          else route.continue_())
            page = context.new_page()
            page.goto(site + "/worker", wait_until="domcontentloaded", timeout=timeout_ms)
            deadline = time.time() + min(8.0, max(2.0, timeout_s / 4.0))
            scripts = []
            while time.time() < deadline:
                scripts = page.evaluate(
                    """() => Array.from(document.scripts)
                        .filter(s => s.type === 'application/json' && s.textContent)
                        .map(s => s.textContent)""")
                parsed = parse_worker_payloads(scripts)
                if parsed:
                    return parsed
                page.wait_for_timeout(350)
            if not scripts:
                raise RuntimeError("data halaman Worker PR.Social tidak ditemukan")
            raise RuntimeError("sesi PR.Social tidak memuat data worker (mungkin perlu Perbarui Sesi PR.Social)")
        finally:
            try:
                if context is not None:
                    context.close()
            except Exception:  # noqa: BLE001
                pass
            try:
                browser.close()
            except Exception:  # noqa: BLE001
                pass


def scrape_official(cfg, timeout_s=40):
    """Scrape official PR.Social worker figures. Never raises; never returns secrets."""
    started = time.time()
    session_path = find_session_file(cfg)
    if not session_path:
        return {
            "ok": False,
            "source": "scrape-prsocial",
            "error": "Sesi web PR.Social belum ada — klik Perbarui Sesi PR.Social atau Import Sesi PR.Social di GUI.",
            "fetched_at": round(started, 3),
            "fetched_iso": _iso_now(),
        }
    try:
        from .prsocial_session import inspect_session
        session_info = inspect_session(cfg, path=session_path)
        if session_info.get("expired") or not session_info.get("valid"):
            return {
                "ok": False,
                "source": "scrape-prsocial",
                "error": session_info.get("error") or (
                    "Sesi web PR.Social tidak valid — klik Perbarui Sesi PR.Social "
                    "atau Import Sesi PR.Social di GUI."),
                "fetched_at": round(started, 3),
                "fetched_iso": _iso_now(),
            }
    except Exception:  # noqa: BLE001
        pass
    site = _site_url(cfg)
    errors = []
    try:
        data = _scrape_with_playwright(site, session_path, timeout_s)
        data["fetched_at"] = round(time.time(), 3)
        data["fetched_iso"] = _iso_now()
        return data
    except Exception as exc:  # noqa: BLE001
        msg = str(exc).strip().splitlines()[0] if str(exc).strip() else exc.__class__.__name__
        msg = re.sub(r"(prsa_)[A-Za-z0-9_-]+", r"\1***", msg)[:180]
        errors.append(msg)

    # Fallback HTTP murni (tanpa Playwright/browser) memakai cookie sesi yang sama.
    try:
        cookie = _cookie_header(session_path)
        if not cookie:
            raise RuntimeError("cookie sesi PR.Social tidak ditemukan")
        data = _extract_from_http(site, cookie)
        data["fetched_at"] = round(time.time(), 3)
        data["fetched_iso"] = _iso_now()
        data["note"] = "Playwright gagal (%s); memakai fallback Cabinet API (on_check resmi tidak tersedia)." % errors[0]
        return data
    except Exception as exc:  # noqa: BLE001
        msg = str(exc).strip().splitlines()[0] if str(exc).strip() else exc.__class__.__name__
        msg = re.sub(r"(prsa_)[A-Za-z0-9_-]+", r"\1***", msg)[:180]
        errors.append(msg)

    return {
        "ok": False,
        "source": "scrape-prsocial",
        "error": "; ".join(errors)[:300],
        "fetched_at": round(time.time(), 3),
        "fetched_iso": _iso_now(),
    }
