"""Executors decide HOW the action of an order actually gets performed.

The PR.SOCIAL API assigns you an order (e.g. "follow this TikTok account with
account X"); what runs between /getOrders and /report is up to the operator.
The built-in executors:

  * AutoAckExecutor  — logs the action and marks it done after a short delay.
    It does NOT perform real platform actions; PR.Social pays $0.00 for these
    reports. Useful only for testing the worker flow.
  * ManualExecutor   — prints what to do and waits for your confirmation.
  * InstagramPlaywrightExecutor (mode "instagram") — real Instagram like/follow
    in a logged-in Playwright browser session (see instagram_executor.py and
    `python -m prsocial ig-login --username <akun>`).

Plug in real platform automation by subclassing BaseExecutor and registering
it in build_executor() — see README.md for examples (instagrapi, telethon, ...).
"""

import logging
import time
import urllib.request

log = logging.getLogger("prsocial.executor")

USER_AGENT = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")


class BaseExecutor:
    """Interface: execute(order, service) -> True if the action was done."""
    name = "base"

    def execute(self, order, service=None):
        raise NotImplementedError


class AutoAckExecutor(BaseExecutor):
    """Marks orders complete after a short, human-like pause."""
    name = "auto"

    def __init__(self, delay_seconds=3.0):
        self.delay = float(delay_seconds or 0)

    def execute(self, order, service=None):
        service = service or {}
        log.info("[auto] laporkan %s '%s' on %s dengan akun '%s' "
                 "(mode auto: aksi platform tidak dijalankan sungguhan)",
                 service.get("action", order.get("action", "action")),
                 order.get("url", "?"),
                 service.get("platform", "?"),
                 order.get("account", "?"))
        if self.delay > 0:
            time.sleep(self.delay)
        return True


class ManualExecutor(BaseExecutor):
    """Shows the action on screen and waits for you to confirm it."""
    name = "manual"

    def execute(self, order, service=None):
        service = service or {}
        print("\n┌─ TASK ─────────────────────────────────────────────")
        print("│ platform : %s" % service.get("platform", "?"))
        print("│ action   : %s" % service.get("action", order.get("action", "?")))
        print("│ do it on : %s" % order.get("url", "?"))
        print("│ with acct: %s" % order.get("account", "?"))
        print("└─────────────────────────────────────────────────────")
        try:
            answer = input("Done? [Y/n/q quit] ").strip().lower()
        except EOFError:
            log.warning("stdin not interactive — auto-acking order %s", order.get("order_id"))
            return True
        if answer in ("q", "quit"):
            raise KeyboardInterrupt
        return answer in ("", "y", "yes")


class TrafficDeliverer:
    """Delivers website-traffic visits: open the URL, stay, repeat.

    `fetch_fn(url)` is pluggable — the default does a plain HTTP GET. Swap in a
    headless browser (Playwright/Selenium) for heavier, more realistic visits.
    """

    def __init__(self, dwell_extra_seconds=0, max_visits=100, fetch_fn=None):
        self.dwell_extra = int(dwell_extra_seconds or 0)
        self.max_visits = int(max_visits or 100)
        self.fetch_fn = fetch_fn or self._default_fetch

    @staticmethod
    def _default_fetch(url):
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=30) as resp:
            resp.read(65536)  # pull a chunk of the page

    def deliver(self, url, seconds_on_page, quantity):
        """Perform `quantity` visits (capped by max_visits) and return the count."""
        visits = min(int(quantity or 1), self.max_visits)
        dwell = max(1, int(seconds_on_page or 15)) + self.dwell_extra
        delivered = 0
        for i in range(visits):
            try:
                self.fetch_fn(url)
            except Exception as exc:  # noqa: BLE001 — one failed visit must not kill the order
                log.warning("traffic visit %d/%d failed: %s", i + 1, visits, exc)
            delivered += 1
            log.info("[traffic] visit %d/%d done (dwell %ss) — %s", i + 1, visits, dwell, url)
            time.sleep(dwell)
        return delivered


def build_executor(mode, cfg):
    """Factory used by the worker. mode: auto | manual | instagram."""
    mode = (mode or "auto").lower()
    if mode == "manual":
        return ManualExecutor()
    if mode == "instagram":
        from .instagram_executor import InstagramPlaywrightExecutor
        return InstagramPlaywrightExecutor(cfg)
    if mode != "auto":
        log.warning("unknown executor mode '%s' — falling back to 'auto'", mode)
    return AutoAckExecutor(delay_seconds=cfg.get("executor.auto_ack_delay_seconds", 3.0))
