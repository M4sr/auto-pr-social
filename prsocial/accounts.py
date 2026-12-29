"""Bulk linking of social accounts: parse a list file, link via /accounts/add.

File format (blank lines and # comments ignored):

    # platform + username
    tiktok   my_account
    instagram @my_ig
    # profile URLs — platform auto-detected from the domain
    https://www.tiktok.com/@someone
    https://x.com/another
    # bare usernames — need --platform (detection can't guess those)
    my_bare_username

Platform slugs follow the site's guide pages (instagram, tiktok, twitter,
youtube, telegram, facebook, linkedin, threads, reddit, quora, snapchat,
likee, discord, kick, github, google-maps, trustpilot, max).
"""

import logging
from urllib.parse import urlparse

from .api import ApiError

log = logging.getLogger("prsocial.accounts")

KNOWN_PLATFORMS = {
    "instagram", "tiktok", "twitter", "youtube", "telegram", "facebook",
    "linkedin", "threads", "reddit", "quora", "snapchat", "likee", "discord",
    "kick", "github", "google-maps", "trustpilot", "max",
}

DOMAIN_PLATFORMS = {
    "tiktok.com": "tiktok",
    "instagram.com": "instagram",
    "twitter.com": "twitter",
    "x.com": "twitter",
    "youtube.com": "youtube",
    "youtu.be": "youtube",
    "t.me": "telegram",
    "telegram.me": "telegram",
    "facebook.com": "facebook",
    "fb.com": "facebook",
    "linkedin.com": "linkedin",
    "threads.net": "threads",
    "reddit.com": "reddit",
    "quora.com": "quora",
    "snapchat.com": "snapchat",
    "likee.com": "likee",
    "discord.com": "discord",
    "discord.gg": "discord",
    "kick.com": "kick",
    "github.com": "github",
    "maps.google.com": "google-maps",
    "trustpilot.com": "trustpilot",
    "max.ru": "max",
}

CHUNK_SIZE = 1000  # usernames per /accounts/add call (API limit)


def detect_platform(token):
    """Guess the platform from a URL token; None for bare usernames."""
    token = (token or "").strip()
    if not token.startswith(("http://", "https://")):
        return None
    host = (urlparse(token).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return DOMAIN_PLATFORMS.get(host)


def normalize_token(token):
    """@handle / bare name / profile URL → clean username token.

    'https://www.tiktok.com/@Someone/' → 'Someone' (last path segment,
    query/fragment dropped). Matches the API's own identity normalization.
    """
    token = (token or "").strip()
    if token.startswith(("http://", "https://")):
        parsed = urlparse(token)
        path = (parsed.path or "").rstrip("/")
        if not path:
            return ""  # bare domain, no profile name
        token = path.rsplit("/", 1)[-1]
    return token.lstrip("@").strip()


def parse_account_file(path, default_platform=None):
    """Parse an accounts file → ({platform: [usernames]}, [parse errors])."""
    groups = {}
    errors = []
    default_platform = (default_platform or "").strip().lower() or None
    if default_platform and default_platform not in KNOWN_PLATFORMS:
        errors.append("unknown default platform '%s' — known: %s"
                      % (default_platform, ", ".join(sorted(KNOWN_PLATFORMS))))
        default_platform = None
    with open(path, encoding="utf-8") as fh:
        for lineno, raw in enumerate(fh, 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split(None, 1)
            if len(parts) == 2 and parts[0].lower() in KNOWN_PLATFORMS:
                platform, username = parts[0].lower(), parts[1].strip()
            else:
                username = line
                platform = detect_platform(username) or default_platform
            if not platform:
                errors.append("line %d: cannot detect platform for '%s' "
                              "(use 'platform username' or --platform)" % (lineno, username))
                continue
            username = normalize_token(username)
            if not username:
                errors.append("line %d: empty username" % lineno)
                continue
            groups.setdefault(platform, []).append(username)
    return groups, errors


def _aggregate(results):
    agg = {"added": 0, "reactivated": 0, "already_yours": 0, "check_queued": 0,
           "taken": [], "invalid": [], "limit_reached": [], "on_site": [],
           "confirm": [], "total_active": None}
    for res in results:
        for key in ("added", "reactivated", "check_queued"):
            agg[key] += int(res.get(key, 0) or 0)
        for key in ("taken", "invalid", "limit_reached", "on_site", "confirm"):
            value = res.get(key)
            if isinstance(value, list):
                agg[key].extend(value)
        if res.get("total_active") is not None:
            agg["total_active"] = res["total_active"]
    return agg


def bulk_link(client, groups):
    """Link parsed accounts per platform. Returns an aggregate report dict."""
    report = {"linked": 0, "platforms": {}, "errors": []}
    for platform, usernames in sorted(groups.items()):
        results = []
        for i in range(0, len(usernames), CHUNK_SIZE):
            chunk = usernames[i:i + CHUNK_SIZE]
            log.info("linking %d %s account(s) …", len(chunk), platform)
            try:
                results.append(client.add_accounts(platform, chunk))
            except ApiError as exc:
                report["errors"].append("%s: %s" % (platform, exc))
        if not results:
            continue
        agg = _aggregate(results)
        report["platforms"][platform] = agg
        report["linked"] += (agg["added"] + agg["reactivated"] + agg["already_yours"])
    return report
