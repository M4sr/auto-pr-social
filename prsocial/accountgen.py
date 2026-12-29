"""Credential-bundle generator for social platforms offered on PR.SOCIAL.

PR.SOCIAL itself supports automated registration (see :mod:`prsocial.register`).
Third-party platforms such as Instagram or TikTok do not offer a public API for
automated account creation, so for those platforms this module builds a ready
to use credential bundle instead: unique username, email alias, strong password
and the expected profile URL.  The bundle is saved locally with mode ``0600``
and can be used while signing up manually in the official app or website.

Nothing here talks to third-party platforms — it only generates and stores the
local credential sheet.
"""

import json
import os
import tempfile
from datetime import datetime, timezone

from .platforms import PLATFORMS, normalize_platform, platform_info, signup_url as platform_signup_url
from .register import (email_for, generate_username, normalize_email_mode,
                       random_password, sanitize_plus_tag)

# Expected profile URL pattern per platform (empty when not obvious).
_PROFILE_URLS = {
    "instagram": "https://www.instagram.com/{u}/",
    "tiktok": "https://www.tiktok.com/@{u}",
    "twitter": "https://x.com/{u}",
    "youtube": "https://www.youtube.com/@{u}",
    "facebook": "https://www.facebook.com/{u}",
    "threads": "https://www.threads.net/@{u}",
    "telegram": "https://t.me/{u}",
    "github": "https://github.com/{u}",
    "reddit": "https://www.reddit.com/user/{u}",
    "snapchat": "https://www.snapchat.com/add/{u}",
    "linkedin": "https://www.linkedin.com/in/{u}",
    "twitch": "https://www.twitch.tv/{u}",
    "spotify": "https://open.spotify.com/user/{u}",
    "pinterest": "https://www.pinterest.com/{u}/",
    "quora": "https://www.quora.com/profile/{u}",
    "bluesky": "https://bsky.app/profile/{u}.bsky.social",
    "mastodon": "https://mastodon.social/@{u}",
    "vkontakte": "https://vk.com/{u}",
    "kick": "https://kick.com/{u}",
    "likee": "https://likee.video/@{u}",
    "soundcloud": "https://soundcloud.com/{u}",
    "dribbble": "https://dribbble.com/{u}",
    "tumblr": "https://{u}.tumblr.com/",
    "medium": "https://medium.com/@{u}",
    "substack": "https://{u}.substack.com/",
    "patreon": "https://www.patreon.com/{u}",
    "producthunt": "https://www.producthunt.com/@{u}",
    "dzen": "https://dzen.ru/{u}",
    "rutube": "https://rutube.ru/channel/{u}/",
    "bilibili": "https://space.bilibili.com/{u}",
}


def profile_url(platform, username):
    """Best-effort expected profile URL for a generated username."""
    pattern = _PROFILE_URLS.get(normalize_platform(platform))
    if not pattern:
        return ""
    return pattern.format(u=username)


def load_records(path):
    """Read saved credential bundles; missing/corrupt files return []."""
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError):
        return []
    if not isinstance(data, list):
        return []
    return [r for r in data if isinstance(r, dict) and r.get("username")]


def save_records(path, records):
    """Write credential bundles atomically with mode 0600."""
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".platformgen-", suffix=".json", dir=parent or ".")
    try:
        os.fchmod(fd, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(records, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass


def generate_batch(platform, count=1, prefix="user", email_mode="alias",
                   email_source="", password_length=16, existing=None,
                   start_index=0, plus_prefix="prs"):
    """Create ``count`` credential bundles for ``platform``.

    ``existing`` is the current list of saved bundles (used to avoid username
    and email collisions).  Raises ``ValueError`` with a user-facing message
    when the email configuration is invalid.
    """
    slug = normalize_platform(platform)
    if slug not in PLATFORMS:
        raise ValueError("Platform tidak dikenal: %s" % platform)
    info = platform_info(slug)
    mode = normalize_email_mode(email_mode or "alias")
    if mode not in ("alias", "real", "domain", "list"):
        raise ValueError("Mode email tidak dikenal.")
    source = str(email_source or "").strip()
    if mode in ("alias", "real") and "@" not in source:
        raise ValueError("Email dasar wajib diisi, contoh: nama@gmail.com.")
    if mode == "domain" and not source:
        raise ValueError("Domain catch-all wajib diisi, contoh: mail.domainmu.com.")
    if mode == "list" and not os.path.exists(source):
        raise ValueError("File daftar email tidak ditemukan: %s" % source)
    if mode == "list" and not source:
        raise ValueError("File daftar email wajib diisi.")

    existing = list(existing or [])
    used_names = {str(r.get("username") or "").lower() for r in existing}
    used_names.discard("")
    used_emails = {str(r.get("email") or "").lower() for r in existing}
    used_emails.discard("")

    try:
        count = int(count)
    except (TypeError, ValueError):
        raise ValueError("Jumlah akun harus berupa angka 1–50.")
    if count < 1 or count > 50:
        raise ValueError("Jumlah akun harus 1–50.")
    if mode == "real" and count > 1:
        raise ValueError("Mode email asli hanya untuk 1 akun — pilih Plus addressing untuk banyak akun.")
    try:
        password_length = int(password_length)
    except (TypeError, ValueError):
        raise ValueError("Panjang password harus berupa angka 8–64.")
    if password_length < 8 or password_length > 64:
        raise ValueError("Panjang password harus 8–64.")
    prefix = str(prefix or "user").strip() or "user"
    plus_tag = sanitize_plus_tag(plus_prefix)
    if mode == "real" and source.lower() in used_emails:
        raise ValueError("Email asli %s sudah dipakai di daftar kredensial." % source)

    stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
    out = []
    cursor = max(0, int(start_index or 0))
    # Plus addressing always starts from the lowest free number (+prs001)
    # regardless of how many unrelated records already exist. Existing emails
    # are skipped by the used_emails loop below.
    email_cursor = 0 if mode == "alias" else cursor
    for i in range(count):
        # username (site-style rule: 3-30 chars [A-Za-z0-9_])
        username = None
        for _ in range(200):
            cand = generate_username(prefix, cursor + i)
            if cand.lower() not in used_names:
                username = cand
                break
        if not username:
            raise ValueError("Gagal membuat username unik — coba prefix lain.")
        used_names.add(username.lower())

        # email — bump cursor until we find one not used by an existing bundle
        email = None
        for attempt in range(1000):
            idx = email_cursor + i + attempt
            try:
                cand_email = email_for(
                    mode, 0 if mode == "real" else idx,
                    base=source if mode in ("alias", "real") else "",
                    domain=source if mode == "domain" else "",
                    list_file=source if mode == "list" else "emails.txt",
                    plus_tag=plus_tag,
                )
            except ValueError as exc:
                raise ValueError(str(exc).replace("registration.", ""))
            key = cand_email.strip().lower()
            if key and key not in used_emails:
                email = cand_email.strip()
                break
            if mode == "list" and attempt > 2000:
                break
        if not email:
            raise ValueError("Tidak ada email unik yang tersedia dari sumber tersebut.")
        used_emails.add(email.lower())

        password = random_password(password_length)
        out.append({
            "platform": slug,
            "platform_name": info["name"],
            "username": username,
            "email": email,
            "password": password,
            "profile_url": profile_url(slug, username),
            "signup_url": platform_signup_url(slug),
            "created_at": stamp,
            "status": "generated",
            "verified": False,
        })
    return out
