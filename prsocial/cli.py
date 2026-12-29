"""Command line interface: python -m prsocial <command>."""

import argparse
import json
import logging
import os
import sys
import time

from . import __version__
from .accounts import bulk_link, parse_account_file
from .api import ApiError, PrSocialClient
from .config import Config
from .instagram_executor import (DEFAULT_USER_AGENT, instagram_session_path)
from .notify import Notifier
from .register import (normalize_email_mode, run_registration,
                       sanitize_plus_tag)
from .worker import Worker

log = logging.getLogger("prsocial.cli")

TOKEN_HELP = (
    "No API token configured.\n"
    "  1. Get a key for an account you own:\n"
    "     python3 -m prsocial claim-key --email YOU@example.com --password 'PW' --headed\n"
    "     (or sign in at https://pr.social/worker/key and click \"Buat kunci\",\n"
    "      or open a Support ticket topic API key if no button appears)\n"
    "  2. The key (starts with prsa_) is saved automatically to config.json (\"api_token\")\n"
    "     or export PR_SOCIAL_API_TOKEN=prsa_...\n"
)


def build_parser():
    p = argparse.ArgumentParser(
        prog="prsocial",
        description="Automation worker for the PR.SOCIAL Worker API (api.pr.social/api/v1).",
    )
    p.add_argument("--config", default="config.json", help="path to config JSON (default: config.json)")
    p.add_argument("--verbose", "-v", action="store_true", help="debug logging")
    p.add_argument("--version", action="version", version="auto-pr-social " + __version__)
    sub = p.add_subparsers(dest="command")
    p.set_defaults(command="gui", mode=None, host="127.0.0.1", port=0,
                    web=False, no_browser=False)

    sub.add_parser("health", help="check API liveness (no token needed)")

    sub.add_parser("services", help="list services with open orders")

    a = sub.add_parser("accounts", help="list accounts linked to your key")
    a.add_argument("--platform", help="filter by platform slug (instagram, tiktok, ...)")
    a.add_argument("--status", choices=["active", "unlinked", "banned"])

    a = sub.add_parser("add-account", help="link social accounts to your key")
    a.add_argument("--platform", required=True, help="platform slug from /services")
    a.add_argument("--usernames", required=True, help="comma-separated usernames / @handles / profile URLs")

    a = sub.add_parser("unlink-account", help="unlink accounts from your key")
    a.add_argument("--platform", required=True)
    a.add_argument("--usernames", required=True, help="comma-separated")

    a = sub.add_parser("confirm", help="Instagram confirmation status (state per account)")
    a.add_argument("--usernames", help="comma-separated, up to 500")
    a.add_argument("--post", action="store_true", help="request a post of ours to like (confirm without orders)")
    a.add_argument("--fresh", action="store_true", help="with --post: fresh window for waiting accounts too")

    a = sub.add_parser("limits", help="Instagram account pace limits (likes/follows)")
    a.add_argument("--usernames", help="comma-separated, up to 500")
    a.add_argument("--page", type=int)

    a = sub.add_parser("ig-login", help="login Instagram sekali, simpan sesi untuk executor asli")
    a.add_argument("--username", required=True, help="username akun Instagram (mis. akuncontoh)")
    a.add_argument("--timeout", type=int, default=300, help="detik menunggu login selesai (default: 300)")
    a.add_argument("--session-dir", help="folder sesi (default: registration.session_dir / sessions)")

    a = sub.add_parser("ig-import",
                       help="import cookie Instagram → sesi 0600 + tautkan ke PR.Social")
    a.add_argument("--username", help="username IG (wajib untuk Playwright/Cookie-Editor; opsional untuk exporter multi-akun)")
    a.add_argument("--file", help="file JSON cookie / exporter / header / Netscape (default: stdin)")
    a.add_argument("--session-dir", help="folder sesi (default: registration.session_dir / sessions)")
    a.add_argument("--no-verify", action="store_true", help="lewati verifikasi login headless")
    a.add_argument("--no-link", action="store_true", help="hanya simpan sesi; jangan /accounts/add atau ubah config")
    a.add_argument("--timeout", type=int, default=25, help="batas detik verifikasi login (default: 25)")
    a.add_argument("--json", action="store_true", help="cetak laporan JSON tanpa nilai cookie")

    a = sub.add_parser("tui", help="run with the modern terminal dashboard (needs rich)")
    a.add_argument("--mode", choices=["batch", "single", "traffic", "all"],
                   help="default: value of 'mode' in config.json")

    a = sub.add_parser("gui", help="run the modern desktop GUI (local app window / browser)")
    a.add_argument("--mode", choices=["batch", "single", "traffic", "all"],
                   help="default: value of 'mode' in config.json")
    a.add_argument("--host", default="127.0.0.1", help="bind address (default: 127.0.0.1, local only)")
    a.add_argument("--port", type=int, default=0, help="port (default: 0 = random free port)")
    a.add_argument("--web", action="store_true",
                   help="open in the default browser instead of a dedicated app window")
    a.add_argument("--no-browser", action="store_true",
                   help="serve only; print the URL without opening a window")

    a = sub.add_parser("bulk-import", help="bulk-link social accounts from a file")
    a.add_argument("--file", required=True,
                   help="accounts file: 'platform username', @handle, profile URL, or bare username")
    a.add_argument("--platform", help="default platform for lines without one")

    a = sub.add_parser("register", help="auto-register PR.SOCIAL accounts")
    a.add_argument("--count", type=int, help="how many accounts (default: config registration.count)")
    a.add_argument("--ref", help="referral code — 10%% commission on every referred account's tasks")
    a.add_argument("--captcha", choices=["browser", "api", "manual"],
                   help="default: config registration.captcha")
    a.add_argument("--verify", choices=["imap", "none"], help="auto-verify email after registering")
    a.add_argument("--email-mode", choices=["alias", "real", "domain", "list"],
                   help="email mode: alias=plus addressing (nama+prs001@gmail.com), real=email asli (1 akun), domain, list")
    a.add_argument("--email-base", help="mailbox for alias/real mode (email_mode=alias|real)")
    a.add_argument("--email-tag", help="plus-addressing tag prefix (default: prs)")
    a.add_argument("--email-domain", help="catch-all domain (email_mode=domain)")
    a.add_argument("--cf-token", help="Turnstile token for --captcha api")
    a.add_argument("--headed", action="store_true", help="browser captcha/API-key claim: show the browser window")
    a.add_argument("--claim-key", dest="claim_key", action="store_true", default=None,
                   help="after registering: sign in, fetch the API key and save it")
    a.add_argument("--no-claim-key", dest="claim_key", action="store_false", default=None,
                   help="skip the automatic API-key claim")
    a.add_argument("--request-support", action="store_true",
                   help="API-key claim: auto-send the API-key support ticket if no self-service key appears")
    a.add_argument("--dry-run", action="store_true", help="print the plan without registering")

    a = sub.add_parser("claim-key", help="sign in to saved accounts and fetch/save their API keys")
    a.add_argument("--username", help="account username in registered_accounts.json")
    a.add_argument("--all", action="store_true", help="all saved accounts without an API key yet")
    a.add_argument("--email", help="ad-hoc account: sign-in email (use with --password)")
    a.add_argument("--password", help="ad-hoc account: sign-in password (use with --email)")
    a.add_argument("--headed", action="store_true", help="show the browser window")
    a.add_argument("--request-support", action="store_true",
                   help="send the API-key support ticket if no key/create button is found")
    a.add_argument("--wait", type=int, default=0,
                   help="seconds to poll /worker/key after requesting the key (default: 0)")
    a.add_argument("--fresh", action="store_true", help="ignore saved session / log in again")

    a = sub.add_parser("stats", help="persistent + today stats from the state file")

    a = sub.add_parser("tasks", help="local task ledger: orders taken + honest status")
    a.add_argument("--limit", type=int, default=50, help="max rows (default: 50)")
    a.add_argument("--status", help="filter status: assigned/on_check/settled/ignored/failed")

    a = sub.add_parser("run", help="run the automation worker")
    a.add_argument("--mode", choices=["batch", "single", "traffic", "all"],
                   help="default: value of 'mode' in config.json")
    a.add_argument("--strategy", choices=["round_robin", "highest_reward", "most_orders"],
                   help="service pick strategy (default: config batch.strategy)")
    a.add_argument("--once", action="store_true", help="run one cycle of each enabled mode and exit")

    sub.add_parser("test", help="smoke test: health + services + accounts")
    return p


def _split_usernames(raw):
    return [u.strip() for u in raw.split(",") if u.strip()]


def _print_table(rows, headers):
    rows = [[str(c) for c in row] for row in rows]
    widths = [max(len(str(h)), *(len(r[i]) for r in rows)) if rows else len(str(h))
              for i, h in enumerate(headers)]
    def fmt(cells):
        return "  ".join(str(c).ljust(widths[i]) for i, c in enumerate(cells))
    print(fmt(headers))
    print("-  ".join("-" * w for w in widths))
    for row in rows:
        print(fmt(row))


def _client(cfg):
    program = cfg.section("program")
    header = None
    if program.get("code") and program.get("version"):
        header = "%s/%s" % (program["code"], program["version"])
    return PrSocialClient(
        cfg.get("api_token", ""),
        base_url=cfg.get("base_url"),
        rpm=cfg.get("requests_per_minute", 55),
        timeout=cfg.get("timeout_seconds", 30),
        program_header=header,
    )


# ---------------------------------------------------------------------- #
# command handlers
# ---------------------------------------------------------------------- #

def cmd_health(client):
    payload = client.health()
    print(json.dumps(payload, indent=2))
    if not payload.get("ok"):
        sys.exit(1)


def cmd_services(client):
    payload = client.services()
    services = payload.get("services", [])
    if not services:
        print("no services returned")
        return
    rows = [(s.get("service_id"), s.get("platform"), s.get("action"), s.get("name"),
             s.get("reward"), s.get("available"), s.get("delay")) for s in services]
    _print_table(rows, ("id", "platform", "action", "name", "reward $", "available", "delay s"))


def cmd_accounts(client, args):
    payload = client.list_accounts(platform=args.platform, status=args.status, limit=500)
    accounts = payload.get("accounts", [])
    print("total: %s (page %s)" % (payload.get("total", "?"), payload.get("page", 1)))
    if not accounts:
        print("no accounts — link some with: add-account --platform <slug> --usernames ...")
        return
    rows = [(a.get("id"), a.get("platform"), a.get("username"), a.get("status"),
             a.get("check_status"), a.get("followers"), a.get("posts"),
             a.get("tasks_completed")) for a in accounts]
    _print_table(rows, ("id", "platform", "username", "status", "check",
                        "followers", "posts", "done"))


def cmd_add_account(client, args):
    payload = client.add_accounts(args.platform, _split_usernames(args.usernames))
    print(json.dumps(payload, indent=2))


def cmd_unlink_account(client, args):
    payload = client.unlink_accounts(args.platform, _split_usernames(args.usernames))
    print(json.dumps(payload, indent=2))


def cmd_confirm(client, args):
    payload = client.confirm_accounts(usernames=args.usernames,
                                      post=1 if args.post else None,
                                      fresh=1 if args.fresh else None)
    if payload.get("required") is False:
        print("Instagram accounts need no confirmation right now.")
        return
    rows = [(a.get("username"), a.get("state"), a.get("how"), a.get("retry_after"),
             a.get("post_url"), a.get("until")) for a in payload.get("accounts", [])]
    _print_table(rows, ("username", "state", "how", "retry_after", "post_url", "until"))
    for name in payload.get("not_linked", []) or []:
        print("not linked: %s" % name)


def cmd_ig_login(client, cfg, args):
    """Open a headed browser, let the user log in to Instagram, save storage_state."""
    try:
        from playwright.sync_api import sync_playwright
        from .platform_signup import _launch_browser
    except Exception as exc:  # noqa: BLE001
        hint = ("pkg install x11-repo && pkg install chromium nodejs python-playwright"
                if os.environ.get("TERMUX_VERSION") or "com.termux" in os.environ.get("PREFIX", "")
                else "pip install playwright")
        log.error("Playwright belum terpasang: %s — jalankan `%s`", exc, hint)
        sys.exit(1)
    username = str(args.username or "").strip().lstrip("@")
    if not username:
        log.error("--username wajib diisi")
        sys.exit(2)
    path = instagram_session_path(cfg, username, getattr(args, "session_dir", None))
    os.makedirs(os.path.dirname(path), exist_ok=True)
    timeout = max(30, int(args.timeout or 300))
    print("Login Instagram untuk @%s..." % username)
    print("Jendela browser akan terbuka. Selesaikan login/2FA/checkpoint di jendela itu;")
    print("jangan tutup jendela sampai muncul pesan sesi tersimpan (maks %ds)." % timeout)
    print("Password TIDAK disimpan oleh aplikasi — hanya cookie sesi ke %s" % path)
    ready = False
    try:
        with sync_playwright() as p:
            browser = _launch_browser(p, headless=False, log=print)
            context = browser.new_context(
                viewport={"width": 1366, "height": 900},
                locale="en-US",
                user_agent=DEFAULT_USER_AGENT,
                extra_http_headers={"Accept-Language": "en-US,en;q=0.9"},
            )
            try:
                page = context.new_page()
                try:
                    page.goto("https://www.instagram.com/accounts/login/?hl=en",
                              wait_until="domcontentloaded", timeout=45000)
                except Exception as exc:  # noqa: BLE001
                    log.error("gagal membuka halaman login Instagram: %s", exc)
                    return
                deadline = time.monotonic() + timeout
                auth_parts = ("/accounts/login", "/challenge", "/two_factor", "/auth_platform")
                while time.monotonic() < deadline:
                    if page.is_closed():
                        log.error("jendela browser ditutup sebelum login selesai")
                        return
                    try:
                        cookies = context.cookies("https://www.instagram.com")
                        has_session = any(c.get("name") == "sessionid" and c.get("value")
                                          for c in cookies)
                        url = (page.url or "").lower()
                        if has_session and not any(part in url for part in auth_parts):
                            try:
                                if page.locator('input[name="password"]').count() == 0:
                                    page.wait_for_timeout(1200)
                                    context.storage_state(path=path)
                                    try:
                                        os.chmod(path, 0o600)
                                    except OSError:
                                        pass
                                    ready = True
                                    break
                            except Exception:  # noqa: BLE001
                                pass
                    except Exception as exc:  # noqa: BLE001
                        log.debug("ig-login poll: %s", exc)
                    page.wait_for_timeout(1000)
            finally:
                try:
                    context.close()
                except Exception:  # noqa: BLE001
                    pass
                try:
                    browser.close()
                except Exception:  # noqa: BLE001
                    pass
    except KeyboardInterrupt:
        print("\nlogin dibatalkan")
        return
    except Exception as exc:  # noqa: BLE001
        log.error("ig-login gagal: %s", exc)
        sys.exit(1)
    if not ready:
        log.error("login tidak terdeteksi dalam %ds — sesi tidak disimpan", timeout)
        sys.exit(1)
    print("Sesi Instagram @%s tersimpan: %s" % (username, path))
    print("Langkah berikutnya: set \"executor.mode\": \"instagram\" di config.json, lalu jalankan worker/GUI.")


def _read_cookie_input(path):
    limit = 2_000_000
    if path and path != "-":
        with open(path, encoding="utf-8") as fh:
            raw = fh.read(limit + 1)
    else:
        if sys.stdin.isatty():
            raise ValueError("berikan --file atau pipe JSON cookie melalui stdin")
        raw = sys.stdin.read(limit + 1)
    if len(raw) > limit:
        raise ValueError("input cookie terlalu besar (maks 2 MB)")
    return raw


def cmd_ig_import(client, cfg, args):
    from .cookie_import import import_instagram_cookies

    link = not args.no_link
    if link and not cfg.get("api_token"):
        log.error("API token belum diatur — isi config.json atau jalankan dengan --no-link")
        sys.exit(1)
    try:
        raw = _read_cookie_input(args.file)
    except (OSError, ValueError) as exc:
        log.error("gagal membaca cookie: %s", exc)
        sys.exit(1)

    report = import_instagram_cookies(
        client, cfg, raw,
        username=args.username,
        session_dir=args.session_dir,
        verify=not args.no_verify,
        link=link,
        timeout=args.timeout,
    )
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        for item in report.get("results") or []:
            name = item.get("username") or "?"
            if not item.get("session_file") and not item.get("ok"):
                print("GAGAL @%s: %s" % (name, item.get("error") or "import gagal"))
                continue
            ver = {True: "login terverifikasi", False: "verifikasi gagal",
                   None: "verifikasi dilewati/tidak pasti"}[item.get("verified")]
            link_text = "-"
            if item.get("linked") is True:
                link_text = "tertaut PR.Social (%s)" % ((item.get("link") or {}).get("status") or "ok")
            elif item.get("linked") is False:
                link_text = "gagal tautkan PR.Social"
            print("%s @%s — %d cookie [%s] — %s — %s" % (
                "OK" if item.get("ok") else "GAGAL", name,
                int(item.get("cookie_count") or 0), item.get("format") or "?",
                ver, link_text))
            if item.get("session_file"):
                print("  sesi : %s (0600)" % item["session_file"])
            if item.get("verify_reason") and item.get("verified") is not True:
                print("  cek  : %s" % item["verify_reason"])
            link_info = item.get("link") or {}
            if link_info:
                print("  link : added=%s reactivated=%s already_yours=%s total_active=%s"
                      % (link_info.get("added", 0), link_info.get("reactivated", 0),
                         link_info.get("already_yours", 0), link_info.get("total_active")))
                conf = link_info.get("confirm")
                if isinstance(conf, dict) and conf.get("state") and conf.get("state") != "confirmed":
                    print("  konfirmasi: state=%s%s" % (
                        conf.get("state"),
                        (" post_url=%s" % conf.get("post_url")) if conf.get("post_url") else ""))
            if item.get("config_error"):
                print("  config: gagal disimpan — %s" % item["config_error"])
            elif item.get("config_updated"):
                print("  config: ditambahkan ke single.accounts")
            if item.get("error"):
                print("  error: %s" % item["error"])
        for err in report.get("errors") or []:
            if not report.get("results"):
                log.error("ig-import: %s", err)
        print("\n%d/%d akun diimpor; %d tertaut PR.Social%s" % (
            report.get("imported", 0), report.get("total", 0),
            report.get("linked", 0), "" if report.get("ok") else " — ada yang gagal"))
    if not report.get("ok"):
        sys.exit(1)


def cmd_limits(client, args):
    payload = client.account_limits(usernames=args.usernames, page=args.page)
    if payload.get("limited") is False:
        print("no pace limits active right now.")
        return
    rows = []
    for a in payload.get("accounts", []):
        likes = a.get("like") or {}
        follows = a.get("follow") or {}
        rows.append((a.get("username"),
                     likes.get("hour", {}).get("used"), likes.get("hour", {}).get("cap"),
                     likes.get("day", {}).get("used"), likes.get("day", {}).get("cap"),
                     follows.get("hour", {}).get("used"), follows.get("hour", {}).get("cap"),
                     a.get("wait"), a.get("limit")))
    _print_table(rows, ("username", "like/hr used", "cap", "like/day used", "cap",
                        "follow/hr used", "cap", "wait s", "limit"))


def cmd_run(client, cfg, args):
    if getattr(args, "strategy", None):
        cfg.data.setdefault("batch", {})["strategy"] = args.strategy
    worker = Worker(client, cfg)
    mode = args.mode or cfg.get("mode", "all")
    Notifier(cfg).notify_start(mode=mode, extra="strategy=%s" % cfg.get("batch.strategy", "round_robin"))
    log.info("worker starting — mode=%s executor=%s strategy=%s rpm<=%s",
             mode, worker.executor.name, cfg.get("batch.strategy", "round_robin"),
             cfg.get("requests_per_minute", 55))
    if args.once:
        log.info("running ONE cycle of each enabled mode (--once)")
        worker.run_once()
        print()
        print(worker.stats.summary())
        return
    worker.run(args.mode)


def cmd_tui(client, cfg, args):
    try:
        from .tui import run_tui
    except ImportError as exc:
        log.error("TUI needs 'rich' (pip install rich): %s", exc)
        sys.exit(1)
    run_tui(cfg, client=client, mode=args.mode)


def cmd_gui(client, cfg, args):
    from .gui import run_gui
    run_gui(cfg, client=client, mode=args.mode, host=args.host, port=args.port,
            open_browser=not getattr(args, "no_browser", False),
            app_window=not getattr(args, "web", False))


def _print_link_report(report):
    for platform, agg in sorted(report["platforms"].items()):
        print("%s: +%d added, %d reactivated, %d already yours"
              % (platform, agg["added"], agg["reactivated"], agg["already_yours"]))
        for key, label in (("taken", "taken by others"), ("invalid", "invalid"),
                           ("limit_reached", "limit reached"),
                           ("on_site", "linked to web profile (unlink there first)")):
            if agg[key]:
                shown = ", ".join(str(x) for x in agg[key][:20])
                if len(agg[key]) > 20:
                    shown += " …"
                print("   %s: %s" % (label, shown))
        if agg.get("check_queued"):
            print("   check queued: %d" % agg["check_queued"])
        if agg.get("total_active") is not None:
            print("   total active on key: %s" % agg["total_active"])
        if agg.get("confirm"):
            print("   Instagram confirm needed: %s"
                  % ", ".join(str(c.get("username", c)) for c in agg["confirm"][:10]))
    if report["errors"]:
        print("errors: %s" % "; ".join(report["errors"]))


def cmd_bulk_import(client, cfg, args):
    groups, errors = parse_account_file(args.file, default_platform=args.platform)
    for err in errors:
        log.warning("bulk-import: %s", err)
    if not groups:
        print("no accounts parsed from %s — check the file format" % args.file)
        sys.exit(1)
    total = sum(len(v) for v in groups.values())
    print("parsed %d account(s): %s"
          % (total, ", ".join("%s×%d" % (k, len(v)) for k, v in sorted(groups.items()))))
    report = bulk_link(client, groups)
    print()
    _print_link_report(report)
    print("\nlinked %d account(s) total" % report["linked"])
    if report["errors"] and not report["linked"]:
        sys.exit(1)


def cmd_register(client, cfg, args):
    reg = cfg.data.setdefault("registration", {})
    if args.count is not None:
        reg["count"] = args.count
    if args.captcha:
        reg["captcha"] = args.captcha
    if args.verify:
        reg["verify"] = args.verify
    if args.ref:
        reg["referral_code"] = args.ref
    if args.email_mode:
        reg["email_mode"] = normalize_email_mode(args.email_mode)
    if args.email_base:
        reg["email_base"] = args.email_base
    if args.email_tag:
        reg["email_plus_prefix"] = sanitize_plus_tag(args.email_tag)
    if args.email_domain:
        reg["email_domain"] = args.email_domain
    if args.cf_token:
        reg["cf_token"] = args.cf_token
    if args.headed:
        reg["browser_headless"] = False
    if getattr(args, "claim_key", None) is not None:
        reg["claim_api_key"] = bool(args.claim_key)
    if getattr(args, "request_support", False):
        reg["claim_request_support"] = True
    try:
        records = run_registration(cfg, dry_run=args.dry_run)
    except (ValueError, RuntimeError) as exc:
        log.error("%s", exc)
        sys.exit(1)
    def _key_cell(r):
        if r.get("api_token"):
            tok = r["api_token"]
            return tok[:9] + "…" + tok[-4:] if len(tok) > 14 else tok
        return r.get("api_key_status") or "-"
    rows = [(r.get("username"), r.get("email"), r.get("password"), r.get("captcha"),
             "yes" if r.get("verified") else "no", r.get("status", "?"),
             _key_cell(r)) for r in records]
    _print_table(rows, ("username", "email", "password", "captcha", "verified", "status", "api_key"))
    out = cfg.get("registration.output", "registered_accounts.json")
    print("\nsaved %d account(s) → %s" % (len(records), out))
    claimed = sum(1 for r in records if r.get("api_token"))
    if claimed:
        cfg_path = getattr(cfg, "path", None) or "config.json"
        print("API key saved for %d account(s); active token is in %s" % (claimed, cfg_path))


def cmd_claim_key(client, cfg, args):
    from .keyflow import claim_for_record, load_records, mask_token
    reg = cfg.data.setdefault("registration", {})
    cfg_path = getattr(cfg, "path", None) or "config.json"
    if args.email:
        if not args.password:
            log.error("--email also needs --password")
            sys.exit(1)
        records = [{"username": args.email.split("@")[0], "email": args.email,
                    "password": args.password}]
        save_path = None
        targets = records
    else:
        save_path = reg.get("output", "registered_accounts.json")
        records = load_records(save_path)
        if args.all:
            targets = [r for r in records if not r.get("api_token")]
        elif args.username:
            targets = [r for r in records if r.get("username") == args.username]
            if not targets:
                log.error("username '%s' not found in %s", args.username, save_path)
                sys.exit(1)
        else:
            log.error("choose --username NAME, --all, or --email ADDRESS --password PW")
            sys.exit(1)
        if not targets:
            print("all saved accounts already have an API key")
            return
    if args.headed:
        reg["browser_headless"] = False
    if args.request_support:
        reg["claim_request_support"] = True

    rows = []
    ok_count = 0
    for record in targets:
        res = claim_for_record(
            record, reg, config_path=cfg_path,
            records=records if save_path else None,
            records_path=save_path,
            headless=reg.get("browser_headless", True),
            request_support=reg.get("claim_request_support", False),
            poll_seconds=args.wait, fresh_session=getattr(args, "fresh", False))
        token = res.get("token")
        if token:
            ok_count += 1
        rows.append((record.get("username") or record.get("email"),
                     res.get("status") or "?",
                     mask_token(token) if token else "-",
                     res.get("error") or res.get("support") or ""))
        if token:
            log.info("API key saved for '%s' (%s) — config %s",
                     record.get("username") or record.get("email"),
                     mask_token(token), res.get("config", "-"))
    _print_table(rows, ("username", "status", "api_token", "detail"))
    if ok_count:
        print("\n%d API key(s) saved → %s and %s" % (ok_count, save_path or "memory", cfg_path))
    if ok_count == 0:
        sys.exit(1)


def cmd_stats(client, cfg, args):
    from .stats import Store
    store = Store(cfg.get("state_file", "state.json"))
    at = store.all_time()
    day = store.today()
    print("state file : %s" % cfg.get("state_file", "state.json"))
    print("all-time   : $%.4f earned · %d settled · %d on_check ($%.4f pending) · "
          "%d executed · %d ignored · %d visits · %d errors"
          % (at.get("earned", 0.0), at.get("settled", 0), at.get("on_check", 0),
             at.get("pending_estimated", 0.0), at.get("executed", 0),
             at.get("ignored", 0), at.get("visits", 0), at.get("errors", 0)))
    print("today (UTC): $%.4f earned · %d settled · %d on_check ($%.4f pending) · %d visits"
          % (day.get("earned", 0.0), day.get("settled", 0), day.get("on_check", 0),
             day.get("pending_estimated", 0.0), day.get("visits", 0)))
    platforms = sorted(at.get("by_platform", {}).items(), key=lambda kv: -kv[1])[:10]
    if platforms:
        print("\nby platform (all-time):")
        for platform, amount in platforms:
            print("  %-12s $%.4f" % (platform, amount))
    accounts = store.top_accounts(10)
    if accounts:
        print("\ntop accounts (all-time):")
        for account, info in accounts:
            print("  @%-16s $%.4f  (%d tasks)" % (account, info["earned"], info["settled"]))


def cmd_tasks(client, cfg, args):
    from .stats import Store
    store = Store(cfg.get("state_file", "state.json"))
    tasks = store.list_tasks(limit=args.limit or 50)
    if args.status:
        tasks = [t for t in tasks if str(t.get("status") or "") == args.status]
    print("state file : %s" % cfg.get("state_file", "state.json"))
    if not tasks:
        print("belum ada tugas tercatat — order yang diambil worker akan muncul di sini")
        return
    rows = [(t.get("updated_at") or t.get("created_at") or "?",
             t.get("status") or "?",
             "%s/%s" % (t.get("platform") or "?", t.get("action") or "?"),
             "@" + str(t.get("account") or "?"),
             "#%s" % (t.get("order_id") if t.get("order_id") is not None else "?"),
             "$%s" % (t.get("earned") if t.get("status") == "settled"
                      else (t.get("reward") if t.get("status") == "on_check" else 0)),
             str(t.get("url") or "—")[:52],
             t.get("detail") or "") for t in tasks]
    _print_table(rows, ("updated", "status", "service", "account", "order", "reward",
                        "target", "detail"))
    print("\nCatatan: status on_check = sudah dilaporkan tapi belum dibayar sampai "
          "verifikasi PR.Social melihat aksinya. Riwayat versi web: "
          "https://pr.social/worker/history")


def cmd_test(client):
    print("1) health ...")
    health = client.health()
    print("   ok=%s service=%s version=%s redis=%s" %
          (health.get("ok"), health.get("service"), health.get("version"), health.get("redis")))
    print("2) services ...")
    services = client.services().get("services", [])
    open_services = [s for s in services if int(s.get("available", 0) or 0) > 0]
    print("   %d services total, %d with open orders" % (len(services), len(open_services)))
    for s in open_services[:10]:
        print("   - #%s %s/%s reward $%s available %s" %
              (s.get("service_id"), s.get("platform"), s.get("action"),
               s.get("reward"), s.get("available")))
    if len(open_services) > 10:
        print("   ... and %d more" % (len(open_services) - 10))
    print("3) accounts ...")
    payload = client.list_accounts(limit=100)
    print("   linked accounts: %s (total)" % payload.get("total", 0))
    print("smoke test finished OK")


HANDLERS = {
    "health": lambda c, cfg, a: cmd_health(c),
    "services": lambda c, cfg, a: cmd_services(c),
    "accounts": lambda c, cfg, a: cmd_accounts(c, a),
    "add-account": lambda c, cfg, a: cmd_add_account(c, a),
    "unlink-account": lambda c, cfg, a: cmd_unlink_account(c, a),
    "confirm": lambda c, cfg, a: cmd_confirm(c, a),
    "limits": lambda c, cfg, a: cmd_limits(c, a),
    "ig-login": cmd_ig_login,
    "ig-import": cmd_ig_import,
    "run": cmd_run,
    "tui": cmd_tui,
    "gui": cmd_gui,
    "bulk-import": cmd_bulk_import,
    "register": cmd_register,
    "claim-key": cmd_claim_key,
    "stats": cmd_stats,
    "tasks": cmd_tasks,
    "test": lambda c, cfg, a: cmd_test(c),
}

# Commands that work without a prsa_ API token.
TOKENLESS = {"health", "register", "claim-key", "ig-login", "ig-import",
             "stats", "tasks", "gui"}


def _maybe_reexec_venv(argv=None):
    """Re-exec into the project virtualenv when Playwright is only there.

    Users often start the app with the system ``python3 -m prsocial`` while the
    optional Playwright dependency lives in ``.venv``.  Switching automatically
    makes browser automation (auto signup / PR.SOCIAL register) work without
    the user remembering to activate the virtualenv.
    """
    args = list(sys.argv[1:] if argv is None else argv)
    if "--version" in args or "-h" in args or "--help" in args:
        return
    # Detect the subcommand with a tiny scan so non-browser commands stay untouched.
    takes_value = {"--config", "--mode", "--host", "--port", "--count", "--ref",
                   "--captcha", "--verify", "--email-base", "--email-domain",
                   "--email-mode", "--email-tag",
                   "--cf-token", "--username", "--email", "--password", "--wait",
                   "--timeout", "--session-dir",
                   "--platform", "--usernames", "--status", "--file", "--strategy"}
    cmd = "gui"
    i = 0
    while i < len(args):
        tok = args[i]
        if tok in takes_value:
            i += 2
            continue
        if tok.startswith("-"):
            i += 1
            continue
        cmd = tok
        break
    if cmd not in ("gui", "register", "claim-key", "tui", "ig-login", "ig-import"):
        return
    if os.environ.get("PRSOCIAL_REEXEC") == "1" or os.environ.get("PRSOCIAL_NO_REEXEC") == "1":
        return
    try:
        import playwright.sync_api  # noqa: F401
        return
    except Exception:  # noqa: BLE001
        pass
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    candidates = [
        os.path.join(root, ".venv", "bin", "python"),
        os.path.join(os.getcwd(), ".venv", "bin", "python"),
    ]
    me = os.path.abspath(sys.executable)
    for py in candidates:
        try:
            if not (os.path.isfile(py) and os.access(py, os.X_OK)):
                continue
            if os.path.abspath(py) == me:
                continue
            env = dict(os.environ)
            env["PRSOCIAL_REEXEC"] = "1"
            old_pp = env.get("PYTHONPATH", "")
            env["PYTHONPATH"] = root + (os.pathsep + old_pp if old_pp else "")
            print("Playwright belum ada di Python ini — beralih otomatis ke %s" % py,
                  flush=True)
            os.execve(py, [py, "-m", "prsocial"] + args, env)
        except OSError:
            continue


def main(argv=None):
    _maybe_reexec_venv(argv)
    args = build_parser().parse_args(argv)
    cfg = Config.load(args.config)

    level = "DEBUG" if args.verbose else str(cfg.get("log_level", "INFO"))
    logging.basicConfig(level=getattr(logging, level.upper(), logging.INFO),
                        format="%(asctime)s %(levelname)-7s %(message)s",
                        datefmt="%H:%M:%S")

    if args.command not in TOKENLESS and not cfg.get("api_token"):
        print(TOKEN_HELP)
        sys.exit(1)

    client = _client(cfg)
    try:
        HANDLERS[args.command](client, cfg, args)
    except ApiError as exc:
        log.error("API error: %s", exc)
        if exc.payload.get("detail"):
            log.error("detail: %s", exc.payload["detail"])
        sys.exit(1)
    except KeyboardInterrupt:
        print("\nbye")
        sys.exit(0)


if __name__ == "__main__":
    main()
