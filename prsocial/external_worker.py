"""Separate ledger + dry-run planner for the experimental Worker Web pathway.

This module is intentionally independent from ``worker.py`` / ``stats.py``:
the web-task ledger lives in its own JSON file (default ``external_state.json``,
mode 0600) and never mixes earnings, counters, or task history with the
official API-key worker.

Safety contract:
  * ``refresh()`` only reads the web task catalog (GET) via ``web_tasks``.
  * ``plan()`` only writes a local dry-run plan to the external ledger.
  * Live execution is handled by ``external_executor.ExternalWebExecutor`` and
    requires ``external.allow_live_actions=true`` plus an explicit confirm flag;
    counters only advance after real server + DOM verification.
"""

import copy
import json
import os
import re
import threading
import time
from datetime import datetime, timezone

from .external_adapters import supported_actions as _supported_actions
from .external_executor import ExternalExecutorError, ExternalWebExecutor
from .external_sessions import (
    PLATFORM_LABELS,
    PLATFORM_SPECS,
    SessionStore,
    _safe_error as _safe_msg,
    connect_session as _connect_platform_session,
)
from .web_tasks import (
    DEFAULT_LIMIT,
    MAX_LIMIT,
    SUPPORTED_PLATFORMS,
    fetch_external_snapshot,
    site_url,
)


class ExternalError(Exception):
    """User-facing error for the external pathway (safe message only)."""


def _utc_now_iso():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _utc_day():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _to_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _normalize_limit(value, default=0):
    """Normalize an optional limit: 0 means unlimited; >0 is an optional cap."""
    if value is None or (isinstance(value, str) and not value.strip()):
        return max(0, _to_int(default, 0))
    try:
        return max(0, int(float(value)))
    except (TypeError, ValueError):
        return max(0, _to_int(default, 0))


def _to_float(value, default=0.0):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


class ExternalLedger:
    """Persistent dry-run ledger for external web tasks (thread-safe, 0600)."""

    DEFAULTS = {
        "version": 1,
        "created_at": "",
        "updated_at": "",
        "last_discovery_at": "",
        "last_plan_at": "",
        "all_time": {
            "discovered": 0,
            "discovered_by_platform": {},
            "planned": 0,
            "executed": 0,
            "submitted": 0,
            "settled": 0,
            "rejected": 0,
            "errors": 0,
            "skipped": 0,
            "earned": 0.0,
        },
        "days": {},
        "tasks": [],
        "live_tasks": {},
        "runs": [],
        "last_live_at": "",
    }

    def __init__(self, path="external_state.json"):
        self.path = path
        self.lock = threading.RLock()
        self.data = copy.deepcopy(self.DEFAULTS)
        now = _utc_now_iso()
        self.data["created_at"] = now
        self.data["updated_at"] = now
        self._load()

    def _load(self):
        if not self.path or not os.path.exists(self.path):
            return
        try:
            with open(self.path, encoding="utf-8") as fh:
                loaded = json.load(fh)
        except (OSError, ValueError):
            try:
                os.replace(self.path, self.path + ".corrupt")
            except OSError:
                pass
            return
        if not isinstance(loaded, dict):
            return
        for key in ("version", "created_at", "updated_at",
                    "last_discovery_at", "last_plan_at", "last_live_at"):
            if key in loaded:
                self.data[key] = loaded[key]
        at = loaded.get("all_time")
        if isinstance(at, dict):
            self.data["all_time"].update(at)
        if not isinstance(self.data["all_time"].get("discovered_by_platform"), dict):
            self.data["all_time"]["discovered_by_platform"] = {}
        if isinstance(loaded.get("days"), dict):
            self.data["days"] = loaded["days"]
        if isinstance(loaded.get("tasks"), list):
            self.data["tasks"] = [t for t in loaded["tasks"] if isinstance(t, dict)][-300:]
        if isinstance(loaded.get("live_tasks"), dict):
            self.data["live_tasks"] = {
                str(k): v for k, v in loaded["live_tasks"].items()
                if isinstance(v, dict)
            }
            if len(self.data["live_tasks"]) > 300:
                keys = sorted(self.data["live_tasks"].keys(),
                              key=lambda k: _to_int(self.data["live_tasks"][k].get("order_id"), 0))
                for key in keys[:-300]:
                    self.data["live_tasks"].pop(key, None)
        if isinstance(loaded.get("runs"), list):
            self.data["runs"] = [r for r in loaded["runs"] if isinstance(r, dict)][-50:]
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    def _save(self):
        if not self.path:
            return
        parent = os.path.dirname(os.path.abspath(self.path))
        try:
            if parent and not os.path.isdir(parent):
                os.makedirs(parent, exist_ok=True)
            tmp = self.path + ".tmp"
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(self.data, fh, indent=2, ensure_ascii=False)
            try:
                os.chmod(tmp, 0o600)
            except OSError:
                pass
            os.replace(tmp, self.path)
        except OSError:
            pass

    def _day(self, create=True):
        today = _utc_day()
        if create:
            return self.data["days"].setdefault(today, {
                "discovered": 0, "planned": 0, "executed": 0,
                "submitted": 0, "settled": 0, "rejected": 0,
                "skipped": 0, "errors": 0, "earned": 0.0,
            })
        item = self.data["days"].get(today)
        return dict(item) if isinstance(item, dict) else {
            "discovered": 0, "planned": 0, "executed": 0,
            "submitted": 0, "settled": 0, "rejected": 0,
            "skipped": 0, "errors": 0, "earned": 0.0,
        }

    def record_discovery(self, tasks, fetched_at=None):
        """Upsert discovered task metadata; only new task IDs increment counters."""
        now = _utc_now_iso()
        with self.lock:
            items = self.data.setdefault("tasks", [])
            index = {str(t.get("id")): t for t in items if isinstance(t, dict)}
            new_count = 0
            new_platforms = {}
            for task in tasks or []:
                if not isinstance(task, dict):
                    continue
                key = str(task.get("id") or "")
                if not key:
                    continue
                reward = round(float(task.get("reward") or 0.0), 6)
                remaining = max(0, _to_int(task.get("remaining")))
                rec = index.get(key)
                if rec is None:
                    rec = {
                        "id": task.get("id"),
                        "platform": str(task.get("platform") or "")[:32],
                        "action": str(task.get("action") or "")[:32],
                        "label": str(task.get("label") or "")[:120],
                        "reward": reward,
                        "remaining": remaining,
                        "target": str(task.get("target") or "")[:80],
                        "first_seen_at": now,
                        "last_seen_at": now,
                    }
                    items.append(rec)
                    index[key] = rec
                    new_count += 1
                    plat = str(task.get("platform") or "?")[:32]
                    new_platforms[plat] = new_platforms.get(plat, 0) + 1
                else:
                    rec["platform"] = str(task.get("platform") or rec.get("platform") or "")[:32]
                    rec["action"] = str(task.get("action") or rec.get("action") or "")[:32]
                    rec["label"] = str(task.get("label") or rec.get("label") or "")[:120]
                    rec["reward"] = reward
                    rec["remaining"] = remaining
                    rec["target"] = str(task.get("target") or rec.get("target") or "")[:80]
                    rec["last_seen_at"] = now
            if len(items) > 300:
                del items[:-300]
            if new_count:
                at = self.data["all_time"]
                at["discovered"] = _to_int(at.get("discovered")) + new_count
                by_plat = at.setdefault("discovered_by_platform", {})
                for plat, count in new_platforms.items():
                    by_plat[plat] = _to_int(by_plat.get(plat)) + count
                day = self._day()
                day["discovered"] = _to_int(day.get("discovered")) + new_count
            self.data["last_discovery_at"] = now
            self.data["updated_at"] = now
            self._save()
            return {"new": new_count, "tracked": len(items)}

    def record_plan(self, filters, selected):
        """Persist one local dry-run plan (no external action is performed)."""
        now = _utc_now_iso()
        selected = [dict(s) for s in (selected or []) if isinstance(s, dict)]
        with self.lock:
            runs = self.data.setdefault("runs", [])
            run = {
                "id": "dry-%d-%d" % (int(time.time() * 1000), len(runs) + 1),
                "kind": "dry_run",
                "mode": "dry_run",
                "created_at": now,
                "filters": dict(filters or {}),
                "selected_count": len(selected),
                "estimated_reward": round(
                    sum(float(s.get("reward") or 0.0) for s in selected), 6),
                "selected": selected,
                "executed": 0,
                "submitted": 0,
                "live_actions_sent": 0,
                "note": "Dry-run lokal — tidak ada aksi yang dikirim ke PR.Social.",
            }
            runs.append(run)
            if len(runs) > 50:
                del runs[:-50]
            at = self.data["all_time"]
            at["planned"] = _to_int(at.get("planned")) + len(selected)
            day = self._day()
            day["planned"] = _to_int(day.get("planned")) + len(selected)
            self.data["last_plan_at"] = now
            self.data["updated_at"] = now
            self._save()
            return copy.deepcopy(run)

    # ------------------------------------------------------------------ #
    # live execution ledger (separate counters, guarded once-per-order)
    # ------------------------------------------------------------------ #
    def _bump_live(self, field, amount=1):
        self.data["all_time"][field] = _to_int(self.data["all_time"].get(field)) + amount
        day = self._day()
        day[field] = _to_int(day.get(field)) + amount

    def _live_entry(self, order_id, meta=None):
        tasks = self.data.setdefault("live_tasks", {})
        oid = _to_int(order_id, 0)
        key = str(oid)
        rec = tasks.get(key)
        meta = meta if isinstance(meta, dict) else {}
        if not isinstance(rec, dict):
            rec = {
                "order_id": oid,
                "platform": str(meta.get("platform") or "")[:32],
                "action": str(meta.get("action") or "")[:32],
                "label": str(meta.get("label") or "")[:120],
                "reward": round(max(0.0, float(meta.get("reward") or 0.0)), 6),
                "target": str(meta.get("target") or "")[:120],
                "status": "idle",
                "reason": "",
                "message": "",
                "executed_counted": False,
                "submitted_counted": False,
                "settled_counted": False,
                "rejected_counted": False,
                "skipped_counted": False,
                "errors_counted": False,
                "claimed_at": "",
                "dom_verified_at": "",
                "updated_at": "",
                "last_attempt_ts": 0.0,
                "next_check_ts": 0.0,
                "wait_seconds": 0,
                "wait_min": 0,
                "reward_credited": 0.0,
                "review_kind": "",
                "screenshot_submitted": False,
            }
            tasks[key] = rec
        else:
            for field in ("platform", "action", "label", "target"):
                if meta.get(field):
                    rec[field] = str(meta.get(field))[:120]
            if "reward" in meta and meta.get("reward") is not None:
                try:
                    rec["reward"] = round(max(0.0, float(meta.get("reward"))), 6)
                except (TypeError, ValueError):
                    pass
        if meta.get("review_kind"):
            rec["review_kind"] = str(meta.get("review_kind"))[:24]
        return rec

    def _finish_live(self):
        self.data["updated_at"] = _utc_now_iso()
        self._save()

    def task_record(self, order_id):
        with self.lock:
            rec = (self.data.get("live_tasks") or {}).get(str(_to_int(order_id, 0)))
            return copy.deepcopy(rec) if isinstance(rec, dict) else None

    def record_live_claim(self, order_id, meta=None, account_id=None):
        now_ts = time.time()
        now = _utc_now_iso()
        with self.lock:
            rec = self._live_entry(order_id, meta)
            rec.update({
                "status": "started", "reason": "", "message": "Dimulai di PR.Social.",
                "claimed_at": now, "updated_at": now,
                "last_attempt_ts": round(now_ts, 3),
                "next_check_ts": 0.0, "wait_seconds": 0, "wait_min": 0,
                "account_id": _to_int(account_id, 0) or None,
                "screenshot_submitted": False,
            })
            self._finish_live()
            return copy.deepcopy(rec)

    def reopen_live_task(self, order_id, meta=None, status="verify_pending",
                         reason="resumed", message=None):
        """Reopen an order that PR.Social still holds in_progress.

        If the worker had previously counted it as rejected (for example when
        the browser action timed out locally before PR.Social released the
        slot), undo that rejected count while the order is resumed and keep
        the final counters honest.
        """
        now_ts = time.time()
        with self.lock:
            rec = self._live_entry(order_id, meta)
            if rec.get("rejected_counted"):
                rec["rejected_counted"] = False
                at = self.data["all_time"]
                at["rejected"] = max(0, _to_int(at.get("rejected")) - 1)
                day = self._day()
                day["rejected"] = max(0, _to_int(day.get("rejected")) - 1)
            if meta.get("review_kind"):
                rec["review_kind"] = str(meta.get("review_kind"))[:24]
            rec.update({
                "status": str(status or "verify_pending")[:32],
                "reason": str(reason or "resumed")[:64],
                "message": (str(message)[:200] if message
                            else "Tugas dilanjutkan manual dari status in_progress PR.Social."),
                "updated_at": _utc_now_iso(),
                "last_attempt_ts": round(now_ts, 3),
                "next_check_ts": 0.0, "wait_seconds": 0, "wait_min": 0,
                "screenshot_submitted": False,
            })
            self._finish_live()
            return copy.deepcopy(rec)

    def record_live_dom(self, order_id, meta=None, already=False):
        now = _utc_now_iso()
        with self.lock:
            rec = self._live_entry(order_id, meta)
            rec.update({
                "status": "dom_verified",
                "reason": "already_done" if already else "verified",
                "message": ("Aksi sudah ada di halaman." if already
                            else "Aksi terverifikasi di halaman."),
                "dom_verified_at": now, "updated_at": now,
                "last_attempt_ts": round(time.time(), 3),
                "next_check_ts": 0.0, "wait_seconds": 0,
            })
            if not rec.get("executed_counted"):
                rec["executed_counted"] = True
                self._bump_live("executed", 1)
            self._finish_live()
            return copy.deepcopy(rec)

    def record_live_verify_pending(self, order_id, meta=None, reason="", wait_seconds=30,
                                   verified=False, clicked=False, review_kind=None,
                                   screenshot_submitted=None, message=None):
        wait_s = max(1, min(3600, _to_int(wait_seconds, 30)))
        now_ts = time.time()
        with self.lock:
            rec = self._live_entry(order_id, meta)
            if clicked:
                rec["clicked"] = True
            if review_kind:
                rec["review_kind"] = str(review_kind)[:24]
            if screenshot_submitted is not None:
                rec["screenshot_submitted"] = bool(screenshot_submitted)
            rec.update({
                "status": "verify_pending",
                "reason": str(reason or "pending")[:64],
                "message": (str(message)[:200] if message
                            else "Menunggu verifikasi PR.Social (order tetap aktif)."),
                "updated_at": _utc_now_iso(),
                "next_check_ts": round(now_ts + wait_s, 3),
                "wait_seconds": wait_s, "wait_min": 0,
            })
            self._finish_live()
            return copy.deepcopy(rec)

    def record_live_pending_review(self, order_id, meta=None, reward=None, wait_min=1,
                                   reason="queued", verified=False, review_kind=None,
                                   screenshot_submitted=None, message=None):
        wait_m = max(1, min(1440, _to_int(wait_min, 1)))
        now_ts = time.time()
        with self.lock:
            rec = self._live_entry(order_id, meta)
            if reward is not None:
                try:
                    rec["reward"] = round(max(0.0, float(reward)), 6)
                except (TypeError, ValueError):
                    pass
            if review_kind:
                rec["review_kind"] = str(review_kind)[:24]
            if screenshot_submitted is not None:
                rec["screenshot_submitted"] = bool(screenshot_submitted)
            rec.update({
                "status": "pending_review",
                "reason": str(reason or "queued")[:64],
                "message": (str(message)[:200] if message
                            else "Dikirim untuk review PR.Social (±%d menit)." % wait_m),
                "updated_at": _utc_now_iso(),
                "last_attempt_ts": round(now_ts, 3),
                "next_check_ts": round(now_ts + wait_m * 60.0, 3),
                "wait_min": wait_m, "wait_seconds": 0,
            })
            if not rec.get("submitted_counted"):
                rec["submitted_counted"] = True
                self._bump_live("submitted", 1)
            self._finish_live()
            return copy.deepcopy(rec)

    def record_live_approved(self, order_id, meta=None, reward=None, verified=False):
        now_ts = time.time()
        with self.lock:
            rec = self._live_entry(order_id, meta)
            if reward is not None:
                try:
                    rec["reward"] = round(max(0.0, float(reward)), 6)
                except (TypeError, ValueError):
                    pass
            reward_val = round(max(0.0, float(rec.get("reward") or 0.0)), 6)
            rec.update({
                "status": "approved", "reason": "approved",
                "message": "Terverifikasi PR.Social.",
                "updated_at": _utc_now_iso(),
                "last_attempt_ts": round(now_ts, 3),
                "next_check_ts": 0.0, "wait_seconds": 0, "wait_min": 0,
            })
            if not rec.get("executed_counted"):
                # A task may be approved via api-check even when the DOM state
                # transition was too slow to observe; count it as executed once.
                rec["executed_counted"] = True
                self._bump_live("executed", 1)
            if not rec.get("submitted_counted"):
                rec["submitted_counted"] = True
                self._bump_live("submitted", 1)
            if not rec.get("settled_counted"):
                rec["settled_counted"] = True
                rec["reward_credited"] = reward_val
                self._bump_live("settled", 1)
                self.data["all_time"]["earned"] = round(
                    float(self.data["all_time"].get("earned") or 0.0) + reward_val, 6)
                day = self._day()
                day["earned"] = round(float(day.get("earned") or 0.0) + reward_val, 6)
            self._finish_live()
            return copy.deepcopy(rec)

    def record_live_rejected(self, order_id, status="rejected", reason="", meta=None,
                             message=None):
        now_ts = time.time()
        with self.lock:
            rec = self._live_entry(order_id, meta)
            rec.update({
                "status": str(status or "rejected")[:32],
                "reason": str(reason or "")[:64],
                "message": (str(message)[:200] if message
                            else "Tidak lolos verifikasi/tidak aktif."),
                "updated_at": _utc_now_iso(),
                "last_attempt_ts": round(now_ts, 3),
                "next_check_ts": 0.0, "wait_seconds": 0, "wait_min": 0,
            })
            if not rec.get("rejected_counted"):
                rec["rejected_counted"] = True
                self._bump_live("rejected", 1)
            self._finish_live()
            return copy.deepcopy(rec)

    def record_live_skip(self, order_id, reason="", meta=None, blocked=False,
                         message=None):
        now_ts = time.time()
        with self.lock:
            rec = self._live_entry(order_id, meta)
            rec.update({
                "status": "blocked" if blocked else "skipped",
                "reason": str(reason or "")[:64],
                "message": (str(message)[:200] if message
                            else "Dilewati sebelum start."),
                "updated_at": _utc_now_iso(),
                "last_attempt_ts": round(now_ts, 3),
                "next_check_ts": 0.0, "wait_seconds": 0, "wait_min": 0,
            })
            if not rec.get("skipped_counted"):
                rec["skipped_counted"] = True
                self._bump_live("skipped", 1)
            self._finish_live()
            return copy.deepcopy(rec)

    def record_live_failed(self, order_id, reason="", meta=None):
        now_ts = time.time()
        with self.lock:
            rec = self._live_entry(order_id, meta)
            rec.update({
                "status": "failed",
                "reason": str(reason or "")[:64],
                "message": "Permintaan ke PR.Social gagal.",
                "updated_at": _utc_now_iso(),
                "last_attempt_ts": round(now_ts, 3),
                "next_check_ts": 0.0, "wait_seconds": 0, "wait_min": 0,
            })
            if not rec.get("errors_counted"):
                rec["errors_counted"] = True
                self._bump_live("errors", 1)
            self._finish_live()
            return copy.deepcopy(rec)

    def record_live_run(self, run):
        run = copy.deepcopy(run) if isinstance(run, dict) else {}
        now = _utc_now_iso()
        with self.lock:
            runs = self.data.setdefault("runs", [])
            run.setdefault("id", "live-%d" % int(time.time() * 1000))
            run.setdefault("created_at", now)
            runs.append(run)
            if len(runs) > 50:
                del runs[:-50]
            self.data["last_live_at"] = now
            self.data["updated_at"] = now
            self._save()
            return copy.deepcopy(run)

    def pending_rechecks(self, platform=None, now=None, limit=0):
        """Pending orders whose next auto-confirm check is due.

        ``limit <= 0`` (default) returns every due pending order so pending
        tasks never starve or block later work.
        """
        now_ts = float(now if now is not None else time.time())
        plat = str(platform or "").strip().lower()
        out = []
        with self.lock:
            for rec in (self.data.get("live_tasks") or {}).values():
                if not isinstance(rec, dict):
                    continue
                if rec.get("status") not in ("verify_pending", "pending_review"):
                    continue
                if plat and str(rec.get("platform") or "").lower() != plat:
                    continue
                next_ts = float(rec.get("next_check_ts") or 0.0)
                if next_ts > now_ts:
                    continue
                out.append(copy.deepcopy(rec))
        out.sort(key=lambda r: (float(r.get("next_check_ts") or 0.0),
                                _to_int(r.get("order_id"), 0)))
        lim = _normalize_limit(limit, 0)
        return out if lim <= 0 else out[:lim]

    def pending_summary(self, platform=None, now=None):
        """Read-only counts/timing for pending auto-confirm orders."""
        now_ts = float(now if now is not None else time.time())
        plat = str(platform or "").strip().lower()
        out = {
            "total": 0, "due": 0, "next_check_ts": 0.0,
            "by_status": {}, "by_platform": {}, "by_reason": {},
        }
        nearest = 0.0
        with self.lock:
            for rec in (self.data.get("live_tasks") or {}).values():
                if not isinstance(rec, dict):
                    continue
                status = str(rec.get("status") or "")
                if status not in ("verify_pending", "pending_review"):
                    continue
                rec_plat = str(rec.get("platform") or "").lower()
                if plat and rec_plat != plat:
                    continue
                out["total"] += 1
                out["by_status"][status] = out["by_status"].get(status, 0) + 1
                out["by_platform"][rec_plat or "?"] = out["by_platform"].get(rec_plat or "?", 0) + 1
                reason = str(rec.get("reason") or "unknown")[:40]
                out["by_reason"][reason] = out["by_reason"].get(reason, 0) + 1
                next_ts = float(rec.get("next_check_ts") or 0.0)
                if next_ts <= now_ts:
                    out["due"] += 1
                elif nearest <= 0.0 or next_ts < nearest:
                    nearest = next_ts
        out["next_check_ts"] = round(nearest, 3)
        return out

    def _live_status_map(self, limit=100):
        items = [r for r in (self.data.get("live_tasks") or {}).values()
                 if isinstance(r, dict)]
        items.sort(key=lambda r: (_to_int(r.get("order_id"), 0),
                                  str(r.get("updated_at") or "")), reverse=True)
        out = {}
        for rec in items[:max(1, _to_int(limit, 100))]:
            oid = _to_int(rec.get("order_id"), 0)
            if oid <= 0:
                continue
            out[str(oid)] = {
                "status": str(rec.get("status") or ""),
                "reason": str(rec.get("reason") or ""),
                "message": str(rec.get("message") or "")[:160],
                "updated_at": str(rec.get("updated_at") or ""),
                "next_check_ts": float(rec.get("next_check_ts") or 0.0),
                "reward": float(rec.get("reward") or 0.0),
            }
        return out

    def recent_runs(self, limit=5):
        with self.lock:
            runs = [copy.deepcopy(r) for r in (self.data.get("runs") or [])
                    if isinstance(r, dict)]
        return list(reversed(runs))[:max(1, _to_int(limit, 5))]

    def summary(self):
        with self.lock:
            at = self.data.get("all_time") or {}
            perm = ""
            exists = bool(self.path and os.path.exists(self.path))
            if exists:
                try:
                    perm = "%04o" % (os.stat(self.path).st_mode & 0o777)
                except OSError:
                    perm = ""
            return {
                "path": os.path.basename(self.path or ""),
                "exists": exists,
                "mode": perm,
                "created_at": str(self.data.get("created_at") or ""),
                "updated_at": str(self.data.get("updated_at") or ""),
                "last_discovery_at": str(self.data.get("last_discovery_at") or ""),
                "last_plan_at": str(self.data.get("last_plan_at") or ""),
                "last_live_at": str(self.data.get("last_live_at") or ""),
                "all_time": {
                    "discovered": _to_int(at.get("discovered")),
                    "discovered_by_platform": dict(at.get("discovered_by_platform") or {}),
                    "planned": _to_int(at.get("planned")),
                    "executed": _to_int(at.get("executed")),
                    "submitted": _to_int(at.get("submitted")),
                    "settled": _to_int(at.get("settled")),
                    "rejected": _to_int(at.get("rejected")),
                    "errors": _to_int(at.get("errors")),
                    "skipped": _to_int(at.get("skipped")),
                    "earned": round(float(at.get("earned") or 0.0), 6),
                },
                "today": self._day(create=False),
                "tracked_tasks": len(self.data.get("tasks") or []),
                "live_tasks": len(self.data.get("live_tasks") or {}),
                "task_status": self._live_status_map(100),
                "runs": len(self.data.get("runs") or []),
            }


class ExternalWorker:
    """Read-only catalog + dry-run planner + guarded live web executor."""

    def __init__(self, cfg):
        self.cfg = cfg
        self._lock = threading.RLock()
        self._refresh_lock = threading.Lock()
        self._snapshot = None
        self._error = ""
        self._loading = False
        # None = full catalog (all real PR.Social networks); list = subset.
        self._snapshot_requested_platforms = None
        self._last_refresh_attempt = 0.0
        self._auto_refresh_lock = threading.Lock()
        self._auto_refresh_sig = ""
        self._auto_refresh_started = 0.0
        self.ledger = ExternalLedger(self._state_path(cfg))
        self._session_store = SessionStore(cfg)
        self.executor = ExternalWebExecutor(cfg, self.ledger, store=self._session_store)
        self._live_lock = threading.RLock()
        self._live_stop = threading.Event()
        self._live = self._empty_live()
        self._live_thread = None
        self._session_lock = threading.RLock()
        self._session_cancel = threading.Event()
        self._session_job = self._empty_session_job()
        self._session_thread = None
        self._auto_lock = threading.RLock()
        self._auto_stop = threading.Event()
        self._auto = self._empty_auto()
        self._auto_thread = None
        self._auto_live_run_id = ""
        self._auto_stop_label = ""
        self._watch_lock = threading.Lock()
        self._watch_stop = threading.Event()
        self._watch_thread = None

    @staticmethod
    def _empty_live():
        return {
            "running": False, "run_id": "", "platform": "", "action": "",
            "trigger": "", "limit": 0, "selected": 0, "rechecked": 0, "processed": 0,
            "started_at": 0.0, "started_iso": "", "finished_at": 0.0,
            "finished_iso": "", "ok": None, "error": "", "message": "",
            "aborted_reason": "", "fatal_kind": "", "counts": {},
            "skip_counts": {}, "results": [], "progress": {
                "kind": "", "message": "", "order_id": 0, "updated_at": 0.0,
            },
            "log": [],
        }

    @staticmethod
    def _empty_session_job():
        return {
            "running": False, "platform": "", "label": "", "ok": None,
            "error": "", "message": "", "cancelled": False,
            "started_at": 0.0, "started_iso": "", "finished_at": 0.0,
            "finished_iso": "", "log": [],
        }

    @staticmethod
    def _empty_auto():
        return {
            "running": False, "stopping": False, "job_id": "",
            "platform": "all", "action": "all", "limit": 0,
            "interval_seconds": 30.0, "error_backoff_seconds": 90.0,
            "cycles": 0, "runs": 0, "processed": 0, "rechecked": 0,
            "auto_confirm_pending": True,
            "started_at": 0.0, "started_iso": "", "finished_at": 0.0,
            "finished_iso": "", "last_cycle_at": 0.0, "last_cycle_iso": "",
            "next_run_at": 0.0, "last_run_id": "", "last_error": "",
            "last_cycle_eligible": 0, "last_cycle_due": 0, "last_cycle_pending": 0,
            "last_cycle_rechecked": 0, "last_cycle_processed": 0,
            "last_run_ok": None, "last_run_counts": {}, "last_run_message": "",
            "last_run_finished_at": 0.0, "last_run_iso": "",
            "last_skip_counts": {}, "last_aborted_reason": "",
            "stop_reason": "", "message": "Auto eksekusi nonaktif.",
            "log": [],
        }

    @staticmethod
    def _state_path(cfg):
        raw = str(cfg.get("external.state_file", "external_state.json")
                  or "external_state.json").strip()
        if os.path.isabs(raw):
            return raw
        cfg_path = getattr(cfg, "path", None)
        base = os.path.dirname(os.path.abspath(cfg_path)) if cfg_path else os.getcwd()
        return os.path.join(base, raw)

    def enabled(self):
        return bool(self.cfg.get("external.enabled", True))

    def mode(self):
        mode = str(self.cfg.get("external.mode", "dry_run") or "dry_run").strip().lower()
        return mode if mode in ("dry_run", "manual") else "dry_run"

    def configured_platforms(self):
        raw = self.cfg.get("external.platforms", list(SUPPORTED_PLATFORMS))
        out = []
        if isinstance(raw, (list, tuple)):
            for item in raw:
                slug = str(item or "").strip().lower()
                if slug in SUPPORTED_PLATFORMS and slug not in out:
                    out.append(slug)
        return out or list(SUPPORTED_PLATFORMS)

    def max_per_platform(self):
        # 0 = unlimited (semua tugas tiap platform); angka > 0 opsional.
        return _normalize_limit(
            self.cfg.get("external.max_tasks_per_platform", DEFAULT_LIMIT),
            DEFAULT_LIMIT,
        )

    def auto_confirm_pending_enabled(self):
        return bool(self.cfg.get("external.auto_confirm_pending", True))

    def timeout_seconds(self):
        try:
            value = float(self.cfg.get("external.timeout_seconds", 20) or 20)
        except (TypeError, ValueError):
            value = 20.0
        return max(5.0, min(60.0, value))

    def auto_interval_seconds(self):
        try:
            value = float(self.cfg.get("external.auto_interval_seconds", 30) or 30)
        except (TypeError, ValueError):
            value = 30.0
        return max(10.0, min(600.0, value))

    def auto_error_backoff_seconds(self):
        try:
            value = float(self.cfg.get("external.auto_error_backoff_seconds", 90) or 90)
        except (TypeError, ValueError):
            value = 90.0
        return max(15.0, min(900.0, value))

    def tasks_auto_refresh_seconds(self):
        try:
            value = float(self.cfg.get("external.tasks_auto_refresh_seconds", 60) or 60)
        except (TypeError, ValueError):
            value = 60.0
        return max(15.0, min(600.0, value))

    def connected_platforms(self, sessions=None):
        """Configured platforms that have a valid browser session right now."""
        sessions = sessions if isinstance(sessions, dict) else self.sessions_snapshot()
        out = []
        for plat in self.configured_platforms():
            info = sessions.get(plat) or {}
            if isinstance(info, dict) and info.get("valid"):
                out.append(plat)
        return out

    def _maybe_auto_refresh(self):
        """Schedule a read-only refresh of the real PR.Social catalog.

        The catalog mirrors every network returned by PR.Social's web
        ``/tasks`` endpoint, not just connected executor platforms. Runs when
        no full snapshot exists yet, when upgrading an older partial snapshot,
        after a failed load (with backoff) or every
        ``external.tasks_auto_refresh_seconds``. Never blocks the caller.
        """
        if not self.enabled():
            return
        now = time.time()
        with self._auto_refresh_lock:
            with self._lock:
                if self._loading:
                    return
                snap = self._snapshot if isinstance(self._snapshot, dict) else None
                requested = self._snapshot_requested_platforms
                if isinstance(requested, (list, tuple)):
                    requested = list(requested)
                last_attempt = float(self._last_refresh_attempt or 0.0)
            needs = False
            if snap and snap.get("ok") and not snap.get("stale"):
                if requested is not None:
                    # Upgrade a partial (connected-only) snapshot to full catalog.
                    needs = True
                elif now - last_attempt >= self.tasks_auto_refresh_seconds():
                    needs = True
            elif last_attempt <= 0.0 or now - last_attempt >= self.tasks_auto_refresh_seconds():
                needs = True
            if not needs:
                return
            sig = "full"
            if self._auto_refresh_sig == sig and now - self._auto_refresh_started < 2.0:
                return
            self._auto_refresh_sig = sig
            self._auto_refresh_started = now
        thread = threading.Thread(
            target=self._auto_refresh_worker, args=(None,),
            daemon=True, name="external-auto-refresh")
        thread.start()

    def _auto_refresh_worker(self, platforms):
        try:
            self.refresh(force=True, platforms=platforms)
        except Exception:  # noqa: BLE001
            pass

    def refresh(self, force=True, platforms=None):
        """Read-only GET refresh, then return snapshot.

        With ``platforms=None`` the full real PR.Social networks catalog is
        fetched. An explicit platform list is still honored for callers that
        only need connected platforms.
        """
        if not self.enabled():
            with self._lock:
                self._error = "Jalur Worker Web dinonaktifkan (external.enabled=false)."
            return self._compose(include_tasks=True)
        wanted = None
        if platforms is None:
            wanted = None
        elif isinstance(platforms, (list, tuple, set)):
            wanted = [str(p or "").strip().lower() for p in platforms
                      if str(p or "").strip().lower() in SUPPORTED_PLATFORMS]
            deduped = []
            for p in wanted:
                if p not in deduped:
                    deduped.append(p)
            wanted = deduped
        else:
            slug = str(platforms or "").strip().lower()
            wanted = [slug] if slug in SUPPORTED_PLATFORMS else []
        with self._refresh_lock:
            with self._lock:
                self._loading = True
            try:
                snap = fetch_external_snapshot(
                    self.cfg,
                    platforms=wanted,
                    limit=self.max_per_platform(),
                    timeout=self.timeout_seconds(),
                )
            except Exception as exc:  # noqa: BLE001
                snap = {
                    "ok": False,
                    "fetched_at": time.time(),
                    "fetched_iso": _utc_now_iso(),
                    "tasks": [],
                    "error": ("Gagal memuat katalog web: %s" % type(exc).__name__)[:220],
                }
            with self._lock:
                self._loading = False
                self._last_refresh_attempt = time.time()
                self._snapshot_requested_platforms = (
                    None if wanted is None else list(wanted or []))
                if snap.get("ok"):
                    self._snapshot = snap
                    self._error = ""
                    self.ledger.record_discovery(snap.get("tasks") or [],
                                                 snap.get("fetched_at"))
                else:
                    self._error = str(snap.get("error") or "Gagal memuat katalog web.")[:300]
                    prev = self._snapshot if isinstance(self._snapshot, dict) else None
                    if prev and prev.get("tasks"):
                        stale = dict(prev)
                        stale["stale"] = True
                        stale["error"] = self._error
                        stale["last_attempt_at"] = snap.get("fetched_at")
                        stale["last_attempt_iso"] = snap.get("fetched_iso")
                        self._snapshot = stale
                    else:
                        self._snapshot = snap
            return self._compose(include_tasks=True)

    def plan(self, payload):
        """Build a local dry-run plan from the cached read-only snapshot."""
        if not self.enabled():
            raise ExternalError("Jalur Worker Web dinonaktifkan (external.enabled=false).")
        payload = payload if isinstance(payload, dict) else {}
        platform = str(payload.get("platform") or "all").strip().lower()
        if platform != "all" and platform not in SUPPORTED_PLATFORMS:
            raise ExternalError("Platform tidak didukung jalur Worker Web.")
        action = str(payload.get("action") or "all").strip().lower()[:32]
        if not action:
            action = "all"
        limit = _normalize_limit(payload.get("limit"), 0)
        try:
            min_reward = float(payload.get("min_reward", 0.0) or 0.0)
        except (TypeError, ValueError):
            min_reward = 0.0
        min_reward = max(0.0, min(1000.0, min_reward))

        with self._lock:
            snap = dict(self._snapshot) if isinstance(self._snapshot, dict) else None
            err = self._error
        if not snap or not snap.get("ok"):
            raise ExternalError(
                err or "Katalog web belum dimuat — muat katalog (read-only) dulu.")
        tasks = [t for t in (snap.get("tasks") or []) if isinstance(t, dict)]
        if not tasks:
            raise ExternalError("Katalog web kosong — tidak ada tugas untuk direncanakan.")
        matches = []
        for task in tasks:
            if platform != "all" and str(task.get("platform") or "") != platform:
                continue
            if action != "all" and str(task.get("action") or "") != action:
                continue
            if float(task.get("reward") or 0.0) < min_reward:
                continue
            if _to_int(task.get("remaining")) <= 0:
                continue
            matches.append(task)
        matches.sort(key=lambda t: (
            -float(t.get("reward") or 0.0),
            -_to_int(t.get("remaining")),
            _to_int(t.get("id")),
        ))
        if not matches:
            return {
                "ok": True,
                "plan": None,
                "matched": 0,
                "message": "Tidak ada tugas web yang cocok dengan filter rencana.",
                "external": self.full_snapshot(),
            }
        matched_tasks = matches if limit <= 0 else matches[:limit]
        selected = [{
            "id": t.get("id"),
            "platform": t.get("platform"),
            "action": t.get("action"),
            "action_label": t.get("action_label"),
            "label": t.get("label"),
            "reward": float(t.get("reward") or 0.0),
            "remaining": _to_int(t.get("remaining")),
        } for t in matched_tasks]
        filters = {
            "platform": platform,
            "action": action,
            "limit": limit,
            "min_reward": min_reward,
        }
        run = self.ledger.record_plan(filters, selected)
        return {
            "ok": True,
            "plan": run,
            "matched": len(matches),
            "message": "Rencana dry-run disimpan (0 aksi live).",
            "external": self.full_snapshot(),
        }

    def _compose(self, include_tasks):
        sessions = self.sessions_snapshot()
        connected = [p for p in self.configured_platforms()
                     if (sessions.get(p) or {}).get("valid")]
        with self._lock:
            snap = dict(self._snapshot) if isinstance(self._snapshot, dict) else {}
            loading = self._loading
            error = self._error or str(snap.get("error") or "") or ""
            stale = bool(snap.get("stale"))
            loaded = bool(snap.get("fetched_at"))
            ok = bool(loaded and not error and snap.get("ok") and not stale)
            raw_tasks = [t for t in (snap.get("tasks") or []) if isinstance(t, dict)]
            tasks = list(raw_tasks)
            snap_platforms = []
            for p in (snap.get("platforms") or []):
                slug = str(p or "").strip().lower()
                if slug and slug not in snap_platforms:
                    snap_platforms.append(slug)
            snap_networks = [n for n in (snap.get("networks") or [])
                             if isinstance(n, dict) and n.get("platform")]
            snap_meta = snap.get("platform_meta") if isinstance(snap.get("platform_meta"), dict) else {}
            platform_meta = dict(snap_meta)
            snap_caps = snap.get("caps") if isinstance(snap.get("caps"), list) else []
            caps = list(snap_caps)
        connected_set = set(connected)
        by_platform = {}
        by_action = {}
        for task in tasks:
            plat = str(task.get("platform") or "").strip().lower()
            act = str(task.get("action") or "").strip().lower()
            if plat:
                by_platform[plat] = by_platform.get(plat, 0) + 1
            if act:
                by_action[act] = by_action.get(act, 0) + 1
        counts = {"total": len(tasks), "by_platform": by_platform, "by_action": by_action}
        catalog = []
        seen_catalog = set()
        for net in snap_networks:
            slug = str(net.get("platform") or "").strip().lower()
            if not slug or slug in seen_catalog:
                continue
            seen_catalog.add(slug)
            meta = platform_meta.get(slug) or {}
            avail = max(0, _to_int(net.get("count"), _to_int(meta.get("total"), 0)))
            catalog.append({
                "platform": slug,
                "count": int(by_platform.get(slug, 0)),
                "available": avail,
                "linked": bool(net.get("linked")),
                "connected": slug in connected_set,
                "executable": slug in SUPPORTED_PLATFORMS,
                "loaded": slug in snap_platforms,
            })
        for slug in snap_platforms:
            if slug in seen_catalog:
                continue
            seen_catalog.add(slug)
            meta = platform_meta.get(slug) or {}
            avail = max(0, _to_int(meta.get("total"), int(by_platform.get(slug, 0))))
            catalog.append({
                "platform": slug,
                "count": int(by_platform.get(slug, 0)),
                "available": avail,
                "linked": False,
                "connected": slug in connected_set,
                "executable": slug in SUPPORTED_PLATFORMS,
                "loaded": True,
            })
        ledger_summary = self.ledger.summary()
        live_allowed = self.live_allowed()
        mode = self.executor.effective_mode()
        live = self.live_state()
        session_connect = self.session_connect_state()
        auto = self.auto_state()
        pending = self.ledger.pending_summary(now=time.time())
        run_limit = self.executor._live_limit()
        cat_limit = self.executor._per_platform_limit()
        out = {
            "ok": ok,
            "experimental": True,
            "unofficial": True,
            "read_only": True,
            "live_actions": live_allowed,
            "live_capable": True,
            "label": "Worker Web (eksperimental)",
            "source": "prsocial-web-tasks",
            "mode": mode,
            "enabled": self.enabled(),
            "loaded": loaded,
            "loading": loading,
            "stale": stale,
            "fetched_at": float(snap.get("fetched_at") or 0),
            "fetched_iso": str(snap.get("fetched_iso") or ""),
            "last_attempt_at": snap.get("last_attempt_at"),
            "session_found": bool(snap.get("session_found", False)),
            "error": error,
            "note": str(snap.get("note") or ""),
            "errors": list(snap.get("errors") or []),
            "platforms": snap_platforms,
            "catalog_platforms": catalog,
            "connected_platforms": list(connected),
            "supported_platforms": list(SUPPORTED_PLATFORMS),
            "supported_actions": _supported_actions(),
            "counts": counts,
            "caps": caps,
            "socials": snap.get("socials") or {
                "total_accounts": 0, "approved_accounts": 0,
                "linked_platforms": [], "supported": {}, "accounts": [],
            },
            "site_url": site_url(self.cfg),
            "ledger": ledger_summary,
            "sessions": sessions,
            "session_connect": session_connect,
            "live": live,
            "auto": auto,
            "pending": pending,
            "pending_rechecks": pending,
            "pending_watch": self.pending_watch_active(),
            "limits": {
                "live_max_tasks_per_run": run_limit,
                "max_tasks_per_platform": cat_limit,
                "per_run_unlimited": run_limit <= 0,
                "per_platform_unlimited": cat_limit <= 0,
            },
            "policy": {
                "live_actions": live_allowed,
                "live_actions_allowed": live_allowed,
                "locked": not live_allowed,
                "confirm_required": True,
                "auto_available": bool(live_allowed and self.enabled()),
                "auto_running": bool(auto.get("running")),
                "auto_confirm_pending": bool(self.auto_confirm_pending_enabled()),
                "unlimited_default": True,
                "reason": ("Aksi live diizinkan — setiap run tetap butuh konfirmasi eksplisit."
                           if live_allowed else
                           "Aksi live terkunci — hanya preview/dry-run; aktifkan izin live "
                           "dengan konfirmasi untuk mengeksekusi tugas."),
            },
        }
        if include_tasks:
            out["tasks"] = tasks
            out["platform_meta"] = platform_meta
            out["plans"] = self.ledger.recent_runs(5)
        else:
            latest = self.ledger.recent_runs(1)
            out["latest_plan"] = latest[0] if latest else None
        return out

    def full_snapshot(self):
        self._maybe_auto_refresh()
        return self._compose(include_tasks=True)

    def summary(self):
        self._maybe_auto_refresh()
        return self._compose(include_tasks=False)

    # ------------------------------------------------------------------ #
    # executor preview / live run / sessions (guarded)
    # ------------------------------------------------------------------ #
    def live_allowed(self):
        return bool(self.executor.allow_live_actions() and self.enabled())

    def live_state(self):
        with self._live_lock:
            out = copy.deepcopy(self._live)
            out["log"] = list(out.get("log") or [])[-60:]
            return out

    def auto_state(self):
        with self._auto_lock:
            out = copy.deepcopy(self._auto)
            out["log"] = list(out.get("log") or [])[-60:]
        plat = str(out.get("platform") or "all")
        pending = self.ledger.pending_summary(
            platform=plat if plat not in ("", "all") else None,
            now=time.time(),
        )
        out["pending"] = pending
        out["pending_total"] = pending["total"]
        out["pending_due"] = pending["due"]
        out["next_recheck_at"] = pending["next_check_ts"]
        out["auto_confirm_pending"] = bool(self.auto_confirm_pending_enabled())
        return out

    def session_connect_state(self):
        with self._session_lock:
            out = copy.deepcopy(self._session_job)
            out["log"] = list(out.get("log") or [])[-40:]
            return out

    # ------------------------------------------------------------------ #
    # manual-run pending auto-confirm watcher (api-check until resolved)
    # ------------------------------------------------------------------ #
    def pending_watch_active(self):
        with self._watch_lock:
            t = self._watch_thread
            return bool(t is not None and t.is_alive())

    def _maybe_start_pending_watch(self):
        if not self.auto_confirm_pending_enabled():
            return False
        if not self.enabled() or not self.live_allowed():
            return False
        if int(self.ledger.pending_summary(now=time.time()).get("total") or 0) <= 0:
            return False
        with self._watch_lock:
            t = self._watch_thread
            stop_old = self._watch_stop
            if t is not None and t.is_alive() and not stop_old.is_set():
                return True
        if t is not None and t.is_alive():
            # Previous watcher was stopped (e.g. stop_run); let it finish so a
            # fresh watcher can pick up pending orders after the next run.
            t.join(timeout=0.6)
        with self._watch_lock:
            t = self._watch_thread
            if t is not None and t.is_alive() and not self._watch_stop.is_set():
                return True
            stop = threading.Event()
            self._watch_stop = stop
            thread = threading.Thread(
                target=self._pending_watch_loop, args=(stop,),
                daemon=True, name="external-pending-confirm")
            self._watch_thread = thread
            thread.start()
            return True

    def stop_pending_watch(self):
        with self._watch_lock:
            self._watch_stop.set()

    def _pending_watch_loop(self, stop):
        """Keep calling api-check for due pending orders after a manual run.

        Never starts new tasks and never cancels orders. Exits when there is
        nothing pending, live is locked/disabled, Auto takes over, or the
        user stops/closes the app.
        """
        try:
            while not stop.is_set():
                if not self.enabled() or not self.live_allowed() \
                        or not self.auto_confirm_pending_enabled():
                    break
                with self._auto_lock:
                    auto_running = bool(self._auto.get("running")
                                        or self._auto.get("stopping"))
                if auto_running:
                    break
                with self._live_lock:
                    live_running = bool(self._live.get("running"))
                if live_running:
                    if stop.wait(0.3):
                        break
                    continue
                pending = self.ledger.pending_summary(now=time.time())
                if int(pending.get("total") or 0) <= 0:
                    break
                due = self.ledger.pending_rechecks(now=time.time(), limit=0)
                if not due:
                    next_ts = float(pending.get("next_check_ts") or 0.0)
                    now = time.time()
                    wait = max(1.0, min(self.auto_interval_seconds(),
                                        (next_ts - now) if next_ts > now else 1.0))
                    if stop.wait(wait):
                        break
                    continue
                try:
                    res = self.executor.recheck_pending(should_stop=stop.is_set)
                except ExternalExecutorError as exc:
                    log.warning("[external] pending auto-confirm berhenti: %s",
                                _safe_msg(exc, 140))
                    break
                except Exception as exc:  # noqa: BLE001
                    log.warning("[external] pending auto-confirm error: %s",
                                _safe_msg(exc, 140))
                    if stop.wait(min(120.0, max(10.0, self.auto_error_backoff_seconds()))):
                        break
                    continue
                if res.get("fatal"):
                    if str(res.get("fatal_kind") or "") == "auth":
                        break
                    if stop.wait(min(120.0, max(10.0, self.auto_error_backoff_seconds()))):
                        break
                    continue
                if int(res.get("rechecked") or 0) <= 0:
                    if stop.wait(1.0):
                        break
        finally:
            with self._watch_lock:
                if self._watch_stop is stop:
                    self._watch_thread = None

    def sessions_snapshot(self):
        try:
            return self.executor.sessions_status()
        except Exception as exc:  # noqa: BLE001
            log = _safe_msg(exc, 140)
            return {p: {"platform": p, "present": False, "valid": False,
                        "error": log} for p in self.executor.adapters}

    def preview(self, payload):
        if not self.enabled():
            raise ExternalError("Jalur Worker Web dinonaktifkan (external.enabled=false).")
        try:
            return self.executor.preview(payload if isinstance(payload, dict) else {})
        except ExternalExecutorError as exc:
            raise ExternalError(str(exc))
        except Exception as exc:  # noqa: BLE001
            raise ExternalError(("Preview gagal: %s" % _safe_msg(exc, 180))[:240])

    def _live_progress(self, run_id, event):
        if not isinstance(event, dict):
            return
        kind = str(event.get("kind") or "")[:40]
        message = str(event.get("message") or "")[:300]
        order_id = _to_int(event.get("order_id"), 0)
        now = time.time()
        with self._live_lock:
            if self._live.get("run_id") != run_id:
                return
            self._live["progress"] = {
                "kind": kind, "message": message, "order_id": order_id,
                "updated_at": round(now, 3),
            }
            lines = self._live.setdefault("log", [])
            lines.append({"ts": round(now, 3), "iso": _utc_now_iso(),
                          "kind": kind, "message": message})
            if len(lines) > 120:
                del lines[:-120]
            if kind == "run_start":
                self._live["selected"] = _to_int(event.get("total"), 0)
                self._live["rechecked"] = _to_int(event.get("recheck"), 0)

    def _run_worker(self, payload, run_id):
        result = None
        error_text = ""
        fatal_kind = ""
        try:
            result = self.executor.run(payload,
                                       progress=lambda ev: self._live_progress(run_id, ev),
                                       should_stop=self._live_stop.is_set)
        except ExternalExecutorError as exc:
            error_text = str(exc)[:240]
            fatal_kind = "blocked"
        except Exception as exc:  # noqa: BLE001
            error_text = ("Run live error: %s" % _safe_msg(exc, 180))[:240]
            fatal_kind = "error"
        finished_ts = time.time()
        finished_iso = _utc_now_iso()
        trigger = ""
        with self._live_lock:
            if self._live.get("run_id") != run_id:
                return
            trigger = str(self._live.get("trigger") or "")
            self._live["running"] = False
            self._live["finished_at"] = round(finished_ts, 3)
            self._live["finished_iso"] = finished_iso
            if result is not None:
                counts = result.get("counts") if isinstance(result.get("counts"), dict) else {}
                skip_counts = result.get("skip_counts") if isinstance(result.get("skip_counts"), dict) else {}
                results = result.get("results") if isinstance(result.get("results"), list) else []
                self._live.update({
                    "ok": bool(result.get("ok")),
                    "counts": dict(counts),
                    "skip_counts": dict(skip_counts),
                    "results": copy.deepcopy(results[:60]),
                    "processed": _to_int(result.get("processed"), len(results)),
                    "selected": _to_int(result.get("selected"), self._live.get("selected") or 0),
                    "rechecked": _to_int(result.get("rechecked"), self._live.get("rechecked") or 0),
                    "message": str(result.get("message") or "")[:300],
                    "aborted_reason": str(result.get("aborted_reason") or "")[:240],
                    "fatal_kind": str(result.get("fatal_kind") or "")[:40],
                })
                self._live["progress"] = {
                    "kind": "run_done",
                    "message": self._live["message"] or "Run live selesai.",
                    "order_id": 0, "updated_at": round(finished_ts, 3),
                }
                self._live["log"].append({
                    "ts": round(finished_ts, 3), "iso": finished_iso,
                    "kind": "run_done", "message": self._live["message"] or "Run live selesai.",
                })
            else:
                self._live.update({
                    "ok": False, "error": error_text or "Run live gagal.",
                    "fatal_kind": fatal_kind,
                    "progress": {
                        "kind": "run_error",
                        "message": error_text or "Run live gagal.",
                        "order_id": 0, "updated_at": round(finished_ts, 3),
                    },
                })
                self._live["log"].append({
                    "ts": round(finished_ts, 3), "iso": finished_iso,
                    "kind": "run_error", "message": error_text or "Run live gagal.",
                })
        if trigger == "manual":
            try:
                self._maybe_start_pending_watch()
            except Exception as exc:  # noqa: BLE001
                log.warning("[external] gagal memulai auto-confirm pending: %s",
                            _safe_msg(exc, 140))

    def start_run(self, payload, trigger="manual"):
        payload = dict(payload) if isinstance(payload, dict) else {}
        if not self.enabled():
            raise ExternalError("Jalur Worker Web dinonaktifkan (external.enabled=false).")
        if not self.live_allowed():
            raise ExternalError(
                "Aksi live terkunci — aktifkan izin aksi live di halaman Worker Web dulu.")
        confirm = payload.get("confirm")
        if not (confirm is True or str(confirm).lower() in ("true", "1", "yes", "live")):
            raise ExternalError("Konfirmasi live diperlukan sebelum mengirim aksi nyata.")
        platform = str(payload.get("platform") or "all").strip().lower()
        if platform not in ("all", "") and platform not in self.executor.adapters:
            raise ExternalError("Platform tidak didukung eksekutor Worker Web.")
        if platform == "all" and str(payload.get("platform") or "").strip() == "":
            platform = "all"
        default_limit = self.executor._live_limit()
        limit = _normalize_limit(payload.get("limit"), default_limit)
        action = str(payload.get("action") or "all").strip().lower()[:32] or "all"
        with self._live_lock:
            if self._live.get("running"):
                raise ExternalError("Run live masih berjalan — tunggu selesai atau hentikan dulu.")
            self._live_stop.clear()
            run_id = "live-%d" % int(time.time() * 1000)
            self._live = self._empty_live()
            self._live.update({
                "running": True, "run_id": run_id,
                "trigger": "auto" if trigger == "auto" else "manual",
                "platform": platform, "action": action, "limit": limit,
                "started_at": round(time.time(), 3), "started_iso": _utc_now_iso(),
                "progress": {
                    "kind": "starting", "message": "Menyiapkan run live…",
                    "order_id": 0, "updated_at": round(time.time(), 3),
                },
            })
            run_payload = dict(payload)
            run_payload.update({"platform": platform, "action": action,
                                "limit": limit, "confirm": True})
            self._live_thread = threading.Thread(
                target=self._run_worker, args=(run_payload, run_id),
                daemon=True, name="external-live-run")
            self._live_thread.start()
        return self.live_state()

    def stop_run(self):
        self.stop_pending_watch()
        with self._live_lock:
            if not self._live.get("running"):
                return self.live_state()
            self._live_stop.set()
            self._live["progress"] = {
                "kind": "stopping", "message": "Menghentikan setelah langkah aktif selesai…",
                "order_id": _to_int((self._live.get("progress") or {}).get("order_id"), 0),
                "updated_at": round(time.time(), 3),
            }
            self._live["log"].append({
                "ts": round(time.time(), 3), "iso": _utc_now_iso(),
                "kind": "stopping", "message": "Menghentikan setelah langkah aktif selesai…",
            })
        return self.live_state()

    # ------------------------------------------------------------------ #
    # auto execution (background loop; gate live + konfirmasi eksplisit)
    # ------------------------------------------------------------------ #
    def _auto_log(self, job_id, kind, message):
        now = time.time()
        with self._auto_lock:
            if self._auto.get("job_id") != job_id:
                return
            lines = self._auto.setdefault("log", [])
            lines.append({
                "ts": round(now, 3), "iso": _utc_now_iso(),
                "kind": str(kind or "")[:24], "message": str(message or "")[:300],
            })
            if len(lines) > 80:
                del lines[:-80]

    def _auto_update(self, job_id, **fields):
        with self._auto_lock:
            if self._auto.get("job_id") != job_id:
                return False
            self._auto.update(fields)
            return True

    def _auto_wait_live_idle(self, stop):
        while not stop.is_set():
            with self._live_lock:
                if not self._live.get("running"):
                    return True
            if stop.wait(0.25):
                return False
        return False

    def _auto_loop(self, job_id, filters, stop):
        interval = self.auto_interval_seconds()
        error_backoff = self.auto_error_backoff_seconds()
        platform = filters.get("platform") or "all"
        action = filters.get("action") or "all"
        limit = _normalize_limit(filters.get("limit"), self.executor._live_limit())
        auto_confirm = self.auto_confirm_pending_enabled()
        cycles = 0
        runs = 0
        processed = 0
        rechecked = 0
        reason = ""
        try:
            while True:
                if stop.is_set():
                    reason = self._auto_stop_label or "dihentikan pengguna"
                    break
                if not self.enabled() or not self.live_allowed():
                    reason = "izin live dinonaktifkan"
                    break
                cycles += 1
                cycle_ts = time.time()
                self._auto_update(
                    job_id, cycles=cycles, next_run_at=0.0,
                    last_cycle_at=round(cycle_ts, 3), last_cycle_iso=_utc_now_iso(),
                    message="Siklus #%d: memeriksa tugas siap & antrean auto konfirmasi…" % cycles,
                )
                pending_now = self.ledger.pending_summary(
                    platform=platform if platform != "all" else None,
                    now=time.time(),
                )
                due = []
                if auto_confirm:
                    try:
                        due = self.ledger.pending_rechecks(
                            platform=platform if platform != "all" else None,
                            now=time.time(), limit=0)
                    except Exception:  # noqa: BLE001
                        due = []
                preview_error = ""
                pv = {}
                try:
                    pv = self.preview(filters)
                except Exception as exc:  # noqa: BLE001
                    preview_error = ("Preview auto gagal: %s" % _safe_msg(exc, 160))[:240]
                if not pv.get("ok"):
                    preview_error = preview_error or str(
                        pv.get("error") or "Katalog web gagal dimuat.")[:240]
                    if not due:
                        err = preview_error
                        next_ts = round(time.time() + error_backoff, 3)
                        self._auto_update(
                            job_id, last_error=err, next_run_at=next_ts,
                            last_cycle_eligible=0, last_cycle_due=0,
                            last_cycle_pending=pending_now.get("total", 0),
                            message=err + " — coba lagi %.0fs." % error_backoff)
                        self._auto_log(job_id, "auto_error",
                                       err + " — backoff %.0fs." % error_backoff)
                        if stop.wait(error_backoff):
                            reason = self._auto_stop_label or "dihentikan pengguna"
                            break
                        continue
                    self._auto_log(
                        job_id, "auto_warn",
                        "Katalog belum terbaca (%s) — auto konfirmasi tetap jalan untuk %d cek ulang."
                        % (preview_error, len(due)))

                eligible = _to_int(pv.get("eligible_count"), 0)
                self._auto_update(
                    job_id, last_cycle_eligible=eligible,
                    last_cycle_due=len(due),
                    last_cycle_pending=pending_now.get("total", 0),
                )
                if eligible <= 0 and not due:
                    msg = ("Siklus #%d: belum ada tugas siap/cek ulang"
                           " (%d pending belum jatuh tempo) — cek lagi dalam %.0fs."
                           % (cycles, pending_now.get("total", 0), interval))
                    next_ts = round(time.time() + interval, 3)
                    self._auto_update(job_id, last_error="", next_run_at=next_ts, message=msg)
                    self._auto_log(job_id, "auto_idle", msg)
                    if stop.wait(interval):
                        reason = self._auto_stop_label or "dihentikan pengguna"
                        break
                    continue

                if not self._auto_wait_live_idle(stop):
                    reason = self._auto_stop_label or "dihentikan pengguna"
                    break
                if stop.is_set():
                    reason = self._auto_stop_label or "dihentikan pengguna"
                    break
                if not self.live_allowed():
                    reason = "izin live dinonaktifkan"
                    break

                self._auto_log(
                    job_id, "auto_cycle",
                    "Siklus #%d: %d tugas siap, %d cek ulang jatuh tempo, %d pending total"
                    " — mulai run otomatis." % (
                        cycles, eligible, len(due), pending_now.get("total", 0)))
                run_payload = {
                    "confirm": True, "platform": platform,
                    "action": action, "limit": limit,
                }
                try:
                    live = self.start_run(run_payload, trigger="auto")
                except ExternalError as exc:
                    err = str(exc)[:240]
                    self._auto_update(job_id, last_error=err,
                                      message="Auto gagal memulai run: " + err)
                    self._auto_log(job_id, "auto_error",
                                   "Gagal memulai run otomatis: " + err)
                    if stop.wait(5.0):
                        reason = self._auto_stop_label or "dihentikan pengguna"
                        break
                    continue
                run_id = str(live.get("run_id") or "")
                with self._live_lock:
                    thread = self._live_thread
                with self._auto_lock:
                    if self._auto.get("job_id") == job_id:
                        self._auto_live_run_id = run_id
                runs += 1
                self._auto_update(job_id, runs=runs, last_run_id=run_id,
                                  message="Run otomatis %s berjalan…" % run_id)

                while thread is not None and thread.is_alive():
                    if stop.is_set():
                        with self._live_lock:
                            still = bool(self._live.get("running")
                                         and self._live.get("run_id") == run_id)
                        if still:
                            self.stop_run()
                    thread.join(0.25)
                with self._auto_lock:
                    if self._auto.get("job_id") == job_id:
                        self._auto_live_run_id = ""

                ls = self.live_state()
                counts = ls.get("counts") if isinstance(ls.get("counts"), dict) else {}
                run_processed = _to_int(ls.get("processed"), 0)
                run_rechecked = _to_int(ls.get("rechecked"), 0)
                processed += run_processed
                rechecked += run_rechecked
                fatal = str(ls.get("fatal_kind") or "")
                skip_counts = ls.get("skip_counts") if isinstance(ls.get("skip_counts"), dict) else {}
                self._auto_update(
                    job_id, processed=processed, rechecked=rechecked,
                    last_cycle_rechecked=run_rechecked,
                    last_cycle_processed=run_processed,
                    last_run_ok=bool(ls.get("ok")),
                    last_run_counts=dict(counts),
                    last_run_message=str(ls.get("message") or "")[:300],
                    last_run_finished_at=float(ls.get("finished_at") or 0.0),
                    last_run_iso=str(ls.get("finished_iso") or ""),
                    last_skip_counts=dict(skip_counts),
                    last_aborted_reason=str(ls.get("aborted_reason") or "")[:240],
                )
                if ls.get("ok"):
                    msg = ("Run %s selesai: %d diproses · %d cek ulang · settled %d"
                           " · ditolak %d · +$%.4f"
                           % (run_id, run_processed, run_rechecked,
                              _to_int(counts.get("settled"), 0),
                              _to_int(counts.get("rejected"), 0),
                              _to_float(counts.get("earned"), 0.0)))
                    self._auto_log(job_id, "auto_run_done", msg)
                    self._auto_update(job_id, last_error="", message=msg)
                    delay = interval
                else:
                    err = str(ls.get("error") or ls.get("aborted_reason")
                              or ls.get("message") or "Run gagal.")[:240]
                    delay = error_backoff if fatal else interval
                    msg = "Run %s: %s" % (run_id, err)
                    self._auto_update(job_id, last_error=err, message=msg)
                    self._auto_log(
                        job_id, "auto_run_error",
                        msg + ((" — backoff %.0fs" % delay) if fatal else ""))
                if stop.is_set():
                    reason = self._auto_stop_label or "dihentikan pengguna"
                    break
                next_ts = round(time.time() + delay, 3)
                self._auto_update(job_id, next_run_at=next_ts)
                if stop.wait(delay):
                    reason = self._auto_stop_label or "dihentikan pengguna"
                    break
        except Exception as exc:  # noqa: BLE001
            err = ("Auto eksekusi error: %s" % _safe_msg(exc, 180))[:240]
            self._auto_update(job_id, last_error=err, message=err)
            self._auto_log(job_id, "auto_error", err)
            reason = reason or "error internal"
        finally:
            finished = time.time()
            with self._auto_lock:
                if self._auto.get("job_id") == job_id:
                    self._auto.update({
                        "running": False, "stopping": False,
                        "finished_at": round(finished, 3),
                        "finished_iso": _utc_now_iso(),
                        "next_run_at": 0.0,
                        "stop_reason": reason or "selesai",
                        "message": "Auto eksekusi berhenti (%s)." % (reason or "selesai"),
                    })
                    self._auto_live_run_id = ""
                    lines = self._auto.setdefault("log", [])
                    lines.append({
                        "ts": round(finished, 3), "iso": _utc_now_iso(),
                        "kind": "auto_stop",
                        "message": "Auto eksekusi berhenti (%s)." % (reason or "selesai"),
                    })
                    if len(lines) > 80:
                        del lines[:-80]

    def start_auto(self, payload):
        payload = payload if isinstance(payload, dict) else {}
        if not self.enabled():
            raise ExternalError("Jalur Worker Web dinonaktifkan (external.enabled=false).")
        if not self.live_allowed():
            raise ExternalError(
                "Aksi live terkunci — aktifkan izin aksi live di halaman Worker Web dulu.")
        confirm = payload.get("confirm")
        if not (confirm is True or str(confirm).lower() in ("true", "1", "yes", "live")):
            raise ExternalError("Konfirmasi diperlukan untuk memulai auto eksekusi live.")
        platform = str(payload.get("platform") or "all").strip().lower()
        if platform not in ("all", "") and platform not in self.executor.adapters:
            raise ExternalError("Platform tidak didukung eksekutor Worker Web.")
        if platform == "":
            platform = "all"
        default_limit = self.executor._live_limit()
        limit = _normalize_limit(payload.get("limit"), default_limit)
        action = str(payload.get("action") or "all").strip().lower()[:32] or "all"
        interval = self.auto_interval_seconds()
        error_backoff = self.auto_error_backoff_seconds()
        with self._auto_lock:
            if self._auto.get("running") or self._auto.get("stopping"):
                raise ExternalError("Auto eksekusi masih berjalan — hentikan dulu.")
            if self._auto_thread is not None and self._auto_thread.is_alive():
                raise ExternalError("Auto eksekusi masih berhenti — tunggu sebentar.")
            stop = threading.Event()
            self._auto_stop = stop
            self._auto_stop_label = ""
            job_id = "auto-%d" % int(time.time() * 1000)
            now = round(time.time(), 3)
            self._auto = self._empty_auto()
            self._auto.update({
                "running": True, "job_id": job_id,
                "platform": platform, "action": action, "limit": limit,
                "interval_seconds": interval, "error_backoff_seconds": error_backoff,
                "auto_confirm_pending": self.auto_confirm_pending_enabled(),
                "started_at": now, "started_iso": _utc_now_iso(),
                "message": "Auto eksekusi dimulai (interval %.0fs)…" % interval,
            })
            limit_label = ("semua tugas" if limit <= 0 else ("maks %d/run" % limit))
            self._auto["log"].append({
                "ts": now, "iso": _utc_now_iso(), "kind": "auto_start",
                "message": ("Auto eksekusi dimulai: platform=%s aksi=%s %s, "
                            "auto konfirmasi pending=%s, cek tiap %.0fs (konfirmasi pengguna)."
                            % (platform, action, limit_label,
                               "aktif" if self.auto_confirm_pending_enabled() else "off",
                               interval)),
            })
            self._auto_live_run_id = ""
            filters = {"platform": platform, "action": action, "limit": limit}
            self._auto_thread = threading.Thread(
                target=self._auto_loop, args=(job_id, filters, stop),
                daemon=True, name="external-auto")
            self._auto_thread.start()
        return self.auto_state()

    def stop_auto(self, reason=None):
        label = str(reason or "").strip()[:120] or "dihentikan pengguna"
        with self._auto_lock:
            if not self._auto.get("running") and not self._auto.get("stopping"):
                return self.auto_state()
            self._auto_stop_label = label
            self._auto["stopping"] = True
            self._auto["message"] = "Menghentikan auto eksekusi setelah langkah aktif selesai…"
            self._auto_stop.set()
            run_id = self._auto_live_run_id
        if run_id:
            with self._live_lock:
                match = bool(self._live.get("running")
                             and self._live.get("run_id") == run_id)
            if match:
                self.stop_run()
        return self.auto_state()

    def shutdown(self):
        try:
            self.stop_pending_watch()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.stop_auto("aplikasi ditutup")
        except Exception:  # noqa: BLE001
            pass
        try:
            with self._live_lock:
                if self._live.get("running"):
                    self._live_stop.set()
        except Exception:  # noqa: BLE001
            pass
        try:
            self.executor.close()
        except Exception:  # noqa: BLE001
            pass

    def _session_progress(self, job_id, message):
        text = str(message or "")[:240]
        if not text:
            return
        with self._session_lock:
            if self._session_job.get("job_id") != job_id:
                return
            self._session_job["message"] = text
            lines = self._session_job.setdefault("log", [])
            lines.append({"ts": round(time.time(), 3),
                          "iso": _utc_now_iso(), "message": text})
            if len(lines) > 60:
                del lines[:-60]

    def _session_worker(self, platform, job_id):
        label = PLATFORM_LABELS.get(platform, platform)
        res = {"ok": False, "error": "Login gagal."}
        try:
            res = _connect_platform_session(
                self.cfg, platform,
                timeout=self.cfg.get("external.session_login_timeout_seconds", 300),
                progress=lambda msg: self._session_progress(job_id, msg),
                should_cancel=self._session_cancel.is_set,
                store=self._session_store,
            )
        except Exception as exc:  # noqa: BLE001
            res = {"ok": False, "error": ("Gagal login %s: %s" % (label, _safe_msg(exc, 160)))[:240]}
        with self._session_lock:
            if self._session_job.get("job_id") != job_id:
                return
            self._session_job.update({
                "running": False, "ok": bool(res.get("ok")),
                "error": str(res.get("error") or "")[:240],
                "cancelled": bool(res.get("cancelled")),
                "finished_at": round(time.time(), 3),
                "finished_iso": _utc_now_iso(),
                "message": ("Sesi %s tersimpan (0600)." % label if res.get("ok")
                            else str(res.get("error") or "Login gagal.")[:240]),
            })
            self._session_job.setdefault("log", []).append({
                "ts": round(time.time(), 3), "iso": _utc_now_iso(),
                "message": self._session_job["message"],
            })

    def start_session_connect(self, payload):
        payload = payload if isinstance(payload, dict) else {}
        platform = str(payload.get("platform") or "").strip().lower()
        if platform not in PLATFORM_SPECS:
            raise ExternalError("Platform sesi tidak dikenal.")
        label = PLATFORM_LABELS.get(platform, platform)
        with self._session_lock:
            if self._session_job.get("running"):
                raise ExternalError("Proses login browser masih berjalan — selesaikan dulu.")
            self._session_cancel.clear()
            job_id = "sess-%d" % int(time.time() * 1000)
            now = round(time.time(), 3)
            self._session_job = self._empty_session_job()
            self._session_job.update({
                "running": True, "platform": platform, "label": label,
                "job_id": job_id, "started_at": now, "started_iso": _utc_now_iso(),
                "message": "Membuka jendela browser %s — login manual di jendela tersebut…" % label,
            })
            self._session_job["log"].append({
                "ts": now, "iso": _utc_now_iso(),
                "message": self._session_job["message"],
            })
            self._session_cancel.clear()
            self._session_thread = threading.Thread(
                target=self._session_worker, args=(platform, job_id),
                daemon=True, name="external-session-login")
            self._session_thread.start()
        return self.session_connect_state()

    def cancel_session_connect(self):
        with self._session_lock:
            if not self._session_job.get("running"):
                return self.session_connect_state()
            self._session_cancel.set()
            self._session_job["message"] = "Membatalkan login…"
            self._session_job.setdefault("log", []).append({
                "ts": round(time.time(), 3), "iso": _utc_now_iso(),
                "message": "Membatalkan login…",
            })
        return self.session_connect_state()

    def clear_session(self, payload):
        payload = payload if isinstance(payload, dict) else {}
        confirm = payload.get("confirm")
        if not (confirm is True or str(confirm).lower() in ("true", "1", "yes")):
            raise ExternalError("Konfirmasi diperlukan untuk memutus sesi browser.")
        platform = str(payload.get("platform") or "").strip().lower()
        if platform not in PLATFORM_SPECS:
            raise ExternalError("Platform sesi tidak dikenal.")
        with self._session_lock:
            if self._session_job.get("running") and self._session_job.get("platform") == platform:
                raise ExternalError("Proses login browser untuk platform ini masih berjalan.")
        try:
            removed = self._session_store.clear(platform)
        except Exception as exc:  # noqa: BLE001
            raise ExternalError(("Gagal memutus sesi: %s" % _safe_msg(exc, 140))[:200])
        info = self._session_store.info(platform)
        return {
            "ok": True, "platform": platform, "removed": bool(removed),
            "message": ("Sesi %s dihapus." % PLATFORM_LABELS.get(platform, platform)
                        if removed else "Sesi %s memang belum tersimpan." %
                        PLATFORM_LABELS.get(platform, platform)),
            "sessions": self.sessions_snapshot(),
            "session": info,
        }
