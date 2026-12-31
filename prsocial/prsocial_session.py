"""Safe inspection, import, and manual login for the PR.Social web session.

PR.Social cabinet features (Tools, Wallet, Worker Web, live platform sync)
use the same browser session saved under ``sessions/``.  That session expires
periodically; this module detects expiry locally without exposing any cookie
or token value, accepts a fresh session export from a logged-in browser, and
can open a visible browser for a human-driven login.

No password is read, stored, or automated here.  Session files are written
atomically with mode 0600 inside a 0700 session directory.
"""

import base64
import json
import os
import re
import tempfile
import time
from datetime import datetime, timezone
from urllib.parse import urlparse

from . import prsocial_scrape as ps
from .cookie_import import _parse_netscape_cookies

DEFAULT_SESSION_FILE = "prsocial.json"
COOKIE_DOMAIN = "pr.social"
_HEADER_ATTRS = {
    "path", "domain", "expires", "max-age", "samesite", "secure", "httponly",
    "priority", "partitioned",
}
_SAME_SITE_MAP = {
    "strict": "Strict", "lax": "Lax", "none": "None", "no_restriction": "None",
}
_SESSION_ERROR = (
    "Sesi web PR.Social belum ditemukan — klik Perbarui Sesi PR.Social atau "
    "Import Sesi PR.Social di GUI."
)
_EXPIRED_ERROR = (
    "Sesi web PR.Social sudah kedaluwarsa — klik Perbarui Sesi PR.Social atau "
    "Import Sesi PR.Social di GUI."
)
_TERMUX_MOBILE_UA = (
    "Mozilla/5.0 (Linux; Android 13; Pixel 7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36"
)


class PrsocialSessionError(ValueError):
    """Raised for an invalid/expired session export."""


# Short alias for callers/tests that use the brand casing.
PrSocialSessionError = PrsocialSessionError


def _iso(ts):
    try:
        return datetime.fromtimestamp(float(ts), timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%SZ")
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def _resolve_session_dir(cfg):
    reg = cfg.section("registration") if hasattr(cfg, "section") else {}
    sdir = str((reg or {}).get("session_dir") or "sessions").strip() or "sessions"
    if not os.path.isabs(sdir):
        cfg_path = getattr(cfg, "path", None)
        if cfg_path:
            sdir = os.path.join(os.path.dirname(os.path.abspath(cfg_path)), sdir)
    return sdir


def _default_session_path(cfg):
    return os.path.join(_resolve_session_dir(cfg), DEFAULT_SESSION_FILE)


def _domain_matches(domain):
    raw = str(domain or "").strip().lower()
    if raw.startswith("."):
        raw = raw[1:]
    return raw == COOKIE_DOMAIN or raw.endswith("." + COOKIE_DOMAIN)


def _token_expiry(value):
    """Decode a JWT payload locally to read ``exp`` (signature not verified)."""
    text = str(value or "").strip()
    if text.count(".") < 2:
        return None
    part = text.split(".", 2)[1]
    try:
        padded = part + "=" * (-len(part) % 4)
        raw = base64.urlsafe_b64decode(padded.encode("ascii"))
        payload = json.loads(raw.decode("utf-8"))
    except Exception:  # noqa: BLE001
        return None
    if not isinstance(payload, dict):
        return None
    exp = payload.get("exp")
    if isinstance(exp, (int, float)) and exp > 0:
        return float(exp)
    return None


def _cookie_expiry(cookie):
    expires = cookie.get("expires") if isinstance(cookie, dict) else None
    if not isinstance(expires, (int, float)):
        expires = cookie.get("expirationDate") if isinstance(cookie, dict) else None
    if isinstance(expires, (int, float)) and expires > 0:
        return float(expires)
    return None


def _prsocial_cookies(state):
    cookies = state.get("cookies") if isinstance(state, dict) else None
    if not isinstance(cookies, list):
        return []
    out = []
    for cookie in cookies:
        if not isinstance(cookie, dict):
            continue
        domain = str(cookie.get("domain") or "")
        if domain and not _domain_matches(domain):
            continue
        name = str(cookie.get("name") or "").strip()
        value = cookie.get("value")
        if not name or value is None or str(value).strip() == "":
            continue
        out.append(cookie)
    return out


def _inspect_cookies(cookies, now, file_path=""):
    out = {
        "found": bool(file_path),
        "valid": False,
        "expired": False,
        "status": "missing",
        "session_file": os.path.basename(file_path) if file_path else "",
        "updated_ts": 0.0,
        "updated_at": "",
        "expires_ts": 0.0,
        "expires_at": "",
        "expired_at": "",
        "expired_since_seconds": None,
        "seconds_remaining": None,
        "cookie_count": len(cookies or []),
        "error": _SESSION_ERROR,
    }
    if not cookies:
        if file_path:
            out["status"] = "missing_token"
            out["error"] = (
                "Cookie token PR.Social tidak ditemukan di file sesi — impor ulang "
                "sesi atau login manual lewat Perbarui Sesi PR.Social."
            )
        return out

    token = None
    expiry_candidates = []
    for cookie in cookies:
        if str(cookie.get("name") or "").strip() != "token":
            continue
        value = str(cookie.get("value") or "").strip()
        if not value:
            continue
        if token is None:
            token = value
        jwt_exp = _token_expiry(value)
        if jwt_exp:
            expiry_candidates.append(jwt_exp)
        cookie_exp = _cookie_expiry(cookie)
        if cookie_exp:
            expiry_candidates.append(cookie_exp)

    if token is None:
        out["status"] = "missing_token"
        out["error"] = (
            "Cookie token PR.Social tidak ditemukan di file sesi — impor ulang "
            "sesi atau login manual lewat Perbarui Sesi PR.Social."
        )
        return out

    expiry = max(expiry_candidates) if expiry_candidates else 0.0
    # When both the JWT exp and cookie exp exist they normally match; use the
    # JWT exp as authoritative if present, otherwise the earliest cookie expiry.
    jwt_exps = []
    for cookie in cookies:
        if str(cookie.get("name") or "").strip() == "token":
            jwt_exp = _token_expiry(cookie.get("value"))
            if jwt_exp:
                jwt_exps.append(jwt_exp)
    if jwt_exps:
        expiry = max(jwt_exps)
    elif expiry_candidates:
        expiry = min(expiry_candidates)

    if expiry:
        out["expires_ts"] = round(expiry, 3)
        out["expires_at"] = _iso(expiry)
        remaining = expiry - float(now)
        out["seconds_remaining"] = int(remaining)
        if remaining <= 0:
            out["expired"] = True
            out["status"] = "expired"
            out["expired_at"] = out["expires_at"]
            out["expired_since_seconds"] = int(-remaining)
            out["error"] = (
                "Sesi web PR.Social kedaluwarsa sejak %s — klik Perbarui Sesi "
                "PR.Social atau Import Sesi PR.Social di GUI." % out["expires_at"]
            )
            return out

    out["valid"] = True
    out["status"] = "ok"
    out["error"] = ""
    return out


def inspect_session(cfg, path=None, now=None):
    """Inspect the saved PR.Social session without returning cookie values."""
    now = time.time() if now is None else float(now)
    target = path or ps.find_session_file(cfg)
    if not target or not os.path.isfile(target):
        return _inspect_cookies([], now)
    try:
        mtime = os.path.getmtime(target)
    except OSError:
        mtime = 0.0
    try:
        with open(target, encoding="utf-8") as fh:
            state = json.load(fh)
    except (OSError, ValueError):
        out = _inspect_cookies([], now, target)
        out["found"] = True
        out["status"] = "invalid_file"
        out["error"] = (
            "File sesi PR.Social tidak bisa dibaca — impor ulang sesi atau login "
            "manual lewat Perbarui Sesi PR.Social."
        )
        return out
    if not isinstance(state, dict):
        out = _inspect_cookies([], now, target)
        out["found"] = True
        out["status"] = "invalid_file"
        out["error"] = "Format file sesi PR.Social tidak dikenali."
        return out
    cookies = _prsocial_cookies(state)
    out = _inspect_cookies(cookies, now, target)
    out["found"] = True
    if mtime:
        out["updated_ts"] = round(mtime, 3)
        out["updated_at"] = _iso(mtime)
    return out


# Backward/forward-friendly alias.
session_status = inspect_session


def _parse_header_cookies(text):
    cookies = []
    for line in str(text or "").splitlines():
        line = re.sub(r"^\s*cookie\s*:\s*", "", line.strip(), flags=re.I)
        for chunk in line.split(";"):
            if "=" not in chunk:
                continue
            name, val = chunk.split("=", 1)
            name = name.strip()
            val = val.strip()
            if not name or not val or name.lower() in _HEADER_ATTRS:
                continue
            cookies.append({
                "name": name,
                "value": val,
                "domain": "." + COOKIE_DOMAIN,
                "path": "/",
                "secure": True,
                "httpOnly": False,
                "expires": -1,
            })
    return cookies


def _parse_raw(raw):
    if isinstance(raw, dict):
        if "cookies" in raw or "origins" in raw:
            return raw
        if "name" in raw and "value" in raw:
            return [raw]
        if raw and all(isinstance(k, str) and isinstance(v, (str, int, float))
                       for k, v in raw.items()):
            return _parse_header_cookies(
                "; ".join("%s=%s" % (k, v) for k, v in raw.items()))
        raise PrsocialSessionError(
            "JSON tidak berisi daftar cookies/sesi PR.Social yang valid."
        )
    if isinstance(raw, list):
        return raw
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", "replace")
    text = str(raw or "").lstrip("\ufeff").strip()
    if not text:
        raise PrsocialSessionError("Data sesi/cookie PR.Social kosong.")
    if text[0] in "[{":
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise PrsocialSessionError("JSON sesi tidak valid: %s" % exc.msg)
        return _parse_raw(data)
    if "\t" in text:
        cookies = _parse_netscape_cookies(text)
        if cookies:
            return cookies
    if "=" in text:
        return _parse_header_cookies(text)
    raise PrsocialSessionError(
        "Format tidak dikenali — tempel JSON storage state, ekspor cookie, "
        "header Cookie, atau cookies.txt."
    )


def _normalize_cookie(item):
    if not isinstance(item, dict):
        return None
    name = str(item.get("name") or "").strip()
    value = item.get("value")
    if not name or value is None:
        return None
    value = str(value)
    if name == "token" and not value.strip():
        return None
    raw_domain = str(item.get("domain") or "").strip()
    domain = raw_domain or ("." + COOKIE_DOMAIN)
    if _domain_matches(domain) and not raw_domain:
        domain = "." + COOKIE_DOMAIN
    if not _domain_matches(domain):
        return None
    out = {
        "name": name,
        "value": value,
        "domain": domain,
        "path": str(item.get("path") or "/") or "/",
        "httpOnly": bool(item.get("httpOnly", item.get("http_only", False))),
        "secure": bool(item.get("secure", True)),
        "expires": -1,
    }
    expires = item.get("expires", item.get("expirationDate"))
    if isinstance(expires, (int, float)) and expires > 0:
        out["expires"] = float(expires)
    same = item.get("sameSite", item.get("same_site"))
    if isinstance(same, str):
        mapped = _SAME_SITE_MAP.get(same.strip().lower())
        if mapped:
            out["sameSite"] = mapped
            if mapped == "None":
                out["secure"] = True
    return out


def _normalize_origins(raw_origins):
    entries = []
    if isinstance(raw_origins, dict):
        entries = [{"origin": k, "localStorage": v} for k, v in raw_origins.items()]
    elif isinstance(raw_origins, list):
        entries = [item for item in raw_origins if isinstance(item, dict)]
    out = []
    by_origin = {}
    for entry in entries:
        raw_origin = str(entry.get("origin") or "").strip()
        try:
            parsed = urlparse(raw_origin)
        except ValueError:
            continue
        host = (parsed.hostname or "").lower()
        if parsed.scheme not in ("http", "https") or not host:
            continue
        if not (host == COOKIE_DOMAIN or host.endswith("." + COOKIE_DOMAIN)
                or host == "challenges.cloudflare.com"):
            continue
        storage = entry.get("localStorage")
        pairs = []
        if isinstance(storage, dict):
            pairs = list(storage.items())
        elif isinstance(storage, list):
            for item in storage:
                if isinstance(item, dict) and "name" in item:
                    pairs.append((item.get("name"), item.get("value")))
        origin_key = "https://" + host
        target = by_origin.get(origin_key)
        if target is None:
            target = {"origin": origin_key, "localStorage": []}
            by_origin[origin_key] = target
            out.append(target)
        seen = {item["name"] for item in target["localStorage"]}
        for raw_name, raw_value in pairs[:200]:
            name = str(raw_name or "").strip()[:120]
            if not name or name in seen:
                continue
            value = raw_value if isinstance(raw_value, str) else str(raw_value or "")
            if len(value) > 512 * 1024:
                continue
            seen.add(name)
            target["localStorage"].append({"name": name, "value": value})
    return [item for item in out if item["localStorage"]]


def parse_prsocial_state(raw, now=None):
    """Normalize an imported PR.Social session export into storage state.

    Accepts Playwright storage state, Cookie-Editor JSON arrays, raw Cookie
    headers, and Netscape ``cookies.txt``.  Rejects empty or expired tokens.
    """
    now = time.time() if now is None else float(now)
    data = _parse_raw(raw)
    if isinstance(data, dict):
        raw_cookies = data.get("cookies") if isinstance(data.get("cookies"), list) else []
        raw_origins = data.get("origins") if isinstance(data.get("origins"), list) else []
    elif isinstance(data, list):
        raw_cookies = data
        raw_origins = []
    else:
        raise PrsocialSessionError("Format sesi PR.Social tidak dikenali.")
    normalized = []
    seen = {}
    for item in raw_cookies:
        norm = _normalize_cookie(item)
        if norm is None:
            continue
        key = (norm["name"], norm["domain"], norm["path"])
        seen[key] = norm
    normalized = list(seen.values())
    origins = _normalize_origins(raw_origins)
    if not normalized:
        raise PrsocialSessionError(
            "Tidak ada cookie pr.social yang cocok — ekspor sesi saat sudah "
            "login di https://pr.social lalu impor ulang."
        )
    info = _inspect_cookies(normalized, now, file_path="_import_")
    if info["status"] == "missing_token":
        raise PrsocialSessionError(
            "Cookie token PR.Social tidak ditemukan — ekspor sesi saat sudah "
            "login penuh di https://pr.social."
        )
    if info["expired"]:
        raise PrsocialSessionError(
            "Sesi PR.Social yang diimpor sudah kedaluwarsa%s — login ulang di "
            "browser lalu ekspor ulang sesi."
            % ((" sejak " + info["expires_at"]) if info.get("expires_at") else "")
        )
    return {"cookies": normalized, "origins": origins}


# Alias matching the external_sessions naming convention.
parse_import_state = parse_prsocial_state


def _ensure_private_dir(directory):
    os.makedirs(directory, exist_ok=True)
    try:
        os.chmod(directory, 0o700)
    except OSError:
        pass


def save_prsocial_state(cfg, state, path=None):
    """Write a validated storage state atomically (file 0600, dir 0700)."""
    if not isinstance(state, dict) or not isinstance(state.get("cookies"), list):
        raise PrsocialSessionError("Storage state PR.Social tidak valid.")
    if not state.get("cookies"):
        raise PrsocialSessionError("Daftar cookie PR.Social kosong.")
    target = path or ps.find_session_file(cfg) or _default_session_path(cfg)
    directory = os.path.dirname(os.path.abspath(target)) or "."
    _ensure_private_dir(directory)
    fd, tmp = tempfile.mkstemp(prefix=".prsocial-session-", dir=directory)
    try:
        os.chmod(tmp, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({
                "cookies": state.get("cookies") or [],
                "origins": state.get("origins") if isinstance(
                    state.get("origins"), list) else [],
            }, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, target)
        try:
            os.chmod(target, 0o600)
        except OSError:
            pass
        return target
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def _existing_origins(path):
    if not path or not os.path.isfile(path):
        return []
    try:
        with open(path, encoding="utf-8") as fh:
            old = json.load(fh)
    except (OSError, ValueError):
        return []
    return _normalize_origins(old.get("origins") if isinstance(old, dict) else [])


def import_prsocial_session(cfg, raw, now=None):
    """Validate and save an imported PR.Social session, returning safe info."""
    state = parse_prsocial_state(raw, now=now)
    existing = ps.find_session_file(cfg)
    if not state.get("origins"):
        # Keep existing PR.Social localStorage when the export only has cookies.
        state["origins"] = _existing_origins(existing)
    path = save_prsocial_state(cfg, state, path=existing)
    info = inspect_session(cfg, path=path, now=now)
    return {
        "ok": True,
        "session_file": os.path.basename(path),
        "cookie_count": len(state.get("cookies") or []),
        "origin_count": len(state.get("origins") or []),
        "session": info,
        "message": "Sesi PR.Social diimpor (%d cookie, 0600)." % len(
            state.get("cookies") or []),
    }


def _login_context_options(termux):
    if termux:
        return {
            "viewport": {"width": 390, "height": 640},
            "screen": {"width": 390, "height": 640},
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
        "extra_http_headers": {"Accept-Language": "en-US,en;q=0.9"},
    }


def interactive_prsocial_login(cfg, timeout=300, progress=None,
                               should_cancel=None, session_dir=None):
    """Open a headed browser for manual PR.Social login and save session 0600.

    Password is never captured or stored, and the existing session file is
    left untouched until a valid non-expired token cookie is detected.
    """
    emit = progress or (lambda _msg: None)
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
            return {
                "ok": False,
                "error": ("Browser otomatis Termux belum lengkap. Jalankan: %s, "
                          "lalu restart server." % termux_browser_install_command()),
                "session_file": None,
            }
        if not info.get("display"):
            return {
                "ok": False,
                "error": ("Di Termux, login browser tampil butuh layar X "
                          "(Termux:X11/VNC) dan DISPLAY belum aktif. Alternatif tanpa "
                          "layar: gunakan Import Sesi PR.Social."),
                "session_file": None,
            }

    site = ps._site_url(cfg).rstrip("/")
    try:
        timeout = max(30, min(int(timeout or 300), 900))
    except (TypeError, ValueError):
        timeout = 300
    started = time.monotonic()
    state = None
    note = ""

    emit("Membuka jendela browser login PR.Social…")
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
                context = browser.new_context(**_login_context_options(termux))
                page = context.new_page()
                try:
                    page.goto(site + "/login?next=%2Fworker",
                              wait_until="domcontentloaded", timeout=45000)
                except Exception as exc:  # noqa: BLE001
                    return {"ok": False,
                            "error": "gagal membuka halaman login: %s" % str(exc)[:160],
                            "session_file": None}
                emit("Selesaikan login PR.Social di jendela browser (password tidak disimpan)…")
                auth_parts = ("/login", "/signin", "/register", "/challenge",
                              "/auth", "/two-factor")
                while time.monotonic() - started < timeout:
                    if should_cancel and should_cancel():
                        return {"ok": False, "cancelled": True,
                                "error": "Login PR.Social dibatalkan — sesi lama tidak diubah",
                                "session_file": None}
                    try:
                        if page.is_closed():
                            return {"ok": False,
                                    "error": "Jendela browser ditutup sebelum login selesai",
                                    "session_file": None}
                    except Exception:  # noqa: BLE001
                        pass
                    try:
                        cookies = context.cookies()
                        pr_cookies = [
                            c for c in cookies
                            if _domain_matches(c.get("domain"))
                        ]
                        inspect = _inspect_cookies(pr_cookies, time.time(), "_login_")
                        url = (page.url or "").lower()
                        path = urlparse(url).path or ""
                    except Exception:  # noqa: BLE001
                        page.wait_for_timeout(700)
                        continue
                    if inspect.get("valid") and not any(part in path for part in auth_parts):
                        try:
                            page.wait_for_timeout(1200)
                            raw_state = context.storage_state()
                            state = parse_prsocial_state(raw_state)
                        except Exception:  # noqa: BLE001
                            state = None
                        if state is not None:
                            break
                    elif inspect.get("valid"):
                        note = "token terdeteksi, menunggu halaman login selesai dialihkan"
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
        return {"ok": False, "error": "login PR.Social gagal: %s" % str(exc)[:360],
                "session_file": None}

    if state is None:
        return {
            "ok": False,
            "error": "login tidak terdeteksi dalam %ds — sesi lama tidak diubah" % timeout,
            "session_file": None,
        }
    try:
        existing = ps.find_session_file(cfg)
        target = existing or (
            os.path.join(session_dir, DEFAULT_SESSION_FILE)
            if session_dir else _default_session_path(cfg)
        )
        saved_path = save_prsocial_state(cfg, state, path=target)
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "gagal menyimpan sesi: %s" % str(exc)[:160],
                "session_file": None}
    return {
        "ok": True,
        "session_file": os.path.basename(saved_path),
        "cookie_count": len(state.get("cookies") or []),
        "note": note,
        "session": inspect_session(cfg, path=saved_path),
    }
