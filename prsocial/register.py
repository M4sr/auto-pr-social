"""Automatic registration of PR.SOCIAL accounts.

Site facts (read from pr.social's own JS, Dec 2026, build 021cdd9577a6):
  * sign-up page:  https://pr.social/register  (SPA route "register")
  * register API:  POST https://pr.social/api/auth/register
                   body {"email","password","username","cfToken","fingerprint","ref"?}
  * captcha:       Cloudflare Turnstile (interaction-only), sitekey
                   0x4AAAAAAComvejBuoADKL4m — the page calls it "I am not a robot"
  * form fields:   data-f="name" | "email" | "pass" | "ref" (no ids),
                   submit button.btn-p[data-go="si-up"]; older builds used
                   #registerForm / #regUsername / #regBtn (kept as fallback)
  * username:      3–30 chars, [a-zA-Z0-9_]+, unique site-wide
  * password:      min 6 chars
  * ref:           optional referral code — referred accounts pay you 10%

Captcha strategies (registration.captcha):
  browser — Playwright/Chromium fills the real form; Turnstile and the
            device fingerprint are handled by the page itself. Most robust.
            If the page asks for interaction, use --headed and solve the
            widget in the visible window — the form submits itself after.
            (pip install playwright && playwright install chromium)
  api     — direct POST to /api/auth/register with a cfToken you supply
            (--cf-token / registration.cf_token), fingerprint optional.
  manual  — generate credentials, print them, you sign up in your own
            browser; the script records what you confirm.

Email modes (registration.email_mode):
  alias  — plus-addressing on one mailbox:  you+prs001@gmail.com
  real   — use the mailbox itself, no tag:   you@gmail.com (1 akun)
  domain — catch-all domain:                prs001@yourdomain.com
  list   — one email per line from registration.email_list_file

Email verification (registration.verify):
  none | imap — poll IMAP for the verification mail, extract the link and
                visit it, so accounts are withdrawal-ready out of the box.
"""

import json
import logging
import os
import re
import secrets
import string
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

log = logging.getLogger("prsocial.register")

USER_AGENT = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

# From the pr.social register page (register.js), Dec 2026:
TURNSTILE_SITEKEY = "0x4AAAAAAComvejBuoADKL4m"

VERIFY_LINK_RE = re.compile(
    r"https?://pr\.social/[^\s\"'<>]*(?:verify|confirm|token|activat)[^\s\"'<>]*",
    re.IGNORECASE)


# ---------------------------------------------------------------------- #
# credential generation
# ---------------------------------------------------------------------- #

def random_password(length=16):
    """Strong random password (site minimum is 6 chars)."""
    alphabet = string.ascii_letters + string.digits + "!?@#$%*_-"
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(length))
        if (any(c.islower() for c in pw) and any(c.isupper() for c in pw)
                and any(c.isdigit() for c in pw)):
            return pw


def generate_username(prefix="user", index=0, used=None):
    """Site rule: 3–30 chars, [a-zA-Z0-9_]+, unique site-wide → random tail."""
    used = used if used is not None else set()
    prefix = re.sub(r"[^A-Za-z0-9_]", "", prefix or "user")[:20] or "user"
    tail_chars = string.ascii_lowercase + string.digits
    while True:
        name = "%s%03d%s" % (prefix, index % 1000,
                             "".join(secrets.choice(tail_chars) for _ in range(4)))
        if name not in used and 3 <= len(name) <= 30:
            used.add(name)
            return name


def normalize_email_mode(mode):
    """Accept friendly aliases and return alias|real|domain|list."""
    value = str(mode or "alias").strip().lower()
    if value in ("plus", "plus_addressing", "plus-addressing", "plus_address",
                 "plus-address", "alias", "plus addressing"):
        return "alias"
    if value in ("real", "asli", "original", "base", "email_asli", "email-asli",
                 "email asli"):
        return "real"
    if value in ("domain", "catchall", "catch-all", "catch_all"):
        return "domain"
    if value in ("list", "file", "daftar"):
        return "list"
    return value


def sanitize_plus_tag(tag):
    """Gmail plus tag: letters/digits/dots/dashes, default 'prs'."""
    clean = re.sub(r"[^A-Za-z0-9._-]", "", str(tag or "")).strip("._-")
    return clean[:24] or "prs"


def email_for(mode, index, base="", domain="", list_file="emails.txt", plus_tag="prs"):
    """Build the email address for registration #index according to mode."""
    mode = normalize_email_mode(mode)
    if mode == "domain":
        domain = (domain or "").strip().lstrip("@").lower()
        if not domain:
            raise ValueError("email_mode=domain needs registration.email_domain "
                             "(a catch-all domain)")
        return "prs%04d@%s" % (int(index), domain)
    if mode == "list":
        path = list_file or "emails.txt"
        if not os.path.exists(path):
            raise ValueError("email_mode=list needs a file of emails: %s" % path)
        with open(path, encoding="utf-8") as fh:
            emails = [ln.strip() for ln in fh
                      if ln.strip() and not ln.strip().startswith("#")]
        if not emails:
            raise ValueError("no emails found in %s" % path)
        return emails[index % len(emails)]
    base = (base or "").strip()
    if "@" not in base:
        raise ValueError("email_mode=%s needs registration.email_base = "
                         "a full email (e.g. you@gmail.com)" % mode)
    if mode == "real":
        return base
    # default "alias": plus-addressing on one mailbox
    local, domain = base.split("@", 1)
    tag = sanitize_plus_tag(plus_tag)
    return "%s+%s%03d@%s" % (local, tag, int(index) + 1, domain)


# ---------------------------------------------------------------------- #
# registration backends
# ---------------------------------------------------------------------- #

class PrSocialRegistrar:
    def __init__(self, site_url="https://pr.social", timeout=30):
        self.site_url = site_url.rstrip("/")
        self.timeout = timeout

    def build_payload(self, email, password, username, ref=None,
                      cf_token=None, fingerprint=None):
        body = {"email": email, "password": password, "username": username,
                "cfToken": cf_token or ""}
        if fingerprint:
            body["fingerprint"] = fingerprint
        if ref:
            body["ref"] = ref
        return body

    def register_via_api(self, email, password, username, ref=None,
                         cf_token="", fingerprint=""):
        """POST /api/auth/register directly. Returns {"ok", "error"?, "user"?}."""
        payload = self.build_payload(email, password, username, ref=ref,
                                     cf_token=cf_token, fingerprint=fingerprint)
        req = urllib.request.Request(
            self.site_url + "/api/auth/register",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json", "User-Agent": USER_AGENT},
            method="POST")
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                data = json.loads(resp.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as exc:
            try:
                data = json.loads(exc.read().decode("utf-8") or "{}")
            except (json.JSONDecodeError, OSError):
                data = {"error": "http_%d" % exc.code}
        except (urllib.error.URLError, OSError, json.JSONDecodeError) as exc:
            return {"ok": False, "error": "transport: %s" % exc}
        if data.get("error"):
            return {"ok": False, "error": str(data["error"]), "raw": data}
        return {"ok": True, "user": data.get("user"), "raw": data}

    @staticmethod
    def _read_form_error(page):
        """Visible error text on the signup page (new SPA build or legacy)."""
        for sel in ('.si-note[role="alert"]', ".signin .fld.err small"):
            for el in page.query_selector_all(sel):
                text = (el.inner_text() or "").strip()
                if text:
                    return " ".join(text.split())[:300]
        for sel in ("#regError.visible", "#regError"):
            el = page.query_selector(sel)
            if el is not None:
                text = (el.inner_text() or "").strip()
                if text:
                    return " ".join(text.split())[:300]
        return None

    @staticmethod
    def _nudge_turnstile(page):
        """Best-effort click of the Turnstile checkbox inside its iframe.

        The challenge iframe is cross-origin and often renders its checkbox in
        a closed shadow root, so DOM selectors find nothing; fall back to
        clicking the checkbox offset inside the iframe's bounding box.
        """
        try:
            for frame in page.frames:
                if "challenges.cloudflare.com" not in (frame.url or ""):
                    continue
                for sel in ('input[type="checkbox"]', ".ctp-checkbox-label", "label"):
                    try:
                        el = frame.query_selector(sel)
                        if el is not None:
                            el.click(timeout=1000)
                            return True
                    except Exception:  # noqa: BLE001 — optional nudge only
                        continue
                try:
                    box = frame.frame_element().bounding_box()
                    if box and box.get("width", 0) > 100 and box.get("height", 0) > 30:
                        page.mouse.click(box["x"] + 18, box["y"] + 31)
                        return True
                except Exception:  # noqa: BLE001 — iframe may be detaching
                    continue
        except Exception:  # noqa: BLE001
            pass
        return False

    def _fill_signup_form(self, page, username, email, password, ref, timeout_s):
        """Fill the form and return the submit-button selector.

        New SPA build (data-build 021cdd9577a6, Dec 2026): the register page
        renders fields with data-f attributes (no ids) inside .signin:
            input[data-f="name"|"email"|"pass"|"ref"], button.btn-p[data-go="si-up"]
        Older builds used #registerForm / #regUsername / ... / #regBtn — kept
        as fallback.
        """
        page.wait_for_selector('input[data-f="name"], #regUsername',
                               state="visible", timeout=timeout_s * 1000)
        if page.query_selector('input[data-f="name"]'):
            page.fill('input[data-f="name"]', username)
            page.fill('input[data-f="email"]', email)
            page.fill('input[data-f="pass"]', password)
            if ref:
                if not page.query_selector('input[data-f="ref"]'):
                    opener = page.query_selector("button.si-ref")
                    if opener is not None:
                        opener.click()
                        page.wait_for_selector('input[data-f="ref"]', timeout=5000)
                ref_input = page.query_selector('input[data-f="ref"]')
                if ref_input is not None:
                    page.fill('input[data-f="ref"]', ref)
            return 'button.btn-p[data-go="si-up"]'
        # legacy form
        page.fill("#regUsername", username)
        page.fill("#regEmail", email)
        page.fill("#regPassword", password)
        page.fill("#regPassword2", password)
        if ref:
            page.fill("#regRef", ref)
        return "#regBtn"

    def register_via_browser(self, email, password, username, ref=None,
                             headless=True, timeout_s=120, page_setup=None):
        """Fill the real sign-up form with Playwright. Returns {"ok","error"?,"user"?}.

        The page itself builds the device fingerprint and runs Cloudflare
        Turnstile. When Turnstile asks for interaction ("I am not a robot"),
        the button is clicked to reveal the widget; in --headed mode you can
        solve it in the visible browser — the form submits itself afterwards.
        """
        from playwright.sync_api import sync_playwright  # lazy import
        from .platform_signup import _launch_browser

        result = {"ok": False, "error": None, "user": None}
        captured = {}

        def on_response(resp):
            if "/api/auth/register" in resp.url and resp.request.method == "POST":
                try:
                    data = resp.json()
                except Exception:  # noqa: BLE001
                    try:
                        data = {"raw": resp.text()}
                    except Exception:  # noqa: BLE001
                        data = {}
                captured["status"] = resp.status
                captured["json"] = data

        with sync_playwright() as p:
            browser = _launch_browser(p, headless)
            try:
                context = browser.new_context(viewport={"width": 1366, "height": 900},
                                              locale="en-US")
                page = context.new_page()
                page.on("response", on_response)
                if page_setup is not None:
                    page_setup(page)  # test/custom hook (e.g. page.route mocks)
                page.goto(self.site_url + "/register",
                          wait_until="domcontentloaded", timeout=timeout_s * 1000)
                submit_sel = self._fill_signup_form(
                    page, username, email, password, ref, timeout_s)
                page.wait_for_timeout(1500)
                page.click(submit_sel)

                deadline = time.time() + timeout_s
                robot_clicked = False
                nudge_at = 0.0
                retries = 0
                while time.time() < deadline and not captured:
                    page.wait_for_timeout(300)
                    if captured:
                        break
                    if page.query_selector("button.btn-p.busy") is not None:
                        continue  # request to /api/auth/register in flight
                    if page.query_selector("#si-ts:not([hidden])") is not None:
                        # Turnstile widget overlay is open — solve it in the
                        # visible browser (--headed) or try the checkbox
                        if time.time() >= nudge_at:
                            nudge_at = time.time() + 1.5
                            self._nudge_turnstile(page)
                        continue
                    ask = page.query_selector(".si-robot.ask")
                    if ask is not None:
                        # inline "I am not a robot" button — reveal the widget
                        if not robot_clicked:
                            try:
                                ask.click(timeout=2000)
                            except Exception:  # noqa: BLE001
                                pass
                            robot_clicked = True
                        continue
                    robot = page.query_selector(".si-robot")
                    if robot is not None:
                        retry = robot.query_selector(".si-robot-acts button[data-go]")
                        if retry is not None:
                            if retries >= 3:
                                captured.setdefault(
                                    "ui_error",
                                    " ".join((robot.inner_text() or "").split())[:200]
                                    or "captcha failed")
                                break
                            retries += 1
                            try:
                                retry.click(timeout=2000)
                            except Exception:  # noqa: BLE001
                                pass
                            robot_clicked = False
                            nudge_at = 0.0
                            page.wait_for_timeout(1200)
                        continue  # waiting / passed / retrying — keep polling
                    # nothing in flight, no robot box: error note, success view,
                    # or a click that didn't register — handle each case
                    btn = page.query_selector(submit_sel)
                    if btn is not None:
                        note = self._read_form_error(page)
                        if note:
                            captured.setdefault("ui_error", note)
                            break
                        if retries < 2:
                            retries += 1
                            try:
                                btn.click(timeout=2000)
                            except Exception:  # noqa: BLE001
                                pass
                            page.wait_for_timeout(1500)
                        else:
                            break
                    elif page.query_selector('.si-box[data-view="sent"]') is not None:
                        break  # success view without a captured body

                if captured.get("json") is not None:
                    data = captured.get("json") or {}
                    status = int(captured.get("status") or 0)
                    if 200 <= status < 300 and not data.get("error"):
                        result["ok"] = True
                        result["user"] = data.get("user")
                    else:
                        result["error"] = str(
                            data.get("error") or data.get("code")
                            or data.get("raw") or "http_%d" % status)
                elif captured.get("ui_error"):
                    result["error"] = captured["ui_error"]
                else:
                    result["error"] = (
                        "timeout — no response from /api/auth/register"
                        + ("" if headless else " (finish the captcha in the browser window)"))
            finally:
                browser.close()
        return result


# ---------------------------------------------------------------------- #
# email verification (optional)
# ---------------------------------------------------------------------- #

def _extract_verify_link(msg):
    for part in msg.walk():
        if part.get_content_type() not in ("text/plain", "text/html"):
            continue
        payload = part.get_payload(decode=True)
        if not payload:
            continue
        body = payload.decode(part.get_content_charset() or "utf-8", "replace")
        match = VERIFY_LINK_RE.search(body)
        if match:
            return match.group(0).rstrip(").,;>'\"")
    return None


def visit(url, timeout=20):
    """GET a verification URL; True when the server accepted it."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return 200 <= resp.status < 400
    except (urllib.error.URLError, OSError) as exc:
        log.debug("verify visit failed: %s", exc)
        return False


def verify_email_imap(address, imap_cfg, timeout_s=180, poll_s=6):
    """Poll IMAP for the verification mail to `address`; return the link or None."""
    import imaplib
    from email import message_from_bytes

    host = (imap_cfg.get("host") or "").strip()
    user = (imap_cfg.get("user") or "").strip() or address
    password = imap_cfg.get("password") or ""
    port = int(imap_cfg.get("port") or 993)
    if not host or not password:
        raise ValueError("IMAP not configured: set registration.imap.host/password")

    tag = address.split("@", 1)[0].lower()
    deadline = time.time() + timeout_s
    last_error = None
    while time.time() < deadline:
        try:
            mail = imaplib.IMAP4_SSL(host, port)
            mail.login(user, password)
            mail.select("INBOX", readonly=True)
            status, data = mail.search(None, "UNSEEN")
            ids = data[0].split() if status == "OK" and data and data[0] else []
            for num in reversed(ids[-15:]):
                status, fetched = mail.fetch(num, "(RFC822)")
                if status != "OK" or not fetched or not isinstance(fetched[0], tuple):
                    continue
                raw = fetched[0][1] if len(fetched[0]) > 1 else b""
                if not raw:
                    continue
                msg = message_from_bytes(raw)
                to_header = (msg.get("To") or "").lower()
                if tag not in to_header:
                    continue
                link = _extract_verify_link(msg)
                if link:
                    mail.logout()
                    return link
            mail.logout()
        except Exception as exc:  # noqa: BLE001 — keep polling through IMAP hiccups
            last_error = exc
            log.debug("imap poll error: %s", exc)
        time.sleep(poll_s)
    if last_error:
        log.warning("imap verification timed out (last error: %s)", last_error)
    return None


# ---------------------------------------------------------------------- #
# batch orchestration
# ---------------------------------------------------------------------- #

def _load_existing(path):
    if path and os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
            if isinstance(data, list):
                return data
        except (json.JSONDecodeError, OSError):
            pass
    return []


def _save_records(path, records):
    if not path:
        return
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(records, fh, indent=2)
        os.replace(tmp, path)
        try:
            os.chmod(path, 0o600)  # passwords inside — keep it private
        except OSError:
            pass
    except OSError as exc:
        log.error("could not save %s: %s", path, exc)


def run_registration(cfg, dry_run=False):
    """Register `registration.count` PR.SOCIAL accounts per config.

    Returns the list of NEW records (existing ones from the output file are
    kept and used for username de-duplication).
    """
    reg = cfg.section("registration")
    count = int(reg.get("count", 5) or 5)
    if count < 1:
        raise ValueError("registration.count must be >= 1")
    captcha = str(reg.get("captcha", "browser")).lower()
    verify = str(reg.get("verify", "none")).lower()
    ref = (reg.get("referral_code") or "").strip()
    email_mode = normalize_email_mode(reg.get("email_mode", "alias"))
    site = (reg.get("site_url") or "https://pr.social").rstrip("/")
    out_path = reg.get("output", "registered_accounts.json")

    # --- upfront validation (fail before registering anything) ---
    if email_mode not in ("alias", "real", "domain", "list"):
        raise ValueError("registration.email_mode must be alias|real|domain|list "
                         "(got '%s')" % email_mode)
    if captcha not in ("browser", "api", "manual"):
        raise ValueError("registration.captcha must be browser|api|manual (got '%s')" % captcha)
    if email_mode in ("alias", "real"):
        base_email = str(reg.get("email_base") or "").strip()
        if "@" not in base_email:
            raise ValueError("email_mode=%s needs registration.email_base = "
                             "a full email (e.g. you@gmail.com)" % email_mode)
        if email_mode == "real":
            existing_count = len(_load_existing(out_path))
            if existing_count + count > 1:
                raise ValueError("email_mode=real hanya untuk 1 akun — pakai "
                                 "email_mode=alias (plus addressing) untuk banyak akun")
    if email_mode == "list":
        list_path = reg.get("email_list_file", "emails.txt")
        try:
            with open(list_path, encoding="utf-8") as fh:
                listed = [ln.strip() for ln in fh
                          if ln.strip() and not ln.strip().startswith("#")]
        except OSError:
            listed = []
        start_n = len(_load_existing(out_path))
        if len(listed) < start_n + count:
            raise ValueError("email_mode=list needs %d email(s) in %s (have %d) — "
                             "add more lines or use alias/domain mode"
                             % (start_n + count, list_path, len(listed)))
    if captcha == "api" and not (reg.get("cf_token") or "").strip():
        if dry_run:
            log.warning("captcha=api needs a Turnstile cfToken — set registration.cf_token "
                        "or pass --cf-token before a real run")
        else:
            raise ValueError("captcha=api needs a Turnstile cfToken: "
                             "set registration.cf_token or pass --cf-token")
    if captcha == "browser":
        try:
            import playwright.sync_api  # noqa: F401
        except ImportError:
            if dry_run:
                log.warning("captcha=browser needs Playwright (pip install playwright && "
                            "playwright install chromium) — required for a real run")
            else:
                raise RuntimeError("captcha=browser needs Playwright — install with: "
                                   "pip install playwright && playwright install chromium")
    if verify == "imap":
        imap_cfg = reg.get("imap") or {}
        if not (imap_cfg.get("host") or "").strip() or not imap_cfg.get("password"):
            log.warning("verify=imap but registration.imap.host/password not set — "
                        "accounts will be registered unverified")

    registrar = PrSocialRegistrar(site)
    records = _load_existing(out_path)
    used_names = {r.get("username") for r in records if r.get("username")}
    used_emails = {str(r.get("email") or "").lower() for r in records if r.get("email")}
    start = len(records)
    new_records = []

    log.info("registering %d account(s) — captcha=%s email=%s ref=%s%s",
             count, captcha, email_mode, ref or "-", " (dry-run)" if dry_run else "")

    for i in range(count):
        index = start + i
        username = generate_username(reg.get("username_prefix", "user"), index, used_names)
        password = random_password(int(reg.get("password_length", 16) or 16))
        try:
            if email_mode == "alias":
                email_index = 0
                email = ""
                for _try in range(5000):
                    cand = email_for("alias", email_index,
                                     base=reg.get("email_base", ""),
                                     plus_tag=reg.get("email_plus_prefix", "prs"))
                    if cand.lower() not in used_emails:
                        email = cand
                        break
                    email_index += 1
                if not email:
                    raise ValueError("tidak ada nomor plus addressing yang tersisa")
            else:
                email = email_for(email_mode, index,
                                  base=reg.get("email_base", ""),
                                  domain=reg.get("email_domain", ""),
                                  list_file=reg.get("email_list_file", "emails.txt"),
                                  plus_tag=reg.get("email_plus_prefix", "prs"))
        except ValueError as exc:
            raise ValueError("%s (account #%d)" % (exc, index + 1))
        used_emails.add(email.lower())

        record = {
            "username": username, "email": email, "password": password,
            "ref": ref or None, "captcha": captcha,
            "status": "planned" if dry_run else "registered",
            "verified": False,
            "registered_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "source": "auto-pr-social",
        }

        if not dry_run:
            if captcha == "api":
                result = registrar.register_via_api(
                    email, password, username, ref=ref or None,
                    cf_token=reg.get("cf_token", ""), fingerprint=reg.get("fingerprint", ""))
            elif captcha == "browser":
                result = registrar.register_via_browser(
                    email, password, username, ref=ref or None,
                    headless=bool(reg.get("browser_headless", True)),
                    timeout_s=int(reg.get("browser_timeout_seconds", 120) or 120))
            else:  # manual
                print("\n--- account #%d ---" % (index + 1))
                print("username : %s" % username)
                print("email    : %s" % email)
                print("password : %s" % password)
                print("ref      : %s" % (ref or "-"))
                print("open %s/register and sign up with these (finish the captcha)." % site)
                try:
                    answer = input("Done? [Y/n/s skip] ").strip().lower()
                    eof = False
                except EOFError:
                    answer, eof = "", True
                if eof:
                    # non-interactive run — nobody confirmed the signup
                    record["status"] = "planned"
                    log.info("stdin closed — leaving account #%d as planned", index + 1)
                    new_records.append(record)
                    _save_records(out_path, records + new_records)
                    continue
                if answer in ("n", "no", "s", "skip"):
                    record["status"] = "skipped"
                    new_records.append(record)
                    _save_records(out_path, records + new_records)
                    continue

            if captcha in ("api", "browser") and not result.get("ok"):
                log.error("register '%s' failed: %s", username, result.get("error"))
                record["status"] = "failed"
                record["error"] = result.get("error")
                new_records.append(record)
                _save_records(out_path, records + new_records)
                continue

            if verify == "imap":
                try:
                    link = verify_email_imap(email, reg.get("imap") or {},
                                             timeout_s=int(reg.get("imap_timeout", 180)))
                    if link and visit(link):
                        record["verified"] = True
                        log.info("'%s' email verified via IMAP", username)
                    else:
                        log.warning("'%s' not verified — no verification mail seen", username)
                except ValueError as exc:
                    log.error("IMAP verify skipped: %s", exc)
                except Exception as exc:  # noqa: BLE001
                    log.warning("IMAP verify error for '%s': %s", username, exc)

            if (reg.get("claim_api_key", True)
                    and record.get("status") == "registered"):
                if not record.get("verified") and not reg.get("claim_unverified", True):
                    record["api_key_status"] = "pending_verification"
                    log.warning("'%s' not verified — API key claim skipped "
                                "(use --verify imap, or verify then run: prsocial claim-key --username %s)",
                                username, username)
                else:
                    if not record.get("verified"):
                        log.info("'%s' not verified yet — trying API-key claim anyway", username)
                    try:
                        from .keyflow import claim_for_record
                        claim_res = claim_for_record(
                            record, reg,
                            config_path=getattr(cfg, "path", None) or "config.json")
                        if claim_res.get("ok"):
                            log.info("'%s' API key saved to config.json", username)
                        else:
                            log.warning("'%s' API key claim: %s — %s",
                                        username, claim_res.get("status"),
                                        claim_res.get("error"))
                    except Exception as exc:  # noqa: BLE001
                        record["api_key_status"] = "error"
                        record["api_key_error"] = str(exc)[:300]
                        log.warning("'%s' API key claim failed: %s", username, exc)

        new_records.append(record)
        _save_records(out_path, records + new_records)  # crash-safe after each account
        if i < count - 1:
            time.sleep(float(reg.get("delay_seconds", 5) or 0))

    return new_records
