"""Real Instagram executor for PR.SOCIAL like/follow orders.

Unlike ``AutoAckExecutor`` (which only logs and reports), this executor drives
a real logged-in Instagram browser session with Playwright:

  1. Log in once interactively::

         python -m prsocial ig-login --username akuncontoh

     The session is saved to ``sessions/instagram_<username>.json`` (0600).
  2. Set ``"executor": {"mode": "instagram"}`` in ``config.json``.
  3. Run the worker/GUI.  Each like/follow order opens the target URL with the
     saved Instagram session and clicks the real Like / Follow control.  The
     worker only reports the order when the click is confirmed in the DOM.

If the session is missing/expired, the button can't be found, or Instagram
shows a login/challenge wall, ``execute()`` returns ``False`` so the worker
ignores the order instead of reporting a fake completion.
"""

import json
import logging
import os
import re
import threading
import time

from .executors import BaseExecutor

log = logging.getLogger("prsocial.instagram")

SESSION_PREFIX = "instagram_"

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

# Finds the post's main Like button without relying on fragile Instagram CSS
# classes. Supports English + Indonesian labels; returns one of liked/like/none.
# Scores candidates by icon size + proximity to the viewport centre so 16px
# suggestion/comment Like icons don't shadow the main 24px action-bar button.
class InstagramAuthError(RuntimeError):
    """The saved Instagram session is missing, invalid, or rejected.

    Worker catches this (attribute ``code == "session_expired"``), pauses the
    affected account, and surfaces a GUI action to import fresh cookies.
    """

    code = "session_expired"

    def __init__(self, username, message):
        super().__init__(message)
        self.username = username


_LIKE_STATE_JS = r"""
() => {
  document.querySelectorAll('[data-prs-ig-like]').forEach((el) => el.removeAttribute('data-prs-ig-like'));
  const norm = (v) => (v || '').trim().toLowerCase();
  const unlike = ['unlike', 'batal suka', 'tidak suka', 'unlike this'];
  const like = ['like', 'suka', 'like this', 'sukai'];
  const cx = (window.innerWidth || 1366) / 2;
  const cy = (window.innerHeight || 900) / 2;
  let best = null;
  for (const b of document.querySelectorAll('button, [role="button"]')) {
    const r = b.getBoundingClientRect();
    if (!r.width || !r.height) continue;
    const labels = [];
    const al = norm(b.getAttribute('aria-label'));
    if (al) labels.push(al);
    const title = norm(b.getAttribute('title'));
    if (title) labels.push(title);
    const txt = norm(b.innerText);
    if (txt && txt.length <= 20 && (like.includes(txt) || unlike.includes(txt))) labels.push(txt);
    let icon = 0;
    for (const svg of b.querySelectorAll('svg')) {
      const sl = norm(svg.getAttribute('aria-label'));
      if (sl) labels.push(sl);
      const st = svg.querySelector('title');
      if (st) {
        const tt = norm(st.textContent);
        if (tt) labels.push(tt);
      }
      const sr = svg.getBoundingClientRect();
      icon = Math.max(icon, sr.width || 0, sr.height || 0);
    }
    let state = null;
    if (labels.some((l) => unlike.includes(l))) state = 'liked';
    else if (labels.some((l) => like.includes(l))) state = 'like';
    if (!state) continue;
    const bcx = r.x + r.width / 2;
    const bcy = r.y + r.height / 2;
    const dist = Math.abs(bcx - cx) + Math.abs(bcy - cy);
    const score = icon * 100 + Math.min(r.width, 80) * 2 - dist * 0.1;
    if (!best || score > best.score) best = {el: b, state, score};
  }
  if (!best) return {state: 'none'};
  best.el.setAttribute('data-prs-ig-like', '1');
  return {state: best.state};
}
"""

# Human-readable reason why a permalink did not load as a usable public post.
_PAGE_REASON_JS = r"""
() => {
  const txt = (document.body && document.body.innerText || '').toLowerCase();
  const path = (location.pathname || '').toLowerCase();
  if (path.includes('/accounts/login') || path.includes('/accounts/suspended') || path.includes('/challenge') || path.includes('/two_factor')) return 'login_wall';
  if (txt.includes("this page isn't available") || txt.includes('halaman ini tidak tersedia')) {
    const isProfile = /^\/[a-z0-9._]+\/?$/.test(path) && !['/explore/', '/reels/', '/direct/', '/accounts/'].some((p) => path.startsWith(p));
    return isProfile ? 'profile_unavailable' : 'post_unavailable';
  }
  if (txt.includes('this profile is private') || txt.includes('akun ini privat')) return 'private_profile';
  return '';
}
"""

# Finds the profile Follow button; supports English + Indonesian labels.
_FOLLOW_STATE_JS = r"""
() => {
  document.querySelectorAll('[data-prs-ig-follow]').forEach((el) => el.removeAttribute('data-prs-ig-follow'));
  const norm = (v) => (v || '').trim().toLowerCase();
  const followed = ['following', 'mengikuti', 'requested', 'diminta'];
  const follow = ['follow', 'ikuti'];
  const scopes = [
    document.querySelector('main header'),
    document.querySelector('header'),
    document.querySelector('main'),
    document,
  ].filter(Boolean);
  let target = null;
  const seen = new Set();
  for (const scope of scopes) {
    for (const b of scope.querySelectorAll('button, [role="button"]')) {
      if (seen.has(b)) continue;
      seen.add(b);
      const text = norm(b.innerText);
      const aria = norm(b.getAttribute('aria-label'));
      if (followed.includes(text) || followed.includes(aria)) {
        return {state: 'followed'};
      }
      if (!target && (follow.includes(text) || follow.includes(aria))) {
        target = b;
      }
    }
    if (target) break;
  }
  if (target) {
    target.setAttribute('data-prs-ig-follow', '1');
    return {state: 'follow'};
  }
  return {state: 'none'};
}
"""


# Dismisses Instagram popups/overlays that intercept pointer events during clicks
# (e.g. "Not now", "Later", cookie consent, or a modal close button). Only
# visible, non-target buttons with an exact safe dismiss label are clicked.
_DISMISS_OVERLAY_JS = r"""
() => {
  const norm = (v) => String(v || '').replace(/\s+/g, ' ').trim().toLowerCase();
  const isVisible = (el) => {
    if (!el || !el.getBoundingClientRect) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    if (r.bottom <= 0 || r.right <= 0 || r.top >= window.innerHeight || r.left >= window.innerWidth) return false;
    const s = window.getComputedStyle(el);
    if (!s || s.display === 'none' || s.visibility === 'hidden') return false;
    return parseFloat(s.opacity || '1') > 0.01;
  };
  const isAction = (el) => !!(el && el.hasAttribute &&
    (el.hasAttribute('data-prs-ig-like') || el.hasAttribute('data-prs-ig-follow')));
  const labelsOf = (el) => {
    const out = [];
    const add = (v) => {
      const t = norm(v);
      if (t && t.length <= 48 && !out.includes(t)) out.push(t);
    };
    add(typeof el.innerText === 'string' ? el.innerText : el.textContent);
    if (el.getAttribute) {
      add(el.getAttribute('aria-label'));
      add(el.getAttribute('title'));
    }
    if (el.querySelectorAll) {
      for (const svg of el.querySelectorAll('svg[aria-label], svg title')) {
        if (svg.tagName && svg.tagName.toLowerCase() === 'title') add(svg.textContent);
        else add(svg.getAttribute('aria-label'));
      }
    }
    return out;
  };
  const dismiss = new Set([
    'not now', 'not now.', 'later', 'maybe later', 'no thanks', 'no, thanks',
    'nanti', 'nanti saja', 'bukan sekarang', 'tidak sekarang',
    'tidak, terima kasih', 'jangan sekarang',
    'close', 'tutup', 'dismiss',
    'reject all', 'decline all', 'decline optional cookies',
    'only allow essential cookies', 'tolak semua', 'hanya izin yang diperlukan',
    'hanya izin esensial'
  ]);
  const dialogOnly = new Set(['skip', 'lewati']);
  const closeLabels = new Set(['close', 'tutup', 'dismiss']);
  const globalDismiss = new Set([
    'not now', 'not now.', 'later', 'maybe later', 'no thanks', 'no, thanks',
    'nanti', 'nanti saja', 'bukan sekarang', 'tidak sekarang',
    'tidak, terima kasih', 'jangan sekarang',
    'reject all', 'decline all', 'decline optional cookies',
    'only allow essential cookies', 'tolak semua', 'hanya izin yang diperlukan',
    'hanya izin esensial'
  ]);
  const buttons = Array.from(document.querySelectorAll('button, [role="button"]'))
    .filter((el) => isVisible(el) && !isAction(el));
  const dialogs = Array.from(document.querySelectorAll(
    '[role="dialog"], [role="alertdialog"], [aria-modal="true"]'
  )).filter(isVisible);
  const inDialog = (el) => dialogs.some((d) => d === el || d.contains(el));

  const findInDialog = () => {
    for (const el of buttons) {
      if (!inDialog(el)) continue;
      for (const l of labelsOf(el)) {
        if (dismiss.has(l) || dialogOnly.has(l)) return {el, label: l};
      }
    }
    return null;
  };
  const findDialogClose = () => {
    for (const el of buttons) {
      if (!inDialog(el)) continue;
      for (const l of labelsOf(el)) {
        if (closeLabels.has(l)) return {el, label: l};
      }
    }
    return null;
  };
  const findGlobalDismiss = () => {
    for (const el of buttons) {
      for (const l of labelsOf(el)) {
        if (globalDismiss.has(l)) return {el, label: l};
      }
    }
    return null;
  };

  // Prioritas: tombol dismiss/close di dalam dialog → tombol dismiss global
  // (mis. "Not now" pada overlay non-dialog).
  const hit = findInDialog() || findDialogClose() || findGlobalDismiss();
  if (!hit) return {label: ''};
  try { hit.el.click(); } catch (err) { return {label: ''}; }
  return {label: hit.label};
}
"""


def _safe_name(username):
    return re.sub(r"[^A-Za-z0-9_.-]", "_", str(username or "account").lstrip("@"))


def resolve_session_dir(cfg, override=None):
    raw = (override
           or (cfg.get("executor.instagram.session_dir", "") if hasattr(cfg, "get") else "")
           or (cfg.get("registration.session_dir", "") if hasattr(cfg, "get") else "")
           or "sessions")
    raw = str(raw).strip() or "sessions"
    if not os.path.isabs(raw):
        cfg_path = getattr(cfg, "path", None)
        if cfg_path:
            raw = os.path.join(os.path.dirname(os.path.abspath(cfg_path)), raw)
    return raw


def instagram_session_path(cfg, username, session_dir=None):
    name = _safe_name(str(username or "").lstrip("@").lower())
    return os.path.join(resolve_session_dir(cfg, session_dir),
                        SESSION_PREFIX + name + ".json")


def has_instagram_session(context):
    """True when the Playwright context contains a logged-in Instagram cookie."""
    try:
        cookies = context.cookies("https://www.instagram.com")
    except Exception:  # noqa: BLE001
        return False
    return any(c.get("name") == "sessionid" and c.get("value") for c in cookies)


_SAME_SITE = {
    "strict": "Strict",
    "lax": "Lax",
    "none": "None",
    "no_restriction": "None",
}


def _normalize_cookie(item):
    """Accept Playwright and browser-extension (Cookie-Editor/EditThisCookie) exports."""
    if not isinstance(item, dict):
        return None
    name = str(item.get("name") or "").strip()
    value = item.get("value")
    if not name or value is None:
        return None
    out = {
        "name": name,
        "value": str(value),
        "domain": str(item.get("domain") or ".instagram.com").strip() or ".instagram.com",
        "path": str(item.get("path") or "/"),
        "httpOnly": bool(item.get("httpOnly", False)),
        "secure": bool(item.get("secure", True)),
    }
    bare_domain = out["domain"].lower().lstrip(".")
    if bare_domain in ("instagram.com", "www.instagram.com"):
        out["domain"] = ".instagram.com"
    expires = item.get("expires", item.get("expirationDate"))
    if isinstance(expires, (int, float)) and expires > 0:
        out["expires"] = float(expires)
    else:
        out["expires"] = -1
    same = item.get("sameSite")
    if isinstance(same, str):
        mapped = _SAME_SITE.get(same.strip().lower())
        if mapped:
            out["sameSite"] = mapped
            if mapped == "None":
                out["secure"] = True
    return out


def load_storage_state(path, username=None):
    """Load an Instagram cookie/session JSON in Playwright, extension, or exporter format."""
    with open(path, "r", encoding="utf-8") as fh:
        raw = json.load(fh)
    if isinstance(raw, dict) and isinstance(raw.get("cookies"), list):
        raw_cookies = raw["cookies"]
        origins = raw.get("origins") if isinstance(raw.get("origins"), list) else []
    elif isinstance(raw, list):
        raw_cookies = raw
        origins = []
    elif isinstance(raw, dict) and isinstance(raw.get("accounts"), list):
        wanted = str(username or "").strip().lstrip("@").lower()
        accounts = [a for a in raw["accounts"] if isinstance(a, dict)]
        chosen = [a for a in accounts
                  if str(a.get("service") or "").lower() == "instagram"
                  and (not wanted or str(a.get("account") or "").strip().lstrip("@").lower() == wanted)]
        if not chosen and wanted:
            chosen = [a for a in accounts
                      if str(a.get("service") or "").lower() == "instagram"]
        if not chosen:
            chosen = accounts
        raw_cookies = []
        for acc in chosen:
            raw_cookies.extend(acc.get("cookies") or [])
        origins = []
    else:
        raise ValueError(
            "format tidak dikenali (pakai {cookies:[...]}, array cookie, atau exporter {accounts:[...]})")
    cookies = []
    for item in raw_cookies:
        norm = _normalize_cookie(item)
        if norm is not None:
            cookies.append(norm)
    if not any(c["name"] == "sessionid" and c["value"] for c in cookies):
        raise ValueError("cookie 'sessionid' Instagram tidak ditemukan")
    return {"cookies": cookies, "origins": origins}


def _human_verification(page):
    """True when Instagram shows the "Confirm you're human" / suspended wall."""
    try:
        url = (page.url or "").lower()
    except Exception:  # noqa: BLE001
        return False
    if "/accounts/suspended" in url:
        return True
    try:
        text = page.evaluate(
            "() => ((document.body && document.body.innerText) || '').slice(0, 2500).toLowerCase()"
        ) or ""
    except Exception:  # noqa: BLE001
        return False
    return ("confirm you're human" in text or "confirm you\u2019re human" in text
            or "confirm that you're human" in text or "verifikasi bahwa kamu manusia" in text)


def _login_wall(page):
    """Detect Instagram login / challenge / human-verification walls."""
    try:
        url = (page.url or "").lower()
    except Exception:  # noqa: BLE001
        return True
    if any(part in url for part in ("/accounts/login", "/accounts/suspended", "/challenge",
                                    "/two_factor", "/auth_platform")):
        return True
    if _human_verification(page):
        return True
    try:
        if (page.locator('input[name="username"], input[name="email"]').count()
                and page.locator('input[name="password"], input[name="pass"]').count()):
            return True
        text = page.evaluate(
            "() => ((document.body && document.body.innerText) || '').slice(0, 2500).toLowerCase()"
        ) or ""
        if "log into instagram" in text or "masuk ke instagram" in text:
            return True
        if "forgot password?" in text and "create new account" in text:
            return True
    except Exception:  # noqa: BLE001
        pass
    return False


class InstagramPlaywrightExecutor(BaseExecutor):
    """Performs real Instagram like/follow actions in a logged-in browser."""

    name = "instagram"

    def __init__(self, cfg, headless=None, session_dir=None, timeout=None):
        self.cfg = cfg
        self.headless = bool(cfg.get("executor.instagram.headless", True)
                             if headless is None else headless)
        self.session_dir = session_dir
        self.timeout = float(timeout if timeout is not None
                             else cfg.get("executor.instagram.action_timeout_seconds", 25))
        self.post_delay = float(cfg.get("executor.instagram.post_action_delay_seconds", 1.5))
        self.user_agent = str(cfg.get("executor.instagram.user_agent", "") or DEFAULT_USER_AGENT)
        raw_cooldown = cfg.get("executor.instagram.target_cooldown_seconds", 1800)
        if raw_cooldown in (None, ""):
            raw_cooldown = 1800
        try:
            self.target_cooldown = max(0.0, float(raw_cooldown))
        except (TypeError, ValueError):
            self.target_cooldown = 1800.0
        self._target_cooldowns = {}
        self._cooldown_lock = threading.Lock()
        self._local = threading.local()
        self._local.last_failure = None

    # ------------------------------------------------------------------ #
    # browser / session management (one browser per worker thread)
    # ------------------------------------------------------------------ #

    def _thread_state(self):
        state = getattr(self._local, "state", None)
        if state is None:
            state = {"playwright": None, "browser": None, "pages": {},
                     "session_mtimes": {}}
            self._local.state = state
        return state

    def _ensure_browser(self, state):
        browser = state.get("browser")
        if browser is not None:
            try:
                if browser.is_connected():
                    return browser
            except Exception:  # noqa: BLE001
                pass
        # Clean up a dead browser/playwright pair before relaunching.
        try:
            if browser is not None:
                browser.close()
        except Exception:  # noqa: BLE001
            pass
        try:
            if state.get("playwright") is not None:
                state["playwright"].stop()
        except Exception:  # noqa: BLE001
            pass
        state["browser"] = None
        state["playwright"] = None
        state["pages"] = {}
        state["session_mtimes"] = {}

        from playwright.sync_api import sync_playwright  # lazy import
        from .platform_signup import _launch_browser  # reuse Chromium fallback

        playwright = sync_playwright().start()
        try:
            browser = _launch_browser(playwright, self.headless, log=log.info)
        except Exception:
            playwright.stop()
            raise
        state["playwright"] = playwright
        state["browser"] = browser
        return browser

    def _page_for(self, username):
        state = self._thread_state()
        session_path = instagram_session_path(self.cfg, username, self.session_dir)
        mtimes = state.setdefault("session_mtimes", {})
        try:
            current_mtime = os.path.getmtime(session_path) if os.path.isfile(session_path) else None
        except OSError:
            current_mtime = None
        cached = state["pages"].get(username)
        if cached is not None:
            page, context = cached
            try:
                if not page.is_closed() and current_mtime is not None \
                        and mtimes.get(username) == current_mtime:
                    return page
            except Exception:  # noqa: BLE001
                pass
            log.info("[instagram] sesi @%s berubah/kedaluwarsa — memuat ulang file sesi",
                     username)
            try:
                page.close()
            except Exception:  # noqa: BLE001
                pass
            try:
                context.close()
            except Exception:  # noqa: BLE001
                pass
            state["pages"].pop(username, None)
            mtimes.pop(username, None)

        if not os.path.isfile(session_path):
            raise InstagramAuthError(
                username,
                "sesi Instagram @%s belum ada (%s) — buka GUI → Akun Sosial → "
                "Import Cookie IG" % (username, session_path))

        try:
            storage_state = load_storage_state(session_path, username=username)
        except Exception as exc:  # noqa: BLE001
            raise InstagramAuthError(
                username,
                "file sesi Instagram @%s tidak valid (%s): %s — ekspor ulang cookies "
                "(pastikan ada cookie sessionid untuk .instagram.com) lewat GUI → "
                "Akun Sosial → Import Cookie IG"
                % (username, session_path, exc))

        browser = self._ensure_browser(state)
        context = browser.new_context(
            storage_state=storage_state,
            viewport={"width": 1366, "height": 900},
            locale="en-US",
            user_agent=self.user_agent,
            extra_http_headers={"Accept-Language": "en-US,en;q=0.9"},
        )
        if not has_instagram_session(context):
            context.close()
            raise InstagramAuthError(
                username,
                "sesi Instagram @%s tidak berisi cookie login (sessionid) — import "
                "ulang cookie lewat GUI → Akun Sosial → Import Cookie IG" % username)
        page = context.new_page()
        page.set_default_timeout(self.timeout * 1000)
        state["pages"][username] = (page, context)
        mtimes[username] = current_mtime
        return page

    def close(self, *args, **kwargs):  # noqa: D401 — worker calls close() without args
        """Close browser/contexts owned by the current thread."""
        close_thread = getattr(self, "close_thread", None)
        if close_thread is not None:
            close_thread()

    def close_thread(self):
        state = getattr(self._local, "state", None)
        if not state:
            return
        for page, context in list((state.get("pages") or {}).values()):
            try:
                page.close()
            except Exception:  # noqa: BLE001
                pass
            try:
                context.close()
            except Exception:  # noqa: BLE001
                pass
        try:
            if state.get("browser") is not None:
                state["browser"].close()
        except Exception:  # noqa: BLE001
            pass
        try:
            if state.get("playwright") is not None:
                state["playwright"].stop()
        except Exception:  # noqa: BLE001
            pass
        self._local.state = None

    # ------------------------------------------------------------------ #
    # DOM actions
    # ------------------------------------------------------------------ #

    @staticmethod
    def _state_of(page, script):
        try:
            out = page.evaluate(script)
            return (out or {}).get("state") or "none"
        except Exception:  # noqa: BLE001
            return "none"

    @staticmethod
    def _page_reason(page):
        try:
            return page.evaluate(_PAGE_REASON_JS) or ""
        except Exception:  # noqa: BLE001
            return ""

    def invalidate_session(self, username):
        """Drop the cached page/context for username so the next call reloads the file."""
        state = getattr(self._local, "state", None)
        if not state:
            return
        cached = (state.get("pages") or {}).pop(username, None)
        if cached:
            page, context = cached
            try:
                page.close()
            except Exception:  # noqa: BLE001
                pass
            try:
                context.close()
            except Exception:  # noqa: BLE001
                pass
        (state.get("session_mtimes") or {}).pop(username, None)

    def _session_rejected(self, page):
        """Probe the Instagram home page to confirm the session itself is dead.

        A target page may show a login wall for unrelated reasons; only treat
        the session as expired when the home page also demands a login.
        """
        try:
            page.goto("https://www.instagram.com/", wait_until="domcontentloaded",
                      timeout=min(self.timeout * 1000, 20000))
        except Exception:  # noqa: BLE001
            return False
        deadline = time.monotonic() + 4.0
        while True:
            try:
                if _login_wall(page):
                    return True
            except Exception:  # noqa: BLE001
                return False
            if time.monotonic() >= deadline:
                return False
            try:
                length = page.evaluate(
                    "() => ((document.body && document.body.innerText) || '').length"
                ) or 0
                if length > 50:
                    return _login_wall(page)
            except Exception:  # noqa: BLE001
                pass
            page.wait_for_timeout(400)

    # ------------------------------------------------------------------ #
    # failure info + cooldown target tidak tersedia
    # ------------------------------------------------------------------ #

    def _note_failure(self, reason, url=""):
        self._local.last_failure = {"reason": str(reason or ""), "url": str(url or "")}

    def last_failure(self):
        """Info kegagalan terakhir pada thread ini (atau None)."""
        info = getattr(self._local, "last_failure", None)
        return dict(info) if isinstance(info, dict) else None

    def _cooldown_get(self, url):
        if self.target_cooldown <= 0:
            return ""
        key = str(url or "").strip()
        if not key:
            return ""
        now = time.monotonic()
        with self._cooldown_lock:
            item = self._target_cooldowns.get(key)
            if not item:
                return ""
            until, reason = item
            if until <= now:
                self._target_cooldowns.pop(key, None)
                return ""
            return reason

    def _cooldown_set(self, url, reason):
        """Tandai URL yang sudah pasti tidak tersedia agar tidak dibuka ulang."""
        if self.target_cooldown <= 0:
            return
        if reason not in ("profile_unavailable", "post_unavailable", "private_profile"):
            return
        key = str(url or "").strip()
        if not key:
            return
        now = time.monotonic()
        with self._cooldown_lock:
            if len(self._target_cooldowns) >= 1000:
                expired = [k for k, (until, _) in self._target_cooldowns.items() if until <= now]
                for k in expired:
                    self._target_cooldowns.pop(k, None)
                if len(self._target_cooldowns) >= 1000:
                    oldest = min(self._target_cooldowns,
                                 key=lambda k: self._target_cooldowns[k][0])
                    self._target_cooldowns.pop(oldest, None)
            self._target_cooldowns[key] = (now + self.target_cooldown, reason)

    # ------------------------------------------------------------------ #
    # popup/overlay handling + resilient click
    # ------------------------------------------------------------------ #

    _CLICK_ATTEMPTS = 3
    _CLICK_TIMEOUT_MS = 5000

    def _dismiss_overlays(self, page, max_rounds=4):
        """Tutup popup/overlay Instagram (mis. 'Not now') yang menghalangi klik.

        Mengembalikan daftar label tombol yang ditutup. Aman dipanggil sebelum
        klik: hanya tombol terlihat dengan label dismiss yang dikenal yang
        diklik, bukan tombol Like/Follow target.
        """
        dismissed = []
        prev = ""
        repeats = 0
        for _ in range(max(0, int(max_rounds))):
            try:
                out = page.evaluate(_DISMISS_OVERLAY_JS) or {}
            except Exception:  # noqa: BLE001
                break
            label = str(out.get("label") or "").strip()
            if not label:
                break
            if label == prev:
                repeats += 1
            else:
                repeats = 0
                prev = label
            if label not in dismissed:
                dismissed.append(label)
            log.info("[instagram] popup/overlay Instagram ditutup: '%s'", label)
            if repeats >= 2:
                break
            try:
                page.wait_for_timeout(300)
            except Exception:  # noqa: BLE001
                break
        return dismissed

    def _click_action(self, page, selector, action_label, state_js,
                      expected_state, done_state):
        """Klik tombol Like/Follow dengan dismiss popup + retry + fallback DOM.

        Return ``(ok, already_done, last_error)``.
        """
        last_error = ""
        for attempt in range(1, self._CLICK_ATTEMPTS + 1):
            self._dismiss_overlays(page)
            state = self._state_of(page, state_js)
            if state == done_state:
                return True, True, ""
            if state != expected_state:
                try:
                    page.wait_for_timeout(300)
                except Exception:  # noqa: BLE001
                    pass
                state = self._state_of(page, state_js)
                if state == done_state:
                    return True, True, ""
                if state != expected_state:
                    last_error = "tombol %s tidak ditemukan (state=%s)" % (
                        action_label, state)
                    continue
            try:
                page.locator(selector).first.click(timeout=self._CLICK_TIMEOUT_MS)
                return True, False, ""
            except Exception as exc:  # noqa: BLE001
                last_error = str(exc).splitlines()[0] if str(exc) else repr(exc)
                log.warning(
                    "[instagram] klik %s percobaan %d/%d gagal — %s",
                    action_label, attempt, self._CLICK_ATTEMPTS, last_error)
                try:
                    page.wait_for_timeout(350)
                except Exception:  # noqa: BLE001
                    pass

        # Fallback terakhir: popup tetap menghalangi pointer event. Klik elemen
        # target lewat DOM (event click asli tetap memicu handler Instagram),
        # lalu verifikasi perubahan state di DOM oleh pemanggil.
        try:
            loc = page.locator(selector).first
            if loc.count():
                self._dismiss_overlays(page)
                loc.evaluate("el => el.click()")
                log.warning(
                    "[instagram] klik %s via DOM setelah %d percobaan klik "
                    "terhalang popup/overlay", action_label, self._CLICK_ATTEMPTS)
                return True, False, ""
        except Exception as exc:  # noqa: BLE001
            last_error = str(exc).splitlines()[0] if str(exc) else repr(exc)

        return False, False, last_error or "klik %s gagal" % action_label

    def _open(self, page, url, username=None):
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=self.timeout * 1000)
        except Exception as exc:  # noqa: BLE001
            self._note_failure("navigation_failed", url)
            log.warning("[instagram] gagal membuka %s: %s — order dilepas", url, exc)
            return False
        self._dismiss_overlays(page)
        if _login_wall(page):
            if username and self._session_rejected(page):
                if _human_verification(page):
                    raise InstagramAuthError(
                        username,
                        "sesi Instagram @%s ditahan Instagram (verifikasi manusia / "
                        "\"Confirm you're human\") — selesaikan verifikasi di browser, "
                        "lalu Perbarui Cookie lewat GUI → Akun Sosial" % username)
                raise InstagramAuthError(
                    username,
                    "sesi Instagram @%s ditolak Instagram (login/challenge) — import "
                    "ulang cookie lewat GUI → Akun Sosial → Import Cookie IG" % username)
            self._note_failure("login_wall", url)
            log.warning("[instagram] target meminta login/challenge: %s — order dilepas", url)
            return False
        return True

    def _perform_like(self, page, url, username=None):
        if not self._open(page, url, username):
            return False
        deadline = time.monotonic() + min(self.timeout, 12.0)
        state = "none"
        while time.monotonic() < deadline:
            state = self._state_of(page, _LIKE_STATE_JS)
            if state in ("liked", "like"):
                break
            if self._page_reason(page) in ("post_unavailable", "profile_unavailable",
                                           "private_profile", "login_wall"):
                break
            page.wait_for_timeout(500)
        if state == "liked":
            log.info("[instagram] posting sudah di-like sebelumnya: %s", url)
            return True
        if state != "like":
            reason = self._page_reason(page)
            self._note_failure(reason or "button_not_found", url)
            if reason in ("profile_unavailable", "post_unavailable"):
                log.warning("[instagram] target Like dilewati — akun/postingan sudah tidak "
                            "tersedia di Instagram [%s] — order dilepas: %s", reason, url)
            elif reason == "private_profile":
                log.warning("[instagram] target Like dilewati — akun target privat "
                            "[private_profile] — order dilepas: %s", url)
            elif reason == "login_wall":
                log.warning("[instagram] target Like dilewati — halaman meminta login/challenge "
                            "[login_wall] — order dilepas: %s", url)
            else:
                log.warning("[instagram] tombol Like tidak ditemukan di %s "
                            "(UI Instagram berubah atau halaman tidak termuat) — order dilepas", url)
            return False
        ok, already, click_err = self._click_action(
            page, '[data-prs-ig-like="1"]', "Like", _LIKE_STATE_JS, "like", "liked")
        if already:
            log.info("[instagram] posting sudah di-like sebelumnya: %s", url)
            return True
        if not ok:
            self._note_failure("click_failed", url)
            log.warning("[instagram] gagal klik Like di %s setelah %d percobaan "
                        "(popup/overlay ditangani): %s — order dilepas",
                        url, self._CLICK_ATTEMPTS, click_err)
            return False
        deadline = time.monotonic() + min(self.timeout, 10.0)
        while time.monotonic() < deadline:
            state = self._state_of(page, _LIKE_STATE_JS)
            if state == "liked":
                log.info("[instagram] LIKE berhasil (terverifikasi di DOM): %s", url)
                return True
            page.wait_for_timeout(400)
        self._note_failure("not_verified", url)
        log.warning("[instagram] klik Like dilakukan tapi status 'Unlike' tidak muncul: %s "
                    "— order dilepas", url)
        return False

    def _perform_follow(self, page, url, username=None):
        if not self._open(page, url, username):
            return False
        deadline = time.monotonic() + self.timeout
        state = "none"
        while time.monotonic() < deadline:
            state = self._state_of(page, _FOLLOW_STATE_JS)
            if state in ("followed", "follow"):
                break
            if self._page_reason(page) in ("profile_unavailable", "post_unavailable",
                                           "login_wall"):
                break
            page.wait_for_timeout(500)
        if state == "followed":
            log.info("[instagram] akun sudah di-follow sebelumnya: %s", url)
            return True
        if state != "follow":
            reason = self._page_reason(page)
            self._note_failure(reason or "button_not_found", url)
            if reason in ("profile_unavailable", "post_unavailable"):
                log.warning("[instagram] target Follow dilewati — akun/postingan sudah tidak "
                            "tersedia di Instagram [%s] — order dilepas: %s", reason, url)
            elif reason == "private_profile":
                log.warning("[instagram] target Follow dilewati — akun target privat "
                            "[private_profile] — order dilepas: %s", url)
            elif reason == "login_wall":
                log.warning("[instagram] target Follow dilewati — halaman meminta login/challenge "
                            "[login_wall] — order dilepas: %s", url)
            else:
                log.warning("[instagram] tombol Follow tidak ditemukan di %s "
                            "(UI Instagram berubah atau halaman tidak termuat) — order dilepas",
                            url)
            return False
        ok, already, click_err = self._click_action(
            page, '[data-prs-ig-follow="1"]', "Follow", _FOLLOW_STATE_JS, "follow", "followed")
        if already:
            log.info("[instagram] akun sudah di-follow sebelumnya: %s", url)
            return True
        if not ok:
            self._note_failure("click_failed", url)
            log.warning("[instagram] gagal klik Follow di %s setelah %d percobaan "
                        "(popup/overlay ditangani): %s — order dilepas",
                        url, self._CLICK_ATTEMPTS, click_err)
            return False
        deadline = time.monotonic() + min(self.timeout, 10.0)
        while time.monotonic() < deadline:
            state = self._state_of(page, _FOLLOW_STATE_JS)
            if state == "followed":
                log.info("[instagram] FOLLOW berhasil (terverifikasi di DOM): %s", url)
                return True
            page.wait_for_timeout(400)
        self._note_failure("not_verified", url)
        log.warning("[instagram] klik Follow dilakukan tapi status 'Following' tidak muncul: %s "
                    "— order dilepas", url)
        return False

    # ------------------------------------------------------------------ #
    # BaseExecutor interface
    # ------------------------------------------------------------------ #

    def execute(self, order, service=None):
        self._local.last_failure = None
        service = service or {}
        action = str(service.get("action") or order.get("action") or "").strip().lower()
        username = str(order.get("account") or "").strip().lstrip("@")
        url = str(order.get("url") or "").strip()
        if not username or not url:
            self._note_failure("bad_order", url)
            log.warning("[instagram] order tanpa akun/URL — dilewati: %s", order)
            return False
        cached_reason = self._cooldown_get(url)
        if cached_reason:
            self._note_failure(cached_reason, url)
            label = {
                "profile_unavailable": "akun sudah tidak tersedia",
                "post_unavailable": "postingan sudah tidak tersedia",
                "private_profile": "akun target privat",
            }.get(cached_reason, cached_reason)
            log.info("[instagram] lewati %s — %s [%s] (cooldown %dm) — order dilepas",
                     url, label, cached_reason, int(self.target_cooldown // 60))
            return False
        try:
            page = self._page_for(username)
        except InstagramAuthError:
            raise
        except Exception as exc:  # noqa: BLE001
            self._note_failure("page_error", url)
            log.error("[instagram] @%s: %s", username, exc)
            return False

        if action.startswith("like"):
            ok = self._perform_like(page, url, username)
        elif action.startswith("follow"):
            ok = self._perform_follow(page, url, username)
        else:
            self._note_failure("unsupported_action", url)
            log.warning("[instagram] aksi '%s' belum didukung executor ini (order %s)",
                        action or "?", order.get("order_id") or order.get("id"))
            return False
        if not ok:
            fail = self.last_failure() or {}
            self._cooldown_set(url, str(fail.get("reason") or ""))
        if ok and self.post_delay > 0:
            time.sleep(self.post_delay)
        return bool(ok)
