"""Automated registration for third-party social platforms.

The official PR.SOCIAL API only covers PR.SOCIAL accounts and linking existing
social accounts.  For the platforms listed in PR.SOCIAL (Instagram, TikTok, X,
YouTube, GitHub, ...) this module drives the platform's own public sign-up
flow in a real Playwright Chromium browser:

  * fills the generated credential bundle (username / email / password),
  * handles multi-step forms, birthday/country selects and checkboxes,
  * retrieves e-mail verification codes and links automatically through IMAP
    when ``verify="imap"`` is configured,
  * handles Cloudflare Turnstile / hCaptcha / reCAPTCHA widgets by nudging
    them and, in headed mode, waiting until the challenge is solved in the
    visible browser window,
  * for Bluesky creates and confirms the account directly through the public
    AT Protocol endpoints.

Platforms that enforce a phone number, SMS OTP or an unsolvable CAPTCHA cannot
be completed headlessly.  In headed mode the browser stays open and the engine
keeps polling until the user finishes the challenge (then records the result
automatically).  The caller receives live updates through ``on_update`` and
``on_event`` callbacks so the GUI can show progress and persist each change.
"""

import html
import imaplib
import json
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from email import message_from_bytes
from email.utils import parsedate_to_datetime

from .platforms import normalize_platform, platform_info, signup_url as catalog_signup_url

STATUS_GENERATED = "generated"
STATUS_QUEUED = "queued"
STATUS_RUNNING = "running"
STATUS_REGISTERED = "registered"
STATUS_VERIFICATION_PENDING = "verification_pending"
STATUS_MANUAL_REQUIRED = "manual_required"
STATUS_FAILED = "failed"
STATUS_CANCELLED = "cancelled"

STATUS_LABELS = {
    STATUS_GENERATED: "Belum didaftarkan",
    STATUS_QUEUED: "Dalam antrean",
    STATUS_RUNNING: "Mendaftar…",
    STATUS_REGISTERED: "Terdaftar",
    STATUS_VERIFICATION_PENDING: "Perlu verifikasi email",
    STATUS_MANUAL_REQUIRED: "Perlu tindakan",
    STATUS_FAILED: "Gagal",
    STATUS_CANCELLED: "Dibatalkan",
}

DEFAULT_BIRTH_DATE = "1995-06-15"
BROWSER_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

# Platforms where the public sign-up flow cannot be completed with e-mail only
# (they require a phone number / another account).  Clear, honest reason.
BLOCKED_REASONS = {
    "telegram": "Telegram hanya mendaftar dengan nomor telepon (kode SMS/telepon).",
    "whatsapp": "WhatsApp hanya mendaftar dengan nomor telepon (kode SMS/telepon).",
    "wechat": "WeChat hanya mendaftar dengan nomor telepon (kode SMS).",
    "max": "MAX hanya mendaftar dengan nomor telepon.",
    "threads": "Threads membutuhkan akun Instagram yang sudah aktif.",
}

# What each platform's adapter advertises in the UI.
ADAPTER_INFO = {
    "bluesky": {"auto": True, "note": "API resmi AT Protocol + konfirmasi email IMAP"},
    "mastodon": {"auto": True, "note": "Browser + link konfirmasi email IMAP"},
    "tiktok": {"auto": True, "note": "Browser multi-langkah + kode email IMAP"},
    "instagram": {"auto": True, "note": "Browser + kode email IMAP (disarankan jendela Tampil; checkpoint nomor HP tergantung IP/risiko)"},
    "twitter": {"auto": True, "note": "Browser + kode email IMAP (CAPTCHA di jendela tampil)"},
    "reddit": {"auto": True, "note": "Browser + verifikasi email IMAP"},
    "github": {"auto": True, "note": "Browser + kode email IMAP"},
    "pinterest": {"auto": True, "note": "Browser + kode email IMAP"},
    "linkedin": {"auto": True, "note": "Browser + kode email IMAP"},
    "facebook": {"auto": True, "note": "Browser + kode email IMAP"},
    "youtube": {"auto": True, "note": "Browser (Google umumnya minta nomor telepon)"},
    "generic": {"auto": True, "note": "Browser otomatis (form generik) + verifikasi IMAP"},
}

DEFAULT_OPTIONS = {
    "headed": True,
    "verify": "none",
    "imap": {},
    "timeout_seconds": 40,
    "otp_timeout_seconds": 120,
    "manual_wait_seconds": 180,
    "delay_seconds": 2,
    "birth_date": DEFAULT_BIRTH_DATE,
}


class SignupCancelled(Exception):
    """Raised internally when the user stops the batch."""


# --------------------------------------------------------------------------- #
# IMAP verification code / link retrieval
# --------------------------------------------------------------------------- #

_LINK_RE = re.compile(r"https?://[^\s\"'<>()]+", re.IGNORECASE)
_CODE_NEAR_RE = re.compile(
    r"(?:verification|confirmation|security|login|one[\s-]?time|otp|code|kode|"
    r"verifikasi|konfirmasi|token)"
    r"(?:[\s:=\-]+(?:is|adalah|anda|your|the|ini|untuk|to|for|code|kode|"
    r"verification|konfirmasi|email|otp|pin)){0,4}"
    r"[\s:=\-]*(?=[A-Za-z0-9]*\d)([A-Za-z0-9]{4,10})(?![A-Za-z0-9])",
    re.IGNORECASE)
_DIGIT6_RE = re.compile(r"(?<![#\d])(\d{6})(?!\d)")
_DIGIT48_RE = re.compile(r"(?<![#\d])(\d{4,8})(?!\d)")
_BAD_LINK_WORDS = (
    "unsubscribe", "preferences", "privacy", "terms", "tos", "help", "support",
    "app-store", "play.google", "facebook.com/", "twitter.com/intent",
    "instagram.com/", "youtube.com/", "linkedin.com/", "tiktok.com/@",
)


def _decode_mail_part(part):
    try:
        raw = part.get_payload(decode=True) or b""
        charset = part.get_content_charset() or "utf-8"
        return raw.decode(charset, "replace")
    except Exception:  # noqa: BLE001
        return ""


def _message_text(msg):
    plain = []
    rich = []
    for part in msg.walk():
        if part.is_multipart():
            continue
        disp = str(part.get("Content-Disposition") or "").lower()
        if "attachment" in disp:
            continue
        ctype = str(part.get_content_type() or "").lower()
        if ctype == "text/plain":
            plain.append(_decode_mail_part(part))
        elif ctype == "text/html":
            rich.append(_decode_mail_part(part))
    text = "\n".join(plain) if plain else "\n".join(rich)
    if not plain and rich:
        text = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", text)
        text = re.sub(r"(?s)<[^>]+>", " ", text)
        text = html.unescape(text)
    return re.sub(r"[ \t]+", " ", text)


def _extract_code(text):
    # Prefer a code that appears near an OTP keyword.
    for match in _CODE_NEAR_RE.finditer(text[:20000]):
        cand = match.group(1).strip()
        if not cand.isdigit() or 4 <= len(cand) <= 8:
            if cand.lower() not in ("http", "https", "email", "verify"):
                return cand
    for regex in (_DIGIT6_RE, _DIGIT48_RE):
        for match in regex.finditer(text[:20000]):
            cand = match.group(1)
            # Skip years and obvious numbers in the 1900-2099 range only if
            # there is no better candidate elsewhere.
            if len(cand) == 4 and 1900 <= int(cand) <= 2099:
                continue
            return cand
    return None


def _extract_link(text, platform=None):
    links = []
    seen = set()
    for raw in _LINK_RE.findall(text):
        link = html.unescape(raw).rstrip(".,);]}")
        if link in seen:
            continue
        seen.add(link)
        low = link.lower()
        if any(bad in low for bad in _BAD_LINK_WORDS):
            continue
        links.append(link)
    if not links:
        return None
    keywords = ("verify", "confirm", "activat", "validate", "token", "email",
                "signup", "sign-up", "register", "auth", "callback", "magic")
    for link in links:
        if any(k in link.lower() for k in keywords):
            return link
    return links[0]


def _poll_imap_once(address, imap_cfg, platform=None, since=None):
    host = (imap_cfg.get("host") or "").strip()
    user = (imap_cfg.get("user") or "").strip() or address
    password = imap_cfg.get("password") or ""
    port = int(imap_cfg.get("port") or 993)
    if not host or not password:
        raise ValueError("IMAP belum dikonfigurasi (host/password).")
    tag = address.split("@", 1)[0].lower()
    mail = imaplib.IMAP4_SSL(host, port)
    try:
        mail.login(user, password)
        mail.select("INBOX", readonly=True)
        ids = []
        for criterion in (("UNSEEN",), ("TO", '"%s"' % address),):
            try:
                status, data = mail.search(None, *criterion)
            except Exception:  # noqa: BLE001
                continue
            if status == "OK" and data and data[0]:
                ids = data[0].split()
                if ids:
                    break
        for num in reversed(ids[-20:]):
            status, fetched = mail.fetch(num, "(RFC822)")
            if status != "OK" or not fetched or not isinstance(fetched[0], tuple):
                continue
            raw = fetched[0][1] if len(fetched[0]) > 1 else b""
            if not raw:
                continue
            msg = message_from_bytes(raw)
            to_header = (msg.get("To") or "").lower()
            cc_header = (msg.get("Cc") or "").lower()
            if tag not in to_header and tag not in cc_header:
                continue
            if since is not None:
                date_hdr = msg.get("Date")
                if date_hdr:
                    try:
                        stamp = parsedate_to_datetime(date_hdr).timestamp()
                        if stamp < since - 120:
                            continue
                    except Exception:  # noqa: BLE001
                        pass
            body = _message_text(msg)
            code = _extract_code(body)
            link = _extract_link(body, platform)
            if not code and not link:
                continue
            return {
                "code": code,
                "link": link,
                "subject": str(msg.get("Subject") or "")[:200],
                "from": str(msg.get("From") or "")[:200],
                "to": str(msg.get("To") or "")[:200],
            }
    finally:
        try:
            mail.logout()
        except Exception:  # noqa: BLE001
            pass
    return None


def wait_for_email_code(address, imap_cfg, timeout_s=120, poll_s=4,
                        platform=None, stop_event=None, since=None):
    """Poll IMAP until a verification code/link for ``address`` arrives."""
    deadline = time.time() + max(1, float(timeout_s or 120))
    last_error = None
    while time.time() < deadline:
        if stop_event is not None and stop_event.is_set():
            raise SignupCancelled()
        try:
            result = _poll_imap_once(address, imap_cfg, platform=platform, since=since)
            if result:
                return result
        except Exception as exc:  # noqa: BLE001
            last_error = exc
        remaining = deadline - time.time()
        if remaining <= 0:
            break
        step_end = time.time() + min(float(poll_s or 4), remaining)
        while time.time() < step_end:
            if stop_event is not None and stop_event.is_set():
                raise SignupCancelled()
            time.sleep(min(0.25, max(0.0, step_end - time.time())))
    if last_error is not None:
        return None
    return None


# --------------------------------------------------------------------------- #
# small utilities
# --------------------------------------------------------------------------- #

def _now_iso():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _err_text(exc, limit=260):
    text = str(exc or "").strip()
    text = re.sub(r"\s+", " ", text)
    return text[:limit] or exc.__class__.__name__


def _parse_birth_date(value):
    raw = str(value or DEFAULT_BIRTH_DATE)
    match = re.match(r"(\d{4})-(\d{2})-(\d{2})", raw)
    if match:
        return int(match.group(1)), int(match.group(2)), int(match.group(3))
    return 1995, 6, 15


def _snippet(text, limit=200):
    text = re.sub(r"\s+", " ", str(text or "")).strip()
    return text[:limit]


def _looks_like_search_url(url):
    low = str(url or "").lower()
    return "google.com/search" in low or "bing.com/search" in low


# --------------------------------------------------------------------------- #
# session wrapper
# --------------------------------------------------------------------------- #

class _Session:
    def __init__(self, context, page, record, options, stop_event=None):
        self.context = context
        self.page = page
        self.record = record
        self.options = options
        self.stop_event = stop_event
        self.slug = normalize_platform(record.get("platform"))
        self.username = str(record.get("username") or "")
        self.email = str(record.get("email") or "")
        self.password = str(record.get("password") or "")
        self.display_name = self.username.replace("_", " ").title() or "User"
        self.logs = []
        self.signup_url = str(options.get("_signup_url") or record.get("signup_url")
                              or catalog_signup_url(self.slug))
        self.timeout_ms = int(max(5, float(options.get("timeout_seconds", 40) or 40)) * 1000)
        self.manual_wait = max(0, int(options.get("manual_wait_seconds", 180) or 180))
        self.headed = bool(options.get("headed", True))
        self.verify_mode = str(options.get("verify") or "none").lower()
        self.imap_cfg = dict(options.get("imap") or {})
        self.started_at = time.time()
        self.code_requested = False
        self.code_submitted = False
        self.otp_attempts = 0
        self._last_click = ""
        self._repeat_count = 0

    # -- logging/state ----------------------------------------------------- #
    def log(self, message):
        line = "%s %s" % (time.strftime("%H:%M:%S"), str(message)[:300])
        self.logs.append(line)
        if len(self.logs) > 80:
            del self.logs[:-80]
        cb = self.options.get("_log_cb")
        if callable(cb):
            try:
                cb(line, self.record)
            except Exception:  # noqa: BLE001
                pass

    def check_stop(self):
        if self.stop_event is not None and self.stop_event.is_set():
            raise SignupCancelled()

    def sleep(self, ms):
        self.check_stop()
        end = time.time() + max(0.0, float(ms) / 1000.0)
        while True:
            self.check_stop()
            remaining = end - time.time()
            if remaining <= 0:
                break
            time.sleep(min(0.1, remaining))

    def wait_manual(self):
        return self.manual_wait if self.headed else 0

    # -- navigation -------------------------------------------------------- #
    def goto(self, url):
        self.check_stop()
        self.log("Membuka %s" % url)
        try:
            self.page.goto(url, wait_until="domcontentloaded", timeout=self.timeout_ms)
        except Exception as exc:  # noqa: BLE001
            # A slow page can still be usable; only fail when nothing loaded.
            if "Timeout" not in exc.__class__.__name__:
                raise
            self.log("Halaman lambat dimuat — lanjut memeriksa konten.")
        self.sleep(900)

    def snapshot(self):
        try:
            data = self.page.evaluate(
                """() => {
                  const body = document.body;
                  const text = body ? (body.innerText || '') : '';
                  const has = (sel) => {
                    try { return [...document.querySelectorAll(sel)].some(e => {
                      const s = getComputedStyle(e); const r = e.getBoundingClientRect();
                      return s.display !== 'none' && s.visibility !== 'hidden' && r.width > 1 && r.height > 1;
                    }); } catch (_) { return false; }
                  };
                  return {
                    url: location.href, host: location.host, path: location.pathname + location.search,
                    title: document.title || '', text: text.slice(0, 6000),
                    has_password: has('input[type=password]'),
                    has_tel: has('input[type=tel]'),
                    has_email: has('input[type=email]'),
                    ready: document.readyState
                  };
                }"""
            )
            return data if isinstance(data, dict) else {"url": self.page.url, "text": "", "path": ""}
        except Exception:  # noqa: BLE001
            return {"url": self.page.url, "host": "", "path": "", "text": "", "title": ""}

    # -- DOM helpers ------------------------------------------------------- #
    def scan_fields(self):
        try:
            fields = self.page.evaluate(
                """() => {
                  const out = []; const seen = new Set();
                  let n = window.__prsFieldSeq || 0;
                  const textOf = (e) => ((e && (e.innerText || e.textContent)) || '').replace(/\\s+/g, ' ').trim();
                  function scan(root) {
                    const list = root.querySelectorAll('input,textarea,select,[role=combobox]');
                    list.forEach(e => {
                      if (seen.has(e)) return; seen.add(e);
                      if (!e.getAttribute('data-prs-idx')) e.setAttribute('data-prs-idx', String(++n));
                      const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
                      const vis = r.width > 1 && r.height > 1 && s.display !== 'none' && s.visibility !== 'hidden' && s.opacity !== '0';
                      let label = '';
                      try {
                        if (e.labels && e.labels.length) label = [...e.labels].map(l => textOf(l)).join(' ');
                      } catch (_) {}
                      const aria = e.getAttribute('aria-label') || '';
                      const lb = e.getAttribute('aria-labelledby');
                      if (!label && lb) {
                        label = lb.split(/\\s+/).map(id => { const x = document.getElementById(id); return x ? textOf(x) : ''; }).join(' ');
                      }
                      if (!label) label = aria;
                      if (!label) {
                        const par = e.closest('label');
                        if (par) label = textOf(par);
                      }
                      const options = e.tagName === 'SELECT' ? [...e.options].slice(0, 30).map(o => ({v: o.value, t: (o.textContent || '').trim()})) : null;
                      out.push({
                        idx: e.getAttribute('data-prs-idx'),
                        tag: e.tagName, type: (e.getAttribute('type') || '').toLowerCase(),
                        name: e.getAttribute('name') || '', id: e.id || '',
                        ph: e.getAttribute('placeholder') || '', aria: aria,
                        ac: e.getAttribute('autocomplete') || '', role: e.getAttribute('role') || '',
                        label: label.slice(0, 160),
                        text: textOf(e).slice(0, 80),
                        visible: vis, disabled: !!e.disabled, checked: !!e.checked,
                        value: (e.value === undefined ? '' : String(e.value)).slice(0, 80),
                        maxlength: e.getAttribute('maxlength') || '',
                        options: options
                      });
                    });
                    root.querySelectorAll('*').forEach(el => { if (el.shadowRoot) scan(el.shadowRoot); });
                  }
                  scan(document);
                  window.__prsFieldSeq = n;
                  return out;
                }"""
            )
            return fields if isinstance(fields, list) else []
        except Exception:  # noqa: BLE001
            return []

    def field_locator(self, idx):
        return self.page.locator('[data-prs-idx="%s"]' % str(idx)).first

    def field_locator_for(self, f):
        """Resolve a scanned field even after the framework re-rendered the DOM."""
        if not isinstance(f, dict):
            return self.field_locator(f)
        loc = self.field_locator(f.get("idx"))
        try:
            if loc.count() > 0:
                return loc
        except Exception:  # noqa: BLE001
            pass
        try:
            fields = self.scan_fields()
        except Exception:  # noqa: BLE001
            fields = []
        for key in ("name", "aria", "label", "ph", "id"):
            val = f.get(key)
            if not val:
                continue
            for cand in fields:
                if cand.get(key) == val and cand.get("visible"):
                    f["idx"] = cand.get("idx")
                    return self.field_locator(f["idx"])
        return loc

    def fill_idx(self, idx, value):
        loc = self.field_locator(idx)
        loc.fill(str(value), timeout=max(3000, min(self.timeout_ms, 10000)))
        return True

    def fill_field(self, f, value):
        loc = self.field_locator_for(f)
        loc.fill(str(value), timeout=max(3000, min(self.timeout_ms, 10000)))
        return True

    def check_idx(self, idx):
        loc = self.field_locator(idx)
        try:
            if not loc.is_checked():
                loc.check(timeout=4000)
        except Exception:  # noqa: BLE001
            try:
                loc.click(timeout=3000)
            except Exception:  # noqa: BLE001
                return False
        return True

    def check_field(self, f):
        loc = self.field_locator_for(f)
        try:
            if not loc.is_checked():
                loc.check(timeout=4000)
        except Exception:  # noqa: BLE001
            try:
                loc.click(timeout=3000)
            except Exception:  # noqa: BLE001
                return False
        return True

    def select_idx(self, idx, option_texts, f=None):
        loc = self.field_locator_for(f) if isinstance(f, dict) else self.field_locator(idx)
        try:
            opts = loc.evaluate(
                "e => [...e.options].map(o => ({v: o.value, t: (o.textContent || '').trim()}))"
            )
        except Exception:  # noqa: BLE001
            opts = []
        wanted = [str(x).lower() for x in option_texts]
        chosen = None
        for opt in opts or []:
            t = str(opt.get("t") or "").strip()
            v = str(opt.get("v") or "").strip()
            if any(w == t.lower() or w == v.lower() for w in wanted):
                chosen = opt
                break
        if chosen is None:
            for opt in opts or []:
                t = str(opt.get("t") or "").strip()
                v = str(opt.get("v") or "").strip()
                if t and not re.search(r"select|choose|pilih|month|day|year|--", t, re.I):
                    chosen = opt
                    break
        if chosen is None:
            return False
        try:
            loc.select_option(value=chosen.get("v") if chosen.get("v") not in (None, "") else None,
                              label=chosen.get("t") if chosen.get("v") in (None, "") else None,
                              timeout=4000)
            return True
        except Exception:  # noqa: BLE001
            try:
                loc.select_option(label=chosen.get("t"), timeout=4000)
                return True
            except Exception:  # noqa: BLE001
                return False

    def click_marked(self):
        marker = self.page.locator('[data-prs-click="1"]').first
        try:
            marker.scroll_into_view_if_needed(timeout=2000)
        except Exception:  # noqa: BLE001
            pass
        try:
            marker.click(timeout=6000)
        except Exception:  # noqa: BLE001
            try:
                marker.click(timeout=4000, force=True)
            except Exception:  # noqa: BLE001
                try:
                    marker.evaluate("e => e.click()")
                except Exception:  # noqa: BLE001
                    return False
        try:
            marker.evaluate("e => e.removeAttribute('data-prs-click')", timeout=400)
        except Exception:  # noqa: BLE001
            pass
        return True

    def click_matching(self, patterns, exclude=None, include_links=True,
                       only_selectors=None, allow_none=False):
        """Mark and click the first visible button/link matching a text regex."""
        exclude_src = "|".join(exclude or [])
        pat_src = "|".join(patterns or [])
        if not pat_src:
            return ""
        try:
            label = self.page.evaluate(
                """(arg) => {
                  const pat = new RegExp(arg.pat, 'i');
                  const ex = arg.ex ? new RegExp(arg.ex, 'i') : null;
                  const sel = arg.links
                    ? 'button,[role=button],input[type=submit],input[type=button],a[href]'
                    : 'button,[role=button],input[type=submit],input[type=button]';
                  document.querySelectorAll('[data-prs-click]').forEach(e => e.removeAttribute('data-prs-click'));
                  const els = [...document.querySelectorAll(sel)];
                  for (const e of els) {
                    const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
                    if (!(r.width > 1 && r.height > 1 && s.display !== 'none' && s.visibility !== 'hidden')) continue;
                    if (e.disabled || e.getAttribute('aria-disabled') === 'true') continue;
                    if (e.getAttribute('data-prs-click') === '1') continue;
                    const t = ((e.innerText || e.value || e.getAttribute('aria-label') || '') + '').replace(/\\s+/g, ' ').trim();
                    if (!t || t.length > 80) continue;
                    if (ex && ex.test(t)) continue;
                    if (pat.test(t)) {
                      e.setAttribute('data-prs-click', '1');
                      return t;
                    }
                  }
                  return '';
                }""",
                {"pat": pat_src, "ex": exclude_src, "links": bool(include_links)},
            )
        except Exception:  # noqa: BLE001
            label = ""
        if not label:
            return ""
        self.log("Klik: %s" % label[:80])
        if not self.click_marked():
            return ""
        self._last_click = label.lower()
        return label

    def click_text(self, texts, exact=True):
        """Click the first visible element containing one of ``texts``."""
        for text in texts:
            try:
                loc = self.page.get_by_text(text, exact=exact)
                count = loc.count()
            except Exception:  # noqa: BLE001
                count = 0
            for i in range(min(count, 6)):
                try:
                    el = loc.nth(i)
                    if el.is_visible():
                        el.scroll_into_view_if_needed(timeout=1500)
                        el.click(timeout=5000)
                        self.log("Klik teks: %s" % text[:60])
                        self._last_click = str(text).lower()
                        return True
                except Exception:  # noqa: BLE001
                    continue
        return False

    def choose_visible_text(self, texts, scope_selector=None):
        """Click a visible dropdown option whose exact text matches one of ``texts``."""
        wanted = [str(t) for t in texts if str(t).strip()]
        if not wanted:
            return False
        try:
            label = self.page.evaluate(
                """(arg) => {
                  const wanted = arg.texts.map(t => t.toLowerCase().trim());
                  const scopes = arg.scope ? [...document.querySelectorAll(arg.scope)] : [document];
                  const pool = [];
                  function scan(root) {
                    root.querySelectorAll('[role=option],[role=menuitem],li,button,div,span').forEach(e => {
                      const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
                      if (!(r.width > 1 && r.height > 1 && s.display !== 'none' && s.visibility !== 'hidden')) return;
                      const t = ((e.innerText || e.textContent || '') + '').replace(/\\s+/g, ' ').trim().toLowerCase();
                      if (!t || t.length > 32 || wanted.indexOf(t) === -1) return;
                      if (e.disabled) return;
                      pool.push({e, r});
                    });
                    root.querySelectorAll('*').forEach(el => { if (el.shadowRoot) scan(el.shadowRoot); });
                  }
                  if (arg.scope && scopes.length) scopes.forEach(s => scan(s));
                  if (!pool.length) scan(document);
                  pool.sort((a, b) => (a.r.width * a.r.height) - (b.r.width * b.r.height));
                  document.querySelectorAll('[data-prs-opt]').forEach(e => e.removeAttribute('data-prs-opt'));
                  if (!pool.length) return '';
                  const chosen = pool[0];
                  chosen.e.setAttribute('data-prs-opt', '1');
                  return (chosen.e.innerText || chosen.e.textContent || '').trim().slice(0, 40);
                }""",
                {"texts": wanted, "scope": scope_selector or ""},
            )
        except Exception:  # noqa: BLE001
            label = ""
        if not label:
            return False
        loc = self.page.locator('[data-prs-opt="1"]').first
        try:
            loc.click(timeout=3000)
        except Exception:  # noqa: BLE001
            try:
                loc.click(timeout=2500, force=True)
            except Exception:  # noqa: BLE001
                try:
                    loc.evaluate("e => e.click()")
                except Exception:  # noqa: BLE001
                    return False
        return True

    # -- captcha ----------------------------------------------------------- #
    def _captcha_once(self):
        try:
            res = self.page.evaluate(
                """() => {
                  const out = [];
                  const visible = (e) => {
                    const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
                    return r.width > 20 && r.height > 20 && s.display !== 'none' && s.visibility !== 'hidden';
                  };
                  const sels = [
                    ['cloudflare', 'iframe[src*="challenges.cloudflare.com"]'],
                    ['turnstile', '.cf-turnstile'],
                    ['hcaptcha', 'iframe[src*="hcaptcha.com"], .h-captcha'],
                    ['recaptcha', 'iframe[src*="recaptcha"], .g-recaptcha'],
                    ['arkose', 'iframe[src*="arkoselabs"], iframe[src*="funcaptcha"]']
                  ];
                  for (const [name, sel] of sels) {
                    try {
                      if ([...document.querySelectorAll(sel)].some(visible)) out.push(name);
                    } catch (_) {}
                  }
                  try {
                    document.querySelectorAll('iframe').forEach(f => {
                      const t = ((f.title || '') + ' ' + (f.getAttribute('aria-label') || '')).toLowerCase();
                      if (visible(f) && /captcha|challenge|verify you are human|robot/.test(t)) {
                        if (out.indexOf('iframe') === -1) out.push('iframe');
                      }
                    });
                  } catch (_) {}
                  return out;
                }"""
            )
            return res if isinstance(res, list) else []
        except Exception:  # noqa: BLE001
            return []

    def has_captcha(self):
        return bool(self._captcha_once())

    def nudge_captcha(self):
        """Best-effort click of Turnstile / hCaptcha checkbox in its iframe."""
        clicked = False
        try:
            frames = list(self.page.frames)
        except Exception:  # noqa: BLE001
            frames = []
        for frame in frames:
            url = (frame.url or "").lower()
            if not any(k in url for k in ("challenges.cloudflare.com", "hcaptcha.com",
                                          "recaptcha", "arkoselabs", "funcaptcha")):
                continue
            for sel in ('input[type="checkbox"]', ".ctp-checkbox-label",
                        "#checkbox", "label", 'button[type="submit"]'):
                try:
                    el = frame.query_selector(sel)
                    if el is not None:
                        el.click(timeout=800)
                        clicked = True
                        break
                except Exception:  # noqa: BLE001
                    continue
            if clicked:
                break
            try:
                box = frame.frame_element().bounding_box()
                if box and box.get("width", 0) > 80 and box.get("height", 0) > 30:
                    self.page.mouse.click(box["x"] + 22, box["y"] + min(30, box["height"] / 2))
                    clicked = True
                    break
            except Exception:  # noqa: BLE001
                continue
        return clicked

    def wait_captcha_clear(self):
        """Wait for a captcha to be solved (nudging once). Returns True if clear."""
        if not self.has_captcha():
            return True
        self.log("CAPTCHA terdeteksi (%s)." % ", ".join(self._captcha_once() or ["challenge"]))
        try:
            self.nudge_captcha()
        except Exception:  # noqa: BLE001
            pass
        if not self.headed:
            # Give invisible/passive Turnstile a short chance to auto-solve.
            for _ in range(6):
                self.sleep(900)
                if not self.has_captcha():
                    self.log("CAPTCHA lolos otomatis.")
                    return True
            return False
        wait_s = self.manual_wait or 120
        self.log("Selesaikan CAPTCHA di jendela browser (menunggu hingga %ds)…" % wait_s)
        deadline = time.time() + wait_s
        while time.time() < deadline:
            self.check_stop()
            if not self.has_captcha():
                self.log("CAPTCHA selesai — lanjut otomatis.")
                return True
            self.sleep(1200)
            # Re-nudge once in a while in case the widget re-rendered.
            if int(deadline - time.time()) % 15 == 0:
                try:
                    self.nudge_captcha()
                except Exception:  # noqa: BLE001
                    pass
        return False


def _session_captcha(s):
    return bool(getattr(s, "_captcha_once", lambda: [])())


# --------------------------------------------------------------------------- #
# page driving: autofill, OTP, outcome detection
# --------------------------------------------------------------------------- #

_MONTH_NAMES = ["January", "February", "March", "April", "May", "June",
                "July", "August", "September", "October", "November", "December"]
_MONTH_SHORT = ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

_SKIP_META_RE = re.compile(
    r"language|bahasa|display|newsletter|promo|coupon|referral|referal|kode referal|"
    r"search|cari|newsletter|marketing|optional", re.I)
_OTP_META_RE = re.compile(
    r"one-?time|one-time-code|otp|verification code|confirmation code|verify code|"
    r"security code|enter.{0,20}code|kode verifikasi|kode konfirmasi|\botp\b|"
    r"6-digit|digit code|sms code|email code|code sent|masukkan kode", re.I)
_PHONE_META_RE = re.compile(
    r"phone|mobile|telepon|telpon|handphone|whatsapp|nomor hp|nomor telepon", re.I)
# Instagram (and similar) risk checkpoints that ask for a phone number after
# the e-mail signup step.  Detected explicitly so the engine stops with a
# clear, honest status instead of treating it as a generic form failure.
_PHONE_CHECKPOINT_RE = re.compile(
    r"enter your (mobile|phone) number|confirm this (mobile|phone) number|"
    r"confirm this mobile number with a code|"
    r"code via sms or whatsapp|send you a code via sms|"
    r"masukkan nomor (ponsel|hp|telepon|seluler)|"
    r"konfirmasi nomor (ponsel|hp|telepon|seluler)", re.I)
_PHONE_EMAIL_ALT_RE = re.compile(
    r"use email|verify with email|confirm with email|email instead|"
    r"use another way|try another way|send code to email|verify by email|"
    r"pakai email|coba email|cara lain", re.I)
_EMAIL_META_RE = re.compile(r"e-?mail|surel", re.I)
_USER_META_RE = re.compile(r"user\s?name|user-name|username|handle|nickname|nick name|"
                           r"display name|nama pengguna|nama akun", re.I)
_NAME_META_RE = re.compile(r"\bname\b|nama", re.I)
_PASSWORD_META_RE = re.compile(r"pass(word|code|phrase)|kata sandi|sandi", re.I)
_AGREE_META_RE = re.compile(r"agree|terms|privacy|kebijakan|persetujuan|syarat|"
                            r"i have read|accept|setuju", re.I)
_MONTH_TRIGGER_RE = re.compile(r"select month|birth.{0,10}month|bday-month|\bbulan\b|"
                               r"^month$|^mm$|\bmonth\b", re.I)
_DAY_TRIGGER_RE = re.compile(r"select day|birth.{0,10}day|bday-day|\btanggal\b|"
                             r"^day$|^dd$|\bday\b", re.I)
_YEAR_TRIGGER_RE = re.compile(r"select year|birth.{0,10}year|bday-year|\btahun\b|"
                              r"^year$|^yyyy$|\byear\b", re.I)


def _field_meta(f):
    return " ".join(str(f.get(k) or "") for k in
                    ("label", "aria", "ph", "name", "id", "ac", "type", "text")).strip()


def _field_is_otp(f):
    meta = _field_meta(f)
    if f.get("disabled") or not f.get("visible"):
        return False
    if re.search(r"promo|referral|coupon|postal|zip|area code|country code", meta, re.I):
        return False
    if str(f.get("ac") or "").lower() == "one-time-code":
        return True
    if _OTP_META_RE.search(meta):
        return True
    if str(f.get("maxlength") or "") == "1" and f.get("tag") == "INPUT" and f.get("type") not in ("checkbox", "radio"):
        return True
    return False


def _otp_fields(fields):
    return [f for f in fields if _field_is_otp(f)]


def _field_date_kind(f, birth_year, birth_month, birth_day):
    """Recognise birthday dropdowns (native selects, ARIA comboboxes, inputs)."""
    meta = _field_meta(f)
    low = meta.lower()
    if re.search(r"expiry|expiration|credit|card|cvv|kartu", low):
        return None
    tag = f.get("tag")
    ftype = str(f.get("type") or "").lower()
    is_select = tag == "SELECT"
    is_combo = is_select or f.get("role") == "combobox"
    is_text = tag in ("INPUT", "DIV") and ftype not in ("checkbox", "radio", "hidden",
                                                       "password", "email", "submit")
    if not (is_combo or is_text):
        return None
    opts = f.get("options") or []
    opt_texts = " ".join(str(o.get("t") or "") for o in opts).lower()
    # Explicit labels such as "Select Month", "Select Day", "Select Year",
    # or options listing month names decide unambiguously.
    if any(m.lower() in opt_texts for m in _MONTH_NAMES[:6]):
        return "month"
    if _MONTH_TRIGGER_RE.search(low) and not re.search(
            r"\byear\b|^yyyy$|select year|\bday\b|^dd$|select day|\btanggal\b|\btahun\b", low):
        return "month"
    if _YEAR_TRIGGER_RE.search(low):
        return "year"
    if _DAY_TRIGGER_RE.search(low) or re.search(r"tanggal lahir|birth\s?day|birthday", low):
        if re.search(r"\bday\b|select day|birth\s?day|birthday|tanggal", low):
            return "day"
    # Generic selects whose option sets reveal day/year ranges.
    if is_select and opts:
        texts = [str(o.get("t") or "").strip() for o in opts if str(o.get("t") or "").strip()]
        nums = []
        for t in texts:
            if t.isdigit():
                nums.append(int(t))
        if nums and max(nums) >= 1900 and min(nums) <= 2012:
            return "year"
        if nums and max(nums) <= 31 and min(nums) >= 1 and len(nums) >= 20:
            return "day"
    return None


def _custom_select_value(s, f, kind):
    """Fill a birthday dropdown (native select or custom combobox)."""
    year, month, day = _parse_birth_date(s.options.get("birth_date"))
    if kind == "month":
        label_text = f.get("text") or f.get("label") or ""
        if any(m.lower() in str(label_text).lower() for m in _MONTH_NAMES) and "select" not in str(label_text).lower():
            return False
        native = f.get("tag") == "SELECT"
        candidates = [_MONTH_NAMES[month - 1], _MONTH_SHORT[month - 1], str(month), "%02d" % month]
        if native:
            return s.select_idx(f["idx"], candidates, f=f)
        loc = s.field_locator_for(f)
        try:
            loc.click(timeout=3000)
        except Exception:  # noqa: BLE001
            return False
        s.sleep(350)
        ok = s.choose_visible_text(candidates)
        if not ok:
            # Some widgets use role=option inside a portal; try numeric again
            ok = s.choose_visible_text([str(month), "%02d" % month])
        return ok
    if kind == "day":
        native = f.get("tag") == "SELECT"
        candidates = [str(day), "%02d" % day]
        if native:
            return s.select_idx(f["idx"], candidates, f=f)
        loc = s.field_locator_for(f)
        try:
            loc.click(timeout=3000)
        except Exception:  # noqa: BLE001
            return False
        s.sleep(350)
        return s.choose_visible_text(candidates)
    if kind == "year":
        native = f.get("tag") == "SELECT"
        candidates = [str(year)]
        if native:
            return s.select_idx(f["idx"], candidates, f=f)
        loc = s.field_locator_for(f)
        try:
            loc.click(timeout=3000)
        except Exception:  # noqa: BLE001
            return False
        s.sleep(350)
        return s.choose_visible_text(candidates)
    return False


def _autofill(s, fields=None):
    """Fill empty signup fields with generated credentials. Returns stats."""
    fields = fields if fields is not None else s.scan_fields()
    stats = {"filled": 0, "kinds": [], "phone": 0, "password": 0, "otp": 0,
             "skipped": 0}
    year, month, day = _parse_birth_date(s.options.get("birth_date"))
    first_name = re.sub(r"[^A-Za-z]", "", s.username)[:14].title() or "User"
    last_name = "Account"
    for f in fields:
        if not f.get("visible") or f.get("disabled"):
            continue
        if _field_is_otp(f):
            stats["otp"] += 1
            continue
        meta = _field_meta(f)
        low = meta.lower()
        tag = f.get("tag")
        ftype = str(f.get("type") or "").lower()
        if ftype in ("hidden", "submit", "button", "file", "image", "radio"):
            continue
        if ftype == "checkbox":
            if _AGREE_META_RE.search(meta) and not f.get("checked"):
                try:
                    if s.check_field(f):
                        stats["filled"] += 1
                        stats["kinds"].append("terms")
                except Exception:  # noqa: BLE001
                    pass
            continue
        if _SKIP_META_RE.search(meta) and not (_USER_META_RE.search(meta)
                                                 or _EMAIL_META_RE.search(meta)):
            stats["skipped"] += 1
            continue
        # Date of birth widgets (native select, custom combobox, or text input)
        date_kind = _field_date_kind(f, year, month, day)
        if date_kind:
            current = str(f.get("value") or "").strip().lower()
            shown = str(f.get("text") or "").strip().lower()
            already_month = date_kind == "month" and any(m.lower() == shown for m in _MONTH_NAMES + _MONTH_SHORT)
            already_day = date_kind == "day" and shown in (str(day), "%02d" % day)
            already_year = date_kind == "year" and shown == str(year)
            if tag == "INPUT":
                if current:
                    continue
                value = {"month": "%02d" % month, "day": "%02d" % day, "year": str(year)}[date_kind]
                try:
                    s.fill_field(f, value)
                    stats["filled"] += 1
                    stats["kinds"].append("bday-" + date_kind)
                except Exception:  # noqa: BLE001
                    pass
            elif not (already_month or already_day or already_year):
                try:
                    if _custom_select_value(s, f, date_kind):
                        stats["filled"] += 1
                        stats["kinds"].append("bday-" + date_kind)
                except Exception:  # noqa: BLE001
                    pass
            continue
        # Native selects: country / language / generic
        if tag == "SELECT":
            if re.search(r"language|bahasa|locale", low):
                continue
            try:
                opts = f.get("options") or []
                opt_texts = " ".join(str(o.get("t") or "") for o in opts).lower()
                if "indonesia" in opt_texts:
                    if s.select_idx(f["idx"], ["Indonesia"], f=f):
                        stats["filled"] += 1
                        stats["kinds"].append("country")
                        continue
                if f.get("value"):
                    continue
                if opts:
                    # Pick first real option for required selects.
                    first_real = None
                    for o in opts:
                        t = str(o.get("t") or "").strip()
                        if t and not re.search(r"^(select|choose|pilih|--)", t, re.I):
                            first_real = o
                            break
                    if first_real:
                        try:
                            s.field_locator_for(f).select_option(value=first_real.get("v"), timeout=3000)
                            stats["filled"] += 1
                            stats["kinds"].append("select")
                        except Exception:  # noqa: BLE001
                            pass
            except Exception:  # noqa: BLE001
                pass
            continue
        # Skip search / language comboboxes
        if ftype == "search" and not _USER_META_RE.search(meta):
            stats["skipped"] += 1
            continue
        if f.get("role") == "combobox" and not (_USER_META_RE.search(meta) or _EMAIL_META_RE.search(meta)):
            continue
        if str(f.get("value") or "").strip() and ftype != "password":
            # Already filled; don't clobber user edits.
            continue

        kind = None
        value = None
        if _PASSWORD_META_RE.search(meta) or ftype == "password":
            kind, value = "password", s.password
            stats["password"] += 1
        elif _EMAIL_META_RE.search(meta) or ftype == "email":
            if "confirm" not in low or "email" in low:
                kind, value = "email", s.email
        elif _PHONE_META_RE.search(meta) or ftype == "tel":
            stats["phone"] += 1
            continue
        elif _USER_META_RE.search(meta):
            kind, value = "username", s.username
        elif re.search(r"first\s?name|nama depan|given", low):
            kind, value = "first-name", first_name
        elif re.search(r"last\s?name|nama belakang|surname|family", low):
            kind, value = "last-name", last_name
        elif _NAME_META_RE.search(meta) or re.search(r"full name|nama lengkap", low):
            kind, value = "name", s.display_name
        elif re.search(r"zip|postal|kode pos", low):
            kind, value = "zip", "10110"
        elif re.search(r"\bcity\b|kota", low):
            kind, value = "city", "Jakarta"
        elif ftype == "text" and f.get("tag") == "INPUT" and not f.get("role"):
            # Unknown required text field: leave it for the platform/manual step.
            stats["skipped"] += 1
            continue
        if not kind or value is None:
            stats["skipped"] += 1
            continue
        # For multiple password fields fill all (password + confirm password).
        try:
            s.fill_field(f, value)
            stats["filled"] += 1
            if kind not in stats["kinds"]:
                stats["kinds"].append(kind)
        except Exception:  # noqa: BLE001
            stats["skipped"] += 1
    return stats


def _looks_like_otp_screen(s, fields=None):
    fields = fields if fields is not None else s.scan_fields()
    otps = _otp_fields(fields)
    if not otps:
        return []
    # Ignore a lone "code" field when the page still asks for password (e.g.
    # a promo/referral field slipped through).
    visible = [f for f in otps if f.get("visible")]
    if not visible:
        return []
    return visible


def _fill_otp(s, code):
    fields = s.scan_fields()
    otps = [f for f in _otp_fields(fields) if f.get("visible")]
    if not otps:
        return False
    digits = re.sub(r"[^A-Za-z0-9]", "", str(code or ""))
    try:
        if len(otps) == 1:
            s.fill_field(otps[0], str(code))
        else:
            for i, f in enumerate(otps):
                ch = digits[i] if i < len(digits) else ""
                try:
                    loc = s.field_locator_for(f)
                    loc.click(timeout=2000)
                    loc.fill(ch, timeout=3000)
                except Exception:  # noqa: BLE001
                    if ch:
                        s.fill_field(f, ch)
        return True
    except Exception:  # noqa: BLE001
        return False


def _error_text(s):
    try:
        errs = s.page.evaluate(
            """() => {
              const out = [];
              const sel = '[role=alert], .error, .err, [class*="error" i], [data-testid*="error" i], .si-note, .fld.err, .form-error, .alert-danger';
              document.querySelectorAll(sel).forEach(e => {
                const r = e.getBoundingClientRect(); const s = getComputedStyle(e);
                if (!(r.width > 1 && r.height > 1 && s.display !== 'none' && s.visibility !== 'hidden')) return;
                const t = ((e.innerText || e.textContent || '') + '').replace(/\\s+/g, ' ').trim();
                if (t && t.length >= 4 && t.length <= 280) out.push(t);
              });
              return [...new Set(out)].slice(0, 4);
            }"""
        )
        if isinstance(errs, list) and errs:
            return _snippet("; ".join(str(e) for e in errs[:2]), 260)
    except Exception:  # noqa: BLE001
        pass
    return ""


def _pending_screen(s, snap=None):
    snap = snap or s.snapshot()
    text = str(snap.get("text") or "").lower()
    patterns = (
        r"verify your e-?mail", r"confirm your e-?mail", r"check your (inbox|e-?mail)",
        r"we('ve| have)? sent", r"we sent", r"confirmation (link|code)", r"verification (link|code)",
        r"email sent", r"check your inbox", r"verify your account",
        r"cek email", r"verifikasi email", r"kami telah mengirim", r"masukkan kode",
    )
    return any(re.search(p, text) for p in patterns)


def _success_text(s, snap=None):
    snap = snap or s.snapshot()
    text = str(snap.get("text") or "").lower()
    patterns = (
        r"your account is ready", r"account (was |has been )?created",
        r"you'?re all set", r"successfully (created|registered|signed up)",
        r"email verified", r"email confirmed", r"account verified",
        r"verification (was )?successful",
        r"berhasil (dibuat|didaftarkan)", r"akun (kamu |anda )?siap",
    )
    return any(re.search(p, text) for p in patterns)


_SIGNUP_PATH_RE = re.compile(
    r"signup|sign-up|register|join|create[-_]?account|auth|login|signin|"
    r"emailsignup|verif|challenge|captcha", re.I)
_POST_SIGNUP_PATH_RE = re.compile(
    r"/(home|feed|dashboard|welcome|onboarding|explore|profile|settings|"
    r"getting-started|discover|inbox|account|accounts)(/|$|\?)", re.I)
_LOGGED_IN_TEXT_RE = re.compile(r"log ?out|sign ?out|logout|keluar|log off", re.I)


def _left_signup_flow(s, snap=None):
    """True only when the browser clearly landed on a post-signup state."""
    snap = snap or s.snapshot()
    path = str(snap.get("path") or "").lower()
    if _SIGNUP_PATH_RE.search(path):
        return False
    text = str(snap.get("text") or "").strip()
    if _success_text(s, snap):
        return True
    if _pending_screen(s, snap):
        return False
    if not text:
        return False
    if _POST_SIGNUP_PATH_RE.search(path) and len(text) >= 3:
        return True
    if len(text) < 15:
        return False
    if _LOGGED_IN_TEXT_RE.search(text) and not snap.get("has_password"):
        return True
    return False


def _outcome(s, status, message, verified=None, extra=None):
    if verified is None:
        verified = bool(getattr(s, "otp_verified", False))
    data = {
        "status": status,
        "signup_error": None if status in (STATUS_REGISTERED,) else (message or None),
        "signup_message": message or None,
        "verified": bool(verified),
        "signup_final_url": s.page.url if s is not None else "",
        "signup_at": _now_iso(),
        "signup_logs": list(s.logs) if s is not None else [],
    }
    if extra:
        data.update(extra)
    return data


def _wait_manual_finish(s, reason, timeout_override=None):
    """In headed mode, keep polling while the user finishes a challenge."""
    wait_s = int(timeout_override if timeout_override is not None else s.manual_wait)
    if not s.headed or wait_s <= 0:
        return None
    s.log(reason + " — selesaikan di jendela browser (menunggu otomatis %ds)…" % wait_s)
    deadline = time.time() + wait_s
    while time.time() < deadline:
        s.check_stop()
        if _success_text(s) and not s.has_captcha():
            return _outcome(s, STATUS_REGISTERED, "Akun terdaftar setelah penyelesaian manual di browser.")
        snap = s.snapshot()
        fields = s.scan_fields()
        otps = _looks_like_otp_screen(s, fields)
        if not otps and not s.has_captcha() and not _pending_screen(s, snap) \
                and _left_signup_flow(s, snap):
            return _outcome(s, STATUS_REGISTERED, "Akun terdaftar setelah penyelesaian manual di browser.")
        if _pending_screen(s, snap) and not otps:
            return _outcome(s, STATUS_VERIFICATION_PENDING,
                            "Pendaftaran diterima — verifikasi email belum selesai.")
        s.sleep(1500)
    return None


def _verify_pending(s, message):
    """Handle an email-verification pending screen using IMAP or manual wait."""
    if s.has_captcha():
        if not s.wait_captcha_clear():
            return _outcome(s, STATUS_MANUAL_REQUIRED,
                            "CAPTCHA belum selesai. " + (message or ""))
    if s.verify_mode == "imap":
        s.log("Menunggu email verifikasi untuk %s…" % s.email)
        try:
            res = wait_for_email_code(
                s.email, s.imap_cfg,
                timeout_s=min(int(s.options.get("otp_timeout_seconds", 120) or 120), 180),
                poll_s=4, platform=s.slug, stop_event=s.stop_event,
                since=s.started_at - 90,
            )
        except SignupCancelled:
            raise
        except Exception as exc:  # noqa: BLE001
            s.log("IMAP error: %s" % _err_text(exc))
            res = None
        if res:
            if res.get("link"):
                s.log("Membuka link verifikasi dari email…")
                try:
                    s.goto(res["link"])
                except Exception as exc:  # noqa: BLE001
                    s.log("Link verifikasi gagal dibuka: %s" % _err_text(exc))
                s.sleep(1200)
                if _success_text(s) or _left_signup_flow(s):
                    return _outcome(s, STATUS_REGISTERED, "Email terverifikasi lewat link IMAP.",
                                    verified=True)
            if res.get("code"):
                s.log("Kode verifikasi ditemukan: %s" % str(res.get("code"))[:2] + "••••")
                fields = s.scan_fields()
                if _fill_otp(s, res["code"]):
                    s.sleep(300)
                    s.click_matching(["verify", "confirm", "continue", "next", "submit", "kirim", "lanjut"],
                                     exclude=["resend", "back", "change", "google", "facebook", "apple"])
                    s.sleep(1600)
                    if _success_text(s) or not _pending_screen(s):
                        return _outcome(s, STATUS_REGISTERED, "Email terverifikasi lewat kode IMAP.",
                                        verified=True)
                # If there was no OTP field, the link may still be in the same mail;
                # try visiting a non-OTP link if one exists.
                if not fields or not _looks_like_otp_screen(s, fields):
                    return _outcome(s, STATUS_REGISTERED,
                                    "Email verifikasi diproses lewat IMAP.", verified=True)
        else:
            s.log("Email verifikasi belum masuk ke IMAP.")
    manual = _wait_manual_finish(s, "Verifikasi email dibutuhkan")
    if manual:
        return manual
    if s.verify_mode == "imap":
        return _outcome(s, STATUS_VERIFICATION_PENDING,
                        (message or "Menunggu verifikasi email.") +
                        " Email verifikasi belum ditemukan di IMAP.")
    return _outcome(s, STATUS_VERIFICATION_PENDING,
                    (message or "Menunggu verifikasi email.") +
                    " Aktifkan IMAP agar kode/link diisi otomatis.")


def _complete_otp(s):
    """Solve an OTP screen. Returns an outcome dict if finished, else None."""
    fields = s.scan_fields()
    otps = _looks_like_otp_screen(s, fields)
    if not otps:
        return None
    # Some flows need the "Send code" button clicked first.
    if not s.code_requested:
        sent = s.click_matching(
            ["send code", "send verification", "kirim kode", "get code", "send otp", "send"],
            exclude=["resend", "send message", "whatsapp", "sms", "google", "facebook", "apple"],
            include_links=False)
        if sent:
            s.code_requested = True
            s.log("Kode verifikasi diminta.")
            s.sleep(1200)
            if s.has_captcha() and not s.wait_captcha_clear():
                return _outcome(s, STATUS_MANUAL_REQUIRED,
                                "CAPTCHA muncul saat meminta kode verifikasi.")
    if s.verify_mode == "imap":
        s.log("Menunggu kode verifikasi email untuk %s via IMAP…" % s.email)
        try:
            res = wait_for_email_code(
                s.email, s.imap_cfg,
                timeout_s=min(int(s.options.get("otp_timeout_seconds", 120) or 120), 180),
                poll_s=4, platform=s.slug, stop_event=s.stop_event,
                since=s.started_at - 90,
            )
        except SignupCancelled:
            raise
        except Exception as exc:  # noqa: BLE001
            s.log("IMAP error: %s" % _err_text(exc))
            res = None
        if res and res.get("code"):
            code = str(res["code"])
            s.log("Kode OTP ditemukan (%s••••) — mengisi otomatis." % code[:2])
            if _fill_otp(s, code):
                s.code_submitted = True
                s.otp_verified = True
                s.sleep(350)
                s.click_matching(["verify", "confirm", "continue", "next", "submit", "lanjut", "kirim"],
                                 exclude=["resend", "back", "change", "google", "facebook", "apple"])
                s.sleep(1800)
                return None  # loop re-evaluates the page
            s.log("Kolom OTP tidak dapat diisi otomatis.")
        elif res and res.get("link"):
            s.log("Link verifikasi ditemukan — membuka otomatis.")
            try:
                s.goto(res["link"])
            except Exception as exc:  # noqa: BLE001
                s.log("Link verifikasi gagal dibuka: %s" % _err_text(exc))
            s.sleep(1500)
            if _success_text(s):
                return _outcome(s, STATUS_REGISTERED, "Email terverifikasi lewat link IMAP.",
                                verified=True)
            return None
        else:
            s.log("Kode OTP belum masuk ke IMAP.")
    # No IMAP code (or IMAP timed out): headed mode waits for manual entry.
    if s.headed and s.manual_wait > 0:
        s.log("Masukkan kode verifikasi di jendela browser (menunggu otomatis %ds)…" % s.manual_wait)
        deadline = time.time() + s.manual_wait
        while time.time() < deadline:
            s.check_stop()
            s.sleep(1500)
            if _success_text(s):
                return _outcome(s, STATUS_REGISTERED, "Verifikasi selesai di jendela browser.",
                                verified=True)
            snap = s.snapshot()
            if not _looks_like_otp_screen(s) and not _pending_screen(s, snap) \
                    and not s.has_captcha() and not snap.get("has_password"):
                # OTP screen disappeared — continue flow to detect final state.
                return None
        return _outcome(s, STATUS_MANUAL_REQUIRED,
                        "Kode verifikasi belum dimasukkan. Aktifkan IMAP agar kode email diisi otomatis.")
    return _outcome(s, STATUS_MANUAL_REQUIRED,
                    "Butuh kode verifikasi email. Aktifkan verifikasi IMAP agar terisi otomatis.")


def _phone_checkpoint_text(snap):
    """Return matching snippet when the page is a phone/SMS verification wall."""
    text = str(snap.get("text") or "")
    if not text:
        return ""
    low = text.lower()
    if _PHONE_CHECKPOINT_RE.search(low):
        return _snippet(text, 180)
    if ("mobile number" in low or "phone number" in low) and \
            ("whatsapp" in low or "via sms" in low) and \
            ("enter" in low or "confirm" in low or "verify" in low):
        return _snippet(text, 180)
    return ""


def _try_phone_email_alt(s):
    """On a phone wall, try an offered 'use email / another way' escape hatch."""
    clicked = s.click_matching(
        ["use email", "verify with email", "confirm with email", "email instead",
         "send code to email", "verify by email", "use another way",
         "try another way", "pakai email", "coba email", "cara lain"],
        exclude=["sms", "whatsapp", "phone", "mobile", "google", "facebook",
                 "apple", "back", "log in", "sign in"],
        include_links=True)
    if clicked:
        s.log("Mencoba beralih dari verifikasi nomor HP ke email: '%s'." % clicked.strip()[:60])
        s.sleep(1300)
        return True
    return False


def _handle_phone_wall(s, detail=""):
    reason = "Platform meminta verifikasi nomor HP (SMS/WhatsApp)."
    if s.slug == "instagram" or "sms or whatsapp" in (detail or "").lower():
        reason = ("Instagram meminta verifikasi nomor HP (SMS/WhatsApp) — "
                  "checkpoint risiko anti-bot/IP, bukan bagian form yang bisa diisi otomatis.")
    if detail:
        s.log("Checkpoint nomor HP terdeteksi: %s" % detail[:160])
    manual = _wait_manual_finish(s, reason)
    if manual:
        return manual
    tips = (" Tidak bisa dilewati otomatis. Cara menekan peluang munculnya: "
            "pakai IP rumah/4G (tanpa VPN/proxy/datacenter), browser Tampil bukan "
            "headless, email unik per akun (hindari +alias berulang), jangan daftar "
            "banyak akun berurutan, dan ulangi setelah beberapa jam/24 jam.")
    return _outcome(s, STATUS_MANUAL_REQUIRED, reason + tips)


def _detect_blocked(s, snap):
    text = str(snap.get("text") or "").lower()
    if re.search(r"captcha|verify you are human|i'?m not a robot|are you human", text) and s.has_captcha():
        return None
    if re.search(r"use phone or email", text) and not s.scan_fields():
        return None
    return None


def _labels_identity(f):
    meta = _field_meta(f)
    return bool(_EMAIL_META_RE.search(meta) or _USER_META_RE.search(meta)
                or f.get("type") == "password" or f.get("type") == "email")


def _credentials_pending(fields):
    """True when a signup form still has empty e-mail/username/password fields."""
    for f in fields:
        if not f.get("visible") or f.get("disabled"):
            continue
        if f.get("type") == "checkbox" or f.get("tag") == "SELECT":
            continue
        if f.get("role") == "combobox" and not _labels_identity(f):
            continue
        if _labels_identity(f):
            if not str(f.get("value") or "").strip():
                return True
    return False


def _drive_flow(s, max_steps=9, allow_register_success=True):
    """Generic multi-step driver from the current page. Returns an outcome dict."""
    last_signature = ""
    repeats = 0
    for step in range(max_steps):
        s.check_stop()
        if s.has_captcha():
            if not s.wait_captcha_clear():
                return _outcome(s, STATUS_MANUAL_REQUIRED,
                                "CAPTCHA belum diselesaikan. Jalankan dengan browser Tampil lalu selesaikan CAPTCHA.")
            s.sleep(800)
        snap = s.snapshot()
        fields = s.scan_fields()
        otps = _looks_like_otp_screen(s, fields)
        phone_text = _phone_checkpoint_text(snap)
        if phone_text and not otps:
            if _try_phone_email_alt(s):
                continue
            return _handle_phone_wall(s, phone_text)
        # Don't jump into OTP handling while email/username/password inputs
        # are still empty (some forms keep the code input visible from step 1).
        if otps and not _credentials_pending(fields):
            result = _complete_otp(s)
            if result is not None:
                return result
            # After OTP submission the page should change; continue loop.
            signature = "otp|" + s.page.url
            if signature == last_signature:
                repeats += 1
            else:
                repeats = 0
            last_signature = signature
            if repeats >= 3:
                break
            continue

        error_before = _error_text(s)
        stats = _autofill(s, fields)
        if stats["filled"]:
            s.log("Form terisi otomatis: %s." % ", ".join(stats["kinds"][:8]))
        if stats["phone"] and not stats["filled"]:
            return _handle_phone_wall(s)
        if stats["otp"] and not stats["filled"] and _credentials_pending(fields):
            # Still waiting for the form fields to render.
            s.sleep(900)
            continue
        fields_after_fill = s.scan_fields()
        if _looks_like_otp_screen(s, fields_after_fill) and not _credentials_pending(fields_after_fill):
            continue

        snap = s.snapshot()
        if _success_text(s, snap) and not _looks_like_otp_screen(s):
            # Could still be a pending/verification page.
            if _pending_screen(s, snap) and not re.search(r"account (was )?created|welcome to", str(snap.get("text") or "").lower()):
                return _verify_pending(s, "Verifikasi email dibutuhkan.")
            if _pending_screen(s, snap):
                return _verify_pending(s, "Verifikasi email dibutuhkan.")
            return _outcome(s, STATUS_REGISTERED, "Akun berhasil dibuat.")
        if _pending_screen(s, snap) and not _looks_like_otp_screen(s):
            return _verify_pending(s, "Verifikasi email dibutuhkan.")

        # If the form disappeared and the URL clearly left the signup flow, treat as done.
        if allow_register_success and not fields and not snap.get("has_password") \
                and _left_signup_flow(s, snap):
            return _outcome(s, STATUS_REGISTERED, "Pendaftaran selesai — halaman akun terbuka.")

        # Prefer an explicit "send code" button before generic next/submit.
        clicked = ""
        if re.search(r"send code|send verification|kirim kode|get code|send otp", _button_text_js(s)):
            clicked = s.click_matching(
                ["send code", "send verification", "kirim kode", "get code", "send otp"],
                exclude=["resend", "whatsapp", "sms", "google", "facebook", "apple"],
                include_links=False)
            if clicked:
                s.code_requested = True
                s.sleep(1200)
                continue
        clicked = s.click_matching(
            ["create account", "create an account", "sign up", "signup", "register",
             "daftar", "join now", "join", "get started", "continue", "next", "lanjut",
             "submit", "verify", "confirm", "save", "done", "accept", "setuju", "agree",
             "sign up with email", "use email", "use phone or email"],
            exclude=["google", "facebook", "apple", "sso", "line", "kakao", "twitter",
                     "github", "microsoft", "resend", "back", "log in", "login",
                     "sign in", "masuk", "learn more", "pelajari"])
        if not clicked:
            if _success_text(s) or _pending_screen(s):
                return (_verify_pending(s, "Verifikasi email dibutuhkan.")
                        if _pending_screen(s) else _outcome(s, STATUS_REGISTERED, "Akun dibuat."))
            break
        s.sleep(1600)
        if s.has_captcha():
            if not s.wait_captcha_clear():
                return _outcome(s, STATUS_MANUAL_REQUIRED,
                                "CAPTCHA belum diselesaikan. Jalankan dengan browser Tampil lalu selesaikan CAPTCHA.")
            s.sleep(800)
        snap = s.snapshot()
        # Error after click (only if no OTP/pending/success screen now)
        err = _error_text(s)
        fields_after = s.scan_fields()
        if err and err != error_before and not _looks_like_otp_screen(s, fields_after) \
                and not _success_text(s, snap) and not _pending_screen(s, snap):
            s.log("Pesan error halaman: %s" % err)
            return _outcome(s, STATUS_FAILED, "Pendaftaran ditolak: %s" % err)
        signature = "%s|%s|%s" % (s.page.url, clicked, stats["filled"])
        if signature == last_signature:
            repeats += 1
        else:
            repeats = 0
        last_signature = signature
        if repeats >= 2:
            break
        if _looks_like_otp_screen(s, fields_after):
            continue
        if _pending_screen(s, snap):
            return _verify_pending(s, "Verifikasi email dibutuhkan.")
        if _success_text(s, snap):
            return _outcome(s, STATUS_REGISTERED, "Akun berhasil dibuat.")

    # Fallback at the end of the step budget.
    s.check_stop()
    snap = s.snapshot()
    fields = s.scan_fields()
    otps = _looks_like_otp_screen(s, fields)
    if otps:
        res = _complete_otp(s)
        if res is not None:
            return res
        snap = s.snapshot()
    if s.has_captcha():
        if not s.wait_captcha_clear():
            return _outcome(s, STATUS_MANUAL_REQUIRED,
                            "CAPTCHA belum diselesaikan. Jalankan dengan browser Tampil lalu selesaikan CAPTCHA.")
        snap = s.snapshot()
    if _success_text(s, snap):
        return _outcome(s, STATUS_REGISTERED, "Akun berhasil dibuat.")
    if _pending_screen(s, snap):
        return _verify_pending(s, "Verifikasi email dibutuhkan.")
    err = _error_text(s)
    if err:
        return _outcome(s, STATUS_FAILED, "Pendaftaran gagal: %s" % err)
    stats = _autofill(s, s.scan_fields())
    if stats["phone"] and not stats["filled"]:
        return _handle_phone_wall(s)
    manual = _wait_manual_finish(s, "Formulir membutuhkan langkah tambahan")
    if manual:
        return manual
    body = _snippet(snap.get("text"), 180)
    if not body:
        return _outcome(s, STATUS_FAILED,
                        "Halaman pendaftaran tidak merespons / kosong (kemungkinan diblokir anti-bot).")
    return _outcome(s, STATUS_MANUAL_REQUIRED,
                    "Belum bisa diselesaikan otomatis. Sisa halaman: %s" % body)


def _button_text_js(s):
    try:
        return s.page.evaluate(
            """() => [...document.querySelectorAll('button,[role=button],input[type=submit],input[type=button],a[href]')]
                   .filter(e => { const r=e.getBoundingClientRect(); const st=getComputedStyle(e);
                     return r.width>1 && r.height>1 && st.display!=='none' && st.visibility!=='hidden'; })
                   .map(e => ((e.innerText||e.value||e.getAttribute('aria-label')||'')+'')).join(' | ').toLowerCase()"""
        ) or ""
    except Exception:  # noqa: BLE001
        return ""


# --------------------------------------------------------------------------- #
# platform adapters
# --------------------------------------------------------------------------- #

def _signup_generic(s):
    s.goto(s.signup_url)
    if _looks_like_search_url(s.page.url):
        return _outcome(s, STATUS_MANUAL_REQUIRED,
                        "URL pendaftaran resmi belum dipetakan untuk platform ini.")
    return _drive_flow(s)


def _signup_mastodon(s):
    s.goto(s.signup_url)
    # Step 1: server rules -> Accept
    try:
        accept = s.page.locator("button[name='accept'], input[name='accept']").first
        if accept.count() and accept.is_visible():
            accept.click(timeout=5000)
            s.log("Aturan server disetujui.")
            s.sleep(1200)
    except Exception:  # noqa: BLE001
        pass
    return _drive_flow(s)


def _signup_tiktok(s):
    s.goto(s.signup_url)
    # Entry screen: "Use phone or email" -> "Sign up with email"
    s.sleep(600)
    if not s.click_text(["Use phone or email", "Use email or phone"], exact=True):
        s.click_matching(["use phone or email", "phone or email"],
                         exclude=["google", "facebook", "apple", "line", "kakao"],
                         include_links=False)
    s.sleep(1400)
    if not s.click_text(["Sign up with email", "Sign up with e-mail"], exact=True):
        s.click_matching(["sign up with email"],
                         exclude=["phone", "google", "facebook", "apple", "line", "kakao"],
                         include_links=False)
    s.sleep(1400)
    # TikTok asks birthday before email; the generic autofill handles the
    # custom comboboxes, then "Send code" triggers the IMAP OTP flow.
    return _drive_flow(s, max_steps=10)


def _signup_instagram(s):
    # Warm up a normal session (cookies + natural referrer + cookie banner)
    # before opening the e-mail signup form; this slightly reduces automated
    # risk scoring that leads to the "Enter your mobile number" checkpoint.
    if "instagram.com" in str(s.signup_url or "").lower():
        try:
            s.goto("https://www.instagram.com/")
            s.sleep(900)
            for label in ("Allow all cookies", "Allow essential and optional cookies",
                          "Only allow essential cookies", "Accept all",
                          "Izinkan semua cookie"):
                if s.click_text([label], exact=True):
                    s.log("Cookie banner Instagram ditutup.")
                    s.sleep(700)
                    break
            try:
                s.page.mouse.wheel(0, 420)
            except Exception:  # noqa: BLE001
                pass
            s.sleep(700)
        except Exception:  # noqa: BLE001
            pass
    s.goto(s.signup_url or "https://www.instagram.com/accounts/emailsignup/")
    # Direct signup URL usually shows the e-mail form; some sessions land on
    # the login/landing page first, so try the "Create new account" entry.
    if not any(f.get("visible") for f in s.scan_fields()):
        s.click_matching(
            ["create new account", "sign up", "daftar"],
            exclude=["google", "facebook", "apple", "log in", "sign in", "masuk"],
            include_links=True)
        s.sleep(1200)
    return _drive_flow(s, max_steps=10)


def _signup_twitter(s):
    s.goto(s.signup_url)
    s.sleep(1000)
    # Entry flow sometimes shows "Create account" / "Sign up".
    s.click_matching(["create account", "sign up", "get started", "daftar"],
                     exclude=["google", "apple", "log in", "sign in"], include_links=True)
    s.sleep(1300)
    return _drive_flow(s, max_steps=10)


def _signup_github(s):
    s.goto(s.signup_url)
    return _drive_flow(s, max_steps=10)


def _signup_reddit(s):
    s.goto(s.signup_url)
    return _drive_flow(s, max_steps=10)


def _signup_pinterest(s):
    s.goto(s.signup_url)
    s.sleep(1000)
    return _drive_flow(s, max_steps=10)


def _signup_linkedin(s):
    s.goto(s.signup_url)
    return _drive_flow(s, max_steps=10)


def _signup_facebook(s):
    s.goto(s.signup_url)
    s.sleep(800)
    return _drive_flow(s, max_steps=10)


def _signup_youtube(s):
    s.goto(s.signup_url)
    return _drive_flow(s, max_steps=10)


def _http_json(url, payload, timeout=30):
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, method="POST",
        headers={"Content-Type": "application/json", "User-Agent": BROWSER_UA,
                 "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")
            try:
                return resp.status, json.loads(body or "{}")
            except ValueError:
                return resp.status, {"raw": body}
    except urllib.error.HTTPError as exc:
        body = ""
        try:
            body = exc.read().decode("utf-8", "replace")
            parsed = json.loads(body or "{}")
        except Exception:  # noqa: BLE001
            parsed = {"error": "http_%d" % exc.code, "raw": body}
        return exc.code, parsed


def _signup_bluesky(s):
    """Create a Bluesky account directly through the public AT Protocol XRPC."""
    base = str(s.options.get("_bsky_base") or "https://bsky.social").rstrip("/")
    handle_name = re.sub(r"[^a-z0-9-]", "", s.username.lower())
    handle_name = re.sub(r"-+", "-", handle_name).strip("-")[:24]
    if len(handle_name) < 3:
        handle_name = ("user%s" % str(int(time.time()))[-6:])
    handle = "%s.bsky.social" % handle_name
    s.log("Membuat akun Bluesky via API resmi: @%s" % handle)
    payload = {
        "email": s.email,
        "handle": handle,
        "password": s.password,
        "birthDate": str(s.options.get("birth_date") or DEFAULT_BIRTH_DATE),
    }
    status, data = _http_json(base + "/xrpc/com.atproto.server.createAccount", payload,
                              timeout=s.timeout_ms // 1000)
    if status >= 400 or data.get("error"):
        err = str(data.get("message") or data.get("error") or ("HTTP %s" % status))
        if "handle" in err.lower() and "taken" in err.lower():
            handle = "%s%s.bsky.social" % (handle_name[:18], str(int(time.time()))[-4:])
            payload["handle"] = handle
            status, data = _http_json(base + "/xrpc/com.atproto.server.createAccount", payload,
                                      timeout=s.timeout_ms // 1000)
    if status >= 400 or data.get("error"):
        msg = str(data.get("message") or data.get("error") or ("HTTP %s" % status))
        if re.search(r"captcha|challenge", msg, re.I):
            return _outcome(s, STATUS_MANUAL_REQUIRED,
                            "Bluesky meminta verifikasi tambahan: %s" % msg[:180])
        return _outcome(s, STATUS_FAILED, "Bluesky menolak pendaftaran: %s" % msg[:240])
    did = str(data.get("did") or "")
    final_handle = str(data.get("handle") or handle)
    s.log("Akun Bluesky dibuat: %s" % final_handle)
    extra = {
        "profile_url": "https://bsky.app/profile/%s" % final_handle,
        "handle": final_handle,
        "did": did,
    }
    verified = False
    note = ""
    if str(s.options.get("verify") or "none").lower() == "imap":
        s.log("Menunggu kode konfirmasi email Bluesky via IMAP…")
        try:
            res = wait_for_email_code(
                s.email, s.imap_cfg,
                timeout_s=int(s.options.get("otp_timeout_seconds", 120) or 120),
                poll_s=4, platform="bluesky", stop_event=s.stop_event,
                since=s.started_at - 90,
            )
        except SignupCancelled:
            raise
        except Exception as exc:  # noqa: BLE001
            s.log("IMAP error: %s" % _err_text(exc))
            res = None
        if res and res.get("code"):
            code = str(res["code"]).strip()
            cstatus, cdata = _http_json(
                base + "/xrpc/com.atproto.server.confirmEmail",
                {"email": s.email, "token": code},
                timeout=s.timeout_ms // 1000)
            if cstatus < 400:
                verified = True
                s.log("Email Bluesky terkonfirmasi via IMAP.")
            else:
                note = str(cdata.get("message") or cdata.get("error") or "kode ditolak")
                s.log("Konfirmasi email Bluesky gagal: %s" % note[:160])
        elif res and res.get("link"):
            s.log("Link konfirmasi email diterima — akun perlu konfirmasi via link.")
            note = "link konfirmasi dikirim ke email"
        else:
            s.log("Email konfirmasi Bluesky belum masuk.")
            note = "email konfirmasi belum diterima"
    if verified:
        return _outcome(s, STATUS_REGISTERED, "Akun Bluesky aktif & email terverifikasi.",
                        verified=True, extra=extra)
    if str(s.options.get("verify") or "none").lower() == "imap" and note and "belum" not in note:
        return _outcome(s, STATUS_REGISTERED,
                        "Akun Bluesky dibuat. Catatan: %s." % note,
                        verified=False, extra=extra)
    if str(s.options.get("verify") or "none").lower() != "imap":
        return _outcome(s, STATUS_VERIFICATION_PENDING,
                        "Akun Bluesky dibuat — verifikasi email dibutuhkan.",
                        verified=False, extra=extra)
    return _outcome(s, STATUS_VERIFICATION_PENDING,
                    "Akun Bluesky dibuat — menunggu konfirmasi email (%s)." % (note or "IMAP"),
                    verified=False, extra=extra)


# --------------------------------------------------------------------------- #
# batch orchestration
# --------------------------------------------------------------------------- #

ADAPTERS = {
    "bluesky": _signup_bluesky,
    "mastodon": _signup_mastodon,
    "tiktok": _signup_tiktok,
    "instagram": _signup_instagram,
    "twitter": _signup_twitter,
    "github": _signup_github,
    "reddit": _signup_reddit,
    "pinterest": _signup_pinterest,
    "linkedin": _signup_linkedin,
    "facebook": _signup_facebook,
    "youtube": _signup_youtube,
}

_STEALTH_JS = """
Object.defineProperty(navigator, 'webdriver', { get: () => undefined });
Object.defineProperty(navigator, 'languages', { get: () => ['en-US', 'en'] });
try { Object.defineProperty(navigator, 'plugins', { get: () => [1, 2, 3, 4, 5] }); } catch (e) {}
window.chrome = window.chrome || { runtime: {} };
"""


def _apply_changes(record, changes, on_update):
    record.update(changes)
    if callable(on_update):
        try:
            on_update(record, changes)
        except Exception:  # noqa: BLE001
            pass


def _process_record(browser, record, options, on_update=None, on_event=None, stop_event=None):
    platform = normalize_platform(record.get("platform"))
    username = str(record.get("username") or "")
    event_cb = on_event

    def emit(kind, message, **extra):
        if callable(event_cb):
            try:
                event_cb(kind, message, extra)
            except Exception:  # noqa: BLE001
                pass

    started = time.time()
    log_cb = options.get("_log_cb")
    if not callable(log_cb) and callable(event_cb):
        def log_cb(line, rec):
            event_cb("log", line, {"platform": normalize_platform(rec.get("platform")),
                                    "username": rec.get("username")})
    run_opts = dict(options)
    run_opts["_log_cb"] = log_cb

    if stop_event is not None and stop_event.is_set():
        return {"status": STATUS_CANCELLED, "signup_error": "Dibatalkan.", "signup_at": _now_iso()}

    base_changes = {
        "status": STATUS_RUNNING,
        "signup_error": None,
        "signup_message": None,
        "signup_started_at": _now_iso(),
        "signup_attempts": int(record.get("signup_attempts") or 0) + 1,
        "signup_logs": [],
    }
    _apply_changes(record, base_changes, on_update)
    emit("account_start", "Mendaftarkan @%s di %s…" % (username, platform_info(platform)["name"]),
         platform=platform, username=username)

    if platform in BLOCKED_REASONS:
        outcome = {
            "status": STATUS_MANUAL_REQUIRED,
            "signup_error": BLOCKED_REASONS[platform],
            "signup_message": BLOCKED_REASONS[platform],
            "verified": False,
            "signup_final_url": record.get("signup_url") or catalog_signup_url(platform),
            "signup_at": _now_iso(),
            "signup_logs": ["%s platform butuh nomor telepon / akun lain" % time.strftime("%H:%M:%S")],
        }
        _apply_changes(record, outcome, on_update)
        emit("account_done", "@%s: %s" % (username, outcome["signup_message"]),
             platform=platform, username=username, status=STATUS_MANUAL_REQUIRED)
        return outcome

    context = None
    page = None
    try:
        context = browser.new_context(
            viewport={"width": 1366, "height": 900},
            locale="en-US",
            timezone_id="Asia/Jakarta",
            user_agent=BROWSER_UA,
        )
        try:
            context.add_init_script(_STEALTH_JS)
        except Exception:  # noqa: BLE001
            pass
        page = context.new_page()
        page.set_default_timeout(min(run_opts["timeout_seconds"] * 1000, 25000))
        page.set_default_navigation_timeout(int(run_opts["timeout_seconds"] * 1000))
        try:
            page.on("dialog", lambda d: d.dismiss())
        except Exception:  # noqa: BLE001
            pass
        session = _Session(context, page, record, run_opts, stop_event=stop_event)
        adapter = ADAPTERS.get(platform) or _signup_generic
        override = run_opts.get("_adapter")
        if override:
            adapter = ADAPTERS.get(override, _signup_generic)
        try:
            outcome = adapter(session)
        except SignupCancelled:
            raise
        except Exception as exc:  # noqa: BLE001
            outcome = _outcome(session, STATUS_FAILED,
                               "Otomasi gagal: %s" % _err_text(exc))
        if not isinstance(outcome, dict):
            outcome = _outcome(session, STATUS_FAILED, "Adapter tidak mengembalikan hasil.")
        if not outcome.get("signup_logs") and session.logs:
            outcome["signup_logs"] = list(session.logs)
        if not outcome.get("signup_final_url"):
            outcome["signup_final_url"] = page.url
        if outcome.get("status") == STATUS_REGISTERED and not outcome.get("signup_at"):
            outcome["signup_at"] = _now_iso()
        if outcome.get("status") == STATUS_REGISTERED and outcome.get("verified"):
            pass
        if outcome.get("status") == STATUS_REGISTERED:
            outcome["registered_at"] = outcome.get("signup_at") or _now_iso()
        outcome["signup_elapsed"] = round(time.time() - started, 1)
        if on_update is None:
            record.update(outcome)
        else:
            # Persist logs now; on_update final update happens below.
            pass
        _apply_changes(record, outcome, on_update)
        emit("account_done",
             "@%s: %s" % (username, outcome.get("signup_error") or outcome.get("signup_message") or outcome.get("status")),
             platform=platform, username=username, status=outcome.get("status"))
        return outcome
    except SignupCancelled:
        outcome = {
            "status": STATUS_CANCELLED,
            "signup_error": "Dihentikan oleh pengguna.",
            "signup_message": "Dihentikan oleh pengguna.",
            "signup_at": _now_iso(),
            "signup_final_url": page.url if page is not None else "",
            "signup_logs": [],
        }
        _apply_changes(record, outcome, on_update)
        emit("account_done", "@%s dibatalkan." % username, platform=platform,
             username=username, status=STATUS_CANCELLED)
        return outcome
    except Exception as exc:  # noqa: BLE001
        outcome = {
            "status": STATUS_FAILED,
            "signup_error": _err_text(exc),
            "signup_message": _err_text(exc),
            "signup_at": _now_iso(),
            "signup_final_url": page.url if page is not None else "",
            "signup_logs": [],
        }
        _apply_changes(record, outcome, on_update)
        emit("account_done", "@%s gagal: %s" % (username, _err_text(exc)),
             platform=platform, username=username, status=STATUS_FAILED)
        return outcome
    finally:
        try:
            if context is not None:
                context.close()
        except Exception:  # noqa: BLE001
            pass


def is_termux():
    """True when running inside the Termux Android environment."""
    if os.environ.get("TERMUX_VERSION") or os.environ.get("TERMUX_APP_PACKAGE"):
        return True
    prefix = str(os.environ.get("PREFIX") or "")
    return "com.termux" in prefix


def _termux_prefix():
    prefix = str(os.environ.get("PREFIX") or "").strip()
    if prefix:
        return prefix
    return "/data/data/com.termux/files/usr"


def configure_browser_env():
    """Set Playwright environment defaults that make Termux's driver workable.

    Termux ships its own Node.js and Chromium (Android bionic).  Playwright's
    bundled Node.js / downloaded Chromium are glibc x86_64 builds and cannot
    execute there, so the Termux packages use system Node + system Chromium.
    Setting these only when absent keeps explicit user overrides intact.
    """
    if not is_termux():
        return {}
    changed = {}
    prefix = _termux_prefix()
    node = os.path.join(prefix, "bin", "node")
    if not os.environ.get("PLAYWRIGHT_NODEJS_PATH") and os.path.isfile(node) \
            and os.access(node, os.X_OK):
        os.environ["PLAYWRIGHT_NODEJS_PATH"] = node
        changed["PLAYWRIGHT_NODEJS_PATH"] = node
    if not os.environ.get("PLAYWRIGHT_BROWSERS_PATH"):
        # Stop Playwright from checking/using Linux desktop browser caches;
        # we always pass the Termux Chromium executable explicitly.
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = "0"
        changed["PLAYWRIGHT_BROWSERS_PATH"] = "0"
    return changed


def _browser_env_override():
    """Return an explicit browser path/name from env, or ``None``."""
    for key in ("PRSOCIAL_BROWSER", "PRSOCIAL_CHROMIUM"):
        raw = str(os.environ.get(key) or "").strip()
        if not raw:
            continue
        if os.path.sep in raw or raw.startswith("~"):
            path = os.path.expanduser(raw)
            if os.path.isfile(path) and os.access(path, os.X_OK):
                return (os.path.basename(path), path)
            continue
        found = shutil.which(raw)
        if found:
            return (os.path.basename(found), found)
    return None


def browser_candidates():
    """Return candidate ``(label, executable_path)`` pairs for Chromium browsers.

    On Termux the system Chromium package is tried first (Playwright's glibc
    builds cannot run on Android bionic).  Elsewhere an explicit
    ``PRSOCIAL_BROWSER``/``PRSOCIAL_CHROMIUM`` override wins, then installed
    system browsers (Brave first, then Chromium/Chrome/Edge) are preferred
    over the bundled Playwright Chromium, with Playwright kept as fallback.
    """
    out = []
    seen = set()

    def add(label, exe):
        if exe:
            rp = os.path.realpath(exe)
            if rp in seen:
                return
            seen.add(rp)
        out.append((label, exe))

    override = _browser_env_override()
    if override:
        add(*override)
    if is_termux():
        prefix = _termux_prefix()
        for name in ("chromium-browser", "chromium"):
            p = os.path.join(prefix, "bin", name)
            if os.path.isfile(p) and os.access(p, os.X_OK):
                add(name, p)
        add("Playwright Chromium", None)
        return out
    names = ["brave-browser", "brave", "chromium", "chromium-browser",
             "google-chrome", "google-chrome-stable", "microsoft-edge",
             "microsoft-edge-stable"]
    paths = [
        "/usr/bin/brave-browser", "/usr/bin/brave", "/opt/brave.com/brave/brave-browser",
        "/usr/bin/chromium", "/usr/bin/chromium-browser", "/snap/bin/chromium",
        "/usr/bin/google-chrome", "/usr/bin/google-chrome-stable",
        "/opt/google/chrome/chrome",
        "/usr/bin/microsoft-edge", "/usr/bin/microsoft-edge-stable",
    ]
    for name in names:
        p = shutil.which(name)
        if p:
            add(os.path.basename(p), p)
    for p in paths:
        if os.path.isfile(p) and os.access(p, os.X_OK):
            add(os.path.basename(p), p)
    add("Playwright Chromium", None)
    return out


def has_display():
    """True when an X11/Wayland display is available for a visible browser."""
    return bool(str(os.environ.get("DISPLAY") or "").strip()
                or str(os.environ.get("WAYLAND_DISPLAY") or "").strip())


def browser_runtime_info():
    """Small, non-sensitive summary of browser automation readiness."""
    termux = is_termux()
    info = {
        "termux": termux,
        "playwright": playwright_available(),
        "chromium": "",
        "node": "",
        "display": has_display(),
    }
    for _label, exe in browser_candidates():
        if exe and os.path.isfile(exe) and os.access(exe, os.X_OK):
            info["chromium"] = exe
            break
    if termux:
        node = os.path.join(_termux_prefix(), "bin", "node")
        if os.path.isfile(node):
            info["node"] = node
    return info


def termux_browser_install_command():
    return ("pkg update -y && pkg install -y x11-repo && pkg update -y && "
            "pkg install -y chromium nodejs python-playwright")


def termux_browser_hint():
    return ("Di Termux jalankan: %s, lalu restart server. Untuk jendela browser "
            "tampil (Perbarui Cookie/login IG), pakai Termux:X11/VNC atau pilih "
            "Import Cookie IG." % termux_browser_install_command())


def _launch_browser(playwright, headless, log=None):
    args = [
        "--no-sandbox", "--disable-dev-shm-usage",
        "--disable-blink-features=AutomationControlled",
        "--no-first-run", "--no-default-browser-check",
        "--disable-extensions", "--disable-features=Translate,MediaRouter",
        "--disable-gpu",
    ]
    tried = []
    errors = []
    candidates = browser_candidates()
    system_found = any(exe for _label, exe in candidates if exe)
    for label, exe in candidates:
        tried.append(label)
        try:
            kwargs = {"headless": headless, "args": args}
            if exe:
                kwargs["executable_path"] = exe
            else:
                try:
                    browser = playwright.chromium.launch(channel="chromium", **kwargs)
                except Exception:  # noqa: BLE001
                    browser = playwright.chromium.launch(**kwargs)
                if callable(log):
                    log("Browser otomasi: %s (bawaan Playwright)." % label)
                return browser
            browser = playwright.chromium.launch(**kwargs)
            if callable(log):
                log("Browser otomasi: %s (%s)." % (label, exe))
            return browser
        except Exception as exc:  # noqa: BLE001
            errors.append("%s: %s" % (label, _err_text(exc, 180)))
            continue
    if is_termux():
        if not headless and not has_display():
            msg = ("Jendela browser tampil tidak bisa dibuka di Termux karena tidak ada "
                   "layar X (DISPLAY/WAYLAND_DISPLAY). Gunakan Import Cookie IG, atau "
                   "jalankan lewat Termux:X11/VNC. Jika Chromium belum terpasang: %s"
                   % termux_browser_install_command())
        elif not system_found:
            msg = ("Chromium Termux belum terpasang. Jalankan: %s, lalu restart server."
                   % termux_browser_install_command())
        else:
            detail = (" Detail: " + errors[0]) if errors else ""
            msg = ("Chromium Termux ditemukan tetapi gagal dijalankan (dicoba: %s). "
                   "Coba pasang ulang: %s.%s"
                   % (", ".join(tried), termux_browser_install_command(), detail))
        if not headless and has_display():
            msg += (" Pastikan layar X aktif (Termux:X11/VNC) lalu coba lagi.")
        raise RuntimeError(msg)
    raise RuntimeError(
        "Tidak ada browser Chromium yang bisa dijalankan (dicoba: %s). "
        "Jalankan 'playwright install chromium' atau pasang Brave/Chromium/Chrome."
        % ", ".join(tried))


# Configure Termux Playwright defaults before any sync_playwright().start() call
# in importing modules; explicit environment values always win.
configure_browser_env()


def run_batch(records, options=None, on_update=None, on_event=None, stop_event=None):
    """Run automated signup for ``records`` (list of credential dicts).

    Updates each record in place and calls ``on_update(record, changes)`` after
    every state change.  ``on_event(kind, message, extra)`` receives batch/log
    events.  Never raises for per-account failures; only severe setup errors
    are reported through failed records and the returned summary.
    """
    opts = dict(DEFAULT_OPTIONS)
    opts.update(options or {})
    opts["headed"] = bool(opts.get("headed", True))
    records = [r for r in (records or []) if isinstance(r, dict)]
    summary = {"total": len(records), "registered": 0, "failed": 0,
               "manual_required": 0, "verification_pending": 0,
               "cancelled": 0, "error": None}

    def emit(kind, message, **extra):
        if callable(on_event):
            try:
                on_event(kind, message, extra)
            except Exception:  # noqa: BLE001
                pass

    if not records:
        return summary

    try:
        from playwright.sync_api import sync_playwright  # lazy import
    except Exception as exc:  # noqa: BLE001
        hint = (termux_browser_hint() if is_termux()
                else "pip install playwright && playwright install chromium")
        msg = "Playwright belum terpasang: %s (%s)" % (hint, _err_text(exc, 100))
        for rec in records:
            _apply_changes(rec, {
                "status": STATUS_FAILED, "signup_error": msg, "signup_message": msg,
                "signup_at": _now_iso(), "signup_logs": [time.strftime("%H:%M:%S") + " " + msg],
            }, on_update)
        summary["failed"] = len(records)
        summary["error"] = msg
        emit("done", msg, summary=summary)
        return summary

    if not callable(opts.get("_log_cb")):
        def batch_log(line, rec):
            emit("log", line,
                 platform=normalize_platform(rec.get("platform")),
                 username=rec.get("username"))
        opts["_log_cb"] = batch_log

    try:
        with sync_playwright() as p:
            browser = _launch_browser(
                p, headless=not opts["headed"],
                log=lambda msg: emit("log", msg))
            try:
                for idx, rec in enumerate(records):
                    if stop_event is not None and stop_event.is_set():
                        # Leave remaining queued records as generated again.
                        for rest in records[idx:]:
                            if rest.get("status") in (STATUS_QUEUED, STATUS_RUNNING):
                                _apply_changes(rest, {
                                    "status": STATUS_GENERATED,
                                    "signup_error": "Dibatalkan sebelum dijalankan.",
                                    "signup_message": "Dibatalkan sebelum dijalankan.",
                                }, on_update)
                            summary["cancelled"] += 1
                        emit("cancelled", "Auto daftar dihentikan.", summary=summary)
                        break
                    res = _process_record(browser, rec, opts, on_update=on_update,
                                          on_event=on_event, stop_event=stop_event)
                    status = res.get("status")
                    if status == STATUS_REGISTERED:
                        summary["registered"] += 1
                    elif status == STATUS_VERIFICATION_PENDING:
                        summary["verification_pending"] += 1
                    elif status == STATUS_MANUAL_REQUIRED:
                        summary["manual_required"] += 1
                    elif status == STATUS_CANCELLED:
                        summary["cancelled"] += 1
                    else:
                        summary["failed"] += 1
                    emit("progress", "%d/%d selesai" % (idx + 1, len(records)),
                         summary=summary, index=idx + 1, total=len(records))
                    if idx < len(records) - 1:
                        delay = float(opts.get("delay_seconds", 2) or 0)
                        end = time.time() + max(0.0, delay)
                        while time.time() < end:
                            if stop_event is not None and stop_event.is_set():
                                break
                            time.sleep(0.1)
            finally:
                try:
                    browser.close()
                except Exception:  # noqa: BLE001
                    pass
    except Exception as exc:  # noqa: BLE001
        # Browser could not start or crashed mid-batch.
        msg = "Browser otomasi gagal: %s" % _err_text(exc, 220)
        summary["error"] = msg
        for rec in records:
            if rec.get("status") in (STATUS_QUEUED, STATUS_RUNNING):
                _apply_changes(rec, {
                    "status": STATUS_FAILED, "signup_error": msg, "signup_message": msg,
                    "signup_at": _now_iso(),
                }, on_update)
                summary["failed"] += 1
        emit("done", msg, summary=summary)

    if not summary.get("error"):
        emit("done", "Auto daftar selesai: %d terdaftar, %d perlu verifikasi, %d perlu tindakan, %d gagal."
             % (summary["registered"], summary["verification_pending"],
                summary["manual_required"], summary["failed"]), summary=summary)
    return summary


def adapter_info(platform):
    slug = normalize_platform(platform)
    if slug in BLOCKED_REASONS:
        return {"mode": "phone", "auto": False, "note": BLOCKED_REASONS[slug]}
    fn = ADAPTERS.get(slug)
    if fn is None:
        return {"mode": "generic", "auto": True, "note": ADAPTER_INFO["generic"]["note"]}
    if slug in ADAPTER_INFO:
        return {"mode": slug, "auto": True, "note": ADAPTER_INFO[slug]["note"]}
    return {"mode": "generic", "auto": True, "note": ADAPTER_INFO["generic"]["note"]}


def playwright_available():
    try:
        import playwright.sync_api  # noqa: F401
        return True
    except Exception:  # noqa: BLE001
        return False


# backwards-compatible alias (earlier draft name)
playright_available = playwright_available
