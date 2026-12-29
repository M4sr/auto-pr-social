"""Tiny notification helper — Telegram bot messages (fire-and-forget).

Configure in config.json:
    "notify": {
        "telegram": {"enabled": true, "bot_token": "123:ABC...", "chat_id": "123456789"},
        "on_start": true,
        "on_settle_above": 0.05
    }

Get a bot token from @BotFather, your chat id from @userinfobot (or the
getUpdates response after messaging your bot). Sends never crash the worker.
"""

import json
import logging
import urllib.request

log = logging.getLogger("prsocial.notify")

USER_AGENT = "auto-pr-social/1.1"


class Notifier:
    def __init__(self, cfg):
        self.enabled = bool(cfg.get("notify.telegram.enabled", False))
        self.token = (cfg.get("notify.telegram.bot_token", "") or "").strip()
        self.chat_id = (cfg.get("notify.telegram.chat_id", "") or "").strip()
        self.on_start = bool(cfg.get("notify.on_start", True))
        # A token/chat without both is useless — degrade quietly.
        self.enabled = self.enabled and bool(self.token and self.chat_id)

    def send(self, text):
        """Send a Telegram message. Returns True on success; never raises."""
        if not self.enabled:
            return False
        url = "https://api.telegram.org/bot%s/sendMessage" % self.token
        body = json.dumps({"chat_id": self.chat_id, "text": text[:4096]}).encode("utf-8")
        req = urllib.request.Request(url, data=body,
                                     headers={"Content-Type": "application/json",
                                              "User-Agent": USER_AGENT})
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                payload = json.loads(resp.read().decode("utf-8") or "{}")
            ok = bool(payload.get("ok"))
            if not ok:
                log.debug("telegram send failed: %s", payload)
            return ok
        except Exception as exc:  # noqa: BLE001 — notifications must never kill the worker
            log.debug("telegram notify error: %s", exc)
            return False

    def notify_start(self, mode="all", extra=None):
        if self.enabled and self.on_start:
            text = "🤖 auto-pr-social started (mode=%s)" % mode
            if extra:
                text += " — " + extra
            self.send(text)
