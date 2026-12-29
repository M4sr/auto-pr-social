"""Worker loops for the PR.SOCIAL Worker API.

Three working modes (all can run together with mode="all", in threads that
share one rate-limited client):

  batch   — /getOrders (up to 200 orders per call) → execute → /report (≤500 items)
  single  — /getOrder → execute → /check (or /ignore when the action failed)
  traffic — /traffic/orders → /traffic/take → deliver visits → /traffic/report

Extras: service-pick strategies (round_robin / highest_reward / most_orders),
pause/resume, per-account stats, persistent Store, daily goal with Telegram
notification, and TUI-friendly control hooks.

Every loop respects the API's pacing rules: `empty`/`flood` carry retry_after,
assignments expire after 600 s (TTL), and the per-service `delay` is the
recommended pause between actions on one account.
"""

import logging
import os
import threading
import time

from .api import ApiError
from .executors import TrafficDeliverer, build_executor
from .notify import Notifier
from .stats import Stats, Store

log = logging.getLogger("prsocial.worker")

# Detail ramah untuk task yang dilepas karena kondisi target di Instagram.
_EXECUTOR_FAILURE_DETAILS = {
    "profile_unavailable": "target sudah tidak tersedia di Instagram (akun dihapus/dipindah) — order dilepas",
    "post_unavailable": "postingan sudah tidak tersedia di Instagram — order dilepas",
    "private_profile": "target privat — tidak bisa diakses — order dilepas",
    "login_wall": "halaman target meminta login/challenge — order dilepas",
    "navigation_failed": "halaman target gagal dimuat — order dilepas",
    "button_not_found": "tombol Like/Follow tidak ditemukan — order dilepas",
    "click_failed": "gagal klik tombol Like/Follow (popup/overlay tidak bisa dilewati) — order dilepas",
    "not_verified": "aksi tidak terverifikasi di DOM — order dilepas",
    "page_error": "gagal menyiapkan halaman Instagram — order dilepas",
    "bad_order": "order tanpa akun/URL — dilepas",
}

STRATEGIES = ("round_robin", "highest_reward", "most_orders")

# Errors that mean "stop hammering this service/account" — log once, back off.
SOFT_SKIP_CODES = {
    "platform_not_allowed", "service_id_invalid", "account_not_linked",
    "account_not_confirmed", "account_check_pending", "account_check_failed",
    "service_not_for_software",
}


def _chunks(items, size):
    for i in range(0, len(items), size):
        yield items[i:i + size]


class Worker:
    def __init__(self, client, cfg, executor=None, store=None, notifier=None):
        self.client = client
        self.cfg = cfg
        self.executor = executor or build_executor(cfg.get("executor.mode", "auto"), cfg)
        self.store = store if store is not None else Store(cfg.get("state_file", "state.json"))
        self.notifier = notifier if notifier is not None else Notifier(cfg)
        self.stats = Stats(self.store)
        self._stop = threading.Event()
        self._pause = threading.Event()
        self.mode_cycles = {}
        self.mode_last = {}
        self._batch_idx = 0
        self._single_idx = 0
        self._goal_notified = False
        self._services_cache = []
        self._services_cached_at = 0.0
        self._traffic_cache = []
        self._traffic_cached_at = 0.0
        self._traffic_blocked_until = 0.0
        self._service_cooldowns = {}
        self._single_hold_notice = None
        self._single_disabled_notice = None
        self._confirm_cache = {}
        self._confirm_checked_at = 0.0
        self._confirm_logged = {}
        self._session_issues = {}
        self._session_lock = threading.Lock()
        self._session_hold_notice = None
        self._session_file_checked = {}
        if getattr(self.executor, "name", "") == "auto":
            log.warning("executor=auto: order hanya dicatat & dilaporkan — aksi like/follow "
                        "tidak benar-benar dijalankan di platform")
        elif getattr(self.executor, "name", "") == "instagram":
            log.info("executor=instagram: like/follow dijalankan di browser dengan sesi IG "
                     "yang tersimpan (import cookie lewat GUI → Akun Sosial → Import Cookie IG)")

    # ------------------------------------------------------------------ #
    # lifecycle / control (also used by the TUI keys)
    # ------------------------------------------------------------------ #

    def stop(self):
        self._stop.set()

    def toggle_pause(self):
        if self._pause.is_set():
            self._pause.clear()
            log.info("worker resumed")
        else:
            self._pause.set()
            log.info("worker paused")

    def is_paused(self):
        return self._pause.is_set()

    # ------------------------------------------------------------------ #
    # Instagram session health (expired cookie → hold account, GUI action)
    # ------------------------------------------------------------------ #

    def _session_path(self, username):
        from .instagram_executor import instagram_session_path

        session_dir = getattr(self.executor, "session_dir", None)
        if session_dir is None:
            session_dir = self.cfg.get("registration.session_dir", "sessions")
        return instagram_session_path(self.cfg, username, session_dir)

    def mark_session_issue(self, username, reason):
        """Pause one account until its session file changes / is re-imported."""
        username = str(username or "").strip().lstrip("@").lower()
        if not username:
            return
        reason = str(reason or "sesi Instagram kedaluwarsa/ditolak")[:220]
        try:
            mtime = os.path.getmtime(self._session_path(username))
        except OSError:
            mtime = None
        now = time.time()
        with self._session_lock:
            existing = self._session_issues.get(username)
            changed = (existing is None
                       or existing.get("reason") != reason
                       or existing.get("session_mtime") != mtime)
            self._session_issues[username] = {
                "username": username,
                "platform": "instagram",
                "reason": reason,
                "at": now,
                "session_mtime": mtime,
                "session_file": self._session_path(username),
            }
        invalidate = getattr(self.executor, "invalidate_session", None)
        if callable(invalidate):
            try:
                invalidate(username)
            except Exception:  # noqa: BLE001
                pass
        if changed:
            log.warning(
                "worker: %s — akun dijeda otomatis; perbarui cookie lewat GUI → "
                "Akun Sosial", reason)

    def clear_session_issue(self, username):
        """Clear a hold after the user imports a fresh session from the GUI."""
        username = str(username or "").strip().lstrip("@").lower()
        with self._session_lock:
            popped = self._session_issues.pop(username, None)
        if popped:
            log.info("single: sesi Instagram @%s diperbarui — akun aktif kembali", username)
        self._session_hold_notice = None
        self._session_file_checked.pop(username, None)
        invalidate = getattr(self.executor, "invalidate_session", None)
        if callable(invalidate):
            try:
                invalidate(username)
            except Exception:  # noqa: BLE001
                pass
        return bool(popped)

    def _session_hold_active(self, username):
        """True while the account is held and its session file hasn't changed."""
        with self._session_lock:
            issue = self._session_issues.get(username)
        if not issue:
            return False
        try:
            mtime = os.path.getmtime(self._session_path(username))
        except OSError:
            mtime = None
        previous = issue.get("session_mtime")
        if (previous is None and mtime is not None) or (
                previous is not None and mtime is not None and mtime != previous):
            with self._session_lock:
                self._session_issues.pop(username, None)
            log.info("single: file sesi @%s berubah — akun aktif kembali", username)
            invalidate = getattr(self.executor, "invalidate_session", None)
            if callable(invalidate):
                try:
                    invalidate(username)
                except Exception:  # noqa: BLE001
                    pass
            return False
        return True

    def _audit_account_session(self, username):
        """Detect missing/empty/corrupt session files proactively (cached by mtime/size)."""
        if getattr(self.executor, "name", "") != "instagram":
            return
        path = self._session_path(username)
        try:
            st = os.stat(path)
            key = (st.st_mtime, st.st_size)
        except OSError:
            key = None
        if self._session_file_checked.get(username) == key:
            return
        self._session_file_checked[username] = key
        if key is None:
            self.mark_session_issue(
                username,
                "file sesi Instagram @%s belum ada (%s) — perbarui cookie lewat GUI"
                % (username, path))
            return
        if key[1] == 0:
            self.mark_session_issue(
                username,
                "file sesi Instagram @%s kosong (0 byte) — perbarui cookie lewat GUI"
                % username)
            return
        try:
            from .instagram_executor import load_storage_state
            load_storage_state(path, username=username)
        except Exception as exc:  # noqa: BLE001
            self.mark_session_issue(
                username,
                "file sesi Instagram @%s tidak valid (%s) — perbarui cookie lewat GUI"
                % (username, str(exc)[:120]))

    def session_issues(self):
        with self._session_lock:
            names = list(self._session_issues.keys())
        for name in names:
            self._session_hold_active(name)
        with self._session_lock:
            items = [dict(v) for v in self._session_issues.values()]
        items.sort(key=lambda x: x.get("username") or "")
        return items

    # ------------------------------------------------------------------ #
    # service selection
    # ------------------------------------------------------------------ #

    def pick_service(self, services):
        """Apply the configured strategy (batch.strategy) to pick one service."""
        strategy = str(self.cfg.get("batch.strategy", "round_robin")).lower()
        if strategy == "highest_reward":
            return max(services, key=lambda s: (float(s.get("reward") or 0),
                                                int(s.get("available") or 0)))
        if strategy == "most_orders":
            return max(services, key=lambda s: int(s.get("available") or 0))
        # round_robin (default)
        service = services[self._batch_idx % len(services)]
        self._batch_idx += 1
        return service

    def cycle_strategy(self):
        current = str(self.cfg.get("batch.strategy", "round_robin")).lower()
        try:
            idx = STRATEGIES.index(current)
        except ValueError:
            idx = -1
        nxt = STRATEGIES[(idx + 1) % len(STRATEGIES)]
        self.cfg.data.setdefault("batch", {})["strategy"] = nxt
        log.info("service strategy → %s", nxt)
        return nxt

    def candidate_services(self):
        """Social services with open orders, filtered by config."""
        self._refresh_services()
        ids = set(self.cfg.get("batch.service_ids", []) or [])
        ids |= set(self.cfg.get("single.service_ids", []) or [])
        exclude = {p.lower() for p in (self.cfg.get("batch.exclude_platforms", []) or [])}
        out = []
        for s in self._services_cache:
            if int(s.get("available", 0) or 0) <= 0:
                continue
            if ids and s.get("service_id") not in ids:
                continue
            if (s.get("platform") or "").lower() in exclude:
                continue
            out.append(s)
        return out

    def _refresh_services(self, max_age=300):
        if time.monotonic() - self._services_cached_at < max_age and self._services_cache:
            return
        try:
            payload = self.client.services()
        except ApiError as exc:
            log.warning("services fetch failed: %s", exc)
            self._services_cached_at = time.monotonic()
            return
        self._services_cache = payload.get("services", [])
        self._services_cached_at = time.monotonic()

    def force_refresh_services(self):
        self._refresh_services(max_age=0)

    def peek_services(self, limit=8):
        """Cached services with open orders — for display without API calls."""
        return [s for s in self._services_cache if int(s.get("available", 0) or 0) > 0][:limit]

    def _traffic_service_map(self, max_age=300):
        if time.monotonic() - self._traffic_cached_at < max_age and self._traffic_cache:
            return {s.get("service_id"): s for s in self._traffic_cache}
        payload = self.client.traffic_services()
        self._traffic_cache = payload.get("services", [])
        self._traffic_cached_at = time.monotonic()
        return {s.get("service_id"): s for s in self._traffic_cache}

    def _traffic_block_message(self, exc):
        if exc.code == "platform_not_allowed":
            plats = exc.payload.get("platforms") if isinstance(exc.payload, dict) else None
            allowed = ", ".join(str(p) for p in (plats or [])) or "tidak ada"
            return ("traffic tidak diizinkan untuk API key ini (network diizinkan: %s); "
                    "minta PR.Social Support mengaktifkan traffic di key ini" % allowed)
        return "key ini belum diaktifkan untuk traffic; minta PR.Social Support mengaktifkan"

    def _block_traffic(self, exc, wait=600):
        self._traffic_blocked_until = time.monotonic() + wait
        log.warning("traffic: %s — mode traffic dilewati %ss",
                    self._traffic_block_message(exc), wait)
        return wait

    def _linked_usernames(self):
        try:
            payload = self.client.list_accounts(limit=500)
        except ApiError as exc:
            log.warning("accounts list failed: %s", exc)
            return []
        return [a.get("username") for a in payload.get("accounts", [])
                if a.get("status") == "active" and a.get("username")]

    # ------------------------------------------------------------------ #
    # per-account on/off (GUI → Akun Sosial) + single-mode selection
    # ------------------------------------------------------------------ #

    @staticmethod
    def _account_key(username):
        return str(username or "").strip().lstrip("@").lower()

    def _disabled_account_keys(self):
        raw = self.cfg.get("accounts.disabled", []) or []
        if not isinstance(raw, (list, tuple, set)):
            return set()
        return {self._account_key(item) for item in raw if self._account_key(item)}

    def account_disabled(self, username):
        key = self._account_key(username)
        return bool(key) and key in self._disabled_account_keys()

    def reset_account_notices(self):
        self._single_disabled_notice = None

    # ------------------------------------------------------------------ #
    # Instagram confirmation status
    # ------------------------------------------------------------------ #

    def _refresh_confirm(self, usernames=None, max_age=55):
        """Fetch Instagram confirmation states, throttled to avoid API spam."""
        if not hasattr(self.client, "confirm_accounts"):
            return dict(self._confirm_cache)
        now = time.monotonic()
        if now - self._confirm_checked_at < max_age:
            if usernames:
                return {u: self._confirm_cache[u] for u in usernames
                        if u in self._confirm_cache}
            return dict(self._confirm_cache)
        try:
            payload = self.client.confirm_accounts(
                usernames=",".join(usernames) if usernames else None)
        except ApiError as exc:
            self._confirm_checked_at = now
            if exc.code != "platform_not_allowed":
                log.warning("accounts/confirm gagal: %s", exc)
            return dict(self._confirm_cache)
        self._confirm_checked_at = now
        accounts = {}
        for item in payload.get("accounts") or []:
            if isinstance(item, dict) and item.get("username"):
                accounts[item["username"]] = item
        if usernames:
            self._confirm_cache.update(accounts)
        else:
            self._confirm_cache = accounts
        return accounts

    def _explain_confirm(self, usernames=None):
        """Log (once per state change) why an Instagram account is not confirmed."""
        accounts = self._refresh_confirm(usernames)
        if not accounts and not usernames:
            accounts = dict(self._confirm_cache)
        for username, info in accounts.items():
            if usernames and username not in usernames:
                continue
            state = str(info.get("state") or "none")
            if self._confirm_logged.get(username) == state:
                continue
            self._confirm_logged[username] = state
            if state == "confirmed":
                log.info("konfirmasi @%s: sudah terkonfirmasi", username)
            elif state == "checking":
                log.warning("konfirmasi @%s: like pertama sedang diperiksa PR.Social "
                            "(cek lagi %ss)", username, info.get("retry_after") or 60)
            elif state == "waiting":
                log.warning("konfirmasi @%s: like postingan %s sebelum %s",
                            username, info.get("post_url") or "?", info.get("until") or "?")
            elif state == "failed":
                log.warning("konfirmasi @%s: like pertama tidak terdeteksi — butuh like "
                            "berikutnya setelah %ss", username, info.get("retry_after") or 60)
            else:
                log.warning("konfirmasi @%s: belum ada like pertama yang terverifikasi",
                            username)

    # ------------------------------------------------------------------ #
    # task ledger (shown in GUI "Tugas Saya" / CLI `tasks`)
    # ------------------------------------------------------------------ #

    def _task_detail(self, text):
        """Append an honest note when the built-in auto executor did no real action."""
        if getattr(self.executor, "name", "") == "auto":
            return text + " — executor auto tidak menjalankan aksi sungguhan"
        return text

    def _track_task(self, order, **fields):
        if not self.store or not hasattr(self.store, "record_task"):
            return
        oid = order.get("order_id") or order.get("id")
        if oid is None:
            return
        data = {"order_id": oid, "account": order.get("account") or "?"}
        for key, value in fields.items():
            if value is not None:
                data[key] = value
        try:
            self.store.record_task(data)
        except Exception as exc:  # noqa: BLE001 — ledger must never break worker
            log.debug("task ledger update failed: %s", exc)

    # ------------------------------------------------------------------ #
    # goals & notifications
    # ------------------------------------------------------------------ #

    def reset_goal_tracking(self):
        """Allow the goal notification/stop check to fire again after goal edits."""
        self._goal_notified = False

    def _check_goal(self):
        goal = float(self.cfg.get("goal.daily_usd", 0) or 0)
        if goal <= 0 or self._goal_notified:
            return
        today = self.store.today_earned() if self.store else self.stats.earnings
        if today >= goal:
            self._goal_notified = True
            msg = "🎯 daily goal reached: $%.2f today (goal $%.2f)" % (today, goal)
            log.info(msg)
            if self.notifier:
                self.notifier.send(msg)
            if str(self.cfg.get("goal.action", "notify")).lower() == "stop":
                log.info("goal.action=stop — stopping worker")
                self.stop()

    def _maybe_notify_settle(self, reward, platform, account):
        threshold = float(self.cfg.get("notify.on_settle_above", 0) or 0)
        if threshold > 0 and float(reward or 0) >= threshold and self.notifier:
            self.notifier.send("💰 settled $%.4f — %s/%s (@%s)"
                               % (float(reward), platform or "?", account or "?", account or "?"))

    # ------------------------------------------------------------------ #
    # batch mode
    # ------------------------------------------------------------------ #

    def _failure_detail(self, default="eksekusi gagal/dilepas"):
        """Detail task dari alasan kegagalan executor (bila tersedia)."""
        getter = getattr(self.executor, "last_failure", None)
        if callable(getter):
            try:
                info = getter() or {}
            except Exception:  # noqa: BLE001
                info = {}
            reason = str(info.get("reason") or "")
            if reason in _EXECUTOR_FAILURE_DETAILS:
                return _EXECUTOR_FAILURE_DETAILS[reason]
        return default

    def _session_hold_detail(self, username):
        """Detail task saat akun masih dijeda karena sesi Instagram ditolak."""
        return ("sesi Instagram @%s sedang ditahan/ditolak — perbarui cookie lewat GUI → "
                "Akun Sosial (order dilepas)" % username)

    def _session_error_detail(self, username, exc):
        """Detail task saat executor melaporkan sesi Instagram kedaluwarsa/ditahan."""
        text = str(exc or "").lower()
        if "ditahan" in text or "verifikasi" in text or "confirm" in text:
            return ("sesi Instagram @%s ditahan Instagram (verifikasi manusia) — selesaikan "
                    "verifikasi lalu Perbarui Cookie di GUI → Akun Sosial (order dilepas)"
                    % username)
        return ("sesi Instagram @%s kedaluwarsa/ditolak — perbarui cookie lewat GUI → "
                "Akun Sosial (order dilepas)" % username)

    def batch_cycle(self):
        """One batch pass: take orders for one service, execute, report.
        Returns the suggested wait before the next cycle."""
        poll = int(self.cfg.get("batch.poll_interval_seconds", 30))
        services = self.candidate_services()
        if not services:
            log.info("batch: no services with open orders — waiting %ds", poll)
            return poll

        service = self.pick_service(services)
        sid = service.get("service_id")
        count = int(self.cfg.get("batch.count", 25))

        try:
            resp = self.client.get_orders(sid, count)
        except ApiError as exc:
            return self._handle_cycle_error(exc, poll, "batch", sid)

        raw_orders = resp.get("orders", [])
        log.info("batch: service %s (%s/%s) — issued %d order(s), ttl %ss",
                 sid, service.get("platform"), service.get("action"),
                 len(raw_orders), resp.get("ttl", 600))
        skipped = resp.get("skipped", []) or []
        for skipped_item in skipped:
            log.info("batch: skipped %s (%s, retry_after=%ss)",
                     skipped_item.get("account"), skipped_item.get("error"),
                     skipped_item.get("retry_after"))
        if any(s.get("error") == "account_not_confirmed" for s in skipped):
            self._explain_confirm()

        orders = []
        for order in raw_orders:
            account = order.get("account")
            if account and self.account_disabled(account):
                oid = order.get("order_id")
                detail = "akun @%s dinonaktifkan untuk worker (GUI) — order dilepas" % account
                try:  # lepaskan slot supaya tidak dipakai akun yang dimatikan
                    self.client.ignore(oid, account)
                    self.stats.record_ignore()
                except ApiError as exc:
                    detail += " (ignore: %s)" % exc
                    log.warning("ignore failed for order %s: %s", oid, exc)
                log.info("batch: order %s untuk @%s dilewati — akun nonaktif", oid, account)
                self._track_task(order, platform=service.get("platform"),
                                 action=service.get("action"), url=order.get("url"),
                                 reward=order.get("reward", service.get("reward")),
                                 source="batch", service_id=sid, status="ignored",
                                 detail=detail)
                continue
            if account:
                self._audit_account_session(account)
                if self._session_hold_active(account):
                    oid = order.get("order_id")
                    detail = self._session_hold_detail(account)
                    try:
                        self.client.ignore(oid, account)
                        self.stats.record_ignore()
                    except ApiError as exc:
                        detail += " (ignore: %s)" % exc
                        log.warning("ignore failed for order %s: %s", oid, exc)
                    log.info("batch: order %s untuk @%s dilewati — %s", oid, account, detail)
                    self._track_task(order, platform=service.get("platform"),
                                     action=service.get("action"), url=order.get("url"),
                                     reward=order.get("reward", service.get("reward")),
                                     source="batch", service_id=sid, status="ignored",
                                     detail=detail)
                    continue
            orders.append(order)
        if not orders:
            return poll

        for order in orders:
            self._track_task(order, platform=service.get("platform"),
                             action=service.get("action"), url=order.get("url"),
                             reward=order.get("reward", service.get("reward")),
                             source="batch", service_id=sid, status="assigned",
                             detail="diambil dari /getOrders")

        delay = min(int(service.get("delay", 15) or 15), 60)
        last_action = {}
        reports = []
        for order in orders:
            if self._stop.is_set():
                break
            account = order.get("account")
            if account and self._session_hold_active(account):
                oid = order.get("order_id")
                detail = self._session_hold_detail(account)
                try:
                    self.client.ignore(oid, account)
                    self.stats.record_ignore()
                except ApiError as exc:
                    detail += " (ignore: %s)" % exc
                    log.warning("ignore failed for order %s: %s", oid, exc)
                log.info("batch: order %s untuk @%s dilewati — %s", oid, account, detail)
                self._track_task(order, status="ignored", detail=detail)
                continue
            # pacing: keep `delay` seconds between actions on the SAME account
            elapsed = time.monotonic() - last_action.get(account, 0)
            if elapsed < delay:
                self._stop.wait(delay - elapsed)
            last_action[account] = time.monotonic()

            session_detail = ""
            try:
                done = self.executor.execute(order, service)
            except KeyboardInterrupt:
                self.stop()
                break
            except Exception as exc:  # noqa: BLE001
                if getattr(exc, "code", None) == "session_expired":
                    self.mark_session_issue(account, str(exc))
                    session_detail = self._session_error_detail(account, exc)
                else:
                    log.error("executor failed for order %s: %s", order.get("order_id"), exc)
                self.stats.record_error()
                done = False

            if done:
                reports.append({"order_id": order["order_id"], "account": account})
                self.stats.record_execute()
            else:
                detail = session_detail or self._failure_detail()
                try:  # release the slot so it can go to another account
                    self.client.ignore(order["order_id"], account)
                    self.stats.record_ignore()
                except ApiError as exc:
                    detail += " (ignore: %s)" % exc
                    log.warning("ignore failed for order %s: %s", order.get("order_id"), exc)
                self._track_task(order, status="ignored", detail=detail)

        self._send_reports(reports, service)
        return poll

    # ------------------------------------------------------------------ #
    # single mode
    # ------------------------------------------------------------------ #

    def single_cycle(self):
        """One single-order pass across accounts/services. Returns suggested wait."""
        poll = int(self.cfg.get("single.poll_interval_seconds", 20))
        services = self.candidate_services()
        if not services:
            log.info("single: no services with open orders — waiting %ds", poll)
            return poll

        raw_accounts = []
        for item in list(self.cfg.get("single.accounts", []) or []):
            name = str(item or "").strip().lstrip("@")
            if name and name.lower() not in {a.lower() for a in raw_accounts}:
                raw_accounts.append(name)
        explicit = bool(self.cfg.get("single.explicit_selection", False))
        if raw_accounts or explicit:
            accounts = raw_accounts
        else:
            # kompatibilitas lama: daftar kosong = semua akun linked aktif
            accounts = self._linked_usernames()
        if not accounts:
            if explicit or raw_accounts:
                log.info("single: belum ada akun dipilih untuk mode single — pilih akun "
                         "di GUI → Akun Sosial atau Dashboard → Mode worker")
            else:
                log.info("single: no accounts configured and none linked — "
                         "link accounts with `bulk-import` or `add-account`, or use batch mode")
            return poll * 3

        disabled = [a for a in accounts if self.account_disabled(a)]
        if disabled:
            accounts = [a for a in accounts if not self.account_disabled(a)]
            key = tuple(str(a).lower() for a in disabled)
            if self._single_disabled_notice != key:
                self._single_disabled_notice = key
                log.info("single: akun dinonaktifkan (worker off) dilewati: %s",
                         ", ".join("@" + str(a) for a in disabled))
            if not accounts:
                return poll
        else:
            self._single_disabled_notice = None

        for account in accounts:
            self._audit_account_session(account)
        held = [a for a in accounts if self._session_hold_active(a)]
        if held:
            accounts = [a for a in accounts if a not in held]
            if not accounts:
                key = tuple(held)
                if self._session_hold_notice != key:
                    self._session_hold_notice = key
                    log.warning(
                        "single: %d akun dijeda karena sesi Instagram kedaluwarsa (%s) — "
                        "import cookie baru lewat GUI → Akun Sosial → Import Cookie IG",
                        len(held), ", ".join("@" + str(a) for a in held))
                return 5

        now = time.monotonic()
        cooldowns = self._service_cooldowns

        def _ready(service_item, acct):
            return cooldowns.get((service_item.get("service_id"), acct), 0.0) <= now

        eligible = [s for s in services
                    if any(_ready(s, acct) for acct in accounts)]
        if not eligible:
            ends = [cooldowns.get((s.get("service_id"), acct), 0.0)
                    for s in services for acct in accounts]
            soonest = min(ends) if ends else now
            wait = max(1, int(max(0.0, soonest - now)) + 1)
            notice = (round(soonest, 1), tuple(s.get("service_id") for s in services))
            if self._single_hold_notice != notice:
                self._single_hold_notice = notice
                log.info("single: layanan %s sedang cooldown untuk akun ini — istirahat %ss",
                         [s.get("service_id") for s in services], wait)
            return min(wait, 10)
        self._single_hold_notice = None

        service = self.pick_service(eligible)
        sid = service.get("service_id")

        for _ in range(min(len(accounts), 5)):  # try a few accounts until one takes an order
            account = accounts[self._single_idx % len(accounts)]
            self._single_idx += 1
            if not _ready(service, account):
                continue
            try:
                resp = self.client.get_order(sid, account)
            except ApiError as exc:
                if exc.code == "account_not_confirmed":
                    self._explain_confirm([account])
                if exc.code in ("account_limit", "account_paused"):
                    retry = max(1, int(exc.retry_after or 60))
                    self._service_cooldowns[(sid, account)] = time.monotonic() + retry
                    limit = str((exc.payload or {}).get("limit") or "")
                    log.info("single: %s kena %s di layanan %s%s — jeda %ss",
                             account, exc.code, sid,
                             (" (limit=%s)" % limit) if limit else "", retry)
                    continue
                if exc.code in ("empty", "flood", "account_not_linked", "account_not_confirmed",
                                "account_check_pending", "account_check_failed"):
                    continue  # try the next account
                log.warning("single: getOrder(%s, %s) failed: %s", sid, account, exc)
                return poll
            order = resp.get("response") or {}
            if not order:
                continue
            order.setdefault("account", account)
            self._track_task(order, platform=service.get("platform"),
                             action=service.get("action"), url=order.get("url"),
                             reward=order.get("reward", service.get("reward")),
                             source="single", service_id=sid, status="assigned",
                             detail="diambil dari /getOrder")

            log.info("single: order %s (%s/%s) for '%s' — %s",
                     order.get("id"), service.get("platform"), service.get("action"),
                     account, order.get("url"))
            session_detail = ""
            session_error = False
            try:
                done = self.executor.execute(order, service)
            except KeyboardInterrupt:
                self.stop()
                return poll
            except Exception as exc:  # noqa: BLE001
                if getattr(exc, "code", None) == "session_expired":
                    self.mark_session_issue(account, str(exc))
                    session_error = True
                    session_detail = self._session_error_detail(account, exc)
                else:
                    log.error("executor failed: %s", exc)
                self.stats.record_error()
                done = False

            if done:
                self.stats.record_execute()
                try:
                    res = self.client.check(order["id"], account)
                    reward = float(res.get("reward") or 0)
                    on_check = res.get("status") == "on_check"
                    self.stats.record_settle(service.get("platform"), account, reward,
                                             on_check=on_check)
                    self._maybe_notify_settle(reward, service.get("platform"), account)
                    self._track_task(order, reward=reward,
                                     earned=0.0 if on_check else reward,
                                     status="on_check" if on_check else "settled",
                                     detail=self._task_detail(
                                         "dilaporkan; menunggu verifikasi PR.Social"
                                         if on_check else "dibayar"))
                    if on_check:
                        log.info("single: order %s on_check — paid once the platform sees it",
                                 order.get("id"))
                    else:
                        log.info("single: order %s settled (+$%.4f) [%s]",
                                 order.get("id"), reward, account)
                    self._check_goal()
                except ApiError as exc:
                    log.warning("single: check failed for order %s: %s", order.get("id"), exc)
                    self._track_task(order, status="failed",
                                     detail="check gagal: %s" % exc)
                    self.stats.record_error()
            else:
                if session_error:
                    detail = (session_detail or
                              "sesi Instagram kedaluwarsa/ditolak — import ulang cookie di GUI")
                else:
                    detail = self._failure_detail()
                try:
                    self.client.ignore(order["id"], account)
                    self.stats.record_ignore()
                except ApiError as exc:
                    detail += " (ignore: %s)" % exc
                    log.warning("single: ignore failed for order %s: %s", order.get("id"), exc)
                self._track_task(order, status="ignored", detail=detail)

            wait = min(int(order.get("retry_after") or service.get("delay") or 15), 60)
            self._stop.wait(wait)
            return poll  # one order per service per cycle; next cycle rotates

        return poll

    # ------------------------------------------------------------------ #
    # traffic mode
    # ------------------------------------------------------------------ #

    def traffic_cycle(self):
        """One traffic pass: resume taken orders, then take + deliver new ones."""
        poll = int(self.cfg.get("traffic.poll_interval_seconds", 60))
        now = time.monotonic()
        if now < self._traffic_blocked_until:
            return max(1, int(self._traffic_blocked_until - now))

        try:
            by_id = self._traffic_service_map()
        except ApiError as exc:
            if exc.code in ("platform_not_allowed", "traffic_not_on_key"):
                return self._block_traffic(exc)
            log.warning("traffic: services fetch failed: %s", exc)
            return max(poll, 120)

        # 1) finish anything still taken from earlier cycles
        try:
            pending = self.client.traffic_taken().get("orders", [])
        except ApiError as exc:
            if exc.code in ("platform_not_allowed", "traffic_not_on_key"):
                return self._block_traffic(exc)
            log.warning("traffic: taken-list failed: %s", exc)
            pending = []
        for order in pending:
            if self._stop.is_set():
                break
            self._deliver_traffic_order(order, by_id)

        # 2) take new orders
        if not by_id:
            log.info("traffic: no traffic services returned by API — waiting %ds", poll)
            return poll
        wanted = set(self.cfg.get("traffic.service_ids", []) or [])
        candidates = [s for s in by_id.values()
                      if not wanted or s.get("service_id") in wanted]
        if not candidates:
            log.info("traffic: configured service_ids not offered — waiting %ds", poll)
            return poll

        try:
            orders = self.client.traffic_orders(
                service_ids=[s.get("service_id") for s in candidates], limit=100
            ).get("orders", [])
        except ApiError as exc:
            if exc.code in ("platform_not_allowed", "traffic_not_on_key"):
                return self._block_traffic(exc)
            log.warning("traffic: orders fetch failed: %s", exc)
            return poll * 2

        if not orders:
            log.info("traffic: no open traffic orders — waiting %ds", poll)
            return poll

        max_take = int(self.cfg.get("traffic.max_orders_per_cycle", 5))
        take_ids = [o.get("order_id") for o in orders[:max_take]]
        try:
            res = self.client.traffic_take(take_ids)
        except ApiError as exc:
            if exc.code in ("platform_not_allowed", "traffic_not_on_key"):
                return self._block_traffic(exc)
            log.warning("traffic: take failed: %s", exc)
            return poll

        taken = []
        for item in res.get("results", []):
            if item.get("ok"):
                taken.append(item.get("order") or {"order_id": item.get("order_id")})
            else:
                log.warning("traffic: take failed for order %s: %s",
                            item.get("order_id"), item.get("error"))
        for order in taken:
            if self._stop.is_set():
                break
            self._deliver_traffic_order(order, by_id)
        return poll

    def _deliver_traffic_order(self, order, by_id):
        oid = order.get("order_id") or order.get("id")
        url = order.get("url")
        quantity = int(order.get("quantity") or 1)
        already = int(order.get("delivered") or order.get("delivered_visits") or 0)
        service = by_id.get(order.get("service_id"), {})
        seconds = (service.get("seconds") or service.get("seconds_on_page")
                   or service.get("dwell_seconds") or 15)

        deliverer = TrafficDeliverer(
            dwell_extra_seconds=self.cfg.get("traffic.dwell_extra_seconds", 0),
            max_visits=self.cfg.get("traffic.max_visits_per_order", 100),
        )
        remaining = max(0, quantity - already)
        if remaining > 0 and url:
            delivered_now = deliverer.deliver(url, seconds, remaining)
            self.stats.record_visit(delivered_now)
        else:
            delivered_now = 0
        total = already + delivered_now

        reports = [{"order_id": oid, "delivered": total,
                    "done": bool(total >= quantity and remaining == 0)}]
        try:
            res = self.client.traffic_report(reports)
        except ApiError as exc:
            log.warning("traffic: report failed for order %s: %s", oid, exc)
            self.stats.record_error()
            return
        for item in res.get("results", []):
            if item.get("ok"):
                earned = float(item.get("earned") or 0)
                self.stats.record_settle("traffic", "traffic", earned)
                self._maybe_notify_settle(earned, "traffic", "traffic")
                log.info("traffic: order %s reported — delivered %s, earned $%.4f%s",
                         oid, item.get("delivered", total), earned,
                         " (closed)" if item.get("closed") else "")
            else:
                log.warning("traffic: report item error for order %s: %s", oid, item.get("error"))
                self.stats.record_error()
        self._check_goal()

    # ------------------------------------------------------------------ #
    # shared helpers
    # ------------------------------------------------------------------ #

    def _send_reports(self, reports, service):
        if not reports:
            return
        for chunk in _chunks(reports, 500):
            try:
                res = self.client.report(chunk)
            except ApiError as exc:
                log.error("report failed (%d items): %s", len(chunk), exc)
                self.stats.record_error()
                for report_item in chunk:
                    self._track_task(report_item, status="failed",
                                     detail="report gagal: %s" % exc)
                continue
            for item in res.get("results", []):
                if item.get("ok"):
                    reward = float(item.get("reward") or service.get("reward") or 0)
                    account = item.get("account")
                    on_check = item.get("status") == "on_check"
                    self.stats.record_settle(service.get("platform"), account, reward,
                                             on_check=on_check)
                    self._maybe_notify_settle(reward, service.get("platform"), account)
                    self._track_task({"order_id": item.get("order_id"),
                                      "account": account or "?"},
                                     reward=reward,
                                     earned=0.0 if on_check else reward,
                                     status="on_check" if on_check else "settled",
                                     detail=self._task_detail(
                                         "dilaporkan; menunggu verifikasi PR.Social"
                                         if on_check else "dibayar"))
                    if on_check:
                        log.info("report: order %s on_check — paid once seen", item.get("order_id"))
                    else:
                        log.info("report: order %s settled (+$%.4f) [%s]",
                                 item.get("order_id"), reward, account or "?")
                else:
                    log.warning("report: order %s not settled: %s",
                                item.get("order_id"), item.get("error"))
                    self._track_task({"order_id": item.get("order_id"),
                                      "account": item.get("account") or "?"},
                                     status="failed",
                                     detail=str(item.get("error") or "gagal"))
                    self.stats.record_error()
        self._check_goal()

    def _handle_cycle_error(self, exc, default_wait, context, sid):
        code = exc.code
        if code == "empty":
            wait = exc.retry_after or 60
            log.info("%s: service %s empty — backing off %ss", context, sid, wait)
        elif code == "flood":
            wait = exc.retry_after or 60
            log.info("%s: flood — waiting %ss", context, wait)
        elif code == "account_not_confirmed":
            self._explain_confirm()
            log.info("%s: service %s skipped (account_not_confirmed) — trying another service",
                     context, sid)
            return default_wait
        elif code in ("account_limit", "account_paused"):
            wait = max(1, int(exc.retry_after or default_wait))
            limit = str((exc.payload or {}).get("limit") or "")
            log.info("%s: service %s %s%s — backing off %ss", context, sid, code,
                     (" (limit=%s)" % limit) if limit else "", wait)
            return wait
        elif code in SOFT_SKIP_CODES:
            log.info("%s: service %s skipped (%s) — trying another service", context, sid, code)
            return default_wait
        elif code == "service_unavailable":
            wait = max(exc.retry_after or 30, 30)
            log.warning("%s: API unavailable — retrying in %ss", context, wait)
        else:
            log.error("%s: unexpected error on service %s: %s", context, sid, exc)
            self.stats.record_error()
            wait = default_wait
        self._stop.wait(wait)
        return wait

    # ------------------------------------------------------------------ #
    # runners
    # ------------------------------------------------------------------ #

    def _loop(self, cycle_fn, label):
        enabled_state = None
        try:
            while not self._stop.is_set():
                if not self.cfg.get("%s.enabled" % label, True):
                    if enabled_state is not False:
                        log.info("mode '%s' nonaktif — menunggu diaktifkan dari GUI", label)
                        enabled_state = False
                    self._stop.wait(0.5)
                    continue
                if enabled_state is False:
                    log.info("mode '%s' diaktifkan kembali — mulai bekerja", label)
                enabled_state = True
                if self._pause.is_set():
                    self._pause.wait(0.5)
                    continue
                try:
                    wait = cycle_fn()
                except ApiError as exc:
                    log.error("%s: cycle failed: %s", label, exc)
                    self.stats.record_error()
                    wait = 60
                except Exception as exc:  # noqa: BLE001 — keep the bot alive on surprises
                    log.exception("%s: unexpected error: %s", label, exc)
                    self.stats.record_error()
                    wait = 60
                self.mode_cycles[label] = self.mode_cycles.get(label, 0) + 1
                self.mode_last[label] = time.time()
                if wait:
                    self._stop.wait(wait)
        finally:
            self._close_executor()

    def _close_executor(self):
        closer = getattr(self.executor, "close_thread", None) or getattr(self.executor, "close", None)
        if callable(closer):
            try:
                closer()
            except Exception:  # noqa: BLE001
                pass

    def run_once(self):
        """One cycle of each enabled mode — useful for smoke tests."""
        try:
            if self.cfg.get("batch.enabled", True):
                self.batch_cycle()
            if self.cfg.get("single.enabled", True):
                self.single_cycle()
            if self.cfg.get("traffic.enabled", True):
                self.traffic_cycle()
        finally:
            self._close_executor()

    def run(self, mode=None, show_summary=True):
        mode = (mode or self.cfg.get("mode", "all")).lower()
        runners = {
            "batch": self.run_batch,
            "single": self.run_single,
            "traffic": self.run_traffic,
            "all": self.run_all,
        }
        if mode not in runners:
            raise ValueError("unknown mode '%s' (batch|single|traffic|all)" % mode)
        try:
            runners[mode]()
        except KeyboardInterrupt:
            log.info("interrupted — shutting down")
            self.stop()
        finally:
            if show_summary:
                print()
                print(self.stats.summary())

    def run_batch(self):
        self._loop(self.batch_cycle, "batch")

    def run_single(self):
        self._loop(self.single_cycle, "single")

    def run_traffic(self):
        self._loop(self.traffic_cycle, "traffic")

    def run_all(self):
        threads = []
        cycles = (("batch", self.batch_cycle), ("single", self.single_cycle),
                  ("traffic", self.traffic_cycle))
        for name, cycle_fn in cycles:
            t = threading.Thread(target=self._loop, args=(cycle_fn, name),
                                 name="worker-%s" % name, daemon=True)
            t.start()
            threads.append(t)
        if not any(self.cfg.get("%s.enabled" % name, True)
                   for name, _ in cycles):
            log.info("semua mode nonaktif di config — thread standby menunggu diaktifkan dari GUI")
        try:
            while not self._stop.is_set() and any(t.is_alive() for t in threads):
                self._stop.wait(1)
        except KeyboardInterrupt:
            log.info("interrupted — shutting down")
            self.stop()
        for t in threads:
            t.join(timeout=10)
