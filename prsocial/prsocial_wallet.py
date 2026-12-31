"""Sanitized bridge to the PR.Social wallet + guarded withdrawal actions.

Read-only snapshots mirror the official cabinet wallet page
(``GET /api/cabinet/wallet`` and ``GET /api/cabinet/wallet/list?type=pay``).
Outward/account-changing calls mirror the official endpoints and always need
an explicit ``confirm=True`` from the GUI:

* ``POST /api/wallet/withdraw``           — request a real payout
* ``POST /api/wallet/addresses``          — save/change a payout address
* ``POST /api/wallet/addresses/confirm``  — finish e-mail code verification
* ``POST /api/wallet/addresses/cancel``   — cancel a pending address change

Only safe aggregates and masked payout addresses leave this module. E-mail
addresses, raw wallet addresses in snapshots/history, cookies, verification
codes, and raw server messages are never returned or logged. Verification
codes entered by the user are forwarded once to PR.Social and never stored.
"""

import json
import math
import re
import secrets
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation, ROUND_FLOOR

from . import prsocial_scrape as ps

_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/126.0 Safari/537.36")

_SESSION_MISSING = ("Sesi web PR.Social belum ditemukan — klik Perbarui Sesi "
                    "PR.Social atau Import Sesi PR.Social di GUI.")
_NO_SESSION = ("Sesi PR.Social tidak valid atau kedaluwarsa — klik Perbarui Sesi "
               "PR.Social atau Import Sesi PR.Social di GUI.")
_KEY_CHARS = "abcdefghijklmnopqrstuvwxyz0123456789"

_WD_MESSAGES = {
    "EMAIL_UNVERIFIED": "Email akun PR.Social belum terverifikasi — verifikasi dulu di situs resmi.",
    "SUSPICIOUS": "Akun dibatasi PR.Social — penarikan tidak tersedia.",
    "RESTRICTED": "Akun dibatasi PR.Social — penarikan tidak tersedia.",
    "WITHDRAWALS_PAUSED": "Penarikan sedang dijeda sementara oleh PR.Social.",
    "METHOD_OFF": "Metode penarikan ini sedang tidak tersedia.",
    "BAD_METHOD": "Metode penarikan tidak dikenal.",
    "INSUFFICIENT_BALANCE": "Saldo tidak cukup untuk penarikan ini.",
    "REJECT_COOLDOWN": "Masih dalam masa jeda setelah penarikan ditolak.",
    "BAD_ADDRESS": "Alamat payout tidak valid untuk metode ini.",
    "BELOW_MINIMUM": "Nominal penarikan di bawah minimum metode ini.",
    "ADDRESS_TAKEN": "Alamat payout sudah dipakai akun lain.",
    "ADDRESS_BLOCKED": "Alamat payout diblokir untuk penarikan.",
    "ADDRESS_KEPT": "Alamat payout masih dalam proses peninjauan PR.Social.",
    "ADD_IN_WALLET": "Tambahkan alamat payout dulu di halaman resmi.",
    "CARD_FUNDS": "Dana yang diisi lewat kartu belum bisa ditarik.",
    "PROMO_LOCKED": "Saldo bonus belum bisa ditarik sebelum penarikan pertama.",
    "RATE_UNAVAILABLE": "Kurs metode ini sedang tidak tersedia — coba lagi nanti.",
    "SOFTWARE_CHECKING": "Akun media sosial masih diperiksa PR.Social.",
    "SOFTWARE_RETURN_NEEDED": "Ada penghasilan dari akun yang tidak aktif yang perlu diselesaikan dulu.",
    "SOFTWARE_HOLD": "Sebagian penghasilan masih ditahan karena akun sosial bermasalah.",
    "FRESH_HOLD": "Sebagian penghasilan akun baru masih ditahan sementara.",
    "TOO_MANY_PENDING": "Masih ada penarikan yang menunggu — batas antrean tercapai.",
    "NO_SESSION": _NO_SESSION,
    "OFFLINE": "Tidak dapat terhubung ke PR.Social — periksa koneksi lalu coba lagi.",
    "TIMEOUT": "Waktu koneksi ke PR.Social habis — coba lagi.",
    "SERVER": "Server PR.Social sedang bermasalah — coba lagi nanti.",
}

_ADR_MESSAGES = {
    "ADDRESS_TAKEN": "Alamat payout ini sudah dipakai akun PR.Social lain.",
    "ADDRESS_BLOCKED": "Alamat payout ini tidak bisa dipakai untuk penarikan.",
    "BAD_ADDRESS": "Alamat payout tidak diterima — periksa kembali alamat dan jaringannya.",
    "EMAIL_UNVERIFIED": "Email akun PR.Social belum terverifikasi — verifikasi dulu di situs resmi.",
    "BAD_CODE": "Kode verifikasi salah. Periksa lagi kode 6 digit dari email.",
    "LOCKED": "Terlalu banyak percobaan kode — mulai ulang perubahan alamat.",
    "EXPIRED": "Kode verifikasi sudah kedaluwarsa — kirim ulang alamat untuk kode baru.",
    "CODE_NEEDED": "Kode verifikasi diperlukan untuk menyimpan alamat ini.",
    "WAIT": "Tunggu sebentar sebelum meminta kode verifikasi lagi.",
    "TOO_MANY_CODES": "Batas pengiriman kode untuk percobaan ini sudah tercapai.",
    "NO_ADDRESS": "Belum ada alamat payout tersimpan untuk metode ini.",
    "OFFLINE": "Tidak dapat terhubung ke PR.Social — periksa koneksi lalu coba lagi.",
    "TIMEOUT": "Waktu koneksi ke PR.Social habis — coba lagi.",
    "SERVER": "Server PR.Social sedang bermasalah — coba lagi nanti.",
    "NO_SESSION": _NO_SESSION,
}

_KNOWN_STATES = ("hold", "queue", "sending", "paid", "rejected", "cancelled")
_KNOWN_METHODS = ("usdt_bep20", "usdt_trc20", "usdt_ton", "trx", "toncoin", "card_rub")

_ADDR_PATTERNS = {
    "usdt_bep20": re.compile(r"^0x[a-fA-F0-9]{40}$"),
    "usdt_trc20": re.compile(r"^T[1-9A-HJ-NP-Za-km-z]{33}$"),
    "trx": re.compile(r"^T[1-9A-HJ-NP-Za-km-z]{33}$"),
    "toncoin": re.compile(r"^(?:[EU]Q[A-Za-z0-9_-]{46}|0:[a-fA-F0-9]{64})$"),
    "usdt_ton": re.compile(r"^(?:[EU]Q[A-Za-z0-9_-]{46}|0:[a-fA-F0-9]{64})$"),
}
_ADDR_SHAPES = {
    "usdt_bep20": "Alamat BEP20 diawali 0x dan panjangnya 42 karakter.",
    "usdt_trc20": "Alamat TRC20 diawali T dan panjangnya 34 karakter.",
    "trx": "Alamat TRX diawali T dan panjangnya 34 karakter.",
    "toncoin": "Alamat TON diawali UQ/EQ (48 karakter) atau 0: diikuti 64 hex.",
    "usdt_ton": "Alamat TON diawali UQ/EQ (48 karakter) atau 0: diikuti 64 hex.",
}


class WalletActionError(RuntimeError):
    """Sanitized error raised by a guarded wallet action."""

    def __init__(self, message, code="", details=None):
        super().__init__(message)
        self.code = str(code or "")
        self.message = str(message or "")
        self.details = details if isinstance(details, dict) else {}


class _ApiError(RuntimeError):
    def __init__(self, status, code, message, data=None):
        super().__init__(message)
        self.status = int(status or 0)
        self.code = str(code or "")
        self.data = data if isinstance(data, dict) else {}


# --------------------------------------------------------------------------- #
# small safe helpers
# --------------------------------------------------------------------------- #

def _iso_now():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _to_int(value, default=0):
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def _to_float(value, default=0.0):
    try:
        num = float(value)
    except (TypeError, ValueError):
        return default
    if not math.isfinite(num):
        return default
    return num


def _to_bool(value):
    if value is True:
        return True
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value != 0
    return str(value or "").strip().lower() in ("1", "true", "yes", "on")


def _dec(value, default="0"):
    if isinstance(value, Decimal):
        return value
    try:
        num = Decimal(str(value).strip())
    except (InvalidOperation, ValueError, TypeError):
        return Decimal(default)
    if not num.is_finite():
        return Decimal(default)
    return num


def _num_out(value, digits=6):
    num = _to_float(value, 0.0)
    return round(num, digits) if digits is not None else num


def _dec_out(value, digits=6):
    return round(float(value), digits)


def _floor_cents(value):
    number = _dec(value)
    if number <= 0:
        return 0.0
    return float(number.quantize(Decimal("0.01"), rounding=ROUND_FLOOR))


def _clean_text(value, limit=80):
    text = re.sub(r"\s+", " ", str(value or "")).strip()
    return text[:limit]


def _safe_code(value, limit=40):
    text = re.sub(r"[^a-z0-9_]", "", str(value or "").strip().lower())
    return text[:limit]


def _safe_method_id(value):
    text = str(value or "").strip().lower()
    if re.match(r"^[a-z0-9_]{1,40}$", text):
        return text
    return ""


def _safe_id(value):
    if isinstance(value, bool):
        return ""
    if isinstance(value, int):
        return str(value) if value > 0 else ""
    text = str(value or "").strip()
    if re.match(r"^[A-Za-z0-9:_-]{1,48}$", text):
        return text
    return ""


def _clean_iso(value):
    text = _clean_text(value, 40)
    if not text:
        return ""
    if not re.match(
        r"^\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?)?"
        r"(?:Z|[+-]\d{2}:?\d{2})?$", text):
        return ""
    if " " in text:
        text = text.replace(" ", "T", 1)
    if re.match(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(?::\d{2}(?:\.\d{1,6})?)?$", text):
        text += "Z"
    return text


def _iso_seconds(value):
    text = _clean_iso(value)
    if not text or "T" not in text:
        return 0.0
    parsed = text
    if parsed.endswith("Z"):
        parsed = parsed[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(parsed)
    except ValueError:
        return 0.0
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.timestamp()


def _mask_address(raw, method=""):
    text = _clean_text(raw, 160)
    if not text:
        return ""
    method = _safe_method_id(method)
    compact_digits = re.sub(r"[\s-]", "", text)
    if method == "card_rub" or (compact_digits.isdigit() and 12 <= len(compact_digits) <= 19):
        digits = re.sub(r"\D", "", text)
        if len(digits) >= 4:
            return "•••• " + digits[-4:]
        return "••••"
    compact = re.sub(r"\s+", "", text)
    if len(compact) <= 10:
        return "••••"
    return compact[:6] + "…" + compact[-4:]


def _safe_tx(value):
    text = str(value or "").strip()
    if re.match(r"^[A-Za-z0-9:_-]{4,140}$", text):
        return text
    return ""


def _shape_hint(method):
    if method == "card_rub":
        return "Nomor kartu harus 16–19 digit dan lolos pemeriksaan."
    return _ADDR_SHAPES.get(method) or "Masukkan alamat payout yang valid (6–160 karakter, tanpa spasi)."


def _luhn_ok(digits):
    total = 0
    double = False
    for ch in reversed(digits):
        val = ord(ch) - 48
        if double:
            val *= 2
            if val > 9:
                val -= 9
        total += val
        double = not double
    return total % 10 == 0


def _validate_address(method, address):
    text = re.sub(r"\s+", "", str(address or ""))
    if not text:
        return "", "Alamat payout wajib diisi."
    if len(text) > 160:
        return "", "Alamat payout terlalu panjang."
    if method == "card_rub":
        digits = text.replace("-", "")
        if not re.match(r"^\d{16,19}$", digits):
            return "", _shape_hint(method)
        if not _luhn_ok(digits):
            return "", "Nomor kartu tidak valid."
        return digits, ""
    pattern = _ADDR_PATTERNS.get(method)
    if pattern:
        if not pattern.match(text):
            return "", _shape_hint(method)
        return text, ""
    if not re.match(r"^[A-Za-z0-9:_-]{6,160}$", text):
        return "", _shape_hint(method)
    return text, ""


def _parse_json_dict(raw):
    try:
        obj = json.loads(raw or "{}")
    except (ValueError, TypeError):
        return {}
    return obj if isinstance(obj, dict) else {}


def _extract_code(obj):
    if not isinstance(obj, dict):
        return ""
    for key in ("code", "error"):
        val = obj.get(key)
        if isinstance(val, str) and re.match(r"^[A-Za-z0-9_]{1,48}$", val.strip()):
            return val.strip()
    return ""


def _friendly_http(status, code="", context="wallet"):
    table = _ADR_MESSAGES if context == "address" else _WD_MESSAGES
    if code in table:
        return table[code]
    if code in _WD_MESSAGES:
        return _WD_MESSAGES[code]
    if status == 401 or code in ("NO_SESSION", "BANNED"):
        return _NO_SESSION
    if code == "TIMEOUT":
        return _WD_MESSAGES["TIMEOUT"]
    if code == "OFFLINE":
        return _WD_MESSAGES["OFFLINE"]
    if status == 403:
        return "Akses ditolak PR.Social (HTTP 403)."
    if status == 404:
        return "Endpoint PR.Social tidak ditemukan (HTTP 404)."
    if status == 429:
        return "Terlalu sering meminta data ke PR.Social (HTTP 429) — coba lagi sebentar."
    if status >= 500:
        return "Server PR.Social sedang bermasalah (HTTP %d)." % status
    if status:
        return "Permintaan ke PR.Social gagal (HTTP %d)." % status
    return "Permintaan ke PR.Social gagal."


def _request_json(site, cookie, method, path, params=None, payload=None,
                  timeout=20, context="wallet"):
    url = site + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    headers = {
        "User-Agent": _UA,
        "Accept": "application/json",
        "X-Requested-With": "XMLHttpRequest",
        "Referer": site + "/wallet",
        "Origin": site,
        "Cookie": cookie,
    }
    body = None
    if payload is not None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read(3_000_000).decode("utf-8", "replace")
            status = int(getattr(resp, "status", 200) or 200)
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read(200_000).decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            detail = ""
        obj = _parse_json_dict(detail)
        code = _extract_code(obj)
        if exc.code == 401:
            code = code or "NO_SESSION"
        if exc.code == 403 and code == "BANNED":
            code = "NO_SESSION"
        raise _ApiError(exc.code, code, _friendly_http(exc.code, code, context), obj)
    except (socket.timeout, TimeoutError):
        raise _ApiError(0, "TIMEOUT", _friendly_http(0, "TIMEOUT", context))
    except (urllib.error.URLError, OSError) as exc:
        reason = getattr(exc, "reason", None)
        if isinstance(reason, (socket.timeout, TimeoutError)):
            raise _ApiError(0, "TIMEOUT", _friendly_http(0, "TIMEOUT", context))
        raise _ApiError(0, "OFFLINE", _friendly_http(0, "OFFLINE", context))
    obj = _parse_json_dict(raw)
    if not obj:
        raise _ApiError(status, "SERVER", "Respons PR.Social tidak valid.", {})
    if obj.get("ok") is False:
        code = _extract_code(obj)
        raise _ApiError(status, code, _friendly_http(status, code, context), obj)
    return obj


def _merged_fields(body):
    out = dict(body) if isinstance(body, dict) else {}
    nested = out.get("data") if isinstance(out.get("data"), dict) else None
    if nested:
        for key, value in nested.items():
            out.setdefault(key, value)
    return out


def _safe_details(data):
    """Whitelist small numeric/timestamp extras from an error payload."""
    out = {}
    if not isinstance(data, dict):
        return out
    source = {}
    nested = data.get("data")
    if isinstance(nested, dict):
        source.update(nested)
    source.update(data)
    for key in ("wait", "wait_max", "waiting", "sends_left", "left"):
        if source.get(key) is not None:
            out[key] = max(0, _to_int(source.get(key), 0))
    for key in ("sum",):
        if source.get(key) is not None:
            out[key] = max(0.0, _num_out(source.get(key)))
    return out


# --------------------------------------------------------------------------- #
# safe parsers
# --------------------------------------------------------------------------- #

def _parse_method(raw):
    if not isinstance(raw, dict):
        return None
    mid = _safe_method_id(raw.get("id"))
    if not mid:
        return None
    min_raw = _dec(raw.get("min"), "0")
    if min_raw < 0:
        min_raw = Decimal("0")
    fee = _dec(raw.get("fee"), "0")
    if fee < 0:
        fee = Decimal("0")
    fee_pct_raw = raw.get("fee_pct")
    fee_pct = _dec(fee_pct_raw, "0") if fee_pct_raw is not None else None
    if fee_pct is not None and fee_pct < 0:
        fee_pct = Decimal("0")
    fiat = _to_bool(raw.get("fiat"))
    rate = _dec(raw.get("rate"), "0")
    min_fiat = _dec(raw.get("min_fiat"), "0")
    min_eff = min_raw
    if fiat and rate > 0 and min_fiat > 0:
        pct = float(fee_pct if fee_pct is not None else Decimal("0"))
        denom = 1.0 - (pct / 100.0)
        if denom > 0:
            try:
                cents = math.ceil(
                    float(min_fiat) / float(rate) / denom * 100.0 - 1e-6)
                candidate = Decimal(cents) / Decimal("100")
                if candidate > min_eff:
                    min_eff = candidate
            except (ValueError, ZeroDivisionError, OverflowError):
                pass
    return {
        "id": mid,
        "min": _dec_out(min_raw, 6),
        "min_effective": _dec_out(max(min_eff, Decimal("0")), 6),
        "fee": _dec_out(fee, 6),
        "fee_pct": None if fee_pct is None else _dec_out(fee_pct, 4),
        "rate": _dec_out(rate, 6) if rate > 0 else 0.0,
        "min_fiat": _dec_out(min_fiat, 4) if min_fiat > 0 else 0.0,
        "fiat": fiat,
    }


def _parse_methods(raw):
    out = []
    seen = set()
    if not isinstance(raw, list):
        return out
    for item in raw:
        parsed = _parse_method(item)
        if not parsed or parsed["id"] in seen:
            continue
        seen.add(parsed["id"])
        out.append(parsed)
        if len(out) >= 40:
            break
    return out


def _parse_address_flag(raw, method, fallback_masked):
    if not isinstance(raw, dict):
        return None
    masked = _mask_address(raw.get("address"), method) or fallback_masked
    return {"address_masked": masked, "at": _clean_iso(raw.get("at"))}


def _parse_addresses(raw):
    out = {}
    if not isinstance(raw, dict):
        return out
    for key, item in list(raw.items())[:40]:
        method = _safe_method_id(key)
        if not method or not isinstance(item, dict):
            continue
        masked = _mask_address(item.get("address"), method)
        if not masked:
            continue
        out[method] = {
            "present": True,
            "address_masked": masked,
            "used": _to_bool(item.get("used")),
            "review": _parse_address_flag(item.get("review"), method, masked),
            "refused": _parse_address_flag(item.get("refused"), method, masked),
        }
    return out


def _parse_last_addresses(raw):
    out = {}
    if not isinstance(raw, dict):
        return out
    for key, value in list(raw.items())[:40]:
        method = _safe_method_id(key)
        masked = _mask_address(value, method)
        if method and masked:
            out[method] = masked
    return out


def _parse_hold_days(raw):
    days = []
    if not isinstance(raw, list):
        return days
    for item in raw:
        if not isinstance(item, dict):
            continue
        day = _clean_text(item.get("day"), 10)
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", day):
            day = ""
        days.append({
            "day": day,
            "amount": max(0.0, _num_out(item.get("amount"))),
            "free_at": _clean_iso(item.get("free_at") or item.get("until")),
        })
        if len(days) >= 31:
            break
    return days


def _parse_sw_hold(raw):
    raw = raw if isinstance(raw, dict) else {}
    return {
        "total": max(0.0, _num_out(raw.get("total"))),
        "days": _parse_hold_days(raw.get("days")),
    }


def _mask_username(raw):
    text = str(raw or "").strip()
    if not text:
        return ""
    if len(text) <= 2:
        return "•••"
    if len(text) <= 5:
        return text[0] + "•••" + text[-1]
    return text[:2] + "•••" + text[-2:]


def _parse_fresh_hold(raw):
    if not isinstance(raw, dict):
        return {"total": 0.0, "days": [], "until": "", "rows": []}
    rows = []
    raw_rows = raw.get("rows")
    if isinstance(raw_rows, list):
        for item in raw_rows[:40]:
            if not isinstance(item, dict):
                continue
            rows.append({
                "username_masked": _mask_username(item.get("username")),
                "amount": max(0.0, _num_out(item.get("amount"))),
                "state": _safe_code(item.get("state"), 16),
                "until": _clean_iso(item.get("until")),
            })
    return {
        "total": max(0.0, _num_out(raw.get("total"))),
        "days": _parse_hold_days(raw.get("days")),
        "until": _clean_iso(raw.get("until")),
        "rows": rows,
    }


def _parse_problem(raw):
    if not isinstance(raw, dict):
        return None
    kind = _safe_code(raw.get("kind"), 24)
    net = _safe_method_id(raw.get("net"))
    ret = raw.get("ret") if isinstance(raw.get("ret"), dict) else {}
    has_return = _to_float(ret.get("units"), 0.0) > 0
    if not kind and not net and not has_return:
        return None
    return {"kind": kind, "net": net, "has_return": has_return}


def _parse_payout_row(raw):
    if not isinstance(raw, dict):
        return None
    pid = _safe_id(raw.get("n") if raw.get("n") is not None else raw.get("id"))
    if not pid:
        return None
    method = _safe_method_id(raw.get("method"))
    state = _safe_code(raw.get("state"), 16)
    if state not in _KNOWN_STATES:
        state = state or "unknown"
    net_raw = raw.get("net")
    return {
        "id": pid,
        "amount": max(0.0, _num_out(raw.get("amount"))),
        "net": None if net_raw is None else max(0.0, _num_out(net_raw)),
        "method": method,
        "state": state,
        "why": _safe_code(raw.get("why"), 40),
        "at": _clean_iso(raw.get("at")),
        "hold_until": _clean_iso(raw.get("hold_until")),
        "done_at": _clean_iso(raw.get("done_at")),
        "address_masked": _mask_address(raw.get("address"), method),
        "tx": _safe_tx(raw.get("tx")),
    }


def _parse_payout_rows(raw_rows, limit=25):
    rows = []
    seen = set()
    if not isinstance(raw_rows, list):
        return rows
    for item in raw_rows:
        if not isinstance(item, dict):
            continue
        kind = _safe_code(item.get("kind"), 16)
        if kind and kind != "pay":
            continue
        row = _parse_payout_row(item)
        if not row or row["id"] in seen:
            continue
        seen.add(row["id"])
        rows.append(row)
        if len(rows) >= limit:
            break
    return rows


def _parse_counts(raw):
    out = {"wait": 0, "paid": 0, "rejected": 0, "cancelled": 0}
    if not isinstance(raw, dict):
        return out
    for key in list(out.keys()):
        if key in raw:
            out[key] = max(0, _to_int(raw.get(key), 0))
    return out


def _parse_history(wallet_data, list_data):
    seed = wallet_data.get("list") if isinstance(wallet_data.get("list"), dict) else {}
    pay_payload = list_data.get("list") if isinstance(list_data.get("list"), dict) else None
    source = pay_payload if pay_payload is not None else seed
    raw_rows = source.get("rows") if isinstance(source.get("rows"), list) else []
    rows = _parse_payout_rows(raw_rows, limit=30)
    # Include active/hot requests even when the payout list page is empty.
    payouts = wallet_data.get("payouts") if isinstance(wallet_data.get("payouts"), dict) else {}
    hot = payouts.get("hot") if isinstance(payouts.get("hot"), list) else []
    seen = {row["id"] for row in rows}
    hot_rows = []
    for item in hot[:20]:
        row = _parse_payout_row(item)
        if row and row["id"] not in seen:
            seen.add(row["id"])
            hot_rows.append(row)
    rows = (hot_rows + rows)[:25]
    totals_raw = source.get("totals") if isinstance(source.get("totals"), dict) else {}
    counts = _parse_counts(source.get("counts"))
    if not counts or not any(counts.values()):
        counts = {
            "wait": sum(1 for row in (hot_rows + rows) if row["state"] in ("hold", "queue", "sending")),
            "paid": sum(1 for row in rows if row["state"] == "paid"),
            "rejected": sum(1 for row in rows if row["state"] == "rejected"),
            "cancelled": sum(1 for row in rows if row["state"] == "cancelled"),
        }
    return {
        "rows": rows,
        "counts": counts,
        "totals": {"sum": max(0.0, _num_out(totals_raw.get("sum")))},
        "total": max(0, _to_int(source.get("total"), 0)),
        "page": max(1, _to_int(source.get("page"), 1)),
        "per": max(1, _to_int(source.get("per"), 25)),
        "more": _to_bool(source.get("more")),
    }


def _parse_payouts(raw):
    raw = raw if isinstance(raw, dict) else {}
    waiting_raw = raw.get("waiting") if isinstance(raw.get("waiting"), dict) else {}
    paid_raw = raw.get("paid") if isinstance(raw.get("paid"), dict) else {}
    hot = []
    for item in (raw.get("hot") if isinstance(raw.get("hot"), list) else [])[:20]:
        row = _parse_payout_row(item)
        if row:
            hot.append(row)
    return {
        "waiting": {
            "n": max(0, _to_int(waiting_raw.get("n"), 0)),
            "sum": max(0.0, _num_out(waiting_raw.get("sum"))),
        },
        "pending": max(0, _to_int(raw.get("pending"), 0)),
        "paid": {
            "n": max(0, _to_int(paid_raw.get("n"), 0)),
            "sum": max(0.0, _num_out(paid_raw.get("sum"))),
        },
        "total": max(0, _to_int(raw.get("total"), 0)),
        "hot": hot,
    }


def _parse_months(raw):
    out = []
    if not isinstance(raw, list):
        return out
    for item in raw:
        text = str(item or "").strip()
        if re.match(r"^\d{4}-\d{2}$", text) and text not in out:
            out.append(text)
        if len(out) >= 24:
            break
    return out


def _empty_snapshot(now, site):
    site = site.rstrip("/")
    return {
        "ok": False,
        "source": "prsocial-wallet",
        "source_label": "Wallet PR.Social",
        "read_only": True,
        "fetched_at": round(now, 3),
        "fetched_iso": _iso_now(),
        "session_found": False,
        "site_url": site,
        "wallet_url": site + "/wallet",
        "server_now": "",
        "error": "",
        "warning": "",
        "balance": 0.0,
        "earned": 0.0,
        "restricted": False,
        "tfa": False,
        "email": {"required": True, "verified": False},
        "withdrawable": 0.0,
        "free_balance": 0.0,
        "min_withdraw": 0.0,
        "locks": {"card": 0.0, "promo": 0.0, "sw": 0.0, "fresh": 0.0, "total": 0.0},
        "sw_hold": {"total": 0.0, "days": []},
        "fresh_hold": {"total": 0.0, "days": [], "until": "", "rows": []},
        "rules": {
            "paused": False,
            "hold_hours": 0.0,
            "hold_minutes": 0,
            "cooldown_hours": 0.0,
            "cooldown_until": "",
            "wait_max": 0,
            "fresh_days": 0,
            "fee_pct": 0.0,
            "addr_review": True,
            "problem": None,
        },
        "gates": {
            "can_request": False,
            "reasons": [],
            "cooldown_active": False,
            "waiting_count": 0,
            "pending": 0,
            "wait_max": 0,
            "email_ok": False,
            "free_balance": 0.0,
            "min_withdraw": 0.0,
        },
        "methods": [],
        "addresses": {},
        "last": {},
        "payouts": {
            "waiting": {"n": 0, "sum": 0.0},
            "pending": 0,
            "paid": {"n": 0, "sum": 0.0},
            "total": 0,
            "hot": [],
        },
        "history": {
            "rows": [],
            "counts": {"wait": 0, "paid": 0, "rejected": 0, "cancelled": 0},
            "totals": {"sum": 0.0},
            "total": 0,
            "page": 1,
            "per": 25,
            "more": False,
        },
        "months": [],
    }


def _parse_wallet(wallet_data, list_data, now, site):
    out = _empty_snapshot(now, site)
    wallet_data = wallet_data if isinstance(wallet_data, dict) else {}
    withdraw = wallet_data.get("withdraw") if isinstance(wallet_data.get("withdraw"), dict) else {}
    payouts_raw = wallet_data.get("payouts") if isinstance(wallet_data.get("payouts"), dict) else {}

    balance = _dec(wallet_data.get("balance"), "0")
    if balance < 0:
        balance = Decimal("0")
    earned = _dec(wallet_data.get("earned"), "0")
    if earned < 0:
        earned = Decimal("0")

    card_locked = max(Decimal("0"), _dec(withdraw.get("card_locked"), "0"))
    promo_locked = max(Decimal("0"), _dec(withdraw.get("promo_locked"), "0"))
    sw_held = max(Decimal("0"), _dec(withdraw.get("sw_held"), "0"))
    fresh = _parse_fresh_hold(withdraw.get("fresh_hold"))
    fresh_total = max(Decimal("0"), _dec(fresh.get("total"), "0"))
    locked_total = card_locked + promo_locked + sw_held + fresh_total
    withdrawable = _floor_cents(balance - locked_total)
    free_balance = max(Decimal("0"), balance - promo_locked - fresh_total)

    methods = _parse_methods(withdraw.get("methods"))
    addresses = _parse_addresses(withdraw.get("addresses"))
    last = _parse_last_addresses(withdraw.get("last"))
    min_withdraw = min((m["min_effective"] for m in methods), default=0.0)

    email_raw = withdraw.get("email") if isinstance(withdraw.get("email"), dict) else {}
    email_required = _to_bool(email_raw.get("required")) if "required" in email_raw else True
    email_verified = _to_bool(email_raw.get("verified"))
    email_ok = (not email_required) or email_verified

    server_now = _clean_iso(wallet_data.get("now"))
    now_ts = _iso_seconds(server_now) or time.time()
    cooldown_until = _clean_iso(withdraw.get("cooldown_until"))
    cooldown_active = bool(cooldown_until and _iso_seconds(cooldown_until) > now_ts)
    wait_max = max(0, _to_int(withdraw.get("wait_max"), 0))
    paused = _to_bool(withdraw.get("paused"))
    restricted = _to_bool(wallet_data.get("restricted"))
    payouts = _parse_payouts(payouts_raw)
    pending = payouts["pending"]
    waiting_limit = bool(wait_max > 0 and pending >= wait_max)
    addr_rules = withdraw.get("addr_rules") if isinstance(withdraw.get("addr_rules"), dict) else {}
    fee_pct = max(0.0, _num_out(withdraw.get("fee_pct"), 4))
    hold_hours = max(0.0, _num_out(withdraw.get("hold_hours"), 4))
    hold_minutes_raw = withdraw.get("hold_minutes")
    hold_minutes = (max(0, _to_int(hold_minutes_raw, 0))
                    if hold_minutes_raw is not None
                    else max(0, int(round(hold_hours * 60))))
    cooldown_hours = max(0.0, _num_out(withdraw.get("cooldown_hours"), 4))

    reasons = []
    if restricted:
        reasons.append("restricted")
    if paused:
        reasons.append("paused")
    if not methods:
        reasons.append("no_methods")
    if not email_ok:
        reasons.append("email_unverified")
    if cooldown_active:
        reasons.append("cooldown")
    if waiting_limit:
        reasons.append("waiting_limit")
    if methods and float(free_balance) < min_withdraw - 1e-9:
        reasons.append("below_minimum")

    out.update({
        "ok": True,
        "server_now": server_now,
        "balance": _dec_out(balance, 6),
        "earned": _dec_out(earned, 6),
        "restricted": restricted,
        "tfa": _to_bool(withdraw.get("tfa")),
        "email": {"required": bool(email_required), "verified": bool(email_verified)},
        "withdrawable": withdrawable,
        "free_balance": _dec_out(free_balance, 6),
        "min_withdraw": _num_out(min_withdraw, 6),
        "locks": {
            "card": _dec_out(card_locked, 6),
            "promo": _dec_out(promo_locked, 6),
            "sw": _dec_out(sw_held, 6),
            "fresh": _dec_out(fresh_total, 6),
            "total": _dec_out(locked_total, 6),
        },
        "sw_hold": _parse_sw_hold(withdraw.get("sw_hold")),
        "fresh_hold": fresh,
        "rules": {
            "paused": paused,
            "hold_hours": hold_hours,
            "hold_minutes": hold_minutes,
            "cooldown_hours": cooldown_hours,
            "cooldown_until": cooldown_until,
            "wait_max": wait_max,
            "fresh_days": max(0, _to_int(withdraw.get("fresh_days"), 0)),
            "fee_pct": fee_pct,
            "addr_review": _to_bool(addr_rules.get("review")) if "review" in addr_rules else True,
            "problem": _parse_problem(withdraw.get("problem")),
        },
        "gates": {
            "can_request": not reasons,
            "reasons": reasons,
            "cooldown_active": cooldown_active,
            "waiting_count": payouts["waiting"]["n"],
            "pending": pending,
            "wait_max": wait_max,
            "email_ok": bool(email_ok),
            "free_balance": _dec_out(free_balance, 6),
            "min_withdraw": _num_out(min_withdraw, 6),
        },
        "methods": methods,
        "addresses": addresses,
        "last": last,
        "payouts": payouts,
        "history": _parse_history(wallet_data, list_data),
        "months": _parse_months(wallet_data.get("months")),
    })
    return out


# --------------------------------------------------------------------------- #
# public snapshot + guarded actions
# --------------------------------------------------------------------------- #

def fetch_wallet_snapshot(cfg, timeout=20):
    """Return a sanitized snapshot of the PR.Social wallet page (read-only)."""
    now = time.time()
    site = ps._site_url(cfg).rstrip("/")
    out = _empty_snapshot(now, site)
    session_path = ps.find_session_file(cfg)
    if not session_path:
        out["error"] = _SESSION_MISSING
        return out
    cookie = ps._cookie_header(session_path)
    out["session_found"] = True
    if not cookie:
        out["error"] = "Cookie sesi PR.Social tidak ditemukan — klik Perbarui Sesi PR.Social atau Import Sesi PR.Social di GUI."
        return out
    try:
        wallet_data = _request_json(
            site, cookie, "GET", "/api/cabinet/wallet", timeout=timeout)
    except _ApiError as exc:
        out["error"] = str(exc) or "Gagal memuat Wallet PR.Social."
        return out
    except Exception as exc:  # noqa: BLE001
        out["error"] = "Gagal memuat Wallet PR.Social: %s" % type(exc).__name__
        return out

    list_data = {}
    try:
        list_data = _request_json(
            site, cookie, "GET", "/api/cabinet/wallet/list",
            params={"type": "pay"}, timeout=timeout)
    except _ApiError as exc:
        out["warning"] = "Riwayat payout tidak termuat: %s" % (str(exc) or "error")
    except Exception as exc:  # noqa: BLE001
        out["warning"] = "Riwayat payout tidak termuat (%s)." % type(exc).__name__

    try:
        parsed = _parse_wallet(wallet_data, list_data, now, site)
    except Exception as exc:  # noqa: BLE001
        out["error"] = "Gagal membaca data Wallet PR.Social (%s)." % type(exc).__name__
        return out
    if out["warning"]:
        parsed["warning"] = out["warning"]
    return parsed


def _get_session(cfg):
    session_path = ps.find_session_file(cfg)
    if not session_path:
        raise WalletActionError(_SESSION_MISSING + " (sesi belum ditemukan)", "NO_SESSION")
    cookie = ps._cookie_header(session_path)
    if not cookie:
        raise WalletActionError(_NO_SESSION + " (cookie kosong)", "NO_SESSION")
    return ps._site_url(cfg).rstrip("/"), cookie


def _require_confirm(confirm):
    if confirm is not True:
        raise WalletActionError(
            "Konfirmasi diperlukan sebelum mengubah wallet PR.Social.",
            "confirm_required")


def _action_error(exc, context="wallet", fallback=""):
    code = exc.code or ""
    table = _ADR_MESSAGES if context == "address" else _WD_MESSAGES
    message = table.get(code) or _friendly_http(exc.status, code, context)
    if not message or message == "Permintaan ke PR.Social gagal.":
        message = fallback or message
    details = _safe_details(exc.data)
    return WalletActionError(message, code or "REFUSED", details)


def _normalize_amount(amount):
    raw = str(amount if amount is not None else "").strip().replace(",", ".")
    if not raw:
        raise WalletActionError("Nominal penarikan wajib diisi.", "BAD_AMOUNT")
    if not re.match(r"^\d+(\.\d{1,2})?$", raw):
        raise WalletActionError(
            "Masukkan nominal dolar dengan maksimal 2 desimal, contoh 2.50.",
            "BAD_AMOUNT")
    value = _dec(raw, "0")
    if value <= 0:
        raise WalletActionError("Nominal penarikan harus lebih dari 0.", "BAD_AMOUNT")
    if value > Decimal("1000000"):
        raise WalletActionError("Nominal penarikan terlalu besar.", "BAD_AMOUNT")
    if value == value.to_integral_value():
        payload_value = int(value)
    else:
        payload_value = float(value)
    return raw, value, payload_value


def _resolve_stored_address(cfg, site, cookie, method, use_last=False, timeout=20):
    data = _request_json(site, cookie, "GET", "/api/cabinet/wallet", timeout=timeout)
    withdraw = data.get("withdraw") if isinstance(data.get("withdraw"), dict) else {}
    addresses = withdraw.get("addresses") if isinstance(withdraw.get("addresses"), dict) else {}
    entry = addresses.get(method)
    if isinstance(entry, dict):
        addr = str(entry.get("address") or "").strip()
        if addr:
            return addr
    if use_last:
        last = withdraw.get("last") if isinstance(withdraw.get("last"), dict) else {}
        addr = str(last.get(method) or "").strip()
        if addr:
            return addr
    return ""


def perform_withdraw(cfg, amount, method, wallet_address="", key="",
                     use_saved=False, use_last=False, confirm=False, timeout=25):
    """Create a real payout request after explicit confirmation."""
    _require_confirm(confirm)
    method = _safe_method_id(method)
    if not method:
        raise WalletActionError("Metode penarikan tidak dikenal.", "BAD_METHOD")
    raw_amount, amount_dec, payload_amount = _normalize_amount(amount)

    key_text = str(key or "").strip().lower()
    if not re.match(r"^[a-z0-9]{16,64}$", key_text):
        key_text = "".join(secrets.choice(_KEY_CHARS) for _ in range(24))

    site, cookie = _get_session(cfg)
    address = str(wallet_address or "").strip()
    try:
        if use_saved is True or (not address and use_last is not True):
            address = _resolve_stored_address(
                cfg, site, cookie, method, use_last=False, timeout=timeout)
            if not address:
                raise WalletActionError(
                    "Belum ada alamat payout tersimpan untuk metode ini — "
                    "tambahkan dulu di bagian Alamat Payout.",
                    "NO_ADDRESS")
        elif not address and use_last is True:
            address = _resolve_stored_address(
                cfg, site, cookie, method, use_last=True, timeout=timeout)
            if not address:
                raise WalletActionError(
                    "Belum ada alamat payout tersimpan atau alamat payout terakhir "
                    "untuk metode ini.",
                    "NO_ADDRESS")
    except WalletActionError:
        raise
    except _ApiError as exc:
        raise _action_error(exc, "wallet", "Gagal membaca alamat payout tersimpan.")
    except Exception as exc:  # noqa: BLE001
        raise WalletActionError(
            "Gagal membaca alamat payout tersimpan: %s" % type(exc).__name__)

    address, err = _validate_address(method, address)
    if err:
        raise WalletActionError(err, "BAD_ADDRESS")

    payload = {
        "amount": payload_amount,
        "method": method,
        "wallet_address": address,
        "key": key_text,
    }
    try:
        body = _request_json(
            site, cookie, "POST", "/api/wallet/withdraw",
            payload=payload, timeout=timeout, context="wallet")
    except _ApiError as exc:
        raise _action_error(exc, "wallet", "Permintaan penarikan ditolak PR.Social.")
    except Exception as exc:  # noqa: BLE001
        raise WalletActionError(
            "Permintaan penarikan gagal: %s" % type(exc).__name__)

    fields = _merged_fields(body)
    withdrawal_id = _safe_id(
        fields.get("withdrawalId") if fields.get("withdrawalId") is not None
        else fields.get("id"))
    out_amount = max(0.0, _num_out(fields.get("amount", payload_amount)))
    hold_until = _clean_iso(fields.get("holdUntil") or fields.get("hold_until"))
    return {
        "ok": True,
        "status": "submitted",
        "withdrawalId": withdrawal_id,
        "amount": out_amount,
        "requestedAmount": _num_out(amount_dec),
        "holdUntil": hold_until,
        "method": method,
        "wallet_address_masked": _mask_address(address, method),
        "message": ("Permintaan penarikan dikirim ke PR.Social."
                    if withdrawal_id
                    else "Permintaan penarikan terkirim, tetapi ID tidak terbaca — "
                         "cek riwayat di PR.Social."),
    }


def save_address(cfg, method, address, confirm=False, timeout=25):
    """Save/change a payout address after explicit confirmation."""
    _require_confirm(confirm)
    method = _safe_method_id(method)
    if not method:
        raise WalletActionError("Metode penarikan tidak dikenal.", "BAD_METHOD")
    cleaned, err = _validate_address(method, address)
    if err:
        raise WalletActionError(err, "BAD_ADDRESS")
    site, cookie = _get_session(cfg)
    try:
        body = _request_json(
            site, cookie, "POST", "/api/wallet/addresses",
            payload={"method": method, "address": cleaned},
            timeout=timeout, context="address")
    except _ApiError as exc:
        code = exc.code or ""
        if code == "CODE_NEEDED":
            data = exc.data or {}
            return {
                "ok": True,
                "status": "code_required",
                "code_required": True,
                "method": method,
                "address_masked": _mask_address(cleaned, method),
                "former": bool(data.get("former")),
                "until": _clean_iso(data.get("until")),
                "sends_left": max(0, _to_int(data.get("sends_left"), 0)),
                "message": "Kode verifikasi 6 digit dikirim ke email akun PR.Social. "
                           "Masukkan kode untuk menyimpan alamat ini.",
            }
        raise _action_error(exc, "address", "Alamat payout gagal disimpan.")
    except Exception as exc:  # noqa: BLE001
        raise WalletActionError(
            "Alamat payout gagal disimpan: %s" % type(exc).__name__)

    fields = _merged_fields(body)
    review = _to_bool(fields.get("review"))
    return {
        "ok": True,
        "status": "saved",
        "method": method,
        "address_masked": _mask_address(cleaned, method),
        "changed": _to_bool(fields.get("changed")),
        "free": _to_bool(fields.get("free")),
        "review": review,
        "moved": max(0, _to_int(fields.get("moved"), 0)),
        "message": ("Alamat payout dikirim untuk ditinjau tim PR.Social."
                    if review else "Alamat payout disimpan."),
    }


def confirm_address(cfg, method, address, code, confirm=False, timeout=25):
    """Confirm a payout address with the 6-digit e-mail code."""
    _require_confirm(confirm)
    method = _safe_method_id(method)
    if not method:
        raise WalletActionError("Metode penarikan tidak dikenal.", "BAD_METHOD")
    cleaned, err = _validate_address(method, address)
    if err:
        raise WalletActionError(err, "BAD_ADDRESS")
    code_text = re.sub(r"\s+", "", str(code or ""))
    if not re.match(r"^\d{6}$", code_text):
        raise WalletActionError("Kode verifikasi harus 6 digit angka.", "BAD_CODE")
    site, cookie = _get_session(cfg)
    try:
        body = _request_json(
            site, cookie, "POST", "/api/wallet/addresses/confirm",
            payload={"method": method, "address": cleaned, "code": code_text},
            timeout=timeout, context="address")
    except _ApiError as exc:
        raise _action_error(exc, "address", "Kode verifikasi gagal diproses.")
    except Exception as exc:  # noqa: BLE001
        raise WalletActionError(
            "Kode verifikasi gagal diproses: %s" % type(exc).__name__)

    fields = _merged_fields(body)
    review = _to_bool(fields.get("review"))
    return {
        "ok": True,
        "status": "saved",
        "method": method,
        "address_masked": _mask_address(cleaned, method),
        "changed": _to_bool(fields.get("changed")),
        "free": _to_bool(fields.get("free")),
        "review": review,
        "moved": max(0, _to_int(fields.get("moved"), 0)),
        "message": ("Alamat payout dikirim untuk ditinjau tim PR.Social."
                    if review else "Alamat payout terverifikasi dan disimpan."),
    }


def cancel_address(cfg, method, confirm=False, timeout=25):
    """Cancel a pending payout address change after explicit confirmation."""
    _require_confirm(confirm)
    method = _safe_method_id(method)
    if not method:
        raise WalletActionError("Metode penarikan tidak dikenal.", "BAD_METHOD")
    site, cookie = _get_session(cfg)
    try:
        body = _request_json(
            site, cookie, "POST", "/api/wallet/addresses/cancel",
            payload={"method": method}, timeout=timeout, context="address")
    except _ApiError as exc:
        raise _action_error(exc, "address", "Perubahan alamat gagal dibatalkan.")
    except Exception as exc:  # noqa: BLE001
        raise WalletActionError(
            "Perubahan alamat gagal dibatalkan: %s" % type(exc).__name__)
    fields = _merged_fields(body)
    return {
        "ok": True,
        "status": "cancelled",
        "method": method,
        "changed": _to_bool(fields.get("changed")),
        "message": "Perubahan alamat payout dibatalkan.",
    }
