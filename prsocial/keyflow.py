"""Automatic API-key claim after auto-registration.

Flow (Playwright, real pr.social UI — no undocumented endpoints required):

  1. sign in with the freshly registered email/password
     (POST /api/auth/login is done by the page itself, incl. Turnstile)
  2. open /worker/key and look for an existing key or a self-service
     "Create API key" button; the key is captured from the page, storage or
     any /api/ response containing ``prsa_...``
  3. if no key appears and support requests are enabled, open the prefilled
     API-key support form (/support?do=new&topic=api_key&for=worker) and send
     it, then poll /worker/key for the issued key
  4. save the key into the account record and (when empty/placeholder) into
     config.json ("api_token"); the browser session is saved so a later
     ``prsocial claim-key`` can poll again without the password.

Everything is best-effort against the live SPA: buttons are matched by their
visible text, so small UI renames keep working. The session file contains
cookies — store it with 0600 permissions (done automatically).
"""

import json
import logging
import os
import re
import time
from datetime import datetime, timezone

log = logging.getLogger("prsocial.keyflow")

TOKEN_RE = re.compile(r"prsa_[A-Za-z0-9_-]{10,}")
POSITIVE_BUTTON_RE = re.compile(
    r"(create|generate|issue|request|new|get|make|show|reveal|view|copy|confirm|continue|"
    r"buat|bikin|ambil|minta|dapatkan|tambah|lanjut|ya|kirim|send|submit)",
    re.IGNORECASE)
NEGATIVE_BUTTON_RE = re.compile(
    r"(delete|revoke|remove|reset|disable|deactivate|close|cancel|back|logout|sign\s*out|"
    r"docs|documentation|hapus|cabut|batal|tutup|kembali|keluar)", re.IGNORECASE)
CREATE_BUTTON_RE = re.compile(
    r"(create|generate|issue|request|new|make|get|show|reveal|copy|buat|bikin|ambil|minta|dapatkan)",
    re.IGNORECASE)

DEFAULT_SUPPORT_MESSAGE = (
    "Hello! Please issue a Worker API key (Public API v1) for my account. "
    "Thank you."
)


def is_token(value):
    """True for a real-looking prsa_ token (not docs placeholders)."""
    if not isinstance(value, str) or not value.startswith("prsa_"):
        return False
    upper = value.upper()
    if any(marker in upper for marker in ("YOUR", "REPLACE", "EXAMPLE", "XXXX", "PLACEHOLDER")):
        return False
    return bool(TOKEN_RE.fullmatch(value))


def find_token(text):
    """First plausible prsa_ token in text, or None."""
    if not text:
        return None
    for match in TOKEN_RE.finditer(text):
        token = match.group(0)
        if is_token(token):
            return token
    return None


def find_token_deep(obj):
    """Search a JSON-like structure (preferring token fields) for prsa_."""
    if isinstance(obj, str):
        return find_token(obj)
    if isinstance(obj, dict):
        preferred = ("api_token", "token", "api_key", "key", "value", "secret")
        for key in preferred:
            val = obj.get(key)
            if isinstance(val, str) and is_token(val.strip()):
                return val.strip()
        for val in obj.values():
            found = find_token_deep(val)
            if found:
                return found
        return None
    if isinstance(obj, (list, tuple)):
        for item in obj:
            found = find_token_deep(item)
            if found:
                return found
    return None


def mask_token(token):
    if not token:
        return "-"
    if len(token) <= 14:
        return token[:7] + "…"
    return token[:9] + "…" + token[-4:]


def _chmod_600(path):
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def _read_note(page):
    """Visible error/status note in the sign-in / support UI."""
    selectors = (
        '.si-note[role="alert"]', ".signin .fld.err small", ".si-robot",
        '[role="alert"]', ".error", ".err",
    )
    for sel in selectors:
        try:
            for el in page.query_selector_all(sel):
                text = " ".join((el.inner_text() or "").split())
                if text:
                    return text[:300]
        except Exception:  # noqa: BLE001
            continue
    return None


def _nudge_turnstile(page):
    """Click the Turnstile checkbox (DOM locator first, then coordinates).

    The challenge iframe is cross-origin and sometimes renders its checkbox
    in a closed shadow tree, so Playwright locators see an empty document.
    In that case click inside its frame box at the widget checkbox offset.
    """
    try:
        for frame in page.frames:
            if "challenges.cloudflare.com" not in (frame.url or ""):
                continue
            for sel in ('input[type="checkbox"]', ".ctp-checkbox-label", "label"):
                try:
                    el = frame.query_selector(sel)
                    if el is not None:
                        el.click(timeout=800)
                        return True
                except Exception:  # noqa: BLE001
                    continue
            try:
                box = frame.frame_element().bounding_box()
                if box and box.get("width", 0) > 100 and box.get("height", 0) > 30:
                    page.mouse.click(box["x"] + 18, box["y"] + 31)
                    return True
            except Exception:  # noqa: BLE001
                continue
    except Exception:  # noqa: BLE001
        pass
    return False


def _handle_robot(page, state):
    """Advance captcha UI during sign-in. Returns True while robot UI is shown."""
    if page.query_selector("#si-ts:not([hidden])") is not None:
        now = time.time()
        if now >= state.get("nudge_at", 0.0):
            _nudge_turnstile(page)
            state["nudge_at"] = now + 2.0
            state["nudges"] = state.get("nudges", 0) + 1
            if state["nudges"] > 25:
                return False
        return True
    ask = page.query_selector(".si-robot.ask")
    if ask is not None:
        try:
            ask.click(timeout=1200)
        except Exception:  # noqa: BLE001
            try:
                page.evaluate("document.querySelector('.si-robot.ask')?.click()")
            except Exception:  # noqa: BLE001
                pass
        state["nudge_at"] = time.time() + 1.0
        return True
    robot = page.query_selector(".si-robot")
    if robot is not None:
        retry = robot.query_selector(".si-robot-acts button[data-go]")
        if retry is not None and state.get("retries", 0) < 3:
            state["retries"] = state.get("retries", 0) + 1
            try:
                retry.click(timeout=1500)
            except Exception:  # noqa: BLE001
                pass
        return True  # checking / waiting / passed
    return False


def _page_token(page):
    """Look for a prsa_ token in the rendered page, #cab-data and storage."""
    try:
        token = find_token(page.content())
        if token:
            return token
    except Exception:  # noqa: BLE001
        pass
    try:
        blob = page.evaluate(
            """() => {
              const out = [];
              const data = document.getElementById('cab-data');
              if (data) out.push(data.textContent || '');
              for (const store of [localStorage, sessionStorage]) {
                try {
                  for (let i = 0; i < store.length; i++) {
                    out.push(store.getItem(store.key(i)) || '');
                  }
                } catch (e) {}
              }
              return out.join('\\n');
            }"""
        )
        return find_token(blob)
    except Exception:  # noqa: BLE001
        return None


def _list_buttons(page):
    """Visible, enabled buttons/links with accessible text, stored for click."""
    try:
        items = page.evaluate(
            """() => {
              const sel = 'button, a, [role="button"], input[type="button"], input[type="submit"]';
              const els = [];
              for (const el of document.querySelectorAll(sel)) {
                const r = el.getBoundingClientRect();
                if (!(r.width > 0 && r.height > 0)) continue;
                if (el.disabled) continue;
                const style = window.getComputedStyle(el);
                if (style.visibility === 'hidden' || style.display === 'none') continue;
                const text = [
                  el.innerText || el.value || '',
                  el.getAttribute('aria-label') || '',
                  el.getAttribute('title') || '',
                ].join(' ').replace(/\\s+/g, ' ').trim();
                if (!text) continue;
                els.push(el);
              }
              window.__prsocialCands = els;
              return els.map((el) => ({
                text: [
                  el.innerText || el.value || '',
                  el.getAttribute('aria-label') || '',
                  el.getAttribute('title') || '',
                ].join(' ').replace(/\\s+/g, ' ').trim().slice(0, 120),
              }));
            }"""
        )
    except Exception:  # noqa: BLE001
        return []
    return items or []


def _pick_button(buttons, pattern, exclude=NEGATIVE_BUTTON_RE):
    """Index of the best matching visible button, or None."""
    best = None
    best_score = -1
    for idx, info in enumerate(buttons):
        text = (info.get("text") or "").strip()
        if not text or not pattern.search(text):
            continue
        if exclude and exclude.search(text):
            continue
        score = len(text)
        low = text.lower()
        if any(key in low for key in ("api key", "api-key", "api_key", "worker key",
                                      "create key", "generate key", "request key",
                                      "get key", "show key", "reveal key")):
            score += 100
        if low.startswith("create") or low.startswith("generate") or low.startswith("request"):
            score += 20
        if score > best_score:
            best, best_score = idx, score
    return best


def _click_candidate(page, index):
    try:
        return bool(page.evaluate(
            """(i) => {
              const el = (window.__prsocialCands || [])[i];
              if (!el) return false;
              el.click();
              return true;
            }""", index))
    except Exception:  # noqa: BLE001
        return False


def _wait_for_token(page, tokens, timeout_s, poll_s=0.5):
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if tokens:
            return tokens[0]
        token = _page_token(page)
        if token:
            if token not in tokens:
                tokens.append(token)
            return token
        page.wait_for_timeout(int(poll_s * 1000))
    return tokens[0] if tokens else None


def _sign_in(page, site, email, password, timeout_s, state):
    page.goto(site + "/login?next=%2Fworker%2Fkey",
              wait_until="domcontentloaded", timeout=timeout_s * 1000)
    page.wait_for_selector('input[data-f="email"]', state="visible",
                           timeout=min(timeout_s, 30) * 1000)
    page.fill('input[data-f="email"]', email)
    page.fill('input[data-f="pass"]', password)
    page.wait_for_timeout(400)
    try:
        page.locator('button.btn-p[data-go="si-in"]').first.click(timeout=5000)
    except Exception:  # noqa: BLE001
        page.evaluate("document.querySelector('button[data-go=\"si-in\"]')?.click()")

    robot_state = {}
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        page.wait_for_timeout(350)
        login = state["login"]
        if login["seen"] and login["status"] and login["status"] >= 400:
            data = login["data"] or {}
            if data.get("code") == "CHECK_NEEDED":
                # site asks for a fresh Turnstile token — let robot UI retry
                pass
            else:
                note = _read_note(page)
                if note:
                    return False, note
                if data.get("error") or data.get("code"):
                    return False, str(data.get("error") or data.get("code"))
                return False, "login failed (http_%s)" % login["status"]
        if login["seen"] and login["status"] and 200 <= login["status"] < 300:
            if "/login" not in page.url:
                return True, None
            # siDone replace() is about to fire
            page.wait_for_timeout(300)
            continue
        if "/login" not in page.url and not login["seen"]:
            return True, None  # already authenticated (stored session)
        if _handle_robot(page, robot_state):
            if robot_state.get("nudges", 0) > 25:
                return False, "captcha not solved (try --headed)"
            continue
        btn = page.query_selector('button.btn-p[data-go="si-in"]:not(.busy)')
        if btn is not None and not login["seen"]:
            note = _read_note(page)
            if note and "robot" not in note.lower() and "captcha" not in note.lower():
                return False, note
            # keep waiting briefly; the page may still be loading Turnstile
    note = _read_note(page)
    if not note:
        data = state["login"].get("data") or {}
        note = data.get("error") or data.get("code")
    return False, note or "login timeout"


def _submit_support_request(page, site, message, timeout_s):
    """Open the API-key support form and submit it. Returns (ok, detail)."""
    page.goto(site + "/support?do=new&topic=api_key&for=worker",
              wait_until="domcontentloaded", timeout=timeout_s * 1000)
    page.wait_for_timeout(2500)
    filled = False
    for sel in ("textarea", '[contenteditable="true"]', ".support textarea",
                'textarea[name="message"]'):
        try:
            el = page.query_selector(sel)
            if el is not None and el.is_visible():
                if sel.endswith('contenteditable="true"]'):
                    el.click()
                    page.keyboard.type(message)
                else:
                    el.fill(message)
                filled = True
                break
        except Exception:  # noqa: BLE001
            continue
    if not filled:
        return False, "support message field not found on /support"

    page.wait_for_timeout(300)
    buttons = _list_buttons(page)
    idx = _pick_button(buttons, POSITIVE_BUTTON_RE)
    if idx is None:
        return False, "support submit button not found"
    _click_candidate(page, idx)
    page.wait_for_timeout(2200)
    return True, "support ticket submitted"


def claim_api_key(site_url, email, password, username=None, headless=True,
                  timeout_s=120, session_path=None, request_support=False,
                  support_poll_seconds=0, create_wait_seconds=12,
                  support_message=None, fresh_session=False, page_setup=None):
    """Sign in and obtain an API key for an account.

    Returns a dict:
      {"ok": bool, "token": str|None, "status": "active"|"requested"|
       "pending"|"login_failed"|"error", "error": str|None,
       "session_path": str|None, "support": str|None}
    """
    from playwright.sync_api import sync_playwright  # lazy import
    from .platform_signup import _launch_browser

    site = site_url.rstrip("/")
    result = {"ok": False, "token": None, "status": "error", "error": None,
              "session_path": session_path, "support": None}
    tokens = []
    state = {"login": {"seen": False, "status": None, "data": None}}
    support_events = []

    def add_token(text):
        token = find_token(text)
        if token and token not in tokens:
            tokens.append(token)
        return token

    with sync_playwright() as p:
        browser = _launch_browser(p, headless)
        context = None
        session_ok = False
        try:
            storage_state = None
            if session_path and not fresh_session and os.path.exists(session_path):
                storage_state = session_path
            context = browser.new_context(viewport={"width": 1366, "height": 900},
                                          locale="en-US", storage_state=storage_state)
            page = context.new_page()

            def on_response(resp):
                try:
                    url = resp.url
                    method = resp.request.method
                    if "/api/auth/login" in url and method == "POST":
                        state["login"]["seen"] = True
                        state["login"]["status"] = resp.status
                        try:
                            state["login"]["data"] = resp.json()
                        except Exception:  # noqa: BLE001
                            state["login"]["data"] = None
                            token = find_token(resp.text())
                            if token and token not in tokens:
                                tokens.append(token)
                    if "prsa_" in url:
                        add_token(url)
                    ctype = (resp.headers.get("content-type") or "").lower()
                    interesting = ("/api/" in url or "/worker" in url
                                   or "json" in ctype)
                    if resp.status < 400 and interesting:
                        text = resp.text()
                        if text and "prsa_" in text:
                            add_token(text)
                        if "/api/cabinet/support" in url or "/api/worker" in url:
                            support_events.append({
                                "url": url, "status": resp.status,
                                "body": text[:400] if text else "",
                            })
                except Exception:  # noqa: BLE001
                    pass

            page.on("response", on_response)
            if page_setup is not None:
                page_setup(page)

            # 1) reuse saved session when it still works
            logged_in = False
            if storage_state:
                try:
                    page.goto(site + "/worker/key", wait_until="domcontentloaded",
                              timeout=min(timeout_s, 45) * 1000)
                    page.wait_for_timeout(1200)
                    logged_in = "/login" not in page.url
                except Exception:  # noqa: BLE001
                    logged_in = False
                if logged_in:
                    session_ok = True

            # 2) otherwise sign in with the generated credentials
            if not logged_in:
                try:
                    ok, err = _sign_in(page, site, email, password, timeout_s, state)
                except Exception as exc:  # noqa: BLE001
                    ok, err = False, str(exc)[:300]
                if not ok:
                    result["status"] = "login_failed"
                    result["error"] = err or "login failed"
                    if tokens:
                        result.update(ok=True, token=tokens[0], status="active", error=None)
                    return result
                session_ok = True
                page.wait_for_timeout(800)
                try:
                    if "/worker/key" not in page.url:
                        page.goto(site + "/worker/key", wait_until="domcontentloaded",
                                  timeout=min(timeout_s, 45) * 1000)
                except Exception as exc:  # noqa: BLE001
                    result["error"] = "could not open /worker/key: %s" % str(exc)[:200]
                    return result

            # 3) existing key on the Developer page?
            page.wait_for_timeout(1500)
            token = _wait_for_token(page, tokens, 2.0)
            if token:
                result.update(ok=True, token=token, status="active", error=None)
                return result

            # 4) self-service create / reveal button
            clicked = 0
            for attempt in range(2):
                buttons = _list_buttons(page)
                idx = _pick_button(buttons, CREATE_BUTTON_RE)
                if idx is None:
                    break
                log.debug("clicking key button: %s",
                          buttons[idx].get("text") if idx < len(buttons) else "?")
                _click_candidate(page, idx)
                clicked += 1
                page.wait_for_timeout(1500)
                token = _wait_for_token(page, tokens, create_wait_seconds)
                if token:
                    result.update(ok=True, token=token, status="active", error=None)
                    return result

            # 5) support ticket request (manual review, key shows up later)
            if request_support:
                try:
                    ok, detail = _submit_support_request(
                        page, site, support_message or DEFAULT_SUPPORT_MESSAGE,
                        timeout_s)
                except Exception as exc:  # noqa: BLE001
                    ok, detail = False, str(exc)[:300]
                result["support"] = detail
                if ok:
                    # reload /worker/key hoping the key was issued instantly
                    page.goto(site + "/worker/key", wait_until="domcontentloaded",
                              timeout=min(timeout_s, 45) * 1000)
                    page.wait_for_timeout(1200)
                    token = _wait_for_token(page, tokens, 1.5)
                    if token:
                        result.update(ok=True, token=token, status="active", error=None)
                        return result
                    deadline = time.time() + max(0, support_poll_seconds)
                    while time.time() < deadline:
                        page.wait_for_timeout(2000)
                        token = _page_token(page)
                        if token:
                            result.update(ok=True, token=token, status="active",
                                          error=None)
                            return result
                        try:
                            page.reload(wait_until="domcontentloaded",
                                        timeout=min(timeout_s, 30) * 1000)
                        except Exception:  # noqa: BLE001
                            pass
                        token = _wait_for_token(page, tokens, 1.0)
                        if token:
                            result.update(ok=True, token=token, status="active",
                                          error=None)
                            return result
                    result.update(
                        ok=False, status="requested",
                        error="support ticket sent — key is issued manually; "
                              "run claim-key again later")
                    return result
                log.warning("support API-key request failed: %s", detail)
                result["support"] = detail

            # 6) nothing found
            result["status"] = "pending"
            if clicked:
                result["error"] = ("clicked create key but no prsa_ token appeared "
                                   "(try --headed and finish any captcha/prompt)")
            else:
                result["error"] = ("no API key or create button found on /worker/key — "
                                   "open the Developer area manually once, or enable "
                                   "claim_request_support / --request-support")
            return result
        except Exception as exc:  # noqa: BLE001
            result["status"] = "error"
            result["error"] = str(exc)[:300]
            return result
        finally:
            try:
                if session_ok and session_path and context is not None:
                    parent = os.path.dirname(os.path.abspath(session_path))
                    os.makedirs(parent, exist_ok=True)
                    context.storage_state(path=session_path)
                    _chmod_600(session_path)
            except Exception as exc:  # noqa: BLE001
                log.debug("could not save session state: %s", exc)
            try:
                browser.close()
            except Exception:  # noqa: BLE001
                pass


# ---------------------------------------------------------------------- #
# persistence helpers
# ---------------------------------------------------------------------- #

def session_path_for(sessions_dir, username):
    safe = re.sub(r"[^A-Za-z0-9_.-]", "_", username or "account")
    return os.path.join(sessions_dir or "sessions", safe + ".json")


def update_config_token(config_path, token, overwrite=False):
    """Write ``api_token`` into config.json atomically.

    Only fills an empty or placeholder value unless overwrite=True.
    Returns "updated", "kept" or "error: ...".
    """
    if not config_path:
        return "skipped (no config path)"
    try:
        if os.path.exists(config_path):
            with open(config_path, encoding="utf-8") as fh:
                data = json.load(fh)
            if not isinstance(data, dict):
                return "error: config is not a JSON object"
        else:
            data = {}
        current = str(data.get("api_token") or "").strip()
        placeholder = (not current or not is_token(current)
                       or current.upper().startswith("PRSA_REPLACE"))
        if not overwrite and not placeholder:
            return "kept existing api_token"
        data["api_token"] = token
        tmp = config_path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, indent=2, ensure_ascii=False)
            fh.write("\n")
        os.replace(tmp, config_path)
        _chmod_600(config_path)
        return "updated"
    except Exception as exc:  # noqa: BLE001
        return "error: %s" % exc


def load_records(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
        return data if isinstance(data, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def save_records(path, records):
    if not path:
        return
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(records, fh, indent=2)
    os.replace(tmp, path)
    _chmod_600(path)


def claim_for_record(record, reg, config_path=None, records=None, records_path=None,
                     headless=None, request_support=None, poll_seconds=0,
                     fresh_session=False, page_setup=None):
    """Run the claim flow for one registration record and persist the token.

    Returns the claim result dict (also written into the record:
    api_token, api_key_status, api_key_claimed_at, session_file).
    """
    username = record.get("username") or record.get("email") or "account"
    email = record.get("email")
    password = record.get("password")
    if not email or not password:
        result = {"ok": False, "token": None, "status": "error",
                  "error": "record has no email/password to sign in with"}
        record["api_key_status"] = result["status"]
        record["api_key_error"] = result["error"]
        return result

    site = reg.get("site_url") or "https://pr.social"
    if headless is None:
        headless = bool(reg.get("browser_headless", True))
    if request_support is None:
        request_support = bool(reg.get("claim_request_support", False))
    timeout_s = int(reg.get("browser_timeout_seconds", 120) or 120)
    sessions_dir = reg.get("session_dir", "sessions")
    spath = record.get("session_file") or session_path_for(sessions_dir, username)

    result = claim_api_key(
        site, email, password, username=username, headless=headless,
        timeout_s=timeout_s, session_path=spath,
        request_support=bool(request_support),
        support_poll_seconds=int(poll_seconds or 0),
        support_message=reg.get("claim_support_message") or None,
        fresh_session=bool(fresh_session), page_setup=page_setup)
    result["session_path"] = spath
    record["session_file"] = spath if os.path.exists(spath) else record.get("session_file")
    record["api_key_status"] = result.get("status")
    record["api_key_error"] = result.get("error")
    if result.get("token"):
        token = result["token"]
        record["api_token"] = token
        record["api_key_status"] = "active"
        record["api_key_claimed_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        record["api_key_error"] = None
        if config_path:
            status = update_config_token(
                config_path, token, overwrite=bool(reg.get("claim_overwrite_config", False)))
            result["config"] = status
            log.info("API key for '%s' claimed (%s) — config %s",
                     username, mask_token(token), status)
        else:
            log.info("API key for '%s' claimed (%s)", username, mask_token(token))
    elif result.get("ok"):
        result["ok"] = False
        result["status"] = "error"
        result["error"] = "ok without token"
    if records is not None and records_path:
        try:
            save_records(records_path, records)
        except Exception as exc:  # noqa: BLE001
            log.warning("could not save records after claim: %s", exc)
    return result
