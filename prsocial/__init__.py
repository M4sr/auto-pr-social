"""auto-pr-social — automation worker for the PR.SOCIAL Worker API (api.pr.social/api/v1).

Modules:
    config     — configuration loading (config.json + env overrides)
    api        — HTTP client with rate limiting, retries and error handling
    executors  — pluggable action executors (auto / manual)
    stats      — session Stats + persistent Store (all-time & per-day earnings)
    notify     — Telegram notifications (goal reached, big settlements)
    accounts   — bulk import & auto-detect platform for social accounts
    register   — automatic PR.SOCIAL account registration (browser/api/manual captcha)
    gui        — modern desktop GUI (local web app + optional Chromium app window)
    tui        — terminal dashboard (rich, legacy alternative)
    worker     — main loops: batch, single-order and website-traffic modes
    cli        — command line interface (python -m prsocial ...)
"""

__version__ = "1.2.0"
