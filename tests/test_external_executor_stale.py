import copy
import os
import tempfile
import unittest

from prsocial.config import Config
from prsocial.external_executor import ExternalWebExecutor
from prsocial.external_worker import ExternalLedger


class FakeStore:
    def info(self, platform):
        return {"platform": platform, "valid": platform == "twitter", "present": True}


class FakeClient:
    def __init__(self, snapshot=None, api_check=None):
        self.snapshot_data = snapshot or {"ok": True, "tasks": [], "socials": {"accounts": []}}
        self.api_check = api_check or {
            "ok": False, "status": 400, "code": "NOT_ACTIVE",
            "data": {"error": "No active task to check. Start the task first.",
                     "code": "NOT_ACTIVE"},
            "auth": False, "transport_error": False,
        }
        self.api_checks = []

    def find_my_task(self, order_id, platform=None):
        return {"ok": True, "status": 200, "code": "", "data": {},
                "auth": False, "transport_error": False, "row": None}

    def post_task(self, order_id, endpoint, payload=None):
        self.api_checks.append((order_id, endpoint))
        return copy.deepcopy(self.api_check)

    def snapshot(self, platforms, limit):
        return copy.deepcopy(self.snapshot_data)


def _cfg():
    return Config({"external": {
        "enabled": True,
        "mode": "live",
        "allow_live_actions": True,
        "platforms": ["twitter"],
        "auto_confirm_pending": True,
        "live_retry_minutes": 0,
        "live_delay_seconds": 0,
        "timeout_seconds": 5,
    }})


def _stale_meta(order_id=5011946):
    return {
        "id": order_id, "platform": "twitter", "action": "like",
        "label": "Like on X/Twitter", "reward": 0.0014,
        "remaining": 10, "target": "https://x.com/example/status/1",
    }


class StalePendingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.ledger_path = os.path.join(self.tmp.name, "external_state.json")
        self.ledger = ExternalLedger(self.ledger_path)

    def _executor(self, client, cfg=None):
        ex = ExternalWebExecutor(cfg or _cfg(), self.ledger, store=FakeStore(),
                                 client_factory=lambda _cfg: client)
        ex._sleep = lambda _s: None
        return ex

    def test_missing_my_task_row_reconciles_not_active(self):
        meta = _stale_meta()
        self.ledger.record_live_verify_pending(
            5011946, meta=meta, reason="screenshot_upload_failed",
            wait_seconds=60, verified=False, review_kind="screenshot",
            screenshot_submitted=False)
        self.assertEqual(self.ledger.pending_summary()["total"], 1)
        client = FakeClient()
        ex = self._executor(client)
        out = ex._check_my_task(client, 5011946, meta, lambda: False, None)
        self.assertEqual(out["status"], "rejected")
        self.assertEqual(out["reason"], "not_active")
        self.assertIn((5011946, "api-check"), client.api_checks)
        rec = self.ledger.task_record(5011946)
        self.assertEqual(rec["status"], "not_active")
        self.assertEqual(rec["reason"], "not_active")
        self.assertEqual(self.ledger.pending_summary()["total"], 0)

    def test_run_unblocks_after_stale_pending_reconciles(self):
        meta = _stale_meta()
        self.ledger.record_live_verify_pending(
            5011946, meta=meta, reason="screenshot_upload_failed",
            wait_seconds=1, verified=False, review_kind="screenshot",
            screenshot_submitted=False)
        # Make the stale recheck due immediately.
        self.ledger.data["live_tasks"]["5011946"]["next_check_ts"] = 0.0
        snapshot = {
            "ok": True,
            "tasks": [{
                "id": 5034686, "platform": "twitter", "action": "comment_custom",
                "label": "Custom Reply on X/Twitter", "reward": 0.0057,
                "remaining": 1, "target": "",
            }],
            "socials": {"accounts": [{
                "id": 2485038, "platform": "twitter", "username": "example",
                "status": "approved", "is_default": True,
            }]},
        }
        client = FakeClient(snapshot=snapshot)
        ex = self._executor(client)
        calls = []

        def fake_execute(client_arg, item, stop, progress):
            calls.append(item["id"])
            return {
                "ok": True, "status": "skipped", "reason": "test", "message": "test",
                "id": item["id"], "original_id": item["id"],
                "platform": item["platform"], "action": item["action"],
                "label": item["label"], "reward": item["reward"],
                "target": item.get("target") or "", "already": False,
                "note": "", "skipped": True, "fatal": False, "fatal_kind": "",
            }

        ex._execute_task = fake_execute
        out = ex.run({"confirm": True, "platform": "all", "action": "all", "limit": 0})
        self.assertTrue(out["ok"])
        self.assertEqual(calls, [5034686])
        self.assertEqual(self.ledger.task_record(5011946)["status"], "not_active")
        self.assertEqual(self.ledger.pending_summary()["total"], 0)


if __name__ == "__main__":
    unittest.main()
