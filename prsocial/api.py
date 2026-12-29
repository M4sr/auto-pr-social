"""HTTP client for the PR.SOCIAL Public API v1 (https://api.pr.social/api/v1).

Design notes (from the official docs):
  * Business errors arrive as {"error": "..."} with HTTP 200 — we raise ApiError.
  * Transport-level 429 (IP flood) and 5xx are retried with backoff internally.
  * A global minimum-interval limiter keeps us under the per-key rate limit,
    even when several worker loops run in threads.
"""

import json
import logging
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

log = logging.getLogger("prsocial.api")

USER_AGENT = "auto-pr-social/1.0 (PR.SOCIAL worker API client)"


class ApiError(Exception):
    """A business-level error returned by the API as {"error": "..."}."""

    def __init__(self, code, retry_after=None, payload=None):
        super().__init__(code)
        self.code = code
        self.retry_after = retry_after
        self.payload = payload or {}

    def __str__(self):
        if self.retry_after:
            return "%s (retry_after=%ss)" % (self.code, self.retry_after)
        return self.code


def _parse_retry_after(value):
    try:
        return int(float(value)) if value is not None else None
    except (TypeError, ValueError):
        return None


class PrSocialClient:
    def __init__(self, token, base_url="https://api.pr.social/api/v1",
                 rpm=55, timeout=30, program_header=None):
        self.token = (token or "").strip()
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.program_header = program_header
        self._min_interval = 60.0 / max(int(rpm or 55), 1)
        self._lock = threading.Lock()
        self._last_request = 0.0

    # ------------------------------------------------------------------ #
    # low level
    # ------------------------------------------------------------------ #

    def _throttle(self):
        """Sleep so requests never leave faster than the per-key rate."""
        with self._lock:
            wait = self._last_request + self._min_interval - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._last_request = time.monotonic()

    def request(self, method, path, params=None, body=None, auth=True, max_retries=3):
        """Perform one API call. Returns the parsed JSON payload; raises
        ApiError on business errors or exhausted transport retries."""
        query = dict(params or {})
        if auth:
            if not self.token:
                raise ApiError("api_token_invalid", payload={
                    "detail": "no api_token configured (config.json or PR_SOCIAL_API_TOKEN)"})
            query["api_token"] = self.token

        url = self.base_url + path
        if query:
            url += "?" + urllib.parse.urlencode(query)

        headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}
        if self.program_header:
            headers["X-PR-Program"] = self.program_header
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"

        last_error = None
        for attempt in range(max_retries + 1):
            self._throttle()
            req = urllib.request.Request(url, data=data, headers=headers, method=method)
            try:
                with urllib.request.urlopen(req, timeout=self.timeout) as resp:
                    payload = json.loads(resp.read().decode("utf-8") or "{}")
            except urllib.error.HTTPError as exc:
                raw = exc.read().decode("utf-8", "replace")
                try:
                    payload = json.loads(raw or "{}")
                except json.JSONDecodeError:
                    payload = {"error": "http_%d" % exc.code}
                if exc.code == 429:
                    wait = _parse_retry_after(exc.headers.get("Retry-After")) or (2 ** attempt) * 5
                    last_error = ApiError("flood", retry_after=wait, payload=payload)
                    log.warning("HTTP 429 (IP flood) — waiting %ss", wait)
                    time.sleep(wait)
                    continue
                if exc.code >= 500:
                    wait = (2 ** attempt) * 5
                    last_error = ApiError(payload.get("error", "server_error"), payload=payload)
                    log.warning("HTTP %d server error — retrying in %ss", exc.code, wait)
                    time.sleep(wait)
                    continue
                payload.setdefault("error", "http_%d" % exc.code)
            except (urllib.error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
                wait = (2 ** attempt) * 5
                last_error = ApiError("transport_error", payload={"detail": str(exc)})
                log.warning("Transport error (%s) — retrying in %ss", exc, wait)
                time.sleep(wait)
                continue

            if isinstance(payload, dict) and "error" in payload and not payload.get("ok"):
                raise ApiError(payload["error"], retry_after=payload.get("retry_after"),
                               payload=payload)
            return payload

        raise last_error or ApiError("transport_error")

    # ------------------------------------------------------------------ #
    # core (social) methods
    # ------------------------------------------------------------------ #

    def health(self):
        return self.request("GET", "/health", auth=False)

    def services(self):
        return self.request("GET", "/services")

    def add_accounts(self, platform, usernames):
        return self.request("POST", "/accounts/add",
                            body={"platform": platform, "usernames": usernames})

    def list_accounts(self, platform=None, status=None, page=1, limit=100):
        params = {"page": page, "limit": limit}
        if platform:
            params["platform"] = platform
        if status:
            params["status"] = status
        return self.request("GET", "/accounts", params=params)

    def unlink_accounts(self, platform, usernames):
        return self.request("POST", "/accounts/unlink",
                            body={"platform": platform, "usernames": usernames})

    def confirm_accounts(self, usernames=None, post=None, fresh=None):
        params = {}
        if usernames:
            params["usernames"] = usernames
        if post:
            params["post"] = post
        if fresh:
            params["fresh"] = fresh
        return self.request("GET", "/accounts/confirm", params=params)

    def account_limits(self, usernames=None, page=None):
        params = {}
        if usernames:
            params["usernames"] = usernames
        if page:
            params["page"] = page
        return self.request("GET", "/accounts/limits", params=params)

    def get_orders(self, service_id, count):
        return self.request("POST", "/getOrders",
                            body={"service_id": service_id, "count": count})

    def report(self, reports):
        return self.request("POST", "/report", body={"reports": reports})

    def get_order(self, service_id, account_identity):
        return self.request("GET", "/getOrder",
                            params={"service_id": service_id,
                                    "account_identity": account_identity})

    def check(self, order_id, account_identity):
        return self.request("GET", "/check",
                            params={"order_id": order_id, "account_identity": account_identity})

    def ignore(self, order_id, account_identity):
        return self.request("GET", "/ignore",
                            params={"order_id": order_id, "account_identity": account_identity})

    def cancel(self, order_id, account_identity):
        return self.request("GET", "/cancel",
                            params={"order_id": order_id, "account_identity": account_identity})

    # ------------------------------------------------------------------ #
    # website traffic methods
    # ------------------------------------------------------------------ #

    def traffic_services(self):
        return self.request("GET", "/traffic/services")

    def traffic_orders(self, service_ids=None, limit=100):
        params = {"limit": limit}
        if service_ids:
            params["service_ids"] = ",".join(str(s) for s in service_ids)
        return self.request("GET", "/traffic/orders", params=params)

    def traffic_take(self, order_ids):
        return self.request("POST", "/traffic/take", body={"order_ids": order_ids})

    def traffic_report(self, reports):
        return self.request("POST", "/traffic/report", body={"reports": reports})

    def traffic_taken(self):
        return self.request("GET", "/traffic/taken")

    def traffic_release(self, order_ids):
        return self.request("POST", "/traffic/release", body={"order_ids": order_ids})
