"""Modern, responsive terminal UI for auto-pr-social (built on rich).

Layout
------
Wide terminals get a left navigation sidebar; narrow terminals get a compact
top tab bar. Every view adapts to the available width/height (tables hide
secondary columns and limit rows, forms scroll their fields).

Menu
----
1 Dashboard   earnings, modes, live feed, account/service overview
2 Akun Sosial list linked accounts, link/add accounts (a), unlink (u)
3 Tugas       available services + linked account count per platform; (a)
              links accounts prefilled for the selected service's platform
4 Generate    auto-register PR.SOCIAL accounts from inside the TUI; Cloudflare
              Turnstile is handled automatically by the Playwright browser
              ("Tampil" is recommended for interactive challenges), optional
              IMAP verification, API key claimed + saved to config.json
5 Bantuan     shortcuts and guide

Global keys: 1-5 jump to a menu, left/right (or Tab) cycle menus, q quits
(unless a form is open — Esc cancels forms).
Dashboard: p pause/resume · s cycle strategy · r refresh services
"""

import collections
import json
import logging
import os
import select
import sys
import threading
import time
from datetime import datetime

from rich import box
from rich.console import Console, Group
from rich.layout import Layout
from rich.panel import Panel
from rich.table import Table
from rich.text import Text

from . import __version__
from .accounts import KNOWN_PLATFORMS, detect_platform, normalize_token
from .worker import Worker

# palette (truecolor; rich downgrades gracefully on limited terminals)
BORDER = "#334155"
RULE = "#1e293b"
TEXT = "#e2e8f0"
MUTED = "#94a3b8"
FAINT = "#64748b"
CYAN = "#38bdf8"
GREEN = "#34d399"
AMBER = "#fbbf24"
RED = "#f87171"
PURPLE = "#a78bfa"
FOCUS = "bold #0f172a on #38bdf8"
SELECT = "bold #0f172a on #38bdf8"
SPIN = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"


def _short(value, width):
    """Truncate any value to `width` cells/characters with an ellipsis."""
    s = str(value)
    width = int(width)
    if width <= 0:
        return ""
    if len(s) <= width:
        return s
    if width == 1:
        return "…"
    return s[:width - 1] + "…"


def _mask(token):
    if not token:
        return "-"
    return token[:9] + "…" + token[-4:] if len(token) > 14 else token


class FeedHandler(logging.Handler):
    """Collects log records into a bounded deque for the TUI feed panel."""

    def __init__(self, maxlen=12):
        super().__init__()
        self.lines = collections.deque(maxlen=maxlen)
        # NB: don't touch self.lock — logging.Handler.handle() holds it (RLock)
        # around emit(); a second non-reentrant lock here would deadlock.
        self._lines_lock = threading.Lock()

    def emit(self, record):
        try:
            stamp = datetime.fromtimestamp(record.created).strftime("%H:%M:%S")
            line = "%s %-7s %s" % (stamp, record.levelname, record.getMessage())
            with self._lines_lock:
                self.lines.append(line)
        except Exception:  # noqa: BLE001
            self.handleError(record)

    def snapshot(self):
        with self._lines_lock:
            return list(self.lines)


VIEWS = (
    ("1", "dashboard", "Dashboard", "Ringkasan worker"),
    ("2", "accounts", "Akun Sosial", "Kelola & hubungkan akun"),
    ("3", "services", "Tugas", "Layanan tersedia"),
    ("4", "generate", "Generate", "Auto-register + captcha"),
    ("5", "help", "Bantuan", "Panduan & shortcut"),
)


class TuiApp:
    def __init__(self, worker, feed, mode="all", client=None):
        self.worker = worker
        self.feed = feed
        self.mode = mode
        self.cfg = worker.cfg
        self.client = client or worker.client
        self.size = (130, 46)
        self.view = "dashboard"
        self.form = None
        self._bg = {}
        self._bg_lock = threading.Lock()
        self.accounts = []
        self.accounts_loaded = False
        self.accounts_error = None
        self.accounts_loaded_at = 0.0
        self._accounts_loading = False
        self.link_result = None
        self.sel_service = 0
        self.sel_account = 0
        self.gen_state = None
        self.gen_records = []
        self.history_records = self._load_history()

    # ------------------------------------------------------------------ #
    # helpers
    # ------------------------------------------------------------------ #

    def set_size(self, cols, rows):
        self.size = (max(40, int(cols)), max(12, int(rows)))

    def _emit(self, level, msg):
        rec = logging.LogRecord("prsocial.tui", level, __file__, 0, msg, None, None)
        self.feed.emit(rec)

    def _load_history(self):
        path = self.cfg.get("registration.output", "registered_accounts.json")
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
            return data[-20:] if isinstance(data, list) else []
        except (OSError, ValueError):
            return []

    def _run_bg(self, label, fn, on_done=None):
        key = object()
        with self._bg_lock:
            self._bg[key] = {"label": label, "started": time.time()}

        def runner():
            result = None
            err = None
            try:
                result = fn()
            except Exception as exc:  # noqa: BLE001 — surface error in UI
                err = exc
            finally:
                with self._bg_lock:
                    self._bg.pop(key, None)
            if on_done is not None:
                try:
                    on_done(result, err)
                except Exception as exc:  # noqa: BLE001
                    self._emit(logging.ERROR, "TUI action error: %s" % exc)

        threading.Thread(target=runner, daemon=True, name="tui-task").start()

    def busy_label(self):
        with self._bg_lock:
            items = list(self._bg.values())
        if not items:
            return None
        return items[0]["label"]

    # ------------------------------------------------------------------ #
    # navigation / key handling
    # ------------------------------------------------------------------ #

    def _set_view(self, view):
        self.view = view
        if view in ("accounts", "services"):
            self._ensure_accounts_loaded()
        if view == "generate":
            self.history_records = self._load_history()
        if view == "services" and not self._service_rows():
            self._refresh_services_bg()

    def _cycle_view(self, delta):
        names = [v[1] for v in VIEWS]
        try:
            idx = names.index(self.view)
        except ValueError:
            idx = 0
        self._set_view(names[(idx + delta) % len(names)])

    def handle_key(self, key):
        """Handle one key token. Returns True when the app should quit."""
        if key is None:
            return False
        if self.form is not None:
            return self._handle_form_key(key)
        low = key.lower() if len(key) == 1 else key
        if low == "q":
            self.worker.stop()
            return True
        if key in ("1", "2", "3", "4", "5"):
            self._set_view(VIEWS[int(key) - 1][1])
            return False
        if key in ("right", "tab"):
            self._cycle_view(1)
            return False
        if key in ("left", "shift+tab"):
            self._cycle_view(-1)
            return False
        if low in ("?", "h") or key == "f1":
            self._set_view("help")
            return False

        if self.view == "dashboard":
            if low == "p":
                self.worker.toggle_pause()
            elif low == "s":
                self.worker.cycle_strategy()
            elif low == "r":
                self.worker.force_refresh_services()
            elif low == "a":
                self._set_view("accounts")
            elif low == "g":
                self._set_view("generate")
        elif self.view == "accounts":
            if low == "a":
                self._open_link_form()
            elif low == "r":
                self._refresh_accounts()
            elif low == "u":
                self._open_unlink_form()
            elif key == "up":
                self._move_account(-1)
            elif key == "down":
                self._move_account(1)
        elif self.view == "services":
            if low in ("a", "l") or key == "enter":
                self._open_link_form(self._selected_service_platform())
            elif low == "r":
                self._refresh_services_bg()
            elif key == "up":
                self._move_service(-1)
            elif key == "down":
                self._move_service(1)
        elif self.view == "generate":
            if low in ("g", "n") or key == "enter":
                if not (self.gen_state and self.gen_state.get("running")):
                    self._open_generate_form()
            elif low == "t":
                self._activate_latest_token()
        return False

    def _handle_form_key(self, key):
        f = self.form
        fields = f["fields"]
        if key == "esc":
            self.form = None
            return False
        if not fields:
            return False
        idx = f["index"] % len(fields)
        f["index"] = idx
        if key in ("up", "shift+tab"):
            f["index"] = (idx - 1) % len(fields)
            f["error"] = None
            return False
        if key in ("down", "tab"):
            f["index"] = (idx + 1) % len(fields)
            f["error"] = None
            return False
        field = fields[idx]
        kind = field.get("kind", "text")
        if kind == "confirm":
            if key.lower() == "y":
                field["value"] = "Ya"
                return self._submit_form()
            if key.lower() == "n":
                self.form = None
                return False
            if key == "enter":
                return self._submit_form()
            if key in ("left", "right", " "):
                opts = field["options"]
                pos = opts.index(field["value"]) if field["value"] in opts else 0
                field["value"] = opts[(pos + (1 if key != "left" else -1)) % len(opts)]
            return False
        if kind in ("cycle", "toggle"):
            if key in ("left", "right", " "):
                opts = field["options"]
                pos = opts.index(field["value"]) if field["value"] in opts else 0
                delta = -1 if key == "left" else 1
                field["value"] = opts[(pos + delta) % len(opts)]
                self._on_form_change(field)
                f["error"] = None
                return False
            if key == "enter":
                if idx == len(fields) - 1:
                    return self._submit_form()
                f["index"] = (idx + 1) % len(fields)
                return False
            return False
        # text / int field
        if key == "enter":
            if idx == len(fields) - 1:
                return self._submit_form()
            f["index"] = (idx + 1) % len(fields)
            f["error"] = None
            return False
        if key == "backspace":
            field["value"] = field["value"][:-1]
            f["error"] = None
            return False
        if len(key) == 1 and key.isprintable():
            if kind == "int" and not key.isdigit():
                return False
            if len(field["value"]) < 200:
                field["value"] += key
                f["error"] = None
        return False

    # ------------------------------------------------------------------ #
    # data loading / background actions
    # ------------------------------------------------------------------ #

    def _ensure_accounts_loaded(self, max_age=30):
        if self._accounts_loading:
            return
        if self.accounts_loaded and (time.time() - self.accounts_loaded_at) < max_age:
            return
        self._refresh_accounts()

    def _refresh_accounts(self):
        if self._accounts_loading:
            return
        if not hasattr(self.client, "list_accounts"):
            return
        self._accounts_loading = True

        def work():
            return self.client.list_accounts(limit=500)

        def done(res, err):
            self._accounts_loading = False
            if err is not None:
                self.accounts_error = str(err)[:300]
                self._emit(logging.ERROR, "gagal memuat akun: %s" % self.accounts_error)
                return
            data = res if isinstance(res, dict) else {}
            self.accounts = list(data.get("accounts") or [])
            self.accounts_loaded = True
            self.accounts_loaded_at = time.time()
            self.accounts_error = None
            if self.accounts and self.sel_account >= len(self.accounts):
                self.sel_account = len(self.accounts) - 1

        self._run_bg("memuat akun", work, done)

    def _refresh_services_bg(self):
        if self.busy_label():
            return

        def work():
            self.worker.force_refresh_services()
            return True

        def done(res, err):
            if err is not None:
                self._emit(logging.ERROR, "gagal memuat layanan: %s" % str(err)[:200])

        self._run_bg("memuat layanan", work, done)

    def _service_rows(self):
        cached = list(getattr(self.worker, "_services_cache", []) or [])
        if not cached:
            cached = list(self.worker.peek_services(50) or [])
        return cached

    def _selected_service(self):
        rows = self._service_rows()
        if not rows:
            return None
        self.sel_service = max(0, min(self.sel_service, len(rows) - 1))
        return rows[self.sel_service]

    def _selected_service_platform(self):
        svc = self._selected_service()
        return (svc or {}).get("platform")

    def _move_service(self, delta):
        rows = self._service_rows()
        if not rows:
            return
        self.sel_service = (self.sel_service + delta) % len(rows)

    def _selected_account(self):
        if not self.accounts:
            return None
        self.sel_account = max(0, min(self.sel_account, len(self.accounts) - 1))
        return self.accounts[self.sel_account]

    def _move_account(self, delta):
        if not self.accounts:
            return
        self.sel_account = (self.sel_account + delta) % len(self.accounts)

    def _linked_counts(self):
        counts = {}
        for acc in self.accounts:
            if acc.get("status") != "active":
                continue
            plat = str(acc.get("platform") or "?")
            counts[plat] = counts.get(plat, 0) + 1
        return counts

    # ------------------------------------------------------------------ #
    # forms: open / change / submit
    # ------------------------------------------------------------------ #

    def _open_link_form(self, platform=None):
        platforms = self._platform_choices(platform)
        chosen = platform if platform in platforms else platforms[0]
        self.form = {
            "kind": "link",
            "title": "Hubungkan Akun Sosial",
            "subtitle": "Tambah & hubungkan akun ke API key. Akun aktif langsung siap mengerjakan tugas.",
            "fields": [
                {"key": "platform", "label": "Platform", "kind": "cycle",
                 "options": platforms, "value": chosen,
                 "hint": "Platform default untuk username polos (←/→ ubah)"},
                {"key": "usernames", "label": "Username / URL", "kind": "text",
                 "value": "", "placeholder": "@username, nama, atau link profil",
                 "hint": "Pisahkan dengan koma/spasi; URL profil platform lain terdeteksi otomatis"},
            ],
            "index": 0, "error": None,
        }

    def _platform_choices(self, preferred=None):
        seen = []
        for svc in self._service_rows():
            plat = str(svc.get("platform") or "").strip().lower()
            if plat and plat not in seen:
                seen.append(plat)
        for plat in sorted(KNOWN_PLATFORMS):
            if plat not in seen:
                seen.append(plat)
        pref = (preferred or "").strip().lower()
        if pref and pref not in seen:
            seen.insert(0, pref)
        return seen

    def _open_unlink_form(self):
        acc = self._selected_account()
        if not acc:
            self._emit(logging.WARNING, "belum ada akun terhubung untuk dilepas")
            return
        label = "@%s (%s)" % (acc.get("username", "?"), acc.get("platform", "?"))
        self.form = {
            "kind": "unlink",
            "title": "Lepas Akun",
            "subtitle": "Akun yang dilepas tidak lagi mengerjakan tugas untuk API key ini.",
            "fields": [
                {"key": "confirm", "label": "Lepas " + label[:24], "kind": "confirm",
                 "options": ["Tidak", "Ya"], "value": "Tidak",
                 "hint": "Tekan y untuk ya / n untuk batal / ←→ lalu Enter"},
            ],
            "index": 0, "error": None,
            "meta": {"platform": acc.get("platform"), "username": acc.get("username")},
        }

    @staticmethod
    def _mode_labels():
        return ["alias (plus addressing)", "real (email asli - 1 akun)",
                "domain (catch-all)", "list (file)"]

    def _email_source_meta(self, mode_value):
        mode = (mode_value or "").split()[0]
        if mode == "domain":
            return "Domain", "catch-all.example.com", "Email dibuat acak @domain catch-all milikmu"
        if mode == "list":
            return "File email", "emails.txt", "Satu email per baris di file daftar"
        if mode == "real":
            return "Email asli", "nama@gmail.com", "Dipakai apa adanya tanpa +tag (hanya 1 akun)"
        return "Email dasar", "nama@gmail.com", "Plus addressing otomatis: nama+prs001@gmail.com"

    def _open_generate_form(self):
        if self.busy_label():
            self._emit(logging.WARNING, "masih ada proses berjalan: %s" % self.busy_label())
            return
        reg = self.cfg.section("registration")
        mode_key = str(reg.get("email_mode", "alias") or "alias").lower()
        mode_value = {
            "alias": self._mode_labels()[0],
            "real": self._mode_labels()[1],
            "domain": self._mode_labels()[2],
            "list": self._mode_labels()[3],
        }.get(mode_key, self._mode_labels()[0])
        source = {
            "alias": reg.get("email_base", ""),
            "real": reg.get("email_base", ""),
            "domain": reg.get("email_domain", ""),
            "list": reg.get("email_list_file", "emails.txt"),
        }.get(mode_key, "")
        label, placeholder, _ = self._email_source_meta(mode_value)
        fields = [
            {"key": "count", "label": "Jumlah", "kind": "int",
             "value": str(reg.get("count", 1) or 1), "placeholder": "1",
             "hint": "Jumlah akun baru yang dibuat (1–50)"},
            {"key": "mode", "label": "Mode email", "kind": "cycle",
             "options": self._mode_labels(), "value": mode_value,
             "hint": "Cara membuat alamat email untuk akun baru"},
            {"key": "email_source", "label": label, "kind": "text",
             "value": str(source or ""), "placeholder": placeholder,
             "hint": self._email_source_meta(mode_value)[2]},
            {"key": "prefix", "label": "Prefix user", "kind": "text",
             "value": str(reg.get("username_prefix", "user") or "user"), "placeholder": "user",
             "hint": "Username = prefix + huruf/acak, 3–30 karakter"},
            {"key": "referral", "label": "Referral", "kind": "text",
             "value": str(reg.get("referral_code", "") or ""), "placeholder": "(opsional)",
             "hint": "Opsional — 10% komisi dari tugas akun yang direferalkan"},
            {"key": "verify", "label": "Verifikasi", "kind": "cycle",
             "options": ["none", "imap"], "value": str(reg.get("verify", "none") or "none").lower(),
             "hint": "imap: link verifikasi diambil otomatis via IMAP"},
            {"key": "browser", "label": "Browser", "kind": "cycle",
             "options": ["Tampil (auto Turnstile)", "Headless"], "value": "Tampil (auto Turnstile)",
             "hint": "Tampil disarankan: Turnstile live lebih andal & bisa diselesaikan manual"},
            {"key": "claim", "label": "Auto API key", "kind": "cycle",
             "options": ["Ya", "Tidak"],
             "value": "Ya" if reg.get("claim_api_key", True) else "Tidak",
             "hint": "Setelah daftar: login, klik 'Buat kunci', simpan token ke config.json"},
        ]
        self.form = {
            "kind": "generate",
            "title": "Generate Akun PR.SOCIAL",
            "subtitle": "Auto-registrasi + Cloudflare Turnstile otomatis (Playwright Chromium) + auto-claim API key.",
            "fields": fields,
            "index": 0, "error": None,
        }
        if self.form["fields"][5]["value"] == "imap":
            self._apply_imap_fields(self.form)

    def _apply_imap_fields(self, form):
        fields = form["fields"]
        keys = {f["key"] for f in fields}
        imap = self.cfg.section("registration").get("imap") or {}
        additions = [
            {"key": "imap_host", "label": "IMAP host", "kind": "text",
             "value": str(imap.get("host") or ""), "placeholder": "imap.gmail.com",
             "hint": "Host IMAP untuk mengambil email verifikasi"},
            {"key": "imap_user", "label": "IMAP user", "kind": "text",
             "value": str(imap.get("user") or ""), "placeholder": "nama@gmail.com",
             "hint": "Biasanya alamat Gmail dasar (bukan alamat plus-alias)"},
            {"key": "imap_password", "label": "IMAP pass", "kind": "text", "mask": True,
             "value": str(imap.get("password") or ""), "placeholder": "app password",
             "hint": "App password IMAP (disimpan hanya di memori sesi TUI ini)"},
        ]
        for item in additions:
            if item["key"] not in keys:
                fields.append(item)

    def _remove_imap_fields(self, form):
        form["fields"] = [f for f in form["fields"]
                          if f["key"] not in ("imap_host", "imap_user", "imap_password")]
        if form["index"] >= len(form["fields"]):
            form["index"] = max(0, len(form["fields"]) - 1)

    def _on_form_change(self, field):
        form = self.form
        if form is None:
            return
        if form.get("kind") == "generate" and field["key"] == "mode":
            label, placeholder, hint = self._email_source_meta(field["value"])
            for item in form["fields"]:
                if item["key"] == "email_source":
                    item["label"] = label
                    item["placeholder"] = placeholder
                    item["hint"] = hint
        elif form.get("kind") == "generate" and field["key"] == "verify":
            if field["value"] == "imap":
                self._apply_imap_fields(form)
            else:
                self._remove_imap_fields(form)

    def _form_values(self):
        return {f["key"]: f["value"] for f in self.form["fields"]}

    def _form_error(self, msg):
        if self.form is not None:
            self.form["error"] = msg

    def _submit_form(self):
        form = self.form
        if form is None:
            return False
        if form["kind"] == "link":
            return self._submit_link(form)
        if form["kind"] == "unlink":
            return self._submit_unlink(form)
        if form["kind"] == "generate":
            return self._submit_generate(form)
        self.form = None
        return False

    def _submit_link(self, form):
        vals = self._form_values()
        platform = vals.get("platform") or "instagram"
        raw = (vals.get("usernames") or "").strip()
        if not raw:
            self._form_error("Masukkan minimal satu username atau link profil.")
            return False
        tokens = []
        for part in raw.replace("\n", ",").replace(";", ",").split(","):
            tokens.extend(part.split())
        groups = {}
        for tok in tokens:
            detected = detect_platform(tok) or platform
            name = normalize_token(tok)
            if not name:
                continue
            groups.setdefault(detected, []).append(name)
        if not groups:
            self._form_error("Username tidak valid — contoh: @akun atau https://tiktok.com/@akun")
            return False
        total = sum(len(v) for v in groups.values())
        self.form = None
        self.link_result = None

        def work():
            results = {}
            for plat, names in groups.items():
                results[plat] = self.client.add_accounts(plat, names)
            return results

        def done(results, err):
            if err is not None:
                msg = str(err)[:300]
                self.link_result = ["Gagal menghubungkan akun: " + msg]
                self._emit(logging.ERROR, "link akun gagal: %s" % msg)
                return
            lines = []
            for plat, payload in (results or {}).items():
                data = payload if isinstance(payload, dict) else {}
                parts = ["+%s baru" % int(data.get("added", 0) or 0),
                         "%s reaktivasi" % int(data.get("reactivated", 0) or 0),
                         "%s sudah milikmu" % int(data.get("already_yours", 0) or 0)]
                if data.get("check_queued"):
                    parts.append("%s check" % data.get("check_queued"))
                if data.get("total_active") is not None:
                    parts.append("total aktif %s" % data.get("total_active"))
                line = "%s: %s" % (plat, " · ".join(parts))
                extras = []
                for key, label in (("on_site", "terhubung ke profil web (lepas dulu)"),
                                   ("taken", "sudah dipakai"), ("invalid", "invalid"),
                                   ("limit_reached", "limit tercapai")):
                    val = data.get(key) or []
                    if val:
                        shown = ", ".join(str(x) for x in val[:4])
                        if len(val) > 4:
                            shown += "…"
                        extras.append("%s: %s" % (label, shown))
                if extras:
                    line += " — " + "; ".join(extras)
                lines.append(line)
            self.link_result = lines
            self._emit(logging.INFO, "link %d akun selesai: %s"
                       % (total, " | ".join(lines))[:500])
            self._refresh_accounts()

        self._emit(logging.INFO, "menghubungkan %d akun: %s"
                   % (total, ", ".join("%s×%d" % (p, len(n)) for p, n in groups.items())))
        self._run_bg("menghubungkan akun", work, done)
        return False

    def _submit_unlink(self, form):
        vals = self._form_values()
        choice = vals.get("confirm", "Tidak")
        meta = form.get("meta") or {}
        if choice != "Ya":
            self.form = None
            self._emit(logging.INFO, "lepas akun dibatalkan")
            return False
        platform = meta.get("platform")
        username = meta.get("username")
        self.form = None
        if not platform or not username:
            return False

        def work():
            return self.client.unlink_accounts(platform, [username])

        def done(res, err):
            if err is not None:
                msg = str(err)[:300]
                self.link_result = ["Gagal melepas @%s: %s" % (username, msg)]
                self._emit(logging.ERROR, "unlink @%s gagal: %s" % (username, msg))
                return
            line = "Akun @%s (%s) dilepas." % (username, platform)
            if isinstance(res, dict) and res.get("unlinked") is not None:
                line += " unlinked=%s" % res.get("unlinked")
            self.link_result = [line]
            self._emit(logging.INFO, line)
            self._refresh_accounts()

        self._emit(logging.INFO, "melepas akun @%s (%s)" % (username, platform))
        self._run_bg("melepas akun", work, done)
        return False

    def _submit_generate(self, form):
        vals = self._form_values()
        try:
            count = int(str(vals.get("count") or "1").strip())
        except ValueError:
            self._form_error("Jumlah akun harus angka 1–50.")
            return False
        if count < 1 or count > 50:
            self._form_error("Jumlah akun harus 1–50.")
            return False
        mode = (vals.get("mode") or "alias").split()[0]
        source = (vals.get("email_source") or "").strip()
        if mode in ("alias", "real"):
            if not source or "@" not in source:
                self._form_error("Email dasar wajib diisi, contoh: nama@gmail.com")
                return False
            if mode == "real" and count > 1:
                self._form_error("Mode email asli hanya untuk 1 akun — pilih plus addressing untuk banyak akun.")
                return False
        elif mode == "domain":
            source = source.lstrip("@").strip()
            if not source:
                self._form_error("Domain catch-all wajib diisi, contoh: mail.domainmu.com")
                return False
        else:
            if not source:
                source = "emails.txt"
            if not os.path.exists(source):
                self._form_error("File daftar email tidak ditemukan: %s" % source)
                return False
        verify = vals.get("verify") or "none"
        imap_updates = None
        if verify == "imap":
            host = (vals.get("imap_host") or "").strip()
            user = (vals.get("imap_user") or "").strip()
            password = vals.get("imap_password") or ""
            if not host or not user or not password:
                self._form_error("IMAP host, user, dan password wajib diisi untuk verifikasi imap.")
                return False
            imap_updates = {"host": host, "user": user, "password": password}
        prefix = (vals.get("prefix") or "user").strip() or "user"
        referral = (vals.get("referral") or "").strip()
        browser = vals.get("browser") or "Tampil (auto Turnstile)"
        headed = not browser.startswith("Headless")
        claim = (vals.get("claim") or "Ya") == "Ya"
        try:
            import playwright.sync_api  # noqa: F401
        except ImportError:
            self._form_error("Playwright belum terpasang: pip install playwright && playwright install chromium")
            return False
        if self.busy_label():
            self._form_error("Masih ada proses berjalan: %s" % self.busy_label())
            return False

        reg = self.cfg.data.setdefault("registration", {})
        reg["count"] = count
        reg["username_prefix"] = prefix
        reg["email_mode"] = mode
        if mode in ("alias", "real"):
            reg["email_base"] = source
        elif mode == "domain":
            reg["email_domain"] = source
        else:
            reg["email_list_file"] = source
        reg["referral_code"] = referral
        reg["verify"] = verify
        reg["captcha"] = "browser"
        reg["browser_headless"] = not headed
        reg["claim_api_key"] = claim
        if imap_updates:
            imap_cfg = reg.setdefault("imap", {"host": "", "port": 993, "user": "", "password": ""})
            imap_cfg.update(imap_updates)
            imap_cfg.setdefault("port", 993)
        self.form = None
        self.gen_state = {
            "running": True, "started": time.time(), "elapsed": 0.0,
            "records": [], "error": None, "done": False,
            "token_msg": None, "last_token": None,
            "headed": headed, "count": count,
        }
        self._emit(logging.INFO,
                   "generate %d akun — email=%s, verifikasi=%s, browser=%s"
                   % (count, mode, verify, "tampil" if headed else "headless"))

        def work():
            from .register import run_registration
            return run_registration(self.cfg, dry_run=False)

        def done(records, err):
            state = self.gen_state
            if not state:
                return
            state["running"] = False
            state["elapsed"] = time.time() - state["started"]
            if err is not None:
                state["error"] = str(err)[:400]
                self._emit(logging.ERROR, "generate gagal: %s" % state["error"])
                state["done"] = True
                return
            records = list(records or [])
            state["records"] = records
            self.gen_records = records
            ok = sum(1 for r in records if r.get("status") == "registered")
            failed = sum(1 for r in records if r.get("status") == "failed")
            self._emit(logging.INFO, "generate selesai: %d berhasil, %d gagal (%.1fs)"
                       % (ok, failed, state["elapsed"]))
            try:
                self._sync_token_from_config()
            except Exception:  # noqa: BLE001
                pass
            token_recs = [r for r in records if r.get("api_token")]
            if token_recs:
                tok = token_recs[-1]["api_token"]
                state["last_token"] = tok
                active = self.cfg.get("api_token", "")
                if active == tok:
                    state["token_msg"] = "API key baru aktif & tersimpan di config.json (%s)" % _mask(tok)
                else:
                    state["token_msg"] = ("API key akun baru: %s — token aktif di config.json tetap; "
                                          "tekan t untuk memakai token baru" % _mask(tok))
                self._emit(logging.INFO, state["token_msg"])
            else:
                pending = [r for r in records if r.get("api_key_status")]
                if pending:
                    state["token_msg"] = ("API key belum terbit untuk akun baru (%s)"
                                          % pending[-1].get("api_key_status"))
            state["done"] = True

        self._run_bg("generate akun", work, done)
        return False

    def _sync_token_from_config(self):
        path = getattr(self.cfg, "path", None)
        if not path or not os.path.exists(path):
            return None
        try:
            with open(path, encoding="utf-8") as fh:
                data = json.load(fh)
        except (OSError, ValueError):
            return None
        token = str((data or {}).get("api_token") or "").strip()
        if token and token != self.cfg.get("api_token", ""):
            self.cfg.data["api_token"] = token
            try:
                self.client.token = token
            except Exception:  # noqa: BLE001
                pass
            return token
        return None

    def _latest_token_record(self):
        recs = list(self.gen_records or [])
        if not recs:
            recs = list(self.history_records or [])
        for rec in reversed(recs):
            if rec.get("api_token"):
                return rec
        return None

    def _activate_latest_token(self):
        rec = self._latest_token_record()
        if not rec:
            self._emit(logging.WARNING, "belum ada API key dari akun hasil generate")
            return
        token = rec["api_token"]
        from .keyflow import update_config_token
        path = getattr(self.cfg, "path", None) or "config.json"
        status = update_config_token(path, token, overwrite=True)
        if status == "updated":
            self.cfg.data["api_token"] = token
            try:
                self.client.token = token
            except Exception:  # noqa: BLE001
                pass
            self._emit(logging.INFO, "token aktif diganti ke %s (%s)" % (_mask(token), path))
            if self.gen_state:
                self.gen_state["token_msg"] = "Token aktif sekarang: %s (%s)" % (_mask(token), path)
        else:
            self._emit(logging.ERROR, "gagal menyimpan token: %s" % status)

    # ------------------------------------------------------------------ #
    # rendering: common pieces
    # ------------------------------------------------------------------ #

    def render(self):
        cols, rows = self.size
        root = Layout()
        if cols >= 98:
            side_w = 26 if cols >= 124 else 22
            root.split_row(
                Layout(self._render_sidebar(side_w, rows), name="sidebar", size=side_w),
                Layout(self._render_main(cols - side_w, rows), name="main"),
            )
        else:
            root.split_column(
                Layout(self._render_topbar(cols), name="top", size=3),
                Layout(self._render_main(cols, rows - 3), name="main"),
            )
        return root

    def _status_parts(self):
        paused = self.worker.is_paused()
        pill = "[PAUSED]" if paused else "[RUNNING]"
        style = "bold " + (AMBER if paused else GREEN)
        return pill, style

    def _page_meta(self):
        if self.view == "dashboard":
            return "Dashboard", "Ringkasan worker & earnings"
        if self.view == "accounts":
            return "Akun Sosial", "Tambah, hubungkan & kelola akun untuk tugas"
        if self.view == "services":
            return "Tugas & Layanan", "Layanan tersedia + akun terhubung per platform"
        if self.view == "generate":
            return "Generate Akun", "Auto-registrasi + captcha otomatis + API key"
        return "Bantuan", "Panduan menu & shortcut"

    def _render_sidebar(self, width, height):
        inner = max(10, width - 4)
        paused = self.worker.is_paused()
        lines = []

        def line(text="", style=""):
            lines.append(Text(_short(text, inner).ljust(inner), style=style, no_wrap=True))

        line("PR.SOCIAL WORKER", "bold " + CYAN)
        line("v" + __version__ + " · automation", FAINT)
        line("")
        line("MENU", "bold " + FAINT)
        for idx, (key, view, label, _desc) in enumerate(VIEWS):
            active = view == self.view
            marker = "▸ " if active else "  "
            text = ("%s%s  %s" % (marker, key, label)).ljust(inner)
            lines.append(Text(_short(text, inner), style=FOCUS if active else TEXT, no_wrap=True))
        line("")
        line("STATUS", "bold " + FAINT)
        line(("● " if not paused else "● ") + ("Paused" if paused else "Running"),
             "bold " + (AMBER if paused else GREEN))
        line("Mode      " + str(self.mode), MUTED)
        strat = str(self.cfg.get("batch.strategy", "round_robin"))
        line("Strategy", FAINT)
        line(strat, "bold " + PURPLE)
        if self.accounts_loaded:
            line("Akun API  %d" % len(self.accounts), MUTED)
        if self.busy_label():
            line("Proses    aktif", AMBER)
        line("")
        line("SHORTCUT", "bold " + FAINT)
        line("←/→  pindah menu", MUTED)
        line("1-5  pilih menu", MUTED)
        line("p pause  q quit", MUTED)
        max_lines = max(1, height - 2)
        lines = lines[:max_lines]
        out = Text()
        for i, item in enumerate(lines):
            if i:
                out.append("\n")
            out.append_text(item)
        return Panel(out, box=box.ROUNDED, border_style=BORDER, padding=(0, 1))

    def _render_topbar(self, width):
        status, style = self._status_parts()
        top = Table.grid(expand=True)
        top.add_column(ratio=1)
        top.add_column(justify="right", no_wrap=True)
        top.add_row(Text.assemble(("PR.SOCIAL WORKER", "bold " + CYAN),
                                  ("  v" + __version__, FAINT)),
                    Text(status, style=style))
        tabs = Text(no_wrap=True, overflow="ellipsis")
        for idx, (_key, view, label, _desc) in enumerate(VIEWS):
            active = view == self.view
            tabs.append(" %d %s " % (idx + 1, label),
                        style=FOCUS if active else MUTED)
            tabs.append(" ", style="")
        return Group(top, tabs, Text("─" * width, style=RULE, no_wrap=True))

    def _render_header(self, width):
        title, subtitle = self._page_meta()
        status, style = self._status_parts()
        if self.view == "dashboard":
            up = int(self.worker.stats.uptime())
            hours, rem = divmod(up, 3600)
            minutes, seconds = divmod(rem, 60)
            right_plain = "%s · mode %s · up %02d:%02d:%02d" % (
                status, self.mode, hours, minutes, seconds)
            right = Text(right_plain, style=style, no_wrap=True)
            left_plain = "%s   %s" % (title, subtitle)
            left = Text(_short(left_plain, max(8, width - len(right_plain) - 2)),
                        style="bold " + TEXT, no_wrap=True)
            left.stylize(MUTED, len(title), len(left_plain))
        else:
            pill = self.busy_label() or (self.gen_state or {}).get("running") and "generate…"
            right_plain = ""
            if pill:
                right_plain = "⟳ " + str(pill)
                right = Text(_short(right_plain, 28), style="bold " + AMBER, no_wrap=True)
            else:
                right = Text("")
            left_plain = "%s   %s" % (title, subtitle)
            left = Text(_short(left_plain, max(8, width - (len(right_plain) + 2))),
                        style="bold " + TEXT, no_wrap=True)
            left.stylize(MUTED, len(title), len(left_plain))
        grid = Table.grid(expand=True)
        grid.add_column(ratio=1)
        grid.add_column(justify="right", no_wrap=True)
        grid.add_row(left, right)
        return Group(grid, Text("─" * width, style=RULE, no_wrap=True))

    def _render_footer(self, width):
        if self.form is not None:
            hint = "↑/↓ pindah field  ·  ←/→ ubah opsi  ·  Enter lanjut/simpan  ·  Esc batal"
        elif self.view == "dashboard":
            hint = ("←/→ menu  ·  1-5 pilih  ·  p pause/resume  ·  s strategy  ·  "
                    "r refresh  ·  q quit")
        elif self.view == "accounts":
            hint = ("←/→ menu  ·  ↑/↓ pilih akun  ·  a hubungkan akun  ·  u lepas  ·  "
                    "r muat ulang  ·  q quit")
        elif self.view == "services":
            hint = ("←/→ menu  ·  ↑/↓ pilih layanan  ·  a hubungkan akun  ·  "
                    "r refresh  ·  q quit")
        elif self.view == "generate":
            hint = ("←/→ menu  ·  g / Enter form generate  ·  t pakai token terbaru  ·  "
                    "q quit")
        else:
            hint = "←/→ menu  ·  1-5 pilih menu  ·  q quit"
        text = " " + hint
        return Text(_short(text, max(10, width)), style=MUTED, no_wrap=True)

    def _render_main(self, width, height):
        body_h = max(1, height - 3)
        layout = Layout()
        layout.split_column(
            Layout(self._render_header(width), name="header", size=2),
            Layout(self._render_body(width, body_h), name="body"),
            Layout(self._render_footer(width), name="footer", size=1),
        )
        return layout

    def _render_body(self, width, height):
        if self.form is not None:
            return self._render_form(width, height)
        if self.view == "dashboard":
            return self._render_dashboard(width, height)
        if self.view == "accounts":
            return self._render_accounts(width, height)
        if self.view == "services":
            return self._render_services(width, height)
        if self.view == "generate":
            return self._render_generate(width, height)
        return self._render_help(width, height)

    @staticmethod
    def _panel(title, renderable, border=BORDER, padding=(0, 1)):
        return Panel(renderable, title=Text(title, style="bold " + TEXT),
                     title_align="left", box=box.ROUNDED,
                     border_style=border, padding=padding)

    # ------------------------------------------------------------------ #
    # dashboard
    # ------------------------------------------------------------------ #

    def _render_kpis(self, width, body_h, today, session, all_time, goal):
        if body_h < 12:
            text = Text.assemble(
                ("EARNINGS  ", "bold " + CYAN), ("Today $%.4f" % today, "bold " + GREEN),
                ("  ·  Session $%.4f" % session, MUTED),
                ("  ·  All-time $%.4f" % all_time, MUTED))
            if goal > 0:
                text.append("  ·  Goal $%.2f (%.0f%%)" % (goal, min(today / goal, 1) * 100),
                            style=MUTED)
            return self._panel("EARNINGS", Text(_short(text.plain, max(10, width - 4)),
                                                style=TEXT, no_wrap=True),
                               border=CYAN), 3
        ncols = 4 if (width >= 88 or (body_h < 20 and width >= 64)) else 2

        def card(title, label, big, sub, accent, border):
            content = Text()
            content.append(label + "\n", style=MUTED)
            content.append(big + "\n", style="bold " + accent)
            content.append(sub, style=FAINT)
            return Panel(content, title=Text(title, style="bold " + TEXT),
                         title_align="left", box=box.ROUNDED,
                         border_style=border, padding=(0, 1), height=5)

        if goal > 0:
            frac = min(today / goal, 1.0) if goal else 0.0
            filled = int(round(frac * 10))
            bar = "█" * filled + "░" * (10 - filled)
            goal_label = "Goal $%.2f" % goal
            goal_big = "%.0f%%" % (frac * 100)
            goal_sub = "%s  $%.4f" % (bar, today)
        else:
            goal_label = "Goal"
            goal_big = "—"
            goal_sub = "belum ada target harian"

        compact = width < 88
        cards = [
            card("EARNINGS", "Today", "$%.4f" % today, "hari ini (UTC)",
                 GREEN, GREEN),
            card("Session", "Session", "$%.4f" % session,
                 ("%d ok · %d err" if compact else "%d settled · %d error")
                 % (self.worker.stats.orders_settled, self.worker.stats.errors),
                 CYAN, BORDER),
            card("All-time", "All-time", "$%.4f" % all_time, "sejak mulai",
                 PURPLE, BORDER),
            card("Goal", goal_label, goal_big,
                 (bar if compact else goal_sub) if goal > 0 else goal_sub,
                 AMBER if goal > 0 else FAINT, AMBER if goal > 0 else BORDER),
        ]
        grid = Table.grid(expand=True, padding=(0, 1))
        if ncols == 4:
            for _ in range(4):
                grid.add_column(ratio=1)
            grid.add_row(*cards)
            return grid, 5
        grid.add_column(ratio=1)
        grid.add_column(ratio=1)
        grid.add_row(cards[0], cards[1])
        grid.add_row(cards[2], cards[3])
        return grid, 10

    def _modes_table(self):
        table = Table(box=box.SIMPLE_HEAD, show_edge=False, pad_edge=False,
                      expand=True, header_style="bold " + MUTED, border_style=RULE)
        table.add_column("mode", style="bold " + TEXT, no_wrap=True, overflow="ellipsis")
        table.add_column("state", no_wrap=True, overflow="ellipsis")
        table.add_column("cycles", justify="right", no_wrap=True)
        table.add_column("last", justify="right", no_wrap=True, style=FAINT)
        now = time.time()
        paused = self.worker.is_paused()
        for name in ("batch", "single", "traffic"):
            enabled = bool(self.cfg.get("%s.enabled" % name, True))
            cycles = self.worker.mode_cycles.get(name, 0)
            last = self.worker.mode_last.get(name, 0)
            ago = "%ds ago" % int(now - last) if last else "—"
            if not enabled:
                state = Text("off", style=FAINT)
            elif paused:
                state = Text("● paused", style=AMBER)
            else:
                state = Text("● running", style=GREEN)
            table.add_row(name, state, str(cycles), ago)
        return table

    def _feed_renderable(self, max_lines):
        lines = self.feed.snapshot()
        if not lines:
            return Text("waiting for activity…", style=FAINT)
        lines = lines[-max_lines:]
        out = Text(no_wrap=True, overflow="ellipsis")
        colors = {"ERROR": RED, "WARNING": AMBER, "DEBUG": FAINT}
        for i, raw in enumerate(lines):
            if i:
                out.append("\n")
            parts = raw.split(" ", 2)
            if len(parts) == 3 and len(parts[0]) == 8 and ":" in parts[0]:
                stamp, level, msg = parts
                out.append(stamp + " ", style=FAINT)
                out.append(level.ljust(7) + " ", style="bold " + colors.get(level.strip(), CYAN))
                out.append(msg, style=TEXT)
            else:
                out.append(raw, style=TEXT)
        return out

    def _dashboard_accounts(self, max_rows):
        table = Table(box=box.SIMPLE_HEAD, show_edge=False, pad_edge=False,
                      expand=True, header_style="bold " + MUTED, border_style=RULE)
        table.add_column("account", style="bold " + TEXT, no_wrap=True, overflow="ellipsis")
        table.add_column("settled", justify="right", no_wrap=True)
        table.add_column("earned", justify="right", style=GREEN, no_wrap=True)
        seen = []
        for account, info in sorted(self.worker.stats.by_account.items(),
                                    key=lambda kv: -kv[1]["earned"]):
            if len(seen) >= max_rows:
                break
            table.add_row(account, str(info["settled"]), "$%.4f" % info["earned"])
            seen.append(account)
        if self.worker.store:
            for account, info in self.worker.store.top_accounts(max_rows + 6):
                if len(seen) >= max_rows:
                    break
                if account in seen:
                    continue
                table.add_row(account + " (all-time)", str(info["settled"]),
                              "$%.4f" % info["earned"])
                seen.append(account)
        if not seen:
            table.add_row(Text("no accounts yet", style=FAINT), "-", "-")
        return table

    def _services_table(self, rows, max_rows, width, selected=None, linked=None):
        table = Table(box=box.SIMPLE_HEAD, show_edge=False, pad_edge=False,
                      expand=True, header_style="bold " + MUTED, border_style=RULE)
        table.add_column("id", justify="right", no_wrap=True, style="bold " + TEXT)
        table.add_column("platform", no_wrap=True, overflow="ellipsis")
        if width >= 32:
            table.add_column("action", no_wrap=True, overflow="ellipsis")
        if width >= 28:
            table.add_column("reward $", justify="right", no_wrap=True, style=GREEN)
        if width >= 42:
            table.add_column("available", justify="right", no_wrap=True)
        if linked is not None and width >= 48:
            table.add_column("akun", justify="right", no_wrap=True)
        if width >= 62:
            table.add_column("delay", justify="right", no_wrap=True, style=FAINT)
        for idx, svc in enumerate(rows[:max_rows]):
            is_sel = selected is not None and idx == selected
            style = SELECT if is_sel else TEXT
            plat = str(svc.get("platform", "?"))
            cells = [Text(str(svc.get("service_id", "?")), style=style, no_wrap=True),
                     Text(plat, style=style, no_wrap=True, overflow="ellipsis")]
            if width >= 32:
                cells.append(Text(str(svc.get("action", "?")), style=style, no_wrap=True,
                                  overflow="ellipsis"))
            if width >= 28:
                cells.append(Text("%.4f" % float(svc.get("reward") or 0), style=style))
            if width >= 42:
                cells.append(Text(str(svc.get("available", 0)), style=style))
            if linked is not None and width >= 48:
                cells.append(Text(str(linked.get(plat, 0)), style=style))
            if width >= 62:
                cells.append(Text(str(svc.get("delay", "-")), style=style))
            table.add_row(*cells)
        return table

    def _render_dashboard(self, width, height):
        w = self.worker
        st = w.stats
        store = w.store
        today = store.today_earned() if store else st.earnings
        all_time = store.all_time().get("earned", 0.0) if store else st.earnings
        goal = float(self.cfg.get("goal.daily_usd", 0) or 0)
        kpi_render, kpi_h = self._render_kpis(width, height, today, st.earnings, all_time, goal)
        body_h = max(1, height - kpi_h)
        kpi_panel = kpi_render if kpi_h <= 3 else Panel(
            kpi_render, box=box.ROUNDED, border_style=RULE, padding=(0, 0))
        if kpi_h <= 3:
            kpi_slot = Layout(kpi_render, name="kpis", size=kpi_h)
        else:
            # kpi cards are individual panels already; do not wrap them again
            kpi_slot = Layout(kpi_render, name="kpis", size=kpi_h)
        del kpi_panel
        body = Layout()
        body.name = "dashboard-body"
        if body_h < 4:
            body.split_column(Layout(self._panel(
                "LIVE FEED", self._feed_renderable(max(1, body_h - 2))), name="feed"))
            main = Layout()
            main.split_column(kpi_slot, Layout(body, name="body"))
            return main

        feed_rows = max(1, body_h - 2)
        if width >= 84 and body_h >= 14:
            mid_h = max(7, int(body_h * 0.52))
            bottom_h = max(5, body_h - mid_h)
            remaining = body_h - mid_h - bottom_h
            if remaining > 0:
                mid_h += remaining
            mid = Layout()
            mid.split_row(
                Layout(self._panel("MODES", self._modes_table(), border=RULE),
                       name="modes", ratio=38),
                Layout(self._panel("LIVE FEED", self._feed_renderable(max(1, mid_h - 2)),
                                   border=RULE), name="feed", ratio=62),
            )
            acc_rows = max(1, bottom_h - 4)
            svc_rows = max(1, min(len(w.peek_services(12) or []), bottom_h - 4))
            half_w = max(20, int((width - 1) / 2) - 4)
            bottom = Layout()
            bottom.split_row(
                Layout(self._panel("ACCOUNTS", self._dashboard_accounts(acc_rows),
                                   border=RULE), name="accounts", ratio=50),
                Layout(self._panel(
                    "SERVICES",
                    self._services_table(w.peek_services(12), svc_rows, half_w)
                    if w.peek_services(12) else
                    Text("no services cached yet", style=FAINT),
                    border=RULE), name="services", ratio=50),
            )
            body.split_column(Layout(mid, name="mid", ratio=mid_h),
                              Layout(bottom, name="bottom", ratio=bottom_h))
        elif width >= 64:
            modes_h = 6 if body_h >= 11 else 5
            feed_h = max(3, body_h - modes_h)
            body.split_column(
                Layout(self._panel("MODES", self._modes_table(), border=RULE),
                       name="modes", size=modes_h),
                Layout(self._panel("LIVE FEED", self._feed_renderable(max(1, feed_h - 2)),
                                   border=RULE), name="feed", size=feed_h),
            )
        else:
            body.split_column(
                Layout(self._panel("LIVE FEED", self._feed_renderable(max(1, body_h - 2)),
                                   border=RULE), name="feed"),
            )
        main = Layout()
        main.split_column(kpi_slot, Layout(body, name="body"))
        del feed_rows
        return main

    # ------------------------------------------------------------------ #
    # accounts view
    # ------------------------------------------------------------------ #

    def _link_result_panel(self):
        lines = self.link_result or []
        content = _text_lines([Text(_short(x, 400), style=TEXT) for x in lines])
        return self._panel("HASIL HUBUNGKAN", content, border=GREEN)

    def _render_accounts(self, width, height):
        summary_h = 4
        result_h = min(5, len(self.link_result or []) + 2) if self.link_result else 0
        table_h = max(3, height - summary_h - result_h)
        counts = {"active": 0, "unlinked": 0, "banned": 0}
        for acc in self.accounts:
            st = str(acc.get("status") or "active")
            counts[st] = counts.get(st, 0) + 1
        if self.accounts_error:
            lines = [Text("Gagal memuat akun: " + _short(self.accounts_error, width - 8),
                          style=RED),
                     Text("Tekan r untuk mencoba lagi.", style=MUTED)]
        elif self._accounts_loading:
            spin = SPIN[int(time.time() * 10) % len(SPIN)]
            lines = [Text("%s Memuat daftar akun…" % spin, style=AMBER),
                     Text("Mengambil dari API /accounts", style=FAINT)]
        elif not self.accounts_loaded:
            lines = [Text("Belum dimuat — tekan r untuk memuat akun.", style=MUTED),
                     Text("Tekan a untuk langsung menghubungkan akun baru.", style=FAINT)]
        else:
            upd = datetime.fromtimestamp(self.accounts_loaded_at).strftime("%H:%M:%S")
            lines = [Text.assemble(
                ("Total ", MUTED), (str(len(self.accounts)), "bold " + TEXT),
                ("  ·  active ", MUTED), (str(counts.get("active", 0)), "bold " + GREEN),
                ("  ·  unlinked ", MUTED), (str(counts.get("unlinked", 0)), "bold " + AMBER),
                ("  ·  banned ", MUTED), (str(counts.get("banned", 0)), "bold " + RED),
                ("    diperbarui " + upd, FAINT)),
                Text(_short("a hubungkan akun · u lepas akun terpilih · ↑/↓ pilih baris",
                            width - 6), style=FAINT)]
        summary = self._panel("AKUN TERHUBUNG", _text_lines(lines), border=CYAN)

        acc = self._selected_account()
        if self.accounts_error or not self.accounts_loaded or not self.accounts:
            if self.accounts_loaded and not self.accounts:
                body = Text("Belum ada akun terhubung.\n\n"
                            "Tekan a untuk menambah & menghubungkan akun (username atau link profil).",
                            style=MUTED)
            elif self.accounts_error:
                body = Text("Tidak bisa menampilkan akun.\nTekan r untuk muat ulang.",
                            style=MUTED)
            else:
                body = Text("Memuat data akun…", style=FAINT)
            table_panel = self._panel("Daftar Akun", body)
        else:
            rows_max = max(1, table_h - 4)
            total = len(self.accounts)
            idx = max(0, min(self.sel_account, total - 1))
            sel_idx = idx
            start = 0
            if total > rows_max:
                start = max(0, min(idx - rows_max // 2, total - rows_max))
            visible = self.accounts[start:start + rows_max]
            table = Table(box=box.SIMPLE_HEAD, show_edge=False, pad_edge=False,
                          expand=True, header_style="bold " + MUTED, border_style=RULE)
            table.add_column("platform", no_wrap=True, overflow="ellipsis")
            table.add_column("username", no_wrap=True, overflow="ellipsis")
            if width >= 44:
                table.add_column("status", no_wrap=True)
            if width >= 56:
                table.add_column("check", no_wrap=True, overflow="ellipsis")
            if width >= 68:
                table.add_column("followers", justify="right", no_wrap=True)
            if width >= 90:
                table.add_column("posts", justify="right", no_wrap=True)
                table.add_column("tasks", justify="right", no_wrap=True)
            for off, item in enumerate(visible):
                absolute = start + off
                is_sel = absolute == sel_idx
                style = SELECT if is_sel else TEXT
                status = str(item.get("status") or "?")
                cells = [
                    Text(str(item.get("platform") or "?"), style=style, no_wrap=True,
                         overflow="ellipsis"),
                    Text("@" + str(item.get("username") or "?"), style=style, no_wrap=True,
                         overflow="ellipsis"),
                ]
                if width >= 44:
                    st_style = SELECT if is_sel else (
                        GREEN if status == "active" else AMBER if status == "unlinked" else RED)
                    cells.append(Text(status, style=st_style, no_wrap=True))
                if width >= 56:
                    cells.append(Text(str(item.get("check_status") or "-"), style=style,
                                      no_wrap=True, overflow="ellipsis"))
                if width >= 68:
                    cells.append(Text(str(item.get("followers", "-")), style=style))
                if width >= 90:
                    cells.append(Text(str(item.get("posts", "-")), style=style))
                    cells.append(Text(str(item.get("tasks_completed", "-")), style=style))
                table.add_row(*cells)
            title = "Daftar Akun · %d" % total
            if total > rows_max:
                title += " · %d–%d" % (start + 1, start + len(visible))
            table_panel = self._panel(title, table)

        layout = Layout()
        children = [
            Layout(summary, name="summary", size=summary_h),
            Layout(table_panel, name="table", size=table_h),
        ]
        if self.link_result:
            children.append(Layout(self._link_result_panel(), name="result", size=result_h))
        layout.split_column(*children)
        return layout

    # ------------------------------------------------------------------ #
    # services / tasks view
    # ------------------------------------------------------------------ #

    def _render_services(self, width, height):
        rows = self._service_rows()
        if rows and self.sel_service >= len(rows):
            self.sel_service = len(rows) - 1
        selected = self._selected_service()
        if selected:
            sel_line = Text.assemble(
                ("Layanan: ", FAINT),
                ("#%s" % selected.get("service_id", "?"), "bold " + CYAN),
                ("  %s · %s" % (selected.get("platform", "?"), selected.get("action", "?")),
                 "bold " + TEXT),
                ("  ·  reward $%.4f" % float(selected.get("reward") or 0), GREEN),
                ("  ·  %s tersedia" % selected.get("available", 0), MUTED),
                ("  ·  delay %ss" % selected.get("delay", "-"), FAINT))
        else:
            sel_line = Text("Belum ada layanan dipilih — tekan r untuk refresh layanan.",
                            style=MUTED)
        if self.accounts_loaded:
            counts = self._linked_counts()
            active_total = sum(counts.values())
            parts = ["%s %d" % (plat, n) for plat, n in sorted(counts.items())]
            detail = ", ".join(parts[:6]) if parts else "belum ada akun aktif"
            acct_line = Text(_short("Akun aktif terhubung: %d (%s)" % (active_total, detail),
                                    width - 8), style=MUTED, no_wrap=True)
        elif self._accounts_loading:
            acct_line = Text("Memuat daftar akun terhubung…", style=FAINT)
        else:
            acct_line = Text("Data akun belum dimuat — buka menu Akun Sosial atau tekan a.",
                             style=FAINT)
        summary_h = 4
        summary = self._panel("RINGKASAN LAYANAN", _text_lines([sel_line, acct_line]),
                              border=CYAN)
        table_h = max(3, height - summary_h)
        if not rows:
            table_panel = self._panel(
                "Layanan Tersedia",
                Text("Belum ada layanan tersedia.\nTekan r untuk memuat ulang dari API.",
                     style=MUTED))
        else:
            rows_max = max(1, table_h - 4)
            total = len(rows)
            idx = max(0, min(self.sel_service, total - 1))
            start = 0
            if total > rows_max:
                start = max(0, min(idx - rows_max // 2, total - rows_max))
            visible = rows[start:start + rows_max]
            linked = self._linked_counts() if self.accounts_loaded else None
            table = self._services_table(visible, len(visible), width - 4,
                                         selected=idx - start, linked=linked)
            title = "Layanan Tersedia · %d" % total
            if total > rows_max:
                title += " · %d–%d" % (start + 1, start + len(visible))
            table_panel = self._panel(title, table)
        layout = Layout()
        layout.split_column(
            Layout(summary, name="summary", size=summary_h),
            Layout(table_panel, name="table", size=table_h),
        )
        return layout

    # ------------------------------------------------------------------ #
    # generate accounts view
    # ------------------------------------------------------------------ #

    def _gen_status_panel(self, width):
        gen = self.gen_state
        if not gen:
            return None
        lines = []
        if gen.get("running"):
            spin = SPIN[int(time.time() * 10) % len(SPIN)]
            elapsed = time.time() - gen.get("started", time.time())
            browser = "tampil" if gen.get("headed") else "headless"
            lines.append(Text("%s Sedang berjalan — %.1fs · %s akun"
                              % (spin, elapsed, gen.get("count", "?")),
                              style="bold " + AMBER))
            lines.append(Text("Browser %s — selesaikan Turnstile di jendela browser jika diminta."
                              % browser, style=MUTED))
            feed = self.feed.snapshot()
            if feed:
                lines.append(Text(_short("Log: " + feed[-1], width - 8), style=FAINT))
            else:
                lines.append(Text("Menunggu aktivitas pertama…", style=FAINT))
            border = AMBER
        elif gen.get("error"):
            lines.append(Text("Gagal: " + _short(gen["error"], width - 8),
                              style="bold " + RED))
            lines.append(Text("Periksa konfigurasi/Playwright lalu coba lagi dengan g.",
                              style=MUTED))
            border = RED
        else:
            recs = gen.get("records") or []
            ok = sum(1 for r in recs if r.get("status") == "registered")
            failed = sum(1 for r in recs if r.get("status") == "failed")
            lines.append(Text("Selesai dalam %.1fs · %d berhasil · %d gagal"
                              % (gen.get("elapsed", 0.0), ok, failed),
                              style="bold " + (GREEN if ok else AMBER)))
            if gen.get("token_msg"):
                lines.append(Text(_short(gen["token_msg"], width - 8),
                                  style=CYAN))
            feed = self.feed.snapshot()
            if feed:
                lines.append(Text(_short("Log: " + feed[-1], width - 8), style=FAINT))
            border = GREEN if ok else AMBER
        while len(lines) < 3:
            lines.append(Text(""))
        return self._panel("STATUS GENERATE", _text_lines(lines[:3]), border=border)

    def _render_generate(self, width, height):
        reg = self.cfg.section("registration")
        gen = self.gen_state
        mode_key = str(reg.get("email_mode", "alias") or "alias")
        source = {
            "alias": reg.get("email_base", ""),
            "real": reg.get("email_base", ""),
            "domain": reg.get("email_domain", ""),
            "list": reg.get("email_list_file", ""),
        }.get(mode_key, "")
        browser = "Headless" if reg.get("browser_headless", True) else "Tampil (auto Turnstile)"
        token = self.cfg.get("api_token", "")
        info_lines = [
            Text(_short("Auto-registrasi akun PR.SOCIAL + auto-solve Cloudflare Turnstile "
                        "(Playwright Chromium) + auto-claim API key.", width - 6),
                 style=MUTED),
            Text(_short("Mode email: %s (%s) · prefix: %s · verify: %s · browser: %s"
                        % (mode_key, source or "-", reg.get("username_prefix", "user"),
                           reg.get("verify", "none"), browser), width - 6),
                 style=TEXT),
            Text(_short("Output: %s · token aktif: %s · sesi: %s"
                        % (reg.get("output", "registered_accounts.json"), _mask(token),
                           reg.get("session_dir", "sessions")), width - 6),
                 style=FAINT),
        ]
        if gen and gen.get("running"):
            info_lines.append(Text(_short("Generate sedang berjalan — tunggu hingga selesai.",
                                          width - 6), style=AMBER))
        else:
            info_lines.append(Text(_short("Tekan g atau Enter untuk membuka form Generate Akun.",
                                          width - 6), style="bold " + CYAN))
        if height < 12:
            return self._panel("GENERATE AKUN", _text_lines(info_lines), border=CYAN)
        info_h = 6 if height >= 20 else 5
        info_h = min(info_h, max(3, height - 4))
        info_panel = self._panel("GENERATE AKUN", _text_lines(info_lines[:max(1, info_h - 2)]),
                                 border=CYAN)
        status_panel = self._gen_status_panel(width) if gen else None
        status_h = 5 if (status_panel is not None and height >= info_h + 7) else 0
        if status_panel is None:
            status_h = 0
        table_h = max(1, height - info_h - status_h)
        records = []
        if gen and gen.get("records"):
            records = list(gen["records"])
        else:
            records = list(self.history_records or [])
        if not records:
            body = Text("Belum ada akun hasil generate.\n"
                        "Tekan g / Enter untuk membuat akun baru (Turnstile otomatis).",
                        style=MUTED)
            history_panel = self._panel("AKUN HASIL GENERATE", body)
        elif table_h < 4:
            history_panel = None
        else:
            rows_max = max(1, table_h - 4)
            shown = list(reversed(records))[:rows_max]
            table = Table(box=box.SIMPLE_HEAD, show_edge=False, pad_edge=False,
                          expand=True, header_style="bold " + MUTED, border_style=RULE)
            table.add_column("username", no_wrap=True, overflow="ellipsis",
                             style="bold " + TEXT)
            if width >= 56:
                table.add_column("email", no_wrap=True, overflow="ellipsis")
            if width >= 44:
                table.add_column("status", no_wrap=True)
            if width >= 72:
                table.add_column("verif", no_wrap=True)
            table.add_column("api key", no_wrap=True, overflow="ellipsis")
            for rec in shown:
                status = str(rec.get("status") or "?")
                st_style = GREEN if status == "registered" else RED if status == "failed" else AMBER
                tok = rec.get("api_token")
                key_text = _mask(tok) if tok else str(rec.get("api_key_status") or "-")
                cells = [Text(str(rec.get("username") or "-"), no_wrap=True,
                              overflow="ellipsis"),
                         ]
                if width >= 56:
                    cells.append(Text(str(rec.get("email") or "-"), no_wrap=True,
                                      overflow="ellipsis"))
                if width >= 44:
                    cells.append(Text(status, style=st_style, no_wrap=True))
                if width >= 72:
                    cells.append(Text("yes" if rec.get("verified") else "no",
                                      style=GREEN if rec.get("verified") else AMBER))
                cells.append(Text(key_text, style=GREEN if tok else FAINT, no_wrap=True,
                                  overflow="ellipsis"))
                table.add_row(*cells)
            hist_title = "AKUN HASIL GENERATE · %d" % len(records)
            history_panel = self._panel(hist_title, table)
        layout = Layout()
        children = [Layout(info_panel, name="info", size=info_h)]
        if status_panel is not None and status_h:
            children.append(Layout(status_panel, name="status", size=status_h))
        if history_panel is not None:
            children.append(Layout(history_panel, name="history", size=table_h))
        layout.split_column(*children)
        return layout

    # ------------------------------------------------------------------ #
    # forms / help rendering
    # ------------------------------------------------------------------ #

    def _render_form(self, width, height):
        form = self.form
        inner_w = max(24, width - 6)
        fields = form["fields"]
        if not fields:
            return self._panel(form.get("title", "Form"), Text("Tidak ada field."))
        idx = form.get("index", 0) % len(fields)
        form["index"] = idx
        avail = max(2, height - 2)
        max_fields = max(1, avail - 5)
        start = 0
        if len(fields) > max_fields:
            start = max(0, min(idx - max_fields // 2, len(fields) - max_fields))
            end = min(len(fields), start + max_fields)
        else:
            end = len(fields)
        label_w = min(22, max(12, inner_w - 26))
        val_w = max(6, inner_w - label_w - 4)
        lines = []
        desc = form.get("subtitle") or ""
        if desc:
            lines.append(Text(_short(desc, inner_w), style=MUTED, no_wrap=True))
            lines.append(Text(""))
        for i in range(start, end):
            field = fields[i]
            focused = i == idx
            line = Text(no_wrap=True)
            line.append("▸ " if focused else "  ", style=CYAN if focused else FAINT)
            line.append(_short(field.get("label", ""), label_w).ljust(label_w),
                        style=("bold " + TEXT) if focused else MUTED)
            line.append("  ")
            kind = field.get("kind", "text")
            if kind in ("cycle", "toggle", "confirm"):
                value = "‹ %s ›" % field.get("value", "")
                style = ("bold " + CYAN) if focused else TEXT
                line.append_text(Text(_short(value, val_w), style=style, no_wrap=True))
            else:
                raw = str(field.get("value", ""))
                placeholder = False
                if field.get("mask") and raw:
                    shown = "•" * len(raw)
                else:
                    shown = raw
                if not shown:
                    shown = str(field.get("placeholder") or "")
                    placeholder = True
                if focused:
                    shown = shown + "▏"
                if focused:
                    style = ("bold " + TEXT) if placeholder else "bold #f8fafc on #1e293b"
                else:
                    style = FAINT if placeholder else TEXT
                line.append_text(Text(_short(shown, val_w), style=style, no_wrap=True))
            lines.append(line)
        lines.append(Text(""))
        if form.get("error"):
            lines.append(Text("✕ " + _short(str(form["error"]), inner_w - 2),
                              style="bold " + RED, no_wrap=True))
        else:
            hint = fields[idx].get("hint") or ""
            lines.append(Text(_short("› " + hint, inner_w), style=MUTED, no_wrap=True))
        lines.append(Text(_short("↑↓ pindah · ←→ ubah opsi · Enter lanjut/simpan · Esc batal",
                                 inner_w), style=FAINT, no_wrap=True))
        title = form.get("title", "Form")
        if len(fields) > max_fields:
            title += " · field %d/%d" % (idx + 1, len(fields))
        return Panel(_text_lines(lines), title=Text(title, style="bold " + TEXT),
                     title_align="left", box=box.ROUNDED, border_style=CYAN,
                     padding=(0, 2))

    def _render_help(self, width, height):
        lines = [
            ("MENU", "bold " + CYAN),
            ("  1 Dashboard    earnings, mode, live feed, ringkasan akun & layanan", TEXT),
            ("  2 Akun Sosial  daftar akun terhubung; a tambah/hubungkan, u lepas, r muat ulang", TEXT),
            ("  3 Tugas        layanan tersedia + jumlah akun per platform; a hubungkan akun", TEXT),
            ("  4 Generate     auto-registrasi akun + Turnstile otomatis + auto-claim API key", TEXT),
            ("  5 Bantuan      panduan ini", TEXT),
            ("", TEXT),
            ("NAVIGASI", "bold " + CYAN),
            ("  ←/→ atau Tab   pindah menu", TEXT),
            ("  1–5            langsung ke menu", TEXT),
            ("  ↑/↓            pilih baris akun/layanan", TEXT),
            ("  q              keluar (Esc menutup form)", TEXT),
            ("", TEXT),
            ("DASHBOARD", "bold " + CYAN),
            ("  p pause/resume · s ganti strategi · r refresh layanan", TEXT),
            ("", TEXT),
            ("GENERATE AKUN", "bold " + CYAN),
            ("  • Cloudflare Turnstile diselesaikan otomatis lewat Playwright Chromium.", TEXT),
            ("  • Browser 'Tampil' disarankan; jika challenge interaktif muncul, selesaikan", TEXT),
            ("    di jendela browser yang terbuka — form submit otomatis.", TEXT),
            ("  • Mode email: plus addressing (nama+prs001@gmail.com), email asli (1 akun), domain catch-all, atau file list.", TEXT),
            ("  • Verifikasi IMAP opsional; API key diambil otomatis dan disimpan ke config.json.", TEXT),
            ("  • Setelah selesai, tekan t untuk memakai API key akun baru sebagai token aktif.", TEXT),
            ("", TEXT),
            ("INFO", "bold " + CYAN),
            ("  Versi %s · config: %s · state: %s" % (
                __version__, getattr(self.cfg, "path", None) or "config.json",
                self.cfg.get("state_file", "state.json")), MUTED),
            ("  Token aktif: %s · API: %s" % (_mask(self.cfg.get("api_token", "")),
                                              self.cfg.get("base_url", "")), MUTED),
        ]
        rendered = []
        for text, style in lines[:max(1, height - 2)]:
            rendered.append(Text(_short(text, max(10, width - 6)), style=style, no_wrap=True))
        return self._panel("BANTUAN & SHORTCUT", _text_lines(rendered), border=CYAN)


# --------------------------------------------------------------------------- #
# module-level helpers: key decoding, listener, entrypoint
# --------------------------------------------------------------------------- #

def _text_lines(lines):
    out = Text()
    for i, item in enumerate(lines):
        if i:
            out.append("\n")
        if isinstance(item, Text):
            out.append_text(item)
        else:
            out.append(str(item))
    return out


_CSI_MAP = {"A": "up", "B": "down", "C": "right", "D": "left",
            "H": "home", "F": "end", "Z": "shift+tab"}
_CSI_TILDE = {"5": "pgup", "6": "pgdn", "3": "delete", "1": "home", "4": "end"}


def _parse_key_bytes(buf):
    keys = []
    i = 0
    n = len(buf)
    while i < n:
        b = buf[i]
        if b == 27:  # ESC
            if i + 1 >= n:
                return keys, buf[i:]
            nxt = buf[i + 1:i + 2]
            if nxt in (b"[", b"O"):
                if i + 2 >= n:
                    return keys, buf[i:]
                c = buf[i + 2:i + 3]
                if c.isdigit():
                    j = buf.find(b"~", i + 2)
                    if j == -1:
                        return keys, buf[i:]
                    seq = buf[i + 2:j].decode("ascii", "ignore")
                    keys.append(_CSI_TILDE.get(seq))
                    i = j + 1
                    continue
                keys.append(_CSI_MAP.get(c.decode("ascii", "ignore")))
                i += 3
                continue
            keys.append("esc")
            i += 1
            continue
        if b in (13, 10):
            keys.append("enter")
            i += 1
        elif b == 9:
            keys.append("tab")
            i += 1
        elif b in (127, 8):
            keys.append("backspace")
            i += 1
        elif b == 3:
            keys.append("ctrl+c")
            i += 1
        elif b < 32:
            i += 1
        else:
            if b < 128:
                width = 1
            elif b >> 5 == 0b110:
                width = 2
            elif b >> 4 == 0b1110:
                width = 3
            elif b >> 3 == 0b11110:
                width = 4
            else:
                i += 1
                continue
            if i + width > n:
                return keys, buf[i:]
            try:
                ch = buf[i:i + width].decode("utf-8")
            except UnicodeDecodeError:
                i += 1
                continue
            keys.append(ch)
            i += width
    return keys, b""


def _key_listener(app, stop_evt):
    """Raw-mode key reader. No-op when stdin is not a TTY (display-only mode)."""
    try:
        if sys.platform == "win32":
            import msvcrt
            while not stop_evt.is_set():
                if msvcrt.kbhit():
                    ch = msvcrt.getch()
                    key = None
                    if ch in (b"\x00", b"\xe0"):
                        ch2 = msvcrt.getch()
                        key = {b"H": "up", b"P": "down", b"K": "left", b"M": "right"}.get(ch2)
                    elif ch in (b"\r", b"\n"):
                        key = "enter"
                    elif ch == b"\x1b":
                        key = "esc"
                    elif ch == b"\x08":
                        key = "backspace"
                    elif ch == b"\x03":
                        stop_evt.set()
                        return
                    else:
                        key = ch.decode("latin-1", "replace")
                    if key and app.handle_key(key):
                        stop_evt.set()
                        return
                time.sleep(0.05)
            return
        if not sys.stdin.isatty():
            return
        import termios
        import tty
        fd = sys.stdin.fileno()
        old = termios.tcgetattr(fd)
        pending = b""
        try:
            tty.setraw(fd)
            while not stop_evt.is_set():
                timeout = 0.04 if pending else 0.15
                try:
                    ready, _, _ = select.select([fd], [], [], timeout)
                except OSError:
                    break
                if not ready:
                    if pending == b"\x1b":
                        pending = b""
                        if app.handle_key("esc"):
                            stop_evt.set()
                            return
                    continue
                try:
                    chunk = os.read(fd, 64)
                except OSError:
                    break
                if not chunk:
                    break
                pending += chunk
                keys, pending = _parse_key_bytes(pending)
                for key in keys:
                    if not key:
                        continue
                    if key == "ctrl+c":
                        stop_evt.set()
                        return
                    if app.handle_key(key):
                        stop_evt.set()
                        return
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
    except Exception:  # noqa: BLE001 — keys are a bonus; Ctrl+C still works
        pass


def run_tui(cfg, client=None, mode=None):
    """Run the worker with the rich dashboard. Requires 'rich' (pip install rich)."""
    try:
        from rich.live import Live
    except ImportError:
        print("TUI needs 'rich' — install with: pip install rich")
        print("falling back to plain logging mode…")
        if client is None:
            from .api import PrSocialClient
            client = PrSocialClient(cfg.get("api_token", ""),
                                    base_url=cfg.get("base_url"),
                                    rpm=cfg.get("requests_per_minute", 55),
                                    timeout=cfg.get("timeout_seconds", 30))
        worker = Worker(client, cfg)
        worker.run(mode or cfg.get("mode", "all"))
        return

    if client is None:
        from .api import PrSocialClient
        client = PrSocialClient(cfg.get("api_token", ""),
                                base_url=cfg.get("base_url"),
                                rpm=cfg.get("requests_per_minute", 55),
                                timeout=cfg.get("timeout_seconds", 30))

    mode = (mode or cfg.get("mode", "all")).lower()
    worker = Worker(client, cfg)
    feed = FeedHandler(max(50, int(cfg.get("tui.feed_lines", 12) or 12)))
    root = logging.getLogger()
    old_handlers = root.handlers[:]
    root.handlers = [feed]  # logs go to the feed panel, not the dashboard screen

    app = TuiApp(worker, feed, mode)
    stop_evt = threading.Event()
    keys = threading.Thread(target=_key_listener, args=(app, stop_evt),
                            daemon=True, name="tui-keys")
    keys.start()
    running = threading.Thread(target=worker.run, args=(mode, False),
                               daemon=True, name="tui-worker")
    running.start()
    try:
        app._ensure_accounts_loaded()
    except Exception:  # noqa: BLE001
        pass

    console = Console()

    def renderable():
        try:
            cols, rows = console.size
        except Exception:  # noqa: BLE001
            cols, rows = 130, 46
        app.set_size(cols, rows)
        return app.render()

    try:
        with Live(renderable(), console=console, screen=True,
                  refresh_per_second=int(cfg.get("tui.refresh_per_second", 4) or 4),
                  get_renderable=renderable):
            while running.is_alive() and not stop_evt.is_set() and not worker._stop.is_set():
                stop_evt.wait(0.25)
    except KeyboardInterrupt:
        pass
    finally:
        worker.stop()
        stop_evt.set()
        running.join(timeout=10)
        root.handlers = old_handlers
        console.print()
        console.print(worker.stats.summary())



