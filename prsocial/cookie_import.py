"""Import Instagram browser cookies, save executor sessions, and link accounts.

Users export cookies from a logged-in Instagram browser session (Playwright
storage_state, Cookie-Editor / EditThisCookie array, or a multi-account
exporter).  This module validates that a ``sessionid`` exists, optionally
verifies the login in a headless browser, writes the normalized session to
``sessions/instagram_<username>.json`` with mode 0600, links the username to
the PR.Social API key, and adds it to ``single.accounts`` in config.json.

Cookie values are never logged or returned in reports.
"""

import json
import logging
import os
import re
import tempfile
import time
from urllib.parse import urlparse

from .instagram_executor import (
    DEFAULT_USER_AGENT,
    _human_verification,
    _login_wall,
    _normalize_cookie,
    has_instagram_session,
    instagram_session_path,
    load_storage_state,
)

log = logging.getLogger("prsocial.cookie_import")

_USERNAME_RE = re.compile(r"^[a-z0-9._]{1,30}$")
_TERMUX_MOBILE_UA = (
    "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
)
_TERMUX_LOGIN_VIEWPORT = {"width": 390, "height": 640}


def _login_context_options(termux=False):
    """Browser context options for manual IG login, mobile-sized on Termux X11."""
    if termux:
        return {
            "viewport": dict(_TERMUX_LOGIN_VIEWPORT),
            "screen": dict(_TERMUX_LOGIN_VIEWPORT),
            "locale": "en-US",
            "user_agent": _TERMUX_MOBILE_UA,
            "is_mobile": True,
            "has_touch": True,
            "device_scale_factor": 1,
            "extra_http_headers": {"Accept-Language": "en-US,en;q=0.9"},
        }
    return {
        "viewport": {"width": 1366, "height": 900},
        "locale": "en-US",
        "user_agent": DEFAULT_USER_AGENT,
        "extra_http_headers": {"Accept-Language": "en-US,en;q=0.9"},
    }
_NON_PROFILE_PATHS = {
    "about", "accounts", "api", "auth_platform", "challenge", "developer",
    "direct", "emails", "explore", "help", "legal", "popular", "press",
    "privacy", "reels", "session", "settings", "stories", "terms",
    "two_factor", "web", "your_activity",
}

_LOGIN_PROBE_JS = r"""
() => {
  const body = (document.body && document.body.innerText || '').toLowerCase();
  const links = [];
  for (const a of document.querySelectorAll('a[href]')) {
    const raw = (a.getAttribute('href') || '').toLowerCase();
    const m = raw.match(/^\/([a-z0-9._]{1,30})\/?$/);
    if (m) links.push(m[1]);
  }
  return {
    path: (location.pathname || '').toLowerCase(),
    body: body.slice(0, 4000),
    links: Array.from(new Set(links)),
  };
}
"""


class CookieImportError(ValueError):
    """Raised for invalid cookie input or an unsupported export format."""


def normalize_username(raw):
    """Normalize an Instagram username or profile URL to lowercase."""
    text = str(raw or "").strip()
    if not text:
        raise CookieImportError("username Instagram wajib diisi")
    if "://" in text or "instagram.com/" in text.lower():
        if "://" not in text:
            text = "https://" + text
        parsed = urlparse(text)
        path = (parsed.path or "").strip("/")
        if not path:
            raise CookieImportError("URL profil Instagram tidak berisi username")
        text = path.split("/")[0]
    text = text.strip().lstrip("@").strip().lower()
    if not _USERNAME_RE.match(text) or not any(c.isalnum() for c in text):
        raise CookieImportError("username Instagram tidak valid: %s" % text[:40])
    return text


def _parse_netscape_cookies(text):
    """Parse a Netscape cookies.txt export into raw cookie dicts."""
    cookies = []
    for line in text.splitlines():
        if not line.strip():
            continue
        http_only = line.startswith("#HttpOnly_")
        if line.startswith("#") and not http_only:
            continue
        if http_only:
            line = line[len("#HttpOnly_"):]
        parts = line.split("\t")
        if len(parts) < 7:
            continue
        domain, _sub, path, secure, expiry, name, value = parts[:7]
        name = name.strip()
        if not name:
            continue
        item = {
            "name": name,
            "value": value,
            "domain": domain,
            "path": path or "/",
            "secure": str(secure).strip().upper() == "TRUE",
            "httpOnly": http_only,
        }
        try:
            expires = float(expiry)
            if expires > 0:
                item["expires"] = expires
        except (TypeError, ValueError):
            pass
        cookies.append(item)
    return cookies


def _parse_cookie_blob(value):
    """Decode raw text/JSON/header/Netscape cookie input to Python objects."""
    if isinstance(value, (list, dict)):
        return value
    if isinstance(value, bytes):
        value = value.decode("utf-8", "replace")
    text = str(value or "").lstrip("\ufeff").strip()
    if not text:
        raise CookieImportError("data cookie kosong")

    if text[0] in "[{":
        try:
            return json.loads(text)
        except json.JSONDecodeError as exc:
            raise CookieImportError("JSON cookie tidak valid: %s" % exc.msg)

    if "\t" in text:
        cookies = _parse_netscape_cookies(text)
        if cookies:
            return cookies

    if "=" in text:
        cookies = []
        for line in text.splitlines():
            line = re.sub(r"^\s*cookie\s*:\s*", "", line.strip(), flags=re.I)
            for chunk in line.split(";"):
                if "=" not in chunk:
                    continue
                name, val = chunk.split("=", 1)
                name = name.strip()
                val = val.strip()
                if not name or not val:
                    continue
                if name.lower() in ("path", "domain", "expires", "max-age",
                                    "samesite", "secure", "httponly"):
                    continue
                cookies.append({
                    "name": name,
                    "value": val,
                    "domain": ".instagram.com",
                    "path": "/",
                    "secure": True,
                    "httpOnly": False,
                })
        if cookies:
            return cookies

    raise CookieImportError(
        "format cookie tidak dikenali — gunakan JSON ekspor, header cookie, "
        "atau Netscape cookies.txt")


def _build_storage_state(raw_cookies, origins=None):
    if isinstance(raw_cookies, (str, bytes)):
        parsed = _parse_cookie_blob(raw_cookies)
        raw_cookies = parsed.get("cookies") if isinstance(parsed, dict) else parsed
    if not isinstance(raw_cookies, list) or not raw_cookies:
        raise CookieImportError("daftar cookie kosong atau tidak valid")
    out = []
    for item in raw_cookies:
        norm = _normalize_cookie(item)
        if norm is not None:
            out.append(norm)
    if not any(c.get("name") == "sessionid" and str(c.get("value") or "").strip()
               for c in out):
        raise CookieImportError(
            "cookie 'sessionid' Instagram tidak ditemukan — ekspor ulang cookies "
            "saat browser sudah login ke akun Instagram")
    return {"cookies": out, "origins": origins if isinstance(origins, list) else []}


def _exporter_entries(entries, wanted):
    sessions = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        service = str(entry.get("service") or entry.get("platform") or "").strip().lower()
        if service and service not in ("instagram", "instagram.com", "ig", "instagram "):
            continue
        account = (entry.get("account") or entry.get("username")
                   or entry.get("user") or entry.get("name"))
        if account:
            try:
                account = normalize_username(account)
            except CookieImportError:
                continue
        else:
            account = wanted
        if not account:
            raise CookieImportError(
                "akun di file exporter tidak punya field account; isi username")
        if wanted and account != wanted:
            continue
        cookies = entry.get("cookies")
        if cookies is None:
            cookies = entry.get("cookie")
        state = _build_storage_state(cookies, entry.get("origins"))
        sessions.append({"username": account, "storage_state": state,
                         "format": "exporter"})
    if not sessions:
        if wanted:
            raise CookieImportError("akun @%s tidak ditemukan di file exporter" % wanted)
        raise CookieImportError("file exporter tidak berisi akun Instagram yang valid")
    return sessions


def parse_instagram_sessions(raw, username=None):
    """Return [{'username', 'storage_state', 'format'}] from a cookie export."""
    data = _parse_cookie_blob(raw)
    wanted = normalize_username(username) if username else None

    if isinstance(data, dict) and isinstance(data.get("accounts"), list):
        return _exporter_entries(data["accounts"], wanted)

    if (isinstance(data, list) and data
            and all(isinstance(x, dict) and ("cookies" in x or "account" in x)
                    for x in data)):
        return _exporter_entries(data, wanted)

    if not wanted:
        raise CookieImportError(
            "username Instagram wajib diisi untuk format ini "
            "(contoh: --username namakamu)")

    origins = []
    if isinstance(data, dict):
        if not isinstance(data.get("cookies"), list):
            raise CookieImportError(
                "format JSON tidak dikenali — butuh {\"cookies\":[...]} atau "
                "exporter {\"accounts\":[...]}")
        raw_cookies = data["cookies"]
        origins = data.get("origins") if isinstance(data.get("origins"), list) else []
        fmt = "playwright"
    elif isinstance(data, list):
        raw_cookies = data
        fmt = "extension"
    else:
        raise CookieImportError("format cookie tidak dikenali")

    state = _build_storage_state(raw_cookies, origins)
    return [{"username": wanted, "storage_state": state, "format": fmt}]


def save_instagram_session(cfg, username, storage_state, session_dir=None):
    """Write a normalized storage state to sessions/instagram_<user>.json (0600)."""
    path = instagram_session_path(cfg, username, session_dir)
    directory = os.path.dirname(path) or "."
    os.makedirs(directory, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".ig-session-", dir=directory)
    try:
        os.chmod(tmp, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(storage_state, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, path)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return path
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def _profile_links(probe):
    links = []
    for item in probe.get("links") or []:
        name = str(item or "").strip().lower()
        if name and name not in _NON_PROFILE_PATHS and _USERNAME_RE.match(name):
            links.append(name)
    return list(dict.fromkeys(links))


def verify_instagram_login(storage_state, username, timeout=25):
    """Check the session in headless Instagram; return {'verified', 'reason'}.

    verified is True (session logged in as username), False (rejected/login
    wall or belongs to a different username), or None (verification couldn't
    run / was inconclusive).
    """
    username = normalize_username(username)
    try:
        from playwright.sync_api import sync_playwright
        from .platform_signup import _launch_browser
    except Exception:  # noqa: BLE001
        return {"verified": None,
                "reason": "Playwright tidak tersedia — verifikasi dilewati"}

    timeout = max(8, min(int(timeout or 25), 90))
    started = time.monotonic()
    try:
        with sync_playwright() as p:
            try:
                browser = _launch_browser(p, headless=True)
            except Exception as exc:  # noqa: BLE001
                return {"verified": None,
                        "reason": "browser verifikasi gagal dibuka: %s" % str(exc)[:120]}
            context = None
            try:
                context = browser.new_context(
                    storage_state=storage_state,
                    viewport={"width": 1366, "height": 900},
                    locale="en-US",
                    user_agent=DEFAULT_USER_AGENT,
                    extra_http_headers={"Accept-Language": "en-US,en;q=0.9"},
                )
                if not has_instagram_session(context):
                    return {"verified": False,
                            "reason": "sessionid tidak masuk ke context browser"}
                page = context.new_page()
                try:
                    page.goto("https://www.instagram.com/accounts/edit/",
                              wait_until="domcontentloaded",
                              timeout=min(timeout * 1000, 45000))
                except Exception as exc:  # noqa: BLE001
                    return {"verified": None,
                            "reason": "halaman verifikasi gagal dimuat: %s" % str(exc)[:120]}

                deadline = started + min(timeout, 12)
                probe = {}
                while time.monotonic() < deadline:
                    page.wait_for_timeout(400)
                    try:
                        path = (urlparse(page.url).path or "").lower()
                    except Exception:  # noqa: BLE001
                        path = ""
                    if "/accounts/suspended" in path or _human_verification(page):
                        return {"verified": False,
                                "reason": "Instagram meminta verifikasi manusia (Confirm you're human)"}
                    if any(part in path for part in ("/accounts/login", "/challenge",
                                                     "/two_factor", "/auth_platform")):
                        return {"verified": False,
                                "reason": "cookie ditolak Instagram (diminta login/challenge)"}
                    if _login_wall(page):
                        return {"verified": False,
                                "reason": "cookie ditolak Instagram (halaman login)"}
                    try:
                        probe = page.evaluate(_LOGIN_PROBE_JS) or {}
                    except Exception:  # noqa: BLE001
                        continue
                    body = str(probe.get("body") or "").lower()
                    links = _profile_links(probe)
                    if username in links:
                        return {"verified": True, "reason": ""}
                    if username in body and len(body) > 80:
                        return {"verified": True, "reason": ""}
                    if (links and time.monotonic() - started >= 2.5
                            and username not in body):
                        return {"verified": False,
                                "reason": "cookie milik akun lain (@%s)" % links[0]}

                body = str(probe.get("body") or "").lower()
                links = _profile_links(probe)
                if username in links or username in body:
                    return {"verified": True, "reason": ""}
                if links:
                    return {"verified": False,
                            "reason": "cookie milik akun lain (@%s)" % links[0]}
                return {"verified": None,
                        "reason": "username tidak terlihat di halaman verifikasi"}
            finally:
                if context is not None:
                    try:
                        context.close()
                    except Exception:  # noqa: BLE001
                        pass
                try:
                    browser.close()
                except Exception:  # noqa: BLE001
                    pass
    except Exception as exc:  # noqa: BLE001
        return {"verified": None,
                "reason": "verifikasi gagal: %s" % str(exc)[:140]}


def _confirm_logged_in_as(page, username, timeout=10):
    """Return (True, '') / (False, reason) / (None, reason) after login."""
    try:
        page.goto("https://www.instagram.com/accounts/edit/",
                  wait_until="domcontentloaded", timeout=min(int(timeout * 1000), 30000))
    except Exception:  # noqa: BLE001
        pass
    deadline = time.monotonic() + max(3, timeout)
    probe = {}
    last_links = []
    while time.monotonic() < deadline:
        try:
            path = (urlparse(page.url).path or "").lower()
            if "/accounts/suspended" in path or _human_verification(page):
                return False, ("Instagram meminta verifikasi manusia (Confirm you're human) — "
                               "selesaikan verifikasi di browser yang terbuka lalu coba lagi")
            if any(part in path for part in ("/accounts/login", "/challenge",
                                             "/two_factor", "/auth_platform")):
                return False, "masih di halaman login Instagram"
            if _login_wall(page):
                return False, "masih di halaman login Instagram"
            probe = page.evaluate(_LOGIN_PROBE_JS) or {}
        except Exception:  # noqa: BLE001
            page.wait_for_timeout(500)
            continue
        body = str(probe.get("body") or "").lower()
        links = _profile_links(probe)
        if username in links or username in body:
            return True, ""
        if links:
            last_links = links
        page.wait_for_timeout(500)
    if last_links:
        return False, "login sebagai akun lain (@%s)" % last_links[0]
    return None, "identitas akun tidak terbaca di halaman"


def interactive_instagram_login(cfg, username, session_dir=None, timeout=300,
                                progress=None, should_cancel=None):
    """Open a headed browser, let the user log in manually, save session 0600.

    Password is never captured or stored. Cancellation closes the browser and
    leaves any existing session file untouched.
    """
    emit = progress or (lambda _msg: None)
    try:
        username = normalize_username(username)
    except CookieImportError as exc:
        return {"ok": False, "error": str(exc), "session_file": None}
    try:
        from playwright.sync_api import sync_playwright
        from .platform_signup import (
            _launch_browser,
            browser_runtime_info,
            is_termux,
            termux_browser_install_command,
        )
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "Playwright belum terpasang: %s" % str(exc)[:160],
                "session_file": None}

    termux = is_termux()
    if termux:
        info = browser_runtime_info()
        if not info.get("playwright") or not info.get("chromium"):
            return {"ok": False,
                    "error": ("Browser otomatis Termux belum lengkap. Jalankan: %s, "
                              "lalu restart server." % termux_browser_install_command()),
                    "session_file": None}
        if not info.get("display"):
            return {"ok": False,
                    "error": ("Di Termux, login browser tampil butuh layar X "
                              "(Termux:X11/VNC) dan DISPLAY belum aktif. Alternatif tanpa "
                              "layar: gunakan Import Cookie IG dari browser yang sudah login."),
                    "session_file": None}

    path = instagram_session_path(cfg, username, session_dir)
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    timeout = max(30, min(int(timeout or 300), 900))
    started = time.monotonic()
    state = None
    note = ""

    emit("Membuka jendela browser login Instagram untuk @%s…" % username)
    try:
        with sync_playwright() as p:
            try:
                browser = _launch_browser(p, headless=False)
            except Exception as exc:  # noqa: BLE001
                return {"ok": False,
                        "error": "browser login gagal dibuka: %s" % str(exc)[:360],
                        "session_file": None}
            context = None
            try:
                context = browser.new_context(
                    **_login_context_options(termux))
                page = context.new_page()
                try:
                    page.goto("https://www.instagram.com/accounts/login/?hl=en",
                              wait_until="domcontentloaded", timeout=45000)
                except Exception as exc:  # noqa: BLE001
                    return {"ok": False,
                            "error": "gagal membuka halaman login: %s" % str(exc)[:160],
                            "session_file": None}
                emit("Selesaikan login @%s di jendela browser (password tidak disimpan)…" % username)
                auth_parts = ("/accounts/login", "/accounts/suspended", "/challenge",
                              "/two_factor", "/auth_platform")
                challenge_notified = False
                while time.monotonic() - started < timeout:
                    if should_cancel and should_cancel():
                        return {"ok": False, "cancelled": True,
                                "error": "Login ulang dibatalkan — sesi lama tidak diubah",
                                "session_file": None}
                    try:
                        if page.is_closed():
                            return {"ok": False,
                                    "error": "Jendela browser ditutup sebelum login selesai",
                                    "session_file": None}
                    except Exception:  # noqa: BLE001
                        pass
                    try:
                        cookies = context.cookies("https://www.instagram.com")
                        has_session = any(
                            c.get("name") == "sessionid" and c.get("value")
                            for c in cookies)
                        url = (page.url or "").lower()
                    except Exception:  # noqa: BLE001
                        page.wait_for_timeout(800)
                        continue
                    if has_session and any(part in url for part in auth_parts):
                        if not challenge_notified:
                            challenge_notified = True
                            emit("Instagram meminta verifikasi tambahan — selesaikan di "
                                 "jendela browser yang terbuka…")
                    elif has_session:
                        challenge_notified = False
                    if has_session and not any(part in url for part in auth_parts):
                        try:
                            if page.locator('input[name="password"]').count() == 0:
                                page.wait_for_timeout(1500)
                                emit("Login terdeteksi — memeriksa akun Instagram…")
                                ok, reason = _confirm_logged_in_as(page, username, timeout=10)
                                if ok is False:
                                    return {"ok": False, "error": reason,
                                            "session_file": None}
                                if ok is None:
                                    note = reason
                                raw_state = context.storage_state()
                                state = _build_storage_state(
                                    raw_state.get("cookies"), raw_state.get("origins"))
                                break
                        except CookieImportError as exc:
                            return {"ok": False, "error": str(exc),
                                    "session_file": None}
                        except Exception:  # noqa: BLE001
                            pass
                    page.wait_for_timeout(800)
            finally:
                if context is not None:
                    try:
                        context.close()
                    except Exception:  # noqa: BLE001
                        pass
                try:
                    browser.close()
                except Exception:  # noqa: BLE001
                    pass
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "login ulang gagal: %s" % str(exc)[:360],
                "session_file": None}

    if state is None:
        return {"ok": False,
                "error": "login tidak terdeteksi dalam %ds — sesi lama tidak diubah" % timeout,
                "session_file": None}
    try:
        saved_path = save_instagram_session(cfg, username, state, session_dir=session_dir)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "gagal menyimpan sesi: %s" % str(exc)[:160],
                "session_file": None}
    return {"ok": True, "username": username, "session_file": saved_path,
            "cookie_count": len(state.get("cookies") or []), "note": note}


def verify_instagram_session(cfg, username, session_dir=None, timeout=25):
    """Verify an already-saved session file without exposing cookie values."""
    username = normalize_username(username)
    path = instagram_session_path(cfg, username, session_dir)
    try:
        state = load_storage_state(path, username=username)
    except Exception as exc:  # noqa: BLE001
        return {"verified": False, "reason": "sesi tidak valid: %s" % str(exc)[:160]}
    return verify_instagram_login(state, username, timeout=timeout)


def link_instagram_account(client, username):
    """Link one Instagram username to the API key via /accounts/add."""
    payload = client.add_accounts("instagram", [username])
    data = payload if isinstance(payload, dict) else {}
    added = int(data.get("added") or 0)
    reactivated = int(data.get("reactivated") or 0)
    already = int(data.get("already_yours") or 0)
    on_site = [str(x) for x in (data.get("on_site") or [])]
    taken = [str(x) for x in (data.get("taken") or [])]
    invalid = [str(x) for x in (data.get("invalid") or [])]
    limit_reached = [str(x) for x in (data.get("limit_reached") or [])]
    linked = (added + reactivated + already) > 0 and not on_site

    status = "belum tertaut"
    if added:
        status = "baru ditautkan"
    elif reactivated:
        status = "diaktifkan kembali"
    elif already:
        status = "sudah tertaut"

    error = ""
    if not linked:
        if on_site:
            error = ("akun terhubung ke profil web PR.Social — lepas dulu di "
                     "Profil dan keamanan web, lalu import ulang")
        elif taken:
            error = "akun sudah dipakai API key lain"
        elif invalid:
            error = "username ditolak PR.Social (invalid)"
        elif limit_reached:
            error = "batas akun API key tercapai"
        else:
            error = "PR.Social tidak menautkan akun (respons tanpa added/already_yours)"

    confirm = None
    for item in data.get("confirm") or []:
        if isinstance(item, dict):
            name = str(item.get("username") or "").strip().lstrip("@").lower()
            if name == username:
                confirm = dict(item)
                break
        elif str(item).strip().lstrip("@").lower() == username:
            confirm = {"username": username, "state": "none"}
            break

    return {
        "linked": bool(linked),
        "status": status,
        "added": added,
        "reactivated": reactivated,
        "already_yours": already,
        "on_site": on_site,
        "taken": taken,
        "invalid": invalid,
        "limit_reached": limit_reached,
        "check_queued": int(data.get("check_queued") or 0),
        "total_active": data.get("total_active"),
        "confirm": confirm,
        "error": error,
    }


def ensure_single_account(cfg, username, persist=True, existing=None):
    """Add username to cfg single.accounts, keeping existing entries."""
    username = normalize_username(username)
    single = cfg.data.setdefault("single", {})
    accounts = single.get("accounts")
    if not isinstance(accounts, list):
        accounts = []
    if existing:
        for item in existing:
            try:
                name = normalize_username(item)
            except CookieImportError:
                continue
            if name not in {str(a).strip().lstrip("@").lower() for a in accounts}:
                accounts.append(name)
    changed = username not in {str(a).strip().lstrip("@").lower() for a in accounts}
    if changed:
        accounts.append(username)
    single["accounts"] = accounts

    saved = False
    save_error = None
    if persist and changed:
        path = getattr(cfg, "path", None) or "config.json"
        directory = os.path.dirname(os.path.abspath(path)) or "."
        try:
            os.makedirs(directory, exist_ok=True)
            data = {}
            if os.path.exists(path):
                with open(path, encoding="utf-8") as fh:
                    data = json.load(fh)
                if not isinstance(data, dict):
                    data = {}
            section = data.setdefault("single", {})
            if not isinstance(section, dict):
                section = {}
                data["single"] = section
            disk_accounts = section.get("accounts")
            if not isinstance(disk_accounts, list):
                disk_accounts = []
            for item in accounts:
                if item not in disk_accounts:
                    disk_accounts.append(item)
            section["accounts"] = disk_accounts
            fd, tmp = tempfile.mkstemp(prefix=".config-", dir=directory)
            try:
                os.chmod(tmp, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as fh:
                    json.dump(data, fh, indent=2, ensure_ascii=False)
                    fh.write("\n")
                os.replace(tmp, path)
                os.chmod(path, 0o600)
            finally:
                if os.path.exists(tmp):
                    try:
                        os.unlink(tmp)
                    except OSError:
                        pass
            saved = True
        except Exception as exc:  # noqa: BLE001
            save_error = str(exc)[:160]
            log.warning("ig-import: gagal menyimpan config %s: %s", path, save_error)
    return {"changed": bool(changed), "saved": bool(saved), "error": save_error}


def import_instagram_cookies(client, cfg, raw, username=None, session_dir=None,
                             verify=True, link=True, persist_config=True,
                             timeout=25, dry_run=False):
    """Import one or more Instagram cookie exports → session + PR.Social link.

    Returns a JSON-safe report (never includes cookie values).
    """
    try:
        sessions = parse_instagram_sessions(raw, username=username)
    except CookieImportError as exc:
        return {"ok": False, "results": [], "errors": [str(exc)],
                "imported": 0, "linked": 0, "total": 0}

    existing_single = list(cfg.get("single.accounts", []) or [])
    if not existing_single and link and client is not None and not dry_run:
        try:
            linked_accounts = client.list_accounts(limit=500).get("accounts", [])
            existing_single = [str(a.get("username")) for a in linked_accounts
                               if a.get("status") == "active" and a.get("username")]
        except Exception:  # noqa: BLE001
            existing_single = []

    results = []
    errors = []
    for session in sessions:
        name = session["username"]
        state = session["storage_state"]
        entry = {
            "username": name,
            "ok": False,
            "format": session["format"],
            "cookie_count": len(state.get("cookies") or []),
            "session_file": None,
            "verified": None,
            "verify_reason": "",
            "linked": None,
            "link": None,
            "config_updated": False,
            "config_saved": False,
            "config_error": None,
            "error": "",
        }
        if verify:
            check = verify_instagram_login(state, name, timeout=timeout)
            entry["verified"] = check.get("verified")
            entry["verify_reason"] = check.get("reason") or ""
            if check.get("verified") is False:
                entry["error"] = "verifikasi login gagal: %s" % entry["verify_reason"]
                errors.append("@%s: %s" % (name, entry["error"]))
                log.warning("ig-import: @%s ditolak — %s", name, entry["error"])
                results.append(entry)
                continue
        else:
            entry["verify_reason"] = "verifikasi dilewati"

        if dry_run:
            entry["ok"] = True
            entry["session_file"] = instagram_session_path(cfg, name, session_dir)
            entry["dry_run"] = True
            results.append(entry)
            continue

        try:
            path = save_instagram_session(cfg, name, state, session_dir=session_dir)
        except Exception as exc:  # noqa: BLE001
            entry["error"] = "gagal menyimpan sesi: %s" % str(exc)[:180]
            errors.append("@%s: %s" % (name, entry["error"]))
            log.error("ig-import: @%s %s", name, entry["error"])
            results.append(entry)
            continue
        entry["session_file"] = path
        log.info("ig-import: sesi @%s disimpan — %d cookie → %s (0600)",
                 name, entry["cookie_count"], path)
        if entry["verified"] is True:
            log.info("ig-import: verifikasi login @%s berhasil", name)
        elif entry["verified"] is None and verify:
            log.warning("ig-import: verifikasi @%s tidak meyakinkan (%s) — sesi tetap disimpan",
                        name, entry["verify_reason"])
        elif not verify:
            log.info("ig-import: verifikasi login @%s dilewati (--no-verify)", name)

        if link:
            if client is None or not hasattr(client, "add_accounts"):
                entry["linked"] = False
                entry["error"] = "client PR.Social tidak mendukung /accounts/add"
                errors.append("@%s: %s" % (name, entry["error"]))
            else:
                try:
                    link_result = link_instagram_account(client, name)
                    entry["link"] = link_result
                    entry["linked"] = bool(link_result.get("linked"))
                    if entry["linked"]:
                        log.info("ig-import: @%s PR.Social: %s (total aktif %s)",
                                 name, link_result.get("status"),
                                 link_result.get("total_active"))
                        if persist_config:
                            conf = ensure_single_account(
                                cfg, name, persist=True, existing=existing_single)
                            entry["config_updated"] = conf["changed"]
                            entry["config_saved"] = conf["saved"]
                            entry["config_error"] = conf["error"]
                            if conf["changed"]:
                                log.info("ig-import: @%s ditambahkan ke single.accounts%s",
                                         name, " (config.json)" if conf["saved"] else "")
                        confirm = link_result.get("confirm")
                        if confirm and str(confirm.get("state") or "") != "confirmed":
                            log.warning(
                                "ig-import: @%s butuh konfirmasi like pertama "
                                "(state=%s%s)", name, confirm.get("state") or "?",
                                ", post_url=%s" % confirm.get("post_url")
                                if confirm.get("post_url") else "")
                    else:
                        entry["error"] = link_result.get("error") or "link PR.Social gagal"
                        errors.append("@%s: %s" % (name, entry["error"]))
                        log.warning("ig-import: @%s gagal ditautkan — %s",
                                    name, entry["error"])
                except Exception as exc:  # noqa: BLE001
                    entry["linked"] = False
                    entry["error"] = "link PR.Social gagal: %s" % str(exc)[:180]
                    errors.append("@%s: %s" % (name, entry["error"]))
                    log.warning("ig-import: @%s %s", name, entry["error"])
        else:
            entry["linked"] = None

        entry["ok"] = bool(entry["session_file"]) and (
            not link or bool(entry.get("linked")))
        results.append(entry)

    ok = bool(results) and all(r.get("ok") for r in results) and not errors
    return {
        "ok": ok,
        "results": results,
        "errors": errors,
        "imported": sum(1 for r in results if r.get("session_file")),
        "linked": sum(1 for r in results if r.get("linked")),
        "total": len(results),
    }
