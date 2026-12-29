"""Browser session storage + interactive login helper for Worker Web targets.

Each non-Instagram platform (X/Twitter, GitHub, TikTok, Telegram) needs its own
logged-in browser session so the external executor can perform the real action.
Sessions are stored as Playwright storage-state JSON files inside the configured
``sessions`` directory (``web_<platform>.json``, mode 0600). Cookie, localStorage
and session values never leave this module.
"""

import json
import logging
import os
import re
import tempfile
import time
import urllib.parse
from datetime import datetime, timezone

log = logging.getLogger("prsocial.external.sessions")

SESSION_PREFIX = "web_"

# Domains and cookie names that prove a logged-in session for a platform.
PLATFORM_SPECS = {
    "twitter": {
        "label": "X (Twitter)",
        "file": "web_twitter.json",
        "login_url": "https://x.com/i/flow/login",
        "cookie_domains": ("x.com", "twitter.com"),
        "default_domain": ".x.com",
        "auth_cookies": ("auth_token",),
        "import_also": ("ct0",),
        "allowed_hosts": ("x.com", "twitter.com", "mobile.twitter.com", "mobile.x.com"),
    },
    "github": {
        "label": "GitHub",
        "file": "web_github.json",
        "login_url": "https://github.com/login",
        "cookie_domains": ("github.com",),
        "default_domain": ".github.com",
        "auth_cookies": ("user_session", "logged_in"),
        "allowed_hosts": ("github.com", "www.github.com"),
    },
    "tiktok": {
        "label": "TikTok",
        "file": "web_tiktok.json",
        "login_url": "https://www.tiktok.com/login",
        "cookie_domains": ("tiktok.com",),
        "default_domain": ".tiktok.com",
        "auth_cookies": ("sessionid", "sessionid_ss", "sid_tt"),
        "allowed_hosts": ("tiktok.com", "www.tiktok.com", "m.tiktok.com"),
    },
    "telegram": {
        "label": "Telegram",
        "file": "web_telegram.json",
        # Telegram Web K keeps the MTProto auth in localStorage, not cookies.
        "login_url": "https://web.telegram.org/k/",
        "cookie_domains": ("web.telegram.org", "webk.telegram.org", "telegram.org"),
        "default_domain": ".web.telegram.org",
        "auth_cookies": (),
        "auth_storage": True,
        "allowed_hosts": ("web.telegram.org", "webk.telegram.org", "telegram.org",
                          "t.me", "telegram.me"),
    },
}

PLATFORM_LABELS = {k: v["label"] for k, v in PLATFORM_SPECS.items()}

DEFAULT_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")


def _utc_iso(ts=None):
    return datetime.fromtimestamp(float(ts or time.time()), timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")


def _safe_error(exc, limit=200):
    text = re.sub(r"\s+", " ", str(exc or "")).strip()
    text = re.sub(r"(prsa_)[A-Za-z0-9_-]+", r"\1***", text)
    text = re.sub(r"(?i)(cookie|token|password|session|authorization)\s*[:=]\s*[^\s;]+",
                  r"\1=***", text)
    return text[:limit]


def _resolve_session_dir(cfg, override=None):
    raw = (override
           or (cfg.get("external.session_dir", "") if hasattr(cfg, "get") else "")
           or (cfg.get("registration.session_dir", "") if hasattr(cfg, "get") else "")
           or "sessions")
    raw = str(raw).strip() or "sessions"
    if not os.path.isabs(raw):
        cfg_path = getattr(cfg, "path", None)
        base = os.path.dirname(os.path.abspath(cfg_path)) if cfg_path else os.getcwd()
        raw = os.path.join(base, raw)
    return raw


def _cookie_domain_match(domain, wanted):
    d = str(domain or "").strip().lower().lstrip(".")
    w = str(wanted or "").strip().lower().lstrip(".")
    return d == w or d.endswith("." + w)


def has_auth_cookies(platform, cookies):
    """True when the cookie list contains a logged-in cookie for platform."""
    spec = PLATFORM_SPECS.get(str(platform or "").lower())
    if not spec or not isinstance(cookies, (list, tuple)):
        return False
    names = set(spec["auth_cookies"])
    domains = spec["cookie_domains"]
    for cookie in cookies:
        if not isinstance(cookie, dict):
            continue
        name = str(cookie.get("name") or "").strip()
        value = cookie.get("value")
        if name not in names or value is None or str(value).strip() == "":
            continue
        if name == "logged_in" and str(value).strip().lower() in ("no", "false", "0"):
            continue
        domain = str(cookie.get("domain") or "")
        # A cookie may omit the domain in some exports; require domain only
        # when a non-empty domain is present so fake/minimal states still work.
        if domain and not any(_cookie_domain_match(domain, d) for d in domains):
            continue
        return True
    return False


_TG_AUTH_KEYS = ("account1", "account2", "account3", "account4", "user_auth")


def _telegram_auth_key(name):
    return bool(re.match(r"^dc\d+_auth_key$", str(name or "")))


def _telegram_account_session(obj):
    """True when a parsed localStorage account object holds real auth keys."""
    if not isinstance(obj, dict):
        return False
    has_user = any(obj.get(k) not in (None, "") for k in
                   ("userId", "user_id", "dcID", "dcId", "dc_id"))
    has_key = any(_telegram_auth_key(k) and str(v or "").strip()
                  for k, v in obj.items())
    if has_user and has_key:
        return True
    # Tolerate exports that nest the session one level deep.
    for value in obj.values():
        if isinstance(value, dict):
            sub_user = any(value.get(k) not in (None, "") for k in
                           ("userId", "user_id", "dcID", "dcId", "dc_id"))
            sub_key = any(_telegram_auth_key(k) and str(v or "").strip()
                          for k, v in value.items())
            if sub_user and sub_key:
                return True
    return False


def _telegram_storage_auth(origins):
    """True when web.telegram.org Web K localStorage has a logged-in session."""
    if not isinstance(origins, (list, tuple)):
        return False
    for entry in origins:
        if not isinstance(entry, dict):
            continue
        try:
            host = (urllib.parse.urlsplit(str(entry.get("origin") or "")).hostname or "").lower()
        except ValueError:
            continue
        if host not in ("web.telegram.org", "webk.telegram.org"):
            continue
        storage = entry.get("localStorage")
        pairs = []
        if isinstance(storage, dict):
            pairs = list(storage.items())
        elif isinstance(storage, (list, tuple)):
            for item in storage:
                if isinstance(item, dict) and "name" in item:
                    pairs.append((item.get("name"), item.get("value")))
        direct_key = False
        context_key = False
        for raw_name, raw_value in pairs:
            name = str(raw_name or "").strip()
            value = "" if raw_value is None else str(raw_value)
            if not name or not value.strip():
                continue
            if _telegram_auth_key(name):
                direct_key = True
                continue
            if name in ("current_account", "dc", "user_auth", "number_of_accounts"):
                context_key = True
            if name in _TG_AUTH_KEYS and name != "user_auth":
                try:
                    parsed = json.loads(value)
                except (TypeError, ValueError):
                    continue
                if _telegram_account_session(parsed):
                    return True
            elif name == "user_auth":
                try:
                    parsed = json.loads(value)
                except (TypeError, ValueError):
                    continue
                if _telegram_account_session(parsed):
                    return True
        if direct_key and context_key:
            return True
    return False


def state_has_auth(platform, state):
    """True when a Playwright storage state proves a logged-in session."""
    spec = PLATFORM_SPECS.get(str(platform or "").lower())
    if not spec or not isinstance(state, dict):
        return False
    if has_auth_cookies(platform, state.get("cookies") or []):
        return True
    if spec.get("auth_storage") and _telegram_storage_auth(state.get("origins") or []):
        return True
    return False


def allowed_host(platform, host):
    spec = PLATFORM_SPECS.get(str(platform or "").lower())
    if not spec:
        return False
    h = str(host or "").strip().lower().lstrip(".")
    if h.startswith("www."):
        h = h[4:]
    return h in spec["allowed_hosts"] or any(
        h == d or h.endswith("." + d) for d in spec["cookie_domains"])


class SessionStore:
    """Load/save platform storage-state files without exposing cookie values."""

    def __init__(self, cfg, session_dir=None):
        self.cfg = cfg
        self._dir_override = session_dir

    def session_dir(self):
        return _resolve_session_dir(self.cfg, self._dir_override)

    def session_path(self, platform):
        spec = PLATFORM_SPECS.get(str(platform or "").lower())
        if not spec:
            return ""
        return os.path.join(self.session_dir(), spec["file"])

    def load_state(self, platform):
        path = self.session_path(platform)
        if not path or not os.path.isfile(path):
            raise FileNotFoundError(path or "session path")
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
        if not isinstance(raw, dict):
            raise ValueError("format sesi tidak dikenali")
        cookies = raw.get("cookies")
        if not isinstance(cookies, list):
            raise ValueError("cookies tidak ditemukan")
        origins = raw.get("origins") if isinstance(raw.get("origins"), list) else []
        return {"cookies": cookies, "origins": origins}

    def save_state(self, platform, state):
        path = self.session_path(platform)
        if not path:
            raise ValueError("platform tidak dikenal")
        directory = os.path.dirname(path) or "."
        os.makedirs(directory, exist_ok=True)
        cookies = state.get("cookies") if isinstance(state, dict) else []
        if not isinstance(cookies, list):
            raise ValueError("storage state tidak valid")
        payload = {
            "cookies": cookies,
            "origins": state.get("origins") if isinstance(state.get("origins"), list) else [],
        }
        fd, tmp = tempfile.mkstemp(prefix=".web-session-", dir=directory)
        try:
            os.chmod(tmp, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, ensure_ascii=False)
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
        return path

    def clear(self, platform):
        path = self.session_path(platform)
        if path and os.path.isfile(path):
            try:
                os.unlink(path)
                return True
            except OSError:
                return False
        return False

    def info(self, platform):
        spec = PLATFORM_SPECS.get(str(platform or "").lower())
        if not spec:
            return {"platform": platform, "label": str(platform), "present": False,
                    "valid": False, "updated_at": "", "updated_ts": 0.0,
                    "file": "", "error": "platform tidak dikenal"}
        path = self.session_path(platform)
        out = {
            "platform": platform,
            "label": spec["label"],
            "present": False,
            "valid": False,
            "updated_at": "",
            "updated_ts": 0.0,
            "file": spec["file"],
            "login_url": spec["login_url"],
            "error": "",
        }
        if not path or not os.path.isfile(path):
            return out
        out["present"] = True
        try:
            out["updated_ts"] = os.path.getmtime(path)
            out["updated_at"] = _utc_iso(out["updated_ts"])
        except OSError:
            pass
        try:
            state = self.load_state(platform)
            out["valid"] = state_has_auth(platform, state)
            if not out["valid"]:
                out["error"] = ("login localStorage tidak ditemukan di file sesi"
                                if PLATFORM_SPECS[platform].get("auth_storage")
                                else "cookie login tidak ditemukan di file sesi")
        except Exception as exc:  # noqa: BLE001
            out["error"] = _safe_error(exc, 140) or "file sesi tidak valid"
        return out

    def info_all(self, platforms=None):
        wanted = list(platforms or PLATFORM_SPECS.keys())
        return {p: self.info(p) for p in wanted if p in PLATFORM_SPECS}


# --------------------------------------------------------------------------- #
# Import sesi dari browser biasa (workaround bila login di browser otomasi
# ditolak platform, mis. X: "Sorry, you are not allowed to log in at this time")
# --------------------------------------------------------------------------- #

_SAME_SITE_MAP = {
    "strict": "Strict", "lax": "Lax", "none": "None", "no_restriction": "None",
}

_HEADER_ATTRS = {
    "path", "domain", "expires", "max-age", "samesite", "secure", "httponly",
    "priority", "partitioned",
}


def _normalize_import_cookie(item, platform):
    if not isinstance(item, dict):
        return None
    spec = PLATFORM_SPECS[platform]
    name = str(item.get("name") or "").strip()
    value = item.get("value")
    if not name or value is None:
        return None
    domain = str(item.get("domain") or "").strip() or spec["default_domain"]
    if not any(_cookie_domain_match(domain, d) for d in spec["cookie_domains"]):
        return None
    out = {
        "name": name,
        "value": str(value),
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


def _parse_header_cookies(text, default_domain):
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
                "name": name, "value": val, "domain": default_domain,
                "path": "/", "secure": True, "httpOnly": False, "expires": -1,
            })
    return cookies


def _normalize_import_origins(platform, raw_origins):
    """Keep only safe localStorage entries for platforms that need them."""
    spec = PLATFORM_SPECS[platform]
    if not spec.get("auth_storage") or not raw_origins:
        return []
    entries = []
    if isinstance(raw_origins, dict):
        for origin, storage in raw_origins.items():
            entries.append({"origin": origin, "localStorage": storage})
    elif isinstance(raw_origins, (list, tuple)):
        entries = [item for item in raw_origins if isinstance(item, dict)]
    allowed_hosts = ("web.telegram.org", "webk.telegram.org") \
        if platform == "telegram" else ()
    if not allowed_hosts:
        return []
    out = []
    for entry in entries:
        try:
            parsed = urllib.parse.urlsplit(str(entry.get("origin") or "").strip())
        except ValueError:
            continue
        host = (parsed.hostname or "").lower()
        if parsed.scheme not in ("http", "https") or host not in allowed_hosts:
            continue
        storage = entry.get("localStorage")
        pairs = []
        if isinstance(storage, dict):
            pairs = list(storage.items())
        elif isinstance(storage, (list, tuple)):
            for item in storage:
                if isinstance(item, dict) and "name" in item:
                    pairs.append((item.get("name"), item.get("value")))
        cleaned = []
        seen = set()
        for raw_name, raw_value in pairs[:200]:
            name = str(raw_name or "").strip()[:120]
            if not name or name in seen:
                continue
            value = raw_value if isinstance(raw_value, str) else str(raw_value or "")
            if len(value) > 512 * 1024:
                continue
            seen.add(name)
            cleaned.append({"name": name, "value": value})
        if cleaned:
            out.append({"origin": "https://" + host, "localStorage": cleaned})
    return out


def parse_import_state(platform, raw):
    """Parse an import payload into sanitized cookies + localStorage origins.

    Accepted: Playwright storage state ``{"cookies":[...],"origins":[...]}``,
    Cookie-Editor / EditThisCookie JSON array, Netscape ``cookies.txt``, or a
    raw ``Cookie`` header (``name=value; ...``).  Values for other domains are
    dropped. Telegram Web K auth lives in ``origins[].localStorage``.
    """
    from .cookie_import import _parse_netscape_cookies

    platform = str(platform or "").strip().lower()
    spec = PLATFORM_SPECS.get(platform)
    if not spec:
        raise ValueError("Platform sesi tidak dikenal.")
    raw_origins = []
    if isinstance(raw, (list, dict)):
        data = raw
    else:
        text = str(raw or "").lstrip("\ufeff").strip()
        if not text:
            raise ValueError("Data cookie/sesi kosong.")
        header_cookies = None
        if text[0] in "[{":
            try:
                data = json.loads(text)
            except json.JSONDecodeError as exc:
                raise ValueError("JSON cookie tidak valid: %s" % exc.msg)
        elif "\t" in text:
            cookies = _parse_netscape_cookies(text)
            if cookies:
                data = cookies
            else:
                header_cookies = _parse_header_cookies(text, spec["default_domain"])
        elif "=" in text:
            header_cookies = _parse_header_cookies(text, spec["default_domain"])
        else:
            raise ValueError(
                "Format tidak dikenali — tempel JSON storage state / ekspor "
                "Cookie-Editor, cookies.txt, atau header Cookie.")
        if header_cookies is not None:
            data = header_cookies

    if isinstance(data, dict):
        if isinstance(data.get("cookies"), list) or isinstance(data.get("origins"), list):
            raw_cookies = data.get("cookies") if isinstance(data.get("cookies"), list) else []
            raw_origins = data.get("origins") if isinstance(data.get("origins"), list) else []
        elif data and all(isinstance(k, str) and isinstance(v, (str, int, float))
                          for k, v in data.items()):
            raw_cookies = _parse_header_cookies(
                "; ".join("%s=%s" % (k, v) for k, v in data.items()),
                spec["default_domain"])
        else:
            raise ValueError("JSON tidak berisi daftar cookies/sesi yang valid.")
    elif isinstance(data, (list, tuple)):
        raw_cookies = list(data)
    else:
        try:
            parsed = _parse_cookie_blob(data)
        except Exception as exc:  # noqa: BLE001
            raise ValueError(str(exc)[:180])
        raw_cookies = parsed.get("cookies") if isinstance(parsed, dict) else parsed
        if isinstance(parsed, dict) and isinstance(parsed.get("origins"), list):
            raw_origins = parsed["origins"]

    normalized = []
    seen = {}
    for item in raw_cookies:
        norm = _normalize_import_cookie(item, platform)
        if norm is None:
            continue
        key = (norm["name"], norm["domain"], norm["path"])
        seen[key] = norm
    normalized = list(seen.values())
    origins = _normalize_import_origins(platform, raw_origins)
    state = {"cookies": normalized, "origins": origins}
    if not normalized and not origins:
        if spec.get("auth_storage"):
            raise ValueError(
                "Sesi %s tidak ditemukan — Telegram Web K menyimpan login di "
                "localStorage. Impor JSON storage state berisi origins "
                "web.telegram.org, atau pakai tombol Hubungkan untuk login manual."
                % spec["label"])
        raise ValueError(
            "Tidak ada cookie %s yang cocok (domain harus %s)."
            % (spec["label"], " / ".join(spec["cookie_domains"])))
    if not state_has_auth(platform, state):
        if spec.get("auth_storage"):
            if not origins:
                raise ValueError(
                    "Login %s tidak ditemukan — cookie saja tidak cukup. "
                    "Login dulu di web.telegram.org/k/ lalu impor JSON storage "
                    "state yang menyertakan origins localStorage." % spec["label"])
            raise ValueError(
                "Login %s tidak ditemukan di localStorage origins — login dulu "
                "di web.telegram.org/k/ (Web K), lalu ekspor ulang storage state."
                % spec["label"])
        raise ValueError(
            "Cookie login %s tidak ditemukan — butuh salah satu: %s."
            % (spec["label"], ", ".join(spec["auth_cookies"])))
    for extra in spec.get("import_also", ()):
        if not any(c.get("name") == extra and str(c.get("value") or "").strip()
                   for c in normalized):
            raise ValueError(
                "Cookie %s untuk %s tidak ditemukan — ekspor ulang sesi saat "
                "sudah login penuh." % (extra, spec["label"]))
    return state


def parse_import_cookies(platform, raw):
    """Backward-compatible cookie list parser (cookies only)."""
    return parse_import_state(platform, raw)["cookies"]


def import_session(cfg, platform, raw, store=None):
    """Validate + save imported session to sessions/web_<platform>.json (0600)."""
    platform = str(platform or "").strip().lower()
    store = store or SessionStore(cfg)
    state = parse_import_state(platform, raw)
    path = store.save_state(platform, state)
    return {"ok": True, "platform": platform, "cookie_count": len(state["cookies"]),
            "origin_count": len(state["origins"]),
            "session": store.info(platform), "path": os.path.basename(path)}


def _new_context_options():
    return {
        "viewport": {"width": 1366, "height": 900},
        "locale": "en-US",
        "user_agent": DEFAULT_UA,
        "extra_http_headers": {"Accept-Language": "en-US,en;q=0.9"},
    }


def connect_session(cfg, platform, timeout=None, progress=None, should_cancel=None,
                    headless=False, login_url=None, store=None, poll=0.5):
    """Open a visible browser to log in, then save the session file (0600).

    The user logs in manually in the browser window.  The helper detects the
    platform's auth cookie, saves the storage state and closes the window.
    No password is read or stored.
    """
    platform = str(platform or "").strip().lower()
    spec = PLATFORM_SPECS.get(platform)
    if not spec:
        return {"ok": False, "error": "Platform sesi tidak dikenal.", "platform": platform}
    store = store or SessionStore(cfg)
    try:
        timeout = max(20, min(int(timeout or cfg.get("external.session_login_timeout_seconds", 300)),
                              1800))
    except (TypeError, ValueError):
        timeout = 300
    say = progress if callable(progress) else (lambda _msg: None)
    stop = should_cancel if callable(should_cancel) else (lambda: False)
    url = str(login_url or spec["login_url"])

    try:
        from playwright.sync_api import sync_playwright
        from .platform_signup import _launch_browser
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": "Playwright belum terpasang: %s" % _safe_error(exc, 120),
                "platform": platform}

    say("Membuka jendela browser %s…" % spec["label"])
    pw = None
    browser = None
    context = None
    try:
        pw = sync_playwright().start()
        browser = _launch_browser(pw, headless, log=None)
        context = browser.new_context(**_new_context_options())
        page = context.new_page()
        try:
            page.goto(url, wait_until="domcontentloaded",
                      timeout=min(timeout * 1000, 45000))
        except Exception:  # noqa: BLE001
            pass
        say("Silakan login di jendela browser yang terbuka — menunggu sesi…")
        deadline = time.monotonic() + timeout
        saved_cookies = 0
        anti_bot_hint = False
        last_hint_check = 0.0
        while time.monotonic() < deadline:
            if stop():
                return {"ok": False, "cancelled": True, "platform": platform,
                        "error": "Login dibatalkan."}
            try:
                if spec.get("auth_storage"):
                    state = context.storage_state()
                else:
                    state = {"cookies": context.cookies(), "origins": []}
            except Exception:  # noqa: BLE001
                state = {"cookies": [], "origins": []}
            if state_has_auth(platform, state):
                saved_cookies = len(state.get("cookies") or [])
                saved_origins = len(state.get("origins") or [])
                try:
                    full_state = context.storage_state()
                    if state_has_auth(platform, full_state):
                        state = full_state
                        saved_cookies = len(state.get("cookies") or [])
                        saved_origins = len(state.get("origins") or [])
                    path = store.save_state(platform, state)
                except Exception as exc:  # noqa: BLE001
                    return {"ok": False, "platform": platform,
                            "error": "Gagal menyimpan sesi: %s" % _safe_error(exc, 140)}
                info = store.info(platform)
                say("Login terdeteksi — sesi %s disimpan (0600)." % spec["label"])
                log.info("[external] sesi %s tersimpan (%d cookie, %d origin) mode 0600",
                         platform, saved_cookies, saved_origins)
                return {"ok": True, "platform": platform, "saved": True,
                        "session_file": os.path.basename(path),
                        "session": info}
            try:
                if page.is_closed():
                    return {"ok": False, "platform": platform,
                            "error": "Jendela browser ditutup sebelum login terdeteksi."}
            except Exception:  # noqa: BLE001
                pass
            if not anti_bot_hint and (time.monotonic() - last_hint_check) >= 1.5:
                last_hint_check = time.monotonic()
                try:
                    body = page.inner_text("body", timeout=1200).lower()
                except Exception:  # noqa: BLE001
                    body = ""
                if ("not allowed to log in at this time" in body
                        or "could not authenticate you" in body
                        or "sorry, you are not allowed" in body):
                    anti_bot_hint = True
                    say("Platform menolak login dari browser otomasi ini. "
                        "Tutup jendela login, lalu login lewat browser biasa dan "
                        "pakai tombol Import di kartu sesi.")
            left = deadline - time.monotonic()
            time.sleep(max(0.05, min(poll, left)))
        return {"ok": False, "platform": platform,
                "error": "Waktu login habis — jendela ditutup. Coba lagi."}
    except Exception as exc:  # noqa: BLE001
        log.warning("[external] connect_session %s error: %s", platform, _safe_error(exc, 160))
        return {"ok": False, "platform": platform,
                "error": "Gagal membuka browser login: %s" % _safe_error(exc, 160)}
    finally:
        for closer in (
            (lambda: context.close()) if context is not None else None,
            (lambda: browser.close()) if browser is not None else None,
            (lambda: pw.stop()) if pw is not None else None,
        ):
            if closer is None:
                continue
            try:
                closer()
            except Exception:  # noqa: BLE001
                pass
