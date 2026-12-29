"""Platform catalog for PR.SOCIAL (full network list + brand metadata).

The catalog was extracted from the public PR.Social web bundle and covers all
platforms offered by the service (not only the ones that currently have open
services for one API key). The GUI ships the matching brand icons in
``prsocial/web/platforms.js``; this module is the canonical list for the
backend, CLI, auto-detection and validation.
"""

from urllib.parse import urlparse

PLATFORMS = {
    'amazon': {"name": 'Amazon', "color": '#FF9900'},
    'android': {"name": 'Android apps', "color": '#32b46c'},
    'aparat': {"name": 'Aparat', "color": '#ED145B'},
    'artstation': {"name": 'ArtStation', "color": '#13AFF0'},
    'audiomack': {"name": 'Audiomack', "color": '#f59e0b'},
    'audius': {"name": 'Audius', "color": '#111111'},
    'avito': {"name": 'Avito', "color": '#00AAFF'},
    'bandcamp': {"name": 'Bandcamp', "color": '#1DA0C3'},
    'behance': {"name": 'Behance', "color": '#000B1D'},
    'bilibili': {"name": 'Bilibili', "color": '#FB7299'},
    'binance_square': {"name": 'Binance Square', "color": '#F0B90B'},
    'bluesky': {"name": 'Bluesky', "color": '#0085FF'},
    'boomplay': {"name": 'Boomplay', "color": '#121212'},
    'clapper': {"name": 'Clapper', "color": '#FF6501'},
    'cntoken': {"name": 'CNTOKEN', "color": '#C41024'},
    'coinalpha': {"name": 'CoinAlpha', "color": '#FF8A3D'},
    'coingecko': {"name": 'CoinGecko', "color": '#4BCC00'},
    'coinhunt': {"name": 'CoinHunt', "color": '#8656FE'},
    'coinmarketcap': {"name": 'CoinMarketCap', "color": '#17181B'},
    'coinmooner': {"name": 'CoinMooner', "color": '#4C3CCE'},
    'coinscope': {"name": 'Coinscope', "color": '#1D213E'},
    'coinsniper': {"name": 'CoinSniper', "color": '#E40425'},
    'coinvote': {"name": 'Coinvote', "color": '#0B0D10'},
    'coub': {"name": 'Coub', "color": '#0332FE'},
    'crypto_listings': {"name": 'Crypto listings', "color": '#5B6475'},
    'datpiff': {"name": 'DatPiff', "color": '#2B2F36'},
    'deezer': {"name": 'Deezer', "color": '#A238FF'},
    'discord': {"name": 'Discord', "color": '#5865F2'},
    'dlive': {"name": 'DLive', "color": '#FFD700'},
    'douyin': {"name": 'Douyin', "color": '#161823'},
    'dribbble': {"name": 'Dribbble', "color": '#EA4C89'},
    'dzen': {"name": 'Dzen', "color": '#000000'},
    'ebay': {"name": 'eBay', "color": '#E53238'},
    'etsy': {"name": 'Etsy', "color": '#F1641E'},
    'facebook': {"name": 'Facebook', "color": '#1877F2'},
    'fanvue': {"name": 'Fanvue', "color": '#FD1D5D'},
    'farcaster': {"name": 'Farcaster', "color": '#6A3CFF'},
    'freshcoins': {"name": 'FreshCoins', "color": '#0B182F'},
    'gemfinder': {"name": 'Gemfinder', "color": '#F7941D'},
    'github': {"name": 'GitHub', "color": '#181717'},
    'goodreads': {"name": 'Goodreads', "color": '#EAE2D7'},
    'google_maps': {"name": 'Google Maps', "color": '#4285F4'},
    'instagram': {"name": 'Instagram', "color": '#E4405F'},
    'ios': {"name": 'iOS apps', "color": '#16171c'},
    'jaco': {"name": 'Jaco', "color": '#8710FE'},
    'kick': {"name": 'Kick', "color": '#53FC18'},
    'kuaishou': {"name": 'Kuaishou', "color": '#FF4906'},
    'kwai': {"name": 'Kwai', "color": '#FF421C'},
    'lemon8': {"name": 'Lemon8', "color": '#FFF700'},
    'letterboxd': {"name": 'Letterboxd', "color": '#202830'},
    'likee': {"name": 'Likee', "color": '#EE1D52'},
    'linkedin': {"name": 'LinkedIn', "color": '#0A66C2'},
    'mailru': {"name": 'My World', "color": '#0077FF'},
    'mastodon': {"name": 'Mastodon', "color": '#6364FF'},
    'max': {"name": 'MAX', "color": '#0077FF'},
    'medium': {"name": 'Medium', "color": '#000000'},
    'megamarket': {"name": 'Megamarket', "color": '#8654CD'},
    'mixcloud': {"name": 'Mixcloud', "color": '#5000FF'},
    'niconico': {"name": 'niconico', "color": '#252525'},
    'note': {"name": 'note', "color": '#000000'},
    'odnoklassniki': {"name": 'OK', "color": '#EE8208'},
    'opensea': {"name": 'OpenSea', "color": '#2081E2'},
    'other_marketplaces': {"name": 'Other marketplaces', "color": '#6B7280'},
    'ozon': {"name": 'Ozon', "color": '#005BFF'},
    'paragraph': {"name": 'Paragraph', "color": '#0F1115'},
    'patreon': {"name": 'Patreon', "color": '#000000'},
    'pinterest': {"name": 'Pinterest', "color": '#E60023'},
    'producthunt': {"name": 'Product Hunt', "color": '#FF6154'},
    'quora': {"name": 'Quora', "color": '#B92B27'},
    'reddit': {"name": 'Reddit', "color": '#FF4500'},
    'reverbnation': {"name": 'ReverbNation', "color": '#E43526'},
    'rumble': {"name": 'Rumble', "color": '#85C742'},
    'rutube': {"name": 'Rutube', "color": '#100943'},
    'shazam': {"name": 'Shazam', "color": '#0088FF'},
    'shedevrum': {"name": 'Shedevrum', "color": '#F54820'},
    'site': {"name": 'Websites', "color": '#6366F1'},
    'snackvideo': {"name": 'SnackVideo', "color": '#FAD500'},
    'snapchat': {"name": 'Snapchat', "color": '#FFFC00'},
    'soundcloud': {"name": 'SoundCloud', "color": '#FF5500'},
    'spotify': {"name": 'Spotify', "color": '#1DB954'},
    'steam': {"name": 'Steam', "color": '#153E70'},
    'stocktwits': {"name": 'Stocktwits', "color": '#008FFF'},
    'substack': {"name": 'Substack', "color": '#FF6719'},
    'telegram': {"name": 'Telegram', "color": '#26A5E4'},
    'threads': {"name": 'Threads', "color": '#000000'},
    'tiktok': {"name": 'TikTok', "color": '#00f2ea'},
    'tradingview': {"name": 'TradingView', "color": '#131722'},
    'trustpilot': {"name": 'Trustpilot', "color": '#00B67A'},
    'tumblr': {"name": 'Tumblr', "color": '#36465D'},
    'twitch': {"name": 'Twitch', "color": '#9146FF'},
    'twitter': {"name": 'X (Twitter)', "color": '#000000'},
    'twogis': {"name": '2GIS', "color": '#19AA1E'},
    'vimeo': {"name": 'Vimeo', "color": '#1AB7EA'},
    'vkontakte': {"name": 'VK', "color": '#0077FF'},
    'vumi': {"name": 'Vumi', "color": '#A33263'},
    'wechat': {"name": 'WeChat', "color": '#07C160'},
    'weibo': {"name": 'Weibo', "color": '#E6162D'},
    'whatsapp': {"name": 'WhatsApp', "color": '#25D366'},
    'wildberries': {"name": 'Wildberries', "color": '#FF00FE'},
    'xiaohongshu': {"name": 'Xiaohongshu', "color": '#FF2442'},
    'yandex_maps': {"name": 'Yandex Maps', "color": '#FF4433'},
    'yandex_market': {"name": 'Yandex Market', "color": '#FF4111'},
    'youtube': {"name": 'YouTube', "color": '#FF0000'},
}

# Official sign-up entry points per platform (best effort).  Used by the
# platform generator, the auto-signup browser engine and the UI "Daftar" link.
# Unknown platforms fall back to a Google search for the official signup page.
SIGNUP_URLS = {
    'amazon': 'https://www.amazon.com/ap/register',
    'avito': 'https://www.avito.ru/',
    'bandcamp': 'https://bandcamp.com/signup',
    'behance': 'https://www.behance.net/',
    'bilibili': 'https://www.bilibili.com/',
    'bluesky': 'https://bsky.app/',
    'coinmarketcap': 'https://coinmarketcap.com/account/signup/',
    'coingecko': 'https://www.coingecko.com/en/account/sign_up',
    'discord': 'https://discord.com/register',
    'douyin': 'https://www.douyin.com/',
    'dribbble': 'https://dribbble.com/signup/new',
    'dzen': 'https://dzen.ru/',
    'ebay': 'https://www.ebay.com/',
    'etsy': 'https://www.etsy.com/join',
    'facebook': 'https://www.facebook.com/reg/',
    'github': 'https://github.com/signup',
    'goodreads': 'https://www.goodreads.com/user/sign_up',
    'google_maps': 'https://www.google.com/maps',
    'instagram': 'https://www.instagram.com/accounts/emailsignup/',
    'kick': 'https://kick.com/register',
    'kuaishou': 'https://www.kuaishou.com/',
    'letterboxd': 'https://letterboxd.com/',
    'likee': 'https://likee.video/',
    'linkedin': 'https://www.linkedin.com/signup',
    'mailru': 'https://account.mail.ru/signup',
    'mastodon': 'https://mastodon.social/auth/sign_up',
    'megamarket': 'https://megamarket.ru/',
    'mixcloud': 'https://www.mixcloud.com/join/',
    'niconico': 'https://account.nicovideo.jp/register',
    'odnoklassniki': 'https://ok.ru/reg',
    'opensea': 'https://opensea.io/',
    'ozon': 'https://www.ozon.ru/',
    'patreon': 'https://www.patreon.com/signup',
    'pinterest': 'https://www.pinterest.com/signup/',
    'producthunt': 'https://www.producthunt.com/',
    'quora': 'https://www.quora.com/',
    'reddit': 'https://www.reddit.com/register/',
    'rutube': 'https://rutube.ru/',
    'snapchat': 'https://accounts.snapchat.com/accounts/signup',
    'soundcloud': 'https://soundcloud.com/signup',
    'spotify': 'https://www.spotify.com/signup',
    'substack': 'https://substack.com/signup',
    'telegram': 'https://web.telegram.org/',
    'threads': 'https://www.threads.net/login',
    'tiktok': 'https://www.tiktok.com/signup',
    'tumblr': 'https://www.tumblr.com/register',
    'twitch': 'https://www.twitch.tv/signup',
    'twitter': 'https://x.com/i/flow/signup',
    'vkontakte': 'https://vk.com/reg',
    'whatsapp': 'https://web.whatsapp.com/',
    'youtube': 'https://accounts.google.com/signup',
}


def signup_url(value):
    """Official sign-up URL for a platform (Google search fallback)."""
    from urllib.parse import quote_plus
    slug = normalize_platform(value)
    if slug in SIGNUP_URLS:
        return SIGNUP_URLS[slug]
    return 'https://www.google.com/search?q=' + quote_plus(
        platform_info(slug)['name'] + ' daftar akun resmi')


POPULAR_PLATFORMS = [
    'instagram',
    'tiktok',
    'youtube',
    'twitter',
    'facebook',
    'telegram',
    'threads',
    'snapchat',
    'linkedin',
    'reddit',
    'discord',
    'twitch',
    'spotify',
    'github',
    'pinterest',
    'quora',
    'whatsapp',
    'google_maps',
    'trustpilot',
    'kick',
]

PLATFORM_ALIASES = {
    'binance-square': 'binance_square',
    'crypto-listings': 'crypto_listings',
    'fb': 'facebook',
    'google-maps': 'google_maps',
    'google_map': 'google_maps',
    'googlemaps': 'google_maps',
    'ig': 'instagram',
    'ok': 'odnoklassniki',
    'other-marketplaces': 'other_marketplaces',
    'tg': 'telegram',
    'twitter-x': 'twitter',
    'vk': 'vkontakte',
    'x': 'twitter',
    'yandex-maps': 'yandex_maps',
    'yandex-market': 'yandex_market',
    'yt': 'youtube',
}

DOMAIN_PLATFORMS = {
    '2gis.com': 'twogis',
    '2gis.ru': 'twogis',
    'amazon.com': 'amazon',
    'amzn.to': 'amazon',
    'android.com': 'android',
    'aparat.com': 'aparat',
    'aparats.com': 'aparat',
    'apple.com': 'ios',
    'apps.apple.com': 'ios',
    'artstation.com': 'artstation',
    'audiomack.com': 'audiomack',
    'audius.co': 'audius',
    'avito.ru': 'avito',
    'b23.tv': 'bilibili',
    'bandcamp.com': 'bandcamp',
    'behance.net': 'behance',
    'bilibili.com': 'bilibili',
    'binance.com': 'binance_square',
    'boomplay.com': 'boomplay',
    'bsky.app': 'bluesky',
    'clapper.app': 'clapper',
    'cntoken.io': 'cntoken',
    'coinalpha.com': 'coinalpha',
    'coingecko.com': 'coingecko',
    'coinhunt.cc': 'coinhunt',
    'coinmarketcap.com': 'coinmarketcap',
    'coinmooner.com': 'coinmooner',
    'coinscope.co': 'coinscope',
    'coinsniper.net': 'coinsniper',
    'coinvote.cc': 'coinvote',
    'coub.com': 'coub',
    'datpiff.com': 'datpiff',
    'deezer.com': 'deezer',
    'discord.com': 'discord',
    'discord.gg': 'discord',
    'dlive.tv': 'dlive',
    'douyin.com': 'douyin',
    'dribbble.com': 'dribbble',
    'dzen.ru': 'dzen',
    'ebay.com': 'ebay',
    'etsy.com': 'etsy',
    'facebook.com': 'facebook',
    'fanvue.com': 'fanvue',
    'farcaster.xyz': 'farcaster',
    'fb.com': 'facebook',
    'fb.me': 'facebook',
    'fosstodon.org': 'mastodon',
    'freshcoins.io': 'freshcoins',
    'gemfinder.io': 'gemfinder',
    'github.com': 'github',
    'goo.gl': 'google_maps',
    'goodreads.com': 'goodreads',
    'instagr.am': 'instagram',
    'instagram.com': 'instagram',
    'jaco.live': 'jaco',
    'kick.com': 'kick',
    'kuaishou.com': 'kuaishou',
    'kwai.com': 'kwai',
    'lemon8-app.com': 'lemon8',
    'lemon8.com': 'lemon8',
    'letterboxd.com': 'letterboxd',
    'likee.com': 'likee',
    'likee.video': 'likee',
    'linkedin.com': 'linkedin',
    'mail.ru': 'mailru',
    'maps.app.goo.gl': 'google_maps',
    'maps.google.com': 'google_maps',
    'market.yandex.ru': 'yandex_market',
    'mastodon.online': 'mastodon',
    'mastodon.social': 'mastodon',
    'medium.com': 'medium',
    'megamarket.ru': 'megamarket',
    'mixcloud.com': 'mixcloud',
    'music.youtube.com': 'youtube',
    'my.mail.ru': 'mailru',
    'niconico.com': 'niconico',
    'nicovideo.jp': 'niconico',
    'note.com': 'note',
    'odnoklassniki.ru': 'odnoklassniki',
    'ok.ru': 'odnoklassniki',
    'open.spotify.com': 'spotify',
    'opensea.io': 'opensea',
    'ozon.ru': 'ozon',
    'paragraph.xyz': 'paragraph',
    'patreon.com': 'patreon',
    'pin.it': 'pinterest',
    'pinterest.com': 'pinterest',
    'play.google.com': 'android',
    'producthunt.com': 'producthunt',
    'quora.com': 'quora',
    'redd.it': 'reddit',
    'reddit.com': 'reddit',
    'reverbnation.com': 'reverbnation',
    'rumble.com': 'rumble',
    'rutube.ru': 'rutube',
    'shazam.com': 'shazam',
    'shedevrum.ai': 'shedevrum',
    'snackvideo.com': 'snackvideo',
    'snapchat.com': 'snapchat',
    'soundcloud.com': 'soundcloud',
    'spotify.com': 'spotify',
    'steamcommunity.com': 'steam',
    'stocktwits.com': 'stocktwits',
    'store.steampowered.com': 'steam',
    'substack.com': 'substack',
    't.co': 'twitter',
    't.me': 'telegram',
    'telegram.me': 'telegram',
    'telegram.org': 'telegram',
    'threads.com': 'threads',
    'threads.net': 'threads',
    'tiktok.com': 'tiktok',
    'tradingview.com': 'tradingview',
    'trustpilot.com': 'trustpilot',
    'tumblr.com': 'tumblr',
    'twitch.tv': 'twitch',
    'twitter.com': 'twitter',
    'vimeo.com': 'vimeo',
    'vk.com': 'vkontakte',
    'vk.ru': 'vkontakte',
    'vkontakte.ru': 'vkontakte',
    'vumi.io': 'vumi',
    'wa.me': 'whatsapp',
    'warpcast.com': 'farcaster',
    'wechat.com': 'wechat',
    'weibo.cn': 'weibo',
    'weibo.com': 'weibo',
    'weixin.qq.com': 'wechat',
    'whatsapp.com': 'whatsapp',
    'wildberries.ru': 'wildberries',
    'x.com': 'twitter',
    'xhslink.com': 'xiaohongshu',
    'xiaohongshu.com': 'xiaohongshu',
    'yandex.com': 'yandex_maps',
    'yandex.market': 'yandex_market',
    'yandex.ru': 'yandex_maps',
    'youtu.be': 'youtube',
    'youtube.com': 'youtube',
}


def normalize_platform(value):
    """Return the canonical catalog slug for a platform string."""
    raw = str(value or "").strip().lower()
    if not raw:
        return ""
    if raw in PLATFORMS:
        return raw
    alt = raw.replace("-", "_").replace(" ", "_")
    if alt in PLATFORMS:
        return alt
    if raw in PLATFORM_ALIASES:
        return PLATFORM_ALIASES[raw]
    if alt in PLATFORM_ALIASES:
        return PLATFORM_ALIASES[alt]
    return raw


def platform_info(value):
    """Metadata for a platform slug; never raises for unknown values."""
    slug = normalize_platform(value)
    info = PLATFORMS.get(slug)
    if info:
        return {"id": slug, "name": info["name"], "color": info["color"],
                "known": True}
    display = slug.replace("_", " ").title() if slug else "?"
    return {"id": slug, "name": display, "color": "#6366F1", "known": False}


def catalog():
    """Full platform list in a stable, UI-friendly order (popular first)."""
    seen = set()
    items = []
    for slug in POPULAR_PLATFORMS:
        if slug in PLATFORMS:
            items.append({"id": slug, **PLATFORMS[slug], "popular": True})
            seen.add(slug)
    for slug in sorted(PLATFORMS, key=lambda s: PLATFORMS[s]["name"].lower()):
        if slug not in seen:
            items.append({"id": slug, **PLATFORMS[slug], "popular": False})
    return items


def detect_platform_from_url(token):
    """Detect canonical platform slug from a profile URL (None if unknown)."""
    raw = str(token or "").strip()
    if not raw.startswith(("http://", "https://")):
        return None
    try:
        parsed = urlparse(raw)
    except ValueError:
        return None
    host = (parsed.hostname or "").lower()
    path = (parsed.path or "").lower()
    if host.startswith(("www.", "m.", "mobile.")):
        host = host.split(".", 1)[1] if host.count(".") >= 2 else host
    # Google Maps links can live on google.<tld>/maps
    if (host.startswith("google.") and "/maps" in path) or host == "maps.google.com":
        return "google_maps"
    # Yandex Maps links can live on yandex.<tld>/maps
    if host.startswith("yandex.") and "/maps" in path:
        return "yandex_maps"
    # Match exact domain or a subdomain of a known domain.
    best = None
    for domain, platform in DOMAIN_PLATFORMS.items():
        if host == domain or host.endswith("." + domain):
            if best is None or len(domain) > len(best[0]):
                best = (domain, platform)
    return best[1] if best else None

