"""Session + persistent statistics for the worker.

Stats  — counters for the current run (in-memory, shown in the summary/TUI).
Store  — all-time + per-UTC-day counters persisted to a JSON file (state.json),
         so earnings survive restarts and `stats` / the TUI can show them.
"""

import json
import os
import threading
import time
from datetime import datetime, timezone


def _today():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


class Store:
    """Persistent counters (all-time + per UTC day). Thread-safe, atomic saves."""

    DEFAULTS = {
        "all_time": {
            "executed": 0, "settled": 0, "ignored": 0, "visits": 0, "errors": 0,
            "on_check": 0, "pending_estimated": 0.0,
            "earned": 0.0, "by_platform": {}, "by_account": {},
        },
        "days": {},
        "tasks": [],
    }

    def __init__(self, path="state.json"):
        self.path = path
        self.lock = threading.Lock()
        self.data = json.loads(json.dumps(self.DEFAULTS))  # deep copy
        self._load()

    def _load(self):
        if not self.path or not os.path.exists(self.path):
            return
        try:
            with open(self.path, encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                for key, value in loaded.items():
                    if key == "all_time" and isinstance(value, dict):
                        self.data["all_time"].update(value)
                    elif key == "days" and isinstance(value, dict):
                        self.data["days"].update(value)
                    elif key == "tasks" and isinstance(value, list):
                        self.data["tasks"] = [t for t in value if isinstance(t, dict)][-500:]
        except (json.JSONDecodeError, OSError) as exc:
            # Corrupt file — start fresh, keep the broken one as a backup.
            try:
                if os.path.exists(self.path):
                    os.replace(self.path, self.path + ".corrupt")
            except OSError:
                pass
            print("warning: could not read %s (%s) — starting fresh" % (self.path, exc))

    def _save(self):
        if not self.path:
            return
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self.data, fh, indent=2)
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
            os.replace(tmp, self.path)
        except OSError as exc:
            print("warning: could not save %s: %s" % (self.path, exc))

    def _day(self):
        return self.data["days"].setdefault(
            _today(), {"executed": 0, "settled": 0, "visits": 0, "earned": 0.0,
                        "on_check": 0, "pending_estimated": 0.0})

    # --- record helpers (each locks internally and saves) ---

    def record_settle(self, platform, account, reward=0.0):
        with self.lock:
            at = self.data["all_time"]
            at["settled"] += 1
            at["earned"] += reward
            plat = platform or "?"
            at["by_platform"][plat] = at["by_platform"].get(plat, 0.0) + reward
            acct = at["by_account"].setdefault(account or "?", {"settled": 0, "earned": 0.0})
            acct["settled"] += 1
            acct["earned"] += reward
            day = self._day()
            day["settled"] += 1
            day["earned"] += reward
            self._save()

    def record_execute(self):
        with self.lock:
            self.data["all_time"]["executed"] += 1
            self._day()["executed"] += 1
            self._save()

    def record_ignore(self):
        with self.lock:
            self.data["all_time"]["ignored"] += 1
            self._save()

    def record_visit(self, count):
        with self.lock:
            self.data["all_time"]["visits"] += count
            self._day()["visits"] += count
            self._save()

    def record_error(self):
        with self.lock:
            self.data["all_time"]["errors"] += 1
            self._save()

    # --- readers ---

    def record_on_check(self, reward=0.0):
        with self.lock:
            at = self.data["all_time"]
            at["on_check"] = int(at.get("on_check", 0) or 0) + 1
            at["pending_estimated"] = float(at.get("pending_estimated", 0.0) or 0.0) + float(reward or 0)
            day = self._day()
            day["on_check"] = int(day.get("on_check", 0) or 0) + 1
            day["pending_estimated"] = float(day.get("pending_estimated", 0.0) or 0.0) + float(reward or 0)
            self._save()

    def record_task(self, task):
        """Insert or update a tracked task (order) in the local task ledger."""
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        oid = task.get("order_id")
        account = task.get("account") or "?"
        with self.lock:
            items = self.data.setdefault("tasks", [])
            current = None
            for item in reversed(items):
                if item.get("order_id") == oid and (item.get("account") or "?") == account:
                    current = item
                    break
            if current is None:
                current = {"order_id": oid, "account": account, "created_at": now}
                items.append(current)
            for key, value in task.items():
                if value is not None:
                    current[key] = value
            current["account"] = account
            current["updated_at"] = now
            if len(items) > 500:
                del items[:-500]
            self._save()
            return dict(current)

    def list_tasks(self, limit=200):
        with self.lock:
            return [dict(t) for t in list(reversed(self.data.get("tasks", [])))[:max(1, int(limit))]]

    def today_earned(self):
        with self.lock:
            return float(self._day().get("earned", 0.0))

    def today(self):
        with self.lock:
            return dict(self._day())

    def all_time(self):
        with self.lock:
            return dict(self.data["all_time"])

    def top_accounts(self, limit=10):
        with self.lock:
            items = sorted(self.data["all_time"]["by_account"].items(),
                           key=lambda kv: -kv[1].get("earned", 0.0))
            return items[:limit]

    def summary(self):
        at = self.all_time()
        day = self.today()
        lines = [
            "=== persistent stats (%s) ===" % self.path,
            "all-time     : $%.4f earned · %d settled · %d on_check ($%.4f pending) · "
            "%d executed · %d ignored · %d visits · %d errors"
            % (at.get("earned", 0.0), at.get("settled", 0), at.get("on_check", 0),
               at.get("pending_estimated", 0.0), at.get("executed", 0),
               at.get("ignored", 0), at.get("visits", 0), at.get("errors", 0)),
            "today (UTC)  : $%.4f earned · %d settled · %d on_check ($%.4f pending) · %d visits"
            % (day.get("earned", 0.0), day.get("settled", 0), day.get("on_check", 0),
               day.get("pending_estimated", 0.0), day.get("visits", 0)),
        ]
        platforms = sorted(at.get("by_platform", {}).items(), key=lambda kv: -kv[1])[:8]
        for platform, amount in platforms:
            lines.append("  %-12s $%.4f" % (platform, amount))
        return "\n".join(lines)


class Stats:
    """Current-run counters; mirrors earnings into an optional Store."""

    def __init__(self, store=None):
        self.lock = threading.Lock()
        self.store = store
        self.started_at = time.time()
        self.orders_executed = 0
        self.orders_settled = 0
        self.orders_on_check = 0
        self.orders_ignored = 0
        self.visits_delivered = 0
        self.earnings = 0.0
        self.pending_earnings = 0.0
        self.by_platform = {}
        self.by_account = {}
        self.errors = 0

    def record_settle(self, platform, account=None, reward=0.0, on_check=False):
        reward = float(reward or 0)
        if on_check:
            # PR.Social pays Instagram likes/follows only after its check sees the
            # action. Keep this as pending instead of counting it as settled.
            with self.lock:
                self.orders_on_check += 1
                self.pending_earnings += reward
            if self.store:
                self.store.record_on_check(reward)
            return
        with self.lock:
            self.orders_settled += 1
            self.earnings += reward
            plat = platform or "?"
            self.by_platform[plat] = self.by_platform.get(plat, 0.0) + reward
            acct = self.by_account.setdefault(account or "?", {"settled": 0, "earned": 0.0})
            acct["settled"] += 1
            acct["earned"] += reward
        if self.store:
            self.store.record_settle(platform, account, reward)

    def record_execute(self):
        with self.lock:
            self.orders_executed += 1
        if self.store:
            self.store.record_execute()

    def record_ignore(self):
        with self.lock:
            self.orders_ignored += 1
        if self.store:
            self.store.record_ignore()

    def record_visit(self, count):
        with self.lock:
            self.visits_delivered += count
        if self.store:
            self.store.record_visit(count)

    def record_error(self):
        with self.lock:
            self.errors += 1
        if self.store:
            self.store.record_error()

    def uptime(self):
        return time.time() - self.started_at

    def summary(self):
        lines = [
            "=== session summary ===",
            "orders executed : %d" % self.orders_executed,
            "orders settled  : %d (dibayar langsung)" % self.orders_settled,
            "orders on check : %d (menunggu verifikasi PR.Social, est. $%.4f)"
            % (self.orders_on_check, self.pending_earnings),
            "orders ignored  : %d" % self.orders_ignored,
            "visits delivered: %d" % self.visits_delivered,
            "errors          : %d" % self.errors,
            "earnings        : $%.4f (settled)" % self.earnings,
        ]
        for platform, amount in sorted(self.by_platform.items(), key=lambda kv: -kv[1]):
            lines.append("  %-12s $%.4f" % (platform, amount))
        for account, info in sorted(self.by_account.items(), key=lambda kv: -kv[1]["earned"])[:5]:
            lines.append("  @%-11s $%.4f (%d tasks)" % (account, info["earned"], info["settled"]))
        lines.append("note: Instagram like/follow rewards are credited once the platform's check sees them.")
        return "\n".join(lines)
