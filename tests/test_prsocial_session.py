import base64
import json
import os
import stat
import tempfile
import threading
import time
import unittest
import urllib.request

from prsocial import gui as gui_mod
from prsocial import prsocial_scrape as ps
from prsocial import prsocial_session as pss
from prsocial.config import Config


def _jwt(exp):
    def b64(obj):
        raw = json.dumps(obj, separators=(",", ":")).encode("utf-8")
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")
    return "%s.%s.sig" % (b64({"alg": "HS256", "typ": "JWT"}),
                          b64({"iat": exp - 3600, "exp": exp}))


def _cfg(tempdir, session_dir="sessions"):
    cfg = Config({"registration": {"session_dir": session_dir}})
    cfg.path = os.path.join(tempdir, "config.json")
    return cfg


def _write_state(path, cookies, origins=None):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump({"cookies": cookies, "origins": origins or []}, fh)


class InspectSessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = _cfg(self.tmp.name)
        self.now = 1_800_000_000.0

    def test_missing_session(self):
        info = pss.inspect_session(self.cfg, now=self.now)
        self.assertFalse(info["found"])
        self.assertFalse(info["valid"])
        self.assertFalse(info["expired"])
        self.assertEqual(info["status"], "missing")
        self.assertIn("Perbarui Sesi PR.Social", info["error"])
        self.assertNotIn("cookie", json.dumps(info).lower().replace("cookie_count", ""))

    def test_expired_jwt_is_detected_without_leaking_token(self):
        token = _jwt(int(self.now) - 600)
        path = os.path.join(self.tmp.name, "sessions", "lama.json")
        _write_state(path, [
            {"name": "token", "value": token, "domain": ".pr.social",
             "path": "/", "expires": self.now - 600},
            {"name": "kd", "value": "kd-secret-value", "domain": ".pr.social",
             "path": "/", "expires": self.now + 999999},
        ])
        info = pss.inspect_session(self.cfg, now=self.now)
        self.assertTrue(info["found"])
        self.assertFalse(info["valid"])
        self.assertTrue(info["expired"])
        self.assertEqual(info["status"], "expired")
        self.assertEqual(info["session_file"], "lama.json")
        self.assertGreater(info["expired_since_seconds"], 500)
        self.assertIn("Perbarui Sesi PR.Social", info["error"])
        serialized = json.dumps(info)
        self.assertNotIn(token, serialized)
        self.assertNotIn("kd-secret-value", serialized)

    def test_valid_jwt(self):
        token = _jwt(int(self.now) + 3600)
        path = os.path.join(self.tmp.name, "sessions", "baru.json")
        _write_state(path, [
            {"name": "token", "value": token, "domain": "pr.social",
             "path": "/", "expires": self.now + 3600},
        ])
        info = pss.inspect_session(self.cfg, now=self.now)
        self.assertTrue(info["valid"])
        self.assertFalse(info["expired"])
        self.assertEqual(info["status"], "ok")
        self.assertEqual(info["error"], "")
        self.assertEqual(info["seconds_remaining"], 3600)
        self.assertTrue(info["expires_at"].endswith("Z"))

    def test_missing_token_cookie(self):
        path = os.path.join(self.tmp.name, "sessions", "no-token.json")
        _write_state(path, [{"name": "kd", "value": "x", "domain": ".pr.social"}])
        info = pss.inspect_session(self.cfg, path=path, now=self.now)
        self.assertTrue(info["found"])
        self.assertFalse(info["valid"])
        self.assertEqual(info["status"], "missing_token")
        self.assertIn("Cookie token PR.Social", info["error"])

    def test_invalid_session_file(self):
        path = os.path.join(self.tmp.name, "sessions", "rusak.json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write("{bukan json")
        info = pss.inspect_session(self.cfg, path=path, now=self.now)
        self.assertTrue(info["found"])
        self.assertEqual(info["status"], "invalid_file")
        self.assertFalse(info["valid"])


class ParseImportTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = _cfg(self.tmp.name)
        self.now = 1_800_000_000.0
        self.token = _jwt(int(self.now) + 7200)

    def test_playwright_storage_state_filtered(self):
        raw = json.dumps({
            "cookies": [
                {"name": "token", "value": self.token, "domain": ".pr.social",
                 "path": "/", "httpOnly": True, "secure": True,
                 "sameSite": "Lax", "expires": self.now + 7200},
                {"name": "other", "value": "no", "domain": ".contoh.com",
                 "path": "/"},
            ],
            "origins": [
                {"origin": "https://pr.social", "localStorage": [
                    {"name": "tema", "value": "gelap"},
                    {"name": "tema", "value": "dobel"},
                ]},
                {"origin": "https://challenges.cloudflare.com",
                 "localStorage": [{"name": "cf", "value": "1"}]},
                {"origin": "https://jahat.example", "localStorage": [
                    {"name": "x", "value": "y"}]},
            ],
        })
        state = pss.parse_prsocial_state(raw, now=self.now)
        self.assertEqual([c["name"] for c in state["cookies"]], ["token"])
        self.assertEqual(state["cookies"][0]["domain"], ".pr.social")
        self.assertEqual(state["cookies"][0]["sameSite"], "Lax")
        self.assertEqual(len(state["origins"]), 2)
        self.assertEqual(len(state["origins"][0]["localStorage"]), 1)

    def test_cookie_editor_array(self):
        raw = json.dumps([{
            "name": "token", "value": self.token, "domain": "pr.social",
            "path": "/", "expirationDate": self.now + 7200,
            "sameSite": "no_restriction",
        }])
        state = pss.parse_prsocial_state(raw, now=self.now)
        self.assertEqual(len(state["cookies"]), 1)
        self.assertEqual(state["cookies"][0]["sameSite"], "None")
        self.assertTrue(state["cookies"][0]["secure"])

    def test_raw_cookie_header(self):
        raw = "Cookie: foo=bar; token=%s; Path=/; Domain=.pr.social; HttpOnly" % self.token
        state = pss.parse_prsocial_state(raw, now=self.now)
        self.assertEqual([c["name"] for c in state["cookies"]], ["foo", "token"])

    def test_single_cookie_object(self):
        raw = json.dumps({"name": "token", "value": self.token,
                          "domain": ".pr.social", "path": "/",
                          "expires": self.now + 7200})
        state = pss.parse_prsocial_state(raw, now=self.now)
        self.assertEqual([c["name"] for c in state["cookies"]], ["token"])

    def test_netscape_cookies_txt(self):
        raw = (
            "# Netscape HTTP Cookie File\n"
            ".pr.social\tTRUE\t/\tTRUE\t%d\ttoken\t%s\n"
            ".contoh.com\tTRUE\t/\tTRUE\t%d\tx\ty\n"
        ) % (int(self.now) + 7200, self.token, int(self.now) + 7200)
        state = pss.parse_prsocial_state(raw, now=self.now)
        self.assertEqual([c["name"] for c in state["cookies"]], ["token"])
        self.assertEqual(state["cookies"][0]["expires"], self.now + 7200)

    def test_reject_empty_expired_wrong_domain_missing_token(self):
        expired = _jwt(int(self.now) - 60)
        cases = [
            "",
            "{}",
            "[{}]",
            json.dumps([{"name": "token", "value": expired,
                         "domain": ".pr.social"}]),
            json.dumps([{"name": "token", "value": self.token,
                         "domain": ".contoh.com"}]),
            json.dumps([{"name": "token", "value": "",
                         "domain": ".pr.social"}]),
            json.dumps([{"name": "kd", "value": "x",
                         "domain": ".pr.social"}]),
        ]
        for raw in cases:
            with self.subTest(raw=raw[:40]):
                with self.assertRaises(pss.PrsocialSessionError):
                    pss.parse_prsocial_state(raw, now=self.now)

    def test_import_overwrites_existing_session_private_permissions_and_origins(self):
        old_path = os.path.join(self.tmp.name, "sessions", "sshkit78.json")
        _write_state(old_path, [{"name": "token", "value": _jwt(int(self.now) - 60),
                                 "domain": ".pr.social"}],
                     origins=[{"origin": "https://pr.social", "localStorage": [
                         {"name": "tetap", "value": "ya"}]}])
        os.chmod(os.path.join(self.tmp.name, "sessions"), 0o775)
        result = pss.import_prsocial_session(
            self.cfg, "token=%s" % self.token, now=self.now)
        self.assertTrue(result["ok"])
        self.assertEqual(result["session_file"], "sshkit78.json")
        self.assertEqual(result["cookie_count"], 1)
        self.assertTrue(result["session"]["valid"])
        self.assertNotIn(self.token, json.dumps(result))
        self.assertEqual(stat.S_IMODE(os.stat(os.path.dirname(old_path)).st_mode), 0o700)
        self.assertEqual(stat.S_IMODE(os.stat(old_path).st_mode), 0o600)
        with open(old_path, encoding="utf-8") as fh:
            saved = json.load(fh)
        self.assertEqual([c["name"] for c in saved["cookies"]], ["token"])
        self.assertEqual(saved["origins"][0]["localStorage"][0]["name"], "tetap")

    def test_import_creates_default_session_file(self):
        result = pss.import_prsocial_session(
            self.cfg,
            json.dumps([{"name": "token", "value": self.token,
                         "domain": "pr.social", "expires": self.now + 7200}]),
            now=self.now)
        path = os.path.join(self.tmp.name, "sessions", "prsocial.json")
        self.assertTrue(os.path.isfile(path))
        self.assertEqual(result["session_file"], "prsocial.json")
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        self.assertEqual(stat.S_IMODE(os.stat(os.path.dirname(path)).st_mode), 0o700)

    def test_import_error_does_not_touch_existing_session(self):
        old_path = os.path.join(self.tmp.name, "sessions", "sshkit78.json")
        _write_state(old_path, [{"name": "token", "value": _jwt(int(self.now) - 60),
                                 "domain": ".pr.social"}])
        with open(old_path, encoding="utf-8") as fh:
            before = fh.read()
        with self.assertRaises(pss.PrsocialSessionError):
            pss.import_prsocial_session(
                self.cfg, json.dumps([{"name": "token", "value": _jwt(int(self.now) - 5),
                                       "domain": ".pr.social"}]), now=self.now)
        with open(old_path, encoding="utf-8") as fh:
            self.assertEqual(fh.read(), before)

    def test_login_context_options(self):
        desktop = pss._login_context_options(False)
        self.assertEqual(desktop["viewport"]["width"], 1366)
        mobile = pss._login_context_options(True)
        self.assertEqual(mobile["viewport"]["width"], 390)
        self.assertTrue(mobile["is_mobile"])
        self.assertTrue(mobile["has_touch"])


class ScrapeSessionGuardTests(unittest.TestCase):
    def test_expired_session_blocks_scrape_without_browser(self):
        with tempfile.TemporaryDirectory() as td:
            cfg = _cfg(td)
            now = time.time()
            path = os.path.join(td, "sessions", "expired.json")
            _write_state(path, [{"name": "token", "value": _jwt(int(now) - 60),
                                 "domain": ".pr.social"}])
            called = []
            old_pw, old_http = ps._scrape_with_playwright, ps._extract_from_http
            try:
                ps._scrape_with_playwright = lambda *a, **k: called.append("pw")
                ps._extract_from_http = lambda *a, **k: called.append("http")
                result = ps.scrape_official(cfg)
            finally:
                ps._scrape_with_playwright, ps._extract_from_http = old_pw, old_http
            self.assertFalse(result["ok"])
            self.assertIn("Perbarui Sesi PR.Social", result["error"])
            self.assertEqual(called, [])


class _DummyBackend(gui_mod.GuiBackend):
    def __init__(self, cfg):
        self.cfg = cfg
        self._prsocial_refresh_lock = threading.Lock()
        self._prsocial_refresh_cancel = threading.Event()
        self._prsocial_refresh = {
            "running": False, "mode": "", "message": "", "ok": None,
            "error": "", "cancelled": False, "started_at": 0.0,
            "finished_at": 0.0, "session_file": "", "cookie_count": 0,
        }
        self.events = []
        self.updated = []

    def emit(self, level, message):
        self.events.append((level, message))

    def _on_prsocial_session_updated(self, result):
        self.updated.append(result)


class BackendSessionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.cfg = _cfg(self.tmp.name)
        self.backend = _DummyBackend(self.cfg)
        self.now = time.time()
        self.token = _jwt(int(self.now) + 3600)

    def test_status_exposes_safe_fields(self):
        status = self.backend.prsocial_session_status()
        self.assertFalse(status["valid"])
        self.assertEqual(status["status"], "missing")
        self.assertIn("prsocial_refresh", {
            "prsocial_refresh": self.backend.prsocial_refresh_state()})

    def test_import_updates_status_and_refresh_state(self):
        raw = json.dumps([{"name": "token", "value": self.token,
                           "domain": ".pr.social", "expires": self.now + 3600}])
        result = self.backend.import_prsocial_session({"cookies": raw})
        self.assertTrue(result["ok"])
        self.assertEqual(result["prsocial_session"]["status"], "ok")
        self.assertEqual(result["prsocial_refresh"]["mode"], "import")
        self.assertTrue(result["prsocial_refresh"]["ok"])
        self.assertEqual(len(self.backend.updated), 1)
        self.assertNotIn(self.token, json.dumps(result))
        self.assertNotIn(self.token, json.dumps(self.backend.events))

    def test_import_requires_payload_and_rejects_expired(self):
        with self.assertRaises(gui_mod.GuiError) as ctx:
            self.backend.import_prsocial_session({"cookies": "  "})
        self.assertEqual(ctx.exception.status, 400)
        expired = json.dumps([{"name": "token", "value": _jwt(int(self.now) - 60),
                               "domain": ".pr.social"}])
        with self.assertRaises(gui_mod.GuiError) as ctx2:
            self.backend.import_prsocial_session({"cookies": expired})
        self.assertEqual(ctx2.exception.status, 400)
        self.assertIn("kedaluwarsa", ctx2.exception.message)
        self.assertEqual(self.backend.updated, [])

    def test_import_blocked_while_login_running(self):
        self.backend._prsocial_refresh["running"] = True
        with self.assertRaises(gui_mod.GuiError):
            self.backend.import_prsocial_session({"cookies": "token=x"})

    def test_cancel_and_invalid_action(self):
        self.backend._prsocial_refresh["running"] = True
        result = self.backend.refresh_prsocial_session({"action": "cancel"})
        self.assertTrue(result["ok"])
        self.assertTrue(self.backend._prsocial_refresh_cancel.is_set())
        with self.assertRaises(gui_mod.GuiError):
            self.backend.refresh_prsocial_session({"action": "hapus"})

    def test_refresh_start_rejects_parallel_login(self):
        self.backend._prsocial_refresh["running"] = True
        with self.assertRaises(gui_mod.GuiError):
            self.backend.refresh_prsocial_session({})

    def test_run_prsocial_refresh_success_and_failure(self):
        self.backend._prsocial_refresh["running"] = True
        old_login = pss.interactive_prsocial_login
        try:
            pss.interactive_prsocial_login = lambda *a, **k: {
                "ok": True, "session_file": "sshkit78.json",
                "cookie_count": 3, "note": "uji",
            }
            self.backend._run_prsocial_refresh(30)
            state = self.backend.prsocial_refresh_state()
            self.assertFalse(state["running"])
            self.assertTrue(state["ok"])
            self.assertEqual(state["session_file"], "sshkit78.json")
            self.assertEqual(state["cookie_count"], 3)
            self.assertEqual(len(self.backend.updated), 1)

            self.backend._prsocial_refresh["running"] = True
            pss.interactive_prsocial_login = lambda *a, **k: {
                "ok": False, "cancelled": True,
                "error": "dibatalkan pengguna",
            }
            self.backend._run_prsocial_refresh(30)
            state = self.backend.prsocial_refresh_state()
            self.assertFalse(state["running"])
            self.assertFalse(state["ok"])
            self.assertTrue(state["cancelled"])
            self.assertEqual(state["error"], "")
            self.assertEqual(len(self.backend.updated), 1)
        finally:
            pss.interactive_prsocial_login = old_login


class _RouteBackend:
    def __init__(self):
        self.calls = []
        self.state = {
            "prsocial_session": {"valid": False, "status": "expired"},
            "prsocial_refresh": {"running": False},
        }

    def state_snapshot(self):
        return {}

    def health_badge(self):
        return {}

    def prsocial_session_status(self):
        return self.state["prsocial_session"]

    def prsocial_refresh_state(self):
        return self.state["prsocial_refresh"]

    def refresh_prsocial_session(self, payload):
        self.calls.append(("refresh", payload))
        return {"ok": True, "action": payload.get("action") or "start"}

    def import_prsocial_session(self, payload):
        self.calls.append(("import", payload))
        return {"ok": True, "cookie_count": 1}


class GuiRouteTests(unittest.TestCase):
    def setUp(self):
        self.backend = _RouteBackend()
        self.server = gui_mod.GuiServer(("127.0.0.1", 0), gui_mod.GuiHandler)
        self.server.backend = self.backend
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = "http://127.0.0.1:%d" % self.server.server_address[1]
        self.addCleanup(self._stop)

    def _stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)

    def _get(self, path):
        with urllib.request.urlopen(self.base + path, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def _post(self, path, body):
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(
            self.base + path, data=data, method="POST",
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def test_get_prsocial_session(self):
        status, data = self._get("/api/prsocial-session")
        self.assertEqual(status, 200)
        self.assertEqual(data["prsocial_session"]["status"], "expired")
        self.assertIn("prsocial_refresh", data)

    def test_post_start_cancel_and_import(self):
        status, data = self._post("/api/prsocial-session/start", {})
        self.assertEqual(status, 200)
        self.assertEqual(data["action"], "start")
        status, data = self._post("/api/prsocial-session/refresh", {"timeout": 60})
        self.assertEqual(status, 200)
        self.assertEqual(self.backend.calls[1][1]["timeout"], 60)
        status, data = self._post("/api/prsocial-session/cancel", {})
        self.assertEqual(data["action"], "cancel")
        status, data = self._post("/api/prsocial-session/import", {"cookies": "x=y"})
        self.assertEqual(data["cookie_count"], 1)
        kinds = [c[0] for c in self.backend.calls]
        self.assertEqual(kinds, ["refresh", "refresh", "refresh", "import"])
        self.assertEqual(self.backend.calls[2][1]["action"], "cancel")


class ErrorCopyTests(unittest.TestCase):
    def test_old_generate_account_direction_removed_from_session_errors(self):
        import prsocial.prsocial_tools as tools
        import prsocial.prsocial_wallet as wallet
        texts = [
            tools._ACTION_ERRORS["NO_SESSION"],
            wallet._SESSION_MISSING,
            wallet._NO_SESSION,
        ]
        for text in texts:
            self.assertIn("Perbarui Sesi PR.Social", text)
            self.assertIn("Import Sesi PR.Social", text)
            self.assertNotIn("Generate Akun", text)


if __name__ == "__main__":
    unittest.main()
