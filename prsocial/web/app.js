/* PR.Social Studio — frontend controller (no external dependencies) */
(function () {
  "use strict";

  const $ = (id) => document.getElementById(id);
  const CATALOG = (window.PRS_PLATFORMS && typeof window.PRS_PLATFORMS === "object") ? window.PRS_PLATFORMS : {};
  const POPULAR = Array.isArray(window.PRS_POPULAR) ? window.PRS_POPULAR : [];

  const VIEW_META = {
    dashboard: ["Dashboard", "Ringkasan worker, earnings & jaringan PR.Social"],
    accounts: ["Akun Sosial", "Tambah, hubungkan & kelola akun untuk tugas"],
    tasks: ["Tugas Saya", "Order yang diambil worker & status pengerjaannya"],
    services: ["Tugas & Layanan", "Layanan API + daftar platform live PR.Social"],
    external: ["Worker Web", "Tugas eksternal non-IG (eksperimental) — read-only, dry-run & manual"],
    wallet: ["Penarikan", "Wallet PR.Social — tarik saldo, alamat payout & riwayat"],
    tools: ["Alat", "PR.Social Tools — Jelajah, Web Worker & aplikasi Android"],
    generate: ["Generate Akun", "Auto-registrasi PR.SOCIAL & kredensial platform sosial"],
    help: ["Bantuan", "Panduan menu, platform & tips penggunaan"],
  };
  const EMAIL_META = {
    alias: ["Email dasar (plus addressing)", "nama@gmail.com", "Plus addressing otomatis: nama+prs001@gmail.com, +prs002, …"],
    real: ["Email asli", "nama@gmail.com", "Dipakai apa adanya tanpa +tag — cocok untuk 1 akun"],
    domain: ["Domain catch-all", "mail.domainmu.com", "Email acak @domain catch-all milikmu"],
    list: ["File daftar email", "emails.txt", "Satu alamat email per baris di file"],
  };
  const EMAIL_MODES = ["alias", "real", "domain", "list"];

  function normalizeEmailMode(mode) {
    const m = String(mode || "alias").trim().toLowerCase();
    if (m === "plus" || m === "plus_addressing" || m === "plus-addressing" || m === "plus addressing") return "alias";
    if (m === "real" || m === "asli" || m === "original" || m === "base" || m === "email_asli" || m === "email asli") return "real";
    return EMAIL_MODES.indexOf(m) >= 0 ? m : "alias";
  }

  function sanitizeEmailTag(tag) {
    const clean = String(tag || "").replace(/[^A-Za-z0-9._-]/g, "").replace(/^[._-]+|[._-]+$/g, "");
    return clean.slice(0, 24) || "prs";
  }

  function emailModePreview(mode, base, tag, count) {
    mode = normalizeEmailMode(mode);
    const src = String(base || "").trim();
    if (!src) return "";
    if (mode === "real") return "Hasil: " + src + " (tanpa tambahan)";
    if (mode === "alias") {
      if (src.indexOf("@") === -1) return "Contoh: " + src + "+prs001@gmail.com";
      const at = src.indexOf("@");
      const local = src.slice(0, at);
      const domain = src.slice(at + 1);
      const safeTag = sanitizeEmailTag(tag);
      const n = Math.max(1, Math.min(50, Number(count) || 1));
      const first = local + "+" + safeTag + "001@" + domain;
      if (n === 1) return "Hasil: " + first;
      const last = local + "+" + safeTag + String(n).padStart(3, "0") + "@" + domain;
      return "Hasil: " + first + " … " + last + " (" + n + " alamat)";
    }
    return "";
  }
  const PLATFORM_ALIASES = {
    x: "twitter", "twitter-x": "twitter", ig: "instagram", insta: "instagram",
    fb: "facebook", yt: "youtube", tg: "telegram", vk: "vkontakte",
    ok: "odnoklassniki", "google-maps": "google_maps", googlemaps: "google_maps",
    "yandex-maps": "yandex_maps", "yandex-market": "yandex_market",
    "binance-square": "binance_square", "other-marketplaces": "other_marketplaces",
    "crypto-listings": "crypto_listings", gmaps: "google_maps",
  };
  const SIGNUP_URLS = {
    instagram: "https://www.instagram.com/accounts/emailsignup/",
    tiktok: "https://www.tiktok.com/signup",
    twitter: "https://x.com/i/flow/signup",
    youtube: "https://accounts.google.com/signup",
    telegram: "https://web.telegram.org/",
    facebook: "https://www.facebook.com/reg/",
    linkedin: "https://www.linkedin.com/signup",
    threads: "https://www.threads.net/login",
    reddit: "https://www.reddit.com/register/",
    snapchat: "https://accounts.snapchat.com/accounts/signup",
    discord: "https://discord.com/register",
    twitch: "https://www.twitch.tv/signup",
    spotify: "https://www.spotify.com/signup",
    github: "https://github.com/signup",
    pinterest: "https://www.pinterest.com/business/create/",
    quora: "https://www.quora.com/",
    whatsapp: "https://web.whatsapp.com/",
    google_maps: "https://www.google.com/maps",
    trustpilot: "https://www.trustpilot.com/signup",
    kick: "https://kick.com/register",
    bluesky: "https://bsky.app/",
    mastodon: "https://mastodon.social/auth/sign_up",
    vkontakte: "https://vk.com/reg",
    odnoklassniki: "https://ok.ru/reg",
    dzen: "https://dzen.ru/",
    rutube: "https://rutube.ru/",
    bilibili: "https://www.bilibili.com/",
    likee: "https://likee.video/",
    soundcloud: "https://soundcloud.com/signup",
    medium: "https://medium.com/m/signin",
    substack: "https://substack.com/signup",
    patreon: "https://www.patreon.com/signup",
    dribbble: "https://dribbble.com/signup/new",
    behance: "https://www.behance.net/",
    tumblr: "https://www.tumblr.com/register",
    producthunt: "https://www.producthunt.com/",
    amazon: "https://www.amazon.com/ap/register",
    ebay: "https://www.ebay.com/",
    etsy: "https://www.etsy.com/join",
    goodreads: "https://www.goodreads.com/user/sign_up",
    letterboxd: "https://letterboxd.com/",
    opensea: "https://opensea.io/",
    megamarket: "https://megamarket.ru/",
    ozon: "https://www.ozon.ru/",
    avito: "https://www.avito.ru/",
    mailru: "https://account.mail.ru/signup",
    douyin: "https://www.douyin.com/",
    kuaishou: "https://www.kuaishou.com/",
    niconico: "https://account.nicovideo.jp/register",
    mixcloud: "https://www.mixcloud.com/join/",
    bandcamp: "https://bandcamp.com/signup",
    plus: "https://plus.google.com/",
  };

  const state = {
    data: null,
    view: "dashboard",
    genTab: "prsocial",
    genMenuCollapsed: false,
    accountsCache: null,
    accountsBusy: false,
    servicesBusy: false,
    platformsBusy: false,
    officialAutoBusy: false,
    dashHub: { platform: "all", action: "all", limit: "0", platformSig: "", actionSig: "" },
    lastLinkResult: null,
    unlinkTarget: null,
    platformOptionsKey: "",
    genFormReady: false,
    emailDrafts: {},
    emailTag: "prs",
    currentEmailMode: "alias",
    pgenFormReady: false,
    pgenEmailDrafts: { alias: "", real: "", domain: "", list: "emails.txt" },
    pgenEmailTag: "prs",
    pgenEmailMode: "alias",
    pgenLoading: false,
    pgen: {
      loaded: false,
      busy: false,
      records: [],
      total: 0,
      output: "",
      by_platform: {},
      counts: {},
      capabilities: {},
      statuses: {},
      run: null,
      wasRunning: false,
      seq: -1,
      revealed: {},
      error: "",
      lastResult: null,
    },
    polling: false,
    pollTimer: null,
    renderSig: "",
    shuttingDown: false,
    serverDown: false,
    feedFilter: "ALL",
    feedQuery: "",
    helpQuery: "",
    helpTopic: "all",
    feedFollow: true,
    feedFloatOffset: { x: 0, y: 0 },
    feedUnseen: 0,
    feedPrevLast: "",
    feedVisibleRaw: [],
    tasksLimit: 30,
    diag: { loading: false, fixing: false, data: null, error: "" },
    external: {
      data: null, busy: false, loaded: false,
      previewBusy: false, preview: null, runBusy: false, gateBusy: false,
      autoBusy: false, sessionBusy: false, watchRunId: "", watchSessionStarted: 0,
      activePlatform: "", autoLoadSig: "", autoLoadAt: 0,
      sessionsExpanded: (function () {
        try { return localStorage.getItem("prs.extSessionsExpanded") === "1"; }
        catch (e) { return false; }
      })(),
      catalogExpanded: (function () {
        try { return localStorage.getItem("prs.extCatalogExpanded") === "1"; }
        catch (e) { return false; }
      })(),
    },
    webSocials: { data: null, busy: false, loaded: false },
    tools: { data: null, busy: false, loaded: false, actionBusy: false, error: "", renderSig: "", tab: "surf", auto: null, autoBusy: false, lastSyncAt: 0 },
    wallet: {
      data: null, busy: false, loaded: false, error: "", renderSig: "",
      actionBusy: false, lastResult: null,
      form: { method: "", amount: "" },
      key: "", keySig: "", methodSig: "",
      pendingAddr: null, addrBusy: false,
      addrEditor: false, addrMethod: "", addrInput: "", addrSource: "card",
    },
    earningsSim: { enabled: false, values: null, updatedAt: 0 },
    prsocialSeen: false,
    prsocialRefreshDone: 0,
  };

  /* ------------------------------ helpers ------------------------------ */

  function esc(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  }
  function money(value) { return "$" + (Number(value) || 0).toFixed(4); }
  function fmtUptime(sec) {
    const total = Math.max(0, Math.floor(Number(sec) || 0));
    const h = String(Math.floor(total / 3600)).padStart(2, "0");
    const m = String(Math.floor((total % 3600) / 60)).padStart(2, "0");
    const s = String(total % 60).padStart(2, "0");
    return h + ":" + m + ":" + s;
  }
  function fmtAgo(sec) {
    const n = Number(sec);
    if (!isFinite(n)) return "—";
    if (n < 60) return Math.round(n) + "s lalu";
    if (n < 3600) return Math.floor(n / 60) + "m lalu";
    return Math.floor(n / 3600) + "j lalu";
  }
  function fmtClock(tsSeconds) {
    if (!tsSeconds) return "—";
    try {
      return new Date(tsSeconds * 1000).toLocaleTimeString("id-ID", { hour12: false });
    } catch (e) { return "—"; }
  }
  function fmtIsoTime(iso) {
    if (!iso) return "—";
    try {
      const d = new Date(iso);
      if (isNaN(d.getTime())) return String(iso);
      return d.toLocaleString("id-ID", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false });
    } catch (e) { return String(iso); }
  }
  function fmtFreeAt(iso) {
    if (!iso) return "—";
    try {
      const d = new Date(iso);
      if (isNaN(d.getTime())) return String(iso);
      return d.toLocaleDateString("id-ID", { day: "2-digit", month: "short" }) + " " +
        d.toLocaleTimeString("id-ID", { hour: "2-digit", minute: "2-digit", hour12: false });
    } catch (e) { return String(iso); }
  }
  function safeHttpUrl(url) {
    const s = String(url || "").trim();
    return /^https?:\/\//i.test(s) ? s : "";
  }
  function icon(id) { return '<svg class="icon"><use href="#' + id + '"/></svg>'; }

  /* ------------------------------ simulasi penghasilan (lokal) ------------------------------ */
  // Hanya overlay tampilan di browser ini; tidak mengirim/mengubah data ke server
  // maupun PR.Social. Aktif selama sesi halaman (reload = kembali ke data asli).
  const SIM_FIELDS = [
    ["today_earned", "simTodayEarned", "float"],
    ["today_tasks", "simTodayTasks", "int"],
    ["balance", "simBalance", "float"],
    ["frozen", "simFrozen", "float"],
    ["withdrawable_now", "simWithdrawable", "float"],
    ["total_earned", "simTotalEarned", "float"],
    ["total_tasks", "simTotalTasks", "int"],
    ["review_sum", "simReviewSum", "float"],
    ["review_tasks", "simReviewTasks", "int"],
  ];

  function earningsSimActive() {
    return !!(state.earningsSim && state.earningsSim.enabled);
  }

  function simCleanValue(kind, raw) {
    let n = Number(raw);
    if (!isFinite(n) || n < 0) n = 0;
    if (kind === "int") return Math.max(0, Math.round(n));
    return Math.round(n * 10000) / 10000;
  }

  function defaultEarningsSimValues() {
    const data = state.data || {};
    const st = data.stats || {};
    const official = data.official || {};
    const offOk = !!(official.available && official.ok);
    const today = offOk ? (official.today || {}) : (st.today || {});
    const session = st.session || {};
    const allTime = st.all_time || {};
    const review = official.under_review || {};
    const val = (v) => { const n = Number(v); return isFinite(n) && n > 0 ? n : 0; };
    return {
      today_earned: val(today.earned),
      today_tasks: Math.max(0, Math.round(val(today.tasks))),
      balance: offOk ? val(official.balance) : val(session.earnings),
      frozen: offOk ? val(official.frozen) : 0,
      withdrawable_now: offOk ? val(official.withdrawable_now) : val(session.earnings),
      total_earned: official.total_earned != null ? val(official.total_earned) : val(allTime.earned),
      total_tasks: Math.max(0, Math.round(val(official.total_tasks))),
      review_sum: offOk ? val(review.sum) : 0,
      review_tasks: offOk ? Math.max(0, Math.round(val(review.tasks))) : 0,
    };
  }

  function simulatedEarningsData(data) {
    if (!data || !earningsSimActive()) return data;
    const v = state.earningsSim.values || (state.earningsSim.values = defaultEarningsSimValues());
    const source = data.official || {};
    const official = Object.assign({}, source);
    official.available = true;
    official.ok = true;
    official.loading = false;
    official.error = "";
    official.stale = false;
    official.balance = simCleanValue("float", v.balance);
    official.frozen = simCleanValue("float", v.frozen);
    official.withdrawable_now = simCleanValue("float", v.withdrawable_now);
    official.total_earned = simCleanValue("float", v.total_earned);
    official.total_tasks = simCleanValue("int", v.total_tasks);
    official.today = Object.assign({}, source.today || {}, {
      earned: simCleanValue("float", v.today_earned),
      tasks: simCleanValue("int", v.today_tasks),
    });
    const reviewSum = simCleanValue("float", v.review_sum);
    const reviewTasks = simCleanValue("int", v.review_tasks);
    official.under_review = (reviewSum > 0 || reviewTasks > 0)
      ? Object.assign({}, source.under_review || {}, { sum: reviewSum, tasks: reviewTasks })
      : null;
    if (!official.source) official.source = "scrape-prsocial";
    if (!official.source_label) official.source_label = "Scrape Worker PR.Social";
    official.fetched_at = state.earningsSim.updatedAt || source.fetched_at || (Date.now() / 1000);
    return Object.assign({}, data, { official: official });
  }

  function updateEarningsSimPreview() {
    const v = (state.earningsSim && state.earningsSim.values) || {};
    [["simPreviewToday", v.today_earned], ["simPreviewBalance", v.balance], ["simPreviewTotal", v.total_earned]]
      .forEach(([id, val]) => { const el = $(id); if (el) el.textContent = money(val); });
    const box = $("earningsSimPreview");
    if (box) box.classList.toggle("is-on", earningsSimActive());
  }

  function syncEarningsSimForm(forceValues) {
    if (!state.earningsSim.values) state.earningsSim.values = defaultEarningsSimValues();
    const active = earningsSimActive();
    const master = $("earningsSimEnabled");
    if (master) master.checked = active;
    SIM_FIELDS.forEach(([key, id, kind]) => {
      const el = $(id);
      if (!el) return;
      el.disabled = !active;
      if (forceValues !== false) el.value = String(simCleanValue(kind, state.earningsSim.values[key]));
    });
    updateEarningsSimPreview();
    const btn = $("earningsSimBtn");
    if (btn) {
      btn.classList.toggle("is-active", active);
      const label = active
        ? "Pengaturan penghasilan aktif — klik untuk atur"
        : "Pengaturan data penghasilan";
      btn.title = label;
      btn.setAttribute("aria-label", label);
    }
  }

  function openEarningsSimModal() {
    if (!earningsSimActive()) state.earningsSim.values = defaultEarningsSimValues();
    syncEarningsSimForm(true);
    openModal("modalEarningsSim");
  }

  /* ------------------------------ page loading indicator ------------------------------ */

  let pageLoadSeq = 0;
  const pageLoads = new Map();

  function syncTopbarHeight() {
    const tb = document.querySelector(".topbar");
    if (!tb) return;
    const h = Math.round(tb.getBoundingClientRect().height || tb.offsetHeight || 0);
    if (h > 0) document.documentElement.style.setProperty("--topbar-h", h + "px");
  }

  function renderPageLoading() {
    const el = $("pageLoading");
    if (!el) return;
    const active = pageLoads.size > 0;
    el.classList.toggle("active", active);
    el.setAttribute("aria-hidden", active ? "false" : "true");
    if (!active) return;
    let label = "Memuat…";
    pageLoads.forEach((entry) => {
      if (entry && entry.label) label = entry.label;
    });
    const txt = $("pageLoadingText");
    if (txt) txt.textContent = label;
    syncTopbarHeight();
  }

  function beginPageLoading(label) {
    const token = ++pageLoadSeq;
    pageLoads.set(token, { label: String(label || "Memuat…"), started: Date.now() });
    renderPageLoading();
    return token;
  }

  function endPageLoading(token, minMs) {
    const entry = pageLoads.get(token);
    const min = minMs == null ? 500 : Number(minMs);
    const wait = entry ? Math.max(0, min - (Date.now() - entry.started)) : 0;
    const finish = () => {
      pageLoads.delete(token);
      renderPageLoading();
    };
    if (wait > 0) {
      return new Promise((resolve) => window.setTimeout(() => { finish(); resolve(); }, wait));
    }
    finish();
    return Promise.resolve();
  }
  function shorten(text, max) {
    const s = String(text == null ? "" : text);
    const n = max || 160;
    return s.length > n ? s.slice(0, n - 1) + "…" : s;
  }
  function safeColor(color) {
    const c = String(color || "").trim();
    return /^#[0-9a-fA-F]{3,8}$/.test(c) ? c : "#6366f1";
  }

  /* ------------------------------ lite mode ------------------------------ */
  function isLiteOn() {
    return document.documentElement.classList.contains("lite");
  }
  function syncLiteToggle() {
    const btn = $("liteToggle");
    if (!btn) return;
    const on = isLiteOn();
    btn.setAttribute("aria-pressed", on ? "true" : "false");
    btn.title = on
      ? "Mode ringan aktif — klik untuk mematikan efek berat"
      : "Mode penuh aktif — klik untuk mengaktifkan mode ringan";
    const label = btn.querySelector("span");
    if (label) label.textContent = on ? "Mode ringan" : "Mode penuh";
  }
  function setLite(on) {
    document.documentElement.classList.toggle("lite", !!on);
    try { localStorage.setItem("prs.lite", on ? "1" : "0"); } catch (e) { /* noop */ }
    syncLiteToggle();
  }

  async function api(path, options) {
    const opts = Object.assign({ headers: { "Content-Type": "application/json" } }, options || {});
    const res = await fetch(path, opts);
    let data = null;
    try { data = await res.json(); } catch (e) { data = null; }
    if (!res.ok || (data && data.error && data.ok === false)) {
      const msg = (data && data.error) ? data.error : ("HTTP " + res.status);
      const err = new Error(msg);
      if (data && data.code) err.code = data.code;
      if (data && data.details) err.details = data.details;
      if (data && data.wait) err.wait = data.wait;
      throw err;
    }
    if (!data) throw new Error("Respon server tidak valid");
    return data;
  }

  function toast(message, type) {
    type = type || "info";
    const stack = $("toastStack");
    if (!stack) return;
    const el = document.createElement("div");
    el.className = "toast " + type;
    const ic = type === "success" ? "i-check" : type === "error" ? "i-alert" : "i-zap";
    el.innerHTML = icon(ic) + "<div>" + esc(message) + "</div>";
    stack.appendChild(el);
    while (stack.children.length > 4) stack.removeChild(stack.firstChild);
    window.setTimeout(() => {
      el.style.opacity = "0";
      el.style.transform = "translateX(10px)";
      el.style.transition = "opacity .2s, transform .2s";
      window.setTimeout(() => { if (el.parentNode) el.parentNode.removeChild(el); }, 220);
    }, 4600);
  }

  /* ------------------------------ platform catalog ------------------------------ */

  function normalizePlatform(raw) {
    let s = String(raw == null ? "" : raw).trim().toLowerCase();
    if (!s) return "";
    if (PLATFORM_ALIASES[s]) s = PLATFORM_ALIASES[s];
    if (CATALOG[s]) return s;
    const hyphen = s.replace(/_/g, "-");
    if (PLATFORM_ALIASES[hyphen]) return PLATFORM_ALIASES[hyphen];
    if (CATALOG[hyphen]) return hyphen;
    const under = s.replace(/-/g, "_").replace(/\s+/g, "_");
    if (PLATFORM_ALIASES[under]) return PLATFORM_ALIASES[under];
    if (CATALOG[under]) return under;
    return s;
  }

  function prettyPlatform(raw) {
    return String(raw || "?").replace(/[_-]+/g, " ").replace(/\b\w/g, (m) => m.toUpperCase());
  }

  function platformInfo(slug) {
    const id = normalizePlatform(slug);
    const entry = CATALOG[id];
    if (entry) {
      return {
        id: id,
        name: entry.name || prettyPlatform(id),
        color: safeColor(entry.color),
        svg: entry.svg || "",
        known: true,
      };
    }
    return { id: id, name: prettyPlatform(id), color: "#6366f1", svg: "", known: false };
  }

  function platIcon(slug, size, withTitle) {
    const info = platformInfo(slug);
    const cls = "plat-icon" + (size ? " " + size : "");
    const inner = info.svg
      ? info.svg
      : '<span class="fallback-letter">' + esc((info.name || "?").trim().charAt(0).toUpperCase()) + "</span>";
    return '<span class="' + cls + '" style="--brand:' + esc(info.color) + '"' +
      (withTitle ? ' title="' + esc(info.name) + '"' : "") + ' aria-hidden="true">' + inner + "</span>";
  }

  function platformCell(slug) {
    const info = platformInfo(slug);
    return '<span class="account-platform">' + platIcon(info.id, "sm") +
      '<span class="plat-cell-copy"><strong>' + esc(info.name) + "</strong><small>" + esc(info.id) + "</small></span></span>";
  }

  function catalogCount() { return Object.keys(CATALOG).length; }

  function catalogSlugs() {
    return Object.keys(CATALOG).sort((a, b) => platformInfo(a).name.localeCompare(platformInfo(b).name));
  }

  function platformMeta() {
    const m = (state.data && state.data.platforms) || {};
    const live = Array.isArray(m.live) ? m.live : [];
    return {
      catalog_count: Number(m.catalog_count) || catalogCount(),
      live: live,
      live_count: Number(m.live_count != null ? m.live_count : live.length) || 0,
      fetched_at: Number(m.fetched_at) || 0,
      source: m.source || "catalog",
      error: m.error || null,
      loading: !!m.loading,
    };
  }

  function liveCountsMap() {
    const map = {};
    platformMeta().live.forEach((n) => {
      const id = normalizePlatform(n.id || n.platform);
      if (!id) return;
      map[id] = Math.max(Number(map[id]) || 0, Number(n.count) || 0);
    });
    return map;
  }

  function signupUrl(slug) {
    const id = normalizePlatform(slug);
    if (SIGNUP_URLS[id]) return SIGNUP_URLS[id];
    return "https://www.google.com/search?q=" + encodeURIComponent(platformInfo(id).name + " daftar akun resmi");
  }

  /* ------------------------------ navigation ------------------------------ */

  function activeViewName() {
    if (!VIEW_META[state.view]) state.view = "dashboard";
    return state.view;
  }

  function setGenMenuCollapsed(collapsed) {
    state.genMenuCollapsed = !!collapsed;
    const group = $("navGenerateGroup");
    if (group) group.classList.toggle("collapsed", state.genMenuCollapsed);
    const toggle = $("navGenerateToggle");
    if (toggle) {
      const label = state.genMenuCollapsed
        ? "Buka submenu Generate Akun"
        : "Tutup submenu Generate Akun";
      toggle.setAttribute("aria-expanded", state.genMenuCollapsed ? "false" : "true");
      toggle.setAttribute("aria-label", label);
      toggle.title = label;
    }
  }

  function setGenTab(tab) {
    if (tab !== "platform") tab = "prsocial";
    state.genTab = tab;
    const p1 = $("genPanelPrsocial");
    const p2 = $("genPanelPlatform");
    if (p1) p1.classList.toggle("active", tab === "prsocial");
    if (p2) p2.classList.toggle("active", tab === "platform");
    document.querySelectorAll(".gen-tab[data-gentab]").forEach((btn) => {
      const on = btn.dataset.gentab === tab;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-selected", on ? "true" : "false");
    });
    document.querySelectorAll(".nav-subitem[data-gentab]").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.gentab === tab);
    });
  }

  const MOBILE_NAV_BREAKPOINT = 920;

  function setMobileNavOpen(open) {
    const isMobile = window.innerWidth <= MOBILE_NAV_BREAKPOINT;
    const next = !!(open && isMobile);
    document.body.classList.toggle("nav-open", next);
    const btn = $("mobileSidebarBtn");
    const scrim = $("sidebarScrim");
    if (btn) {
      btn.setAttribute("aria-expanded", next ? "true" : "false");
      btn.setAttribute("aria-label", next ? "Tutup menu navigasi" : "Buka menu navigasi");
      btn.title = next ? "Tutup menu navigasi" : "Menu navigasi";
    }
    if (scrim) scrim.setAttribute("aria-hidden", next ? "false" : "true");
  }

  function toggleMobileNav() {
    setMobileNavOpen(!document.body.classList.contains("nav-open"));
  }

  function goGenTab(tab) {
    state.genTab = tab === "platform" ? "platform" : "prsocial";
    if (state.view !== "generate") {
      setView("generate");
    } else {
      setGenTab(state.genTab);
      if (state.data) renderActive();
    }
    if (state.genTab === "platform") loadPlatformGenHistory({ silent: true });
  }

  function setView(view) {
    if (!VIEW_META[view]) return;
    state.view = view;
    setMobileNavOpen(false);
    closeAllPickers();
    document.querySelectorAll(".nav-item").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.view === view);
    });
    document.querySelectorAll(".view").forEach((sec) => {
      sec.classList.toggle("active", sec.id === "view-" + view);
    });
    const meta = VIEW_META[view];
    const titleEl = $("pageTitle");
    const subEl = $("pageSubtitle");
    const crumbEl = $("topBreadcrumb");
    if (titleEl) titleEl.textContent = meta[0];
    if (subEl) subEl.textContent = meta[1];
    if (crumbEl) crumbEl.textContent = meta[0];
    if (view === "generate") {
      setGenMenuCollapsed(false);
      setGenTab(state.genTab);
    }
    try { window.scrollTo({ top: 0, behavior: "smooth" }); } catch (e) { /* noop */ }
    if (view === "accounts") {
      loadAccounts(false);
      if (!state.webSocials.loaded && !state.webSocials.busy) loadWebSocials(false);
      if (state.data) renderActive();
      return;
    }
    if (view === "generate") {
      loadGenerateHistory();
      loadPlatformGenHistory();
    }
    if (view === "external" && !state.external.loaded) {
      loadExternalSnapshot(false);
    }
    if (view === "tools" && !state.tools.loaded && !state.tools.busy) {
      loadToolsSnapshot(false);
    }
    if (view === "wallet" && !state.wallet.loaded && !state.wallet.busy) {
      loadWalletSnapshot(false);
    }
    if (state.data) renderActive();
  }

  function renderActive() {
    if (!state.data) return;
    const data = state.data;
    const view = activeViewName();
    if (view === "generate") renderGenerate(data);
    renderChrome(data);
    if (view === "dashboard") renderDashboard(data);
    else if (view === "accounts") renderAccounts(data);
    else if (view === "tasks") renderTasks(data);
    else if (view === "services") renderServices(data);
    else if (view === "external") renderExternal(data);
    else if (view === "tools") renderTools(data);
    else if (view === "wallet") renderWallet(data);
    else if (view === "help") renderHelp(data);
    refreshPickersFromState(false);
    syncPlatformButtons();
  }

  /* ------------------------------ chrome ------------------------------ */

  function setStatus(el, cls) {
    if (!el) return;
    el.classList.remove("running", "paused", "offline");
    if (cls) el.classList.add(cls);
  }

  function syncPlatformButtons() {
    const busy = !!state.platformsBusy;
    ["topRefreshPlatformsBtn", "svcNetRefresh", "sideSyncPlatforms"].forEach((id) => {
      const btn = $(id);
      if (!btn) return;
      btn.disabled = busy;
      btn.classList.toggle("is-syncing", busy);
      btn.setAttribute("aria-busy", busy ? "true" : "false");
    });
  }

  function renderSessionAlerts(data) {
    const issues = Array.isArray(data && data.session_issues) ? data.session_issues : [];
    const has = issues.length > 0;
    const text = issues.map((it) =>
      "@" + (it.username || "?") + " — " + (it.reason || "sesi ditolak")).join(" · ");
    const buttons = issues.map((it) => {
      const u = String(it.username || "");
      return '<button class="btn btn-primary btn-sm js-refresh-session" type="button" data-username="' +
        esc(u) + '">' + icon("i-refresh") + " Perbarui @" + esc(u) + "</button>" +
        '<button class="btn btn-soft btn-sm js-import-session" type="button" data-username="' +
        esc(u) + '">' + icon("i-download") + " Import @" + esc(u) + "</button>";
    }).join("");
    [
      ["sessionAlert", "sessionAlertText", "sessionAlertActions"],
      ["accountsSessionAlert", "accountsSessionText", "accountsSessionActions"],
    ].forEach(([boxId, textId, actionsId]) => {
      const box = $(boxId);
      if (!box) return;
      box.classList.toggle("hidden", !has);
      const textEl = $(textId);
      if (textEl) {
        textEl.textContent = has
          ? text + " — akun dijeda otomatis oleh worker; impor ulang cookie agar aktif kembali."
          : "";
      }
      const actionsEl = $(actionsId);
      if (actionsEl) actionsEl.innerHTML = has ? buttons : "";
    });
  }

  /* ---------------------- notifikasi sesi Instagram & badge diagnosa ---------------------- */

  const SESSION_ALERT_SEEN_KEY = "prs_session_alert_seen_v1";

  function readSeenSessionAlerts() {
    try {
      const raw = window.localStorage.getItem(SESSION_ALERT_SEEN_KEY);
      const arr = raw ? JSON.parse(raw) : [];
      return Array.isArray(arr) ? arr.map(String) : [];
    } catch (e) {
      return [];
    }
  }

  function writeSeenSessionAlerts(keys) {
    try {
      window.localStorage.setItem(SESSION_ALERT_SEEN_KEY, JSON.stringify(keys.slice(-40)));
    } catch (e) { /* noop */ }
  }

  function sessionAlertKey(item) {
    const it = item || {};
    return [
      String(it.username || "").toLowerCase(),
      String(it.at || it.session_mtime || ""),
      String(it.reason || ""),
    ].join("|");
  }

  function issueLooksHeld(reason) {
    const t = String(reason || "").toLowerCase();
    return t.indexOf("ditahan") !== -1 || t.indexOf("verifikasi") !== -1 || t.indexOf("confirm") !== -1;
  }

  function renderSessionAlertPopup(issues) {
    const list = $("sessionAlertList");
    const titleEl = $("sessionAlertTitle");
    const descEl = $("sessionAlertDesc");
    const anyHeld = issues.some((it) => issueLooksHeld(it && it.reason));
    if (titleEl) titleEl.textContent = anyHeld ? "Sesi Instagram ditahan" : "Sesi Instagram ditolak";
    if (descEl) {
      descEl.textContent = issues.length === 1
        ? "Worker menjeda akun secara otomatis sampai cookie diperbarui."
        : issues.length + " akun dijeda otomatis oleh worker sampai cookie diperbarui.";
    }
    if (list) {
      list.innerHTML = issues.map((it) => {
        const user = String((it && it.username) || "?").replace(/^@+/, "");
        const held = issueLooksHeld(it && it.reason);
        const reason = String((it && it.reason) || "sesi Instagram ditolak");
        const platform = String((it && it.platform) || "instagram");
        return '<div class="session-alert-item' + (held ? " tone-danger" : "") + '">' +
          '<div class="session-alert-user">' + icon("i-alert") +
          "<span>@" + esc(user) + "</span><small>" + esc(platform) + "</small></div>" +
          "<p>" + esc(reason) + "</p>" +
          '<div class="session-alert-item-actions">' +
          '<button class="btn btn-primary btn-sm" type="button" data-session-refresh="' + esc(user) + '">' +
          icon("i-refresh") + "<span>Perbarui Cookie</span></button>" +
          '<button class="btn btn-soft btn-sm" type="button" data-session-import="' + esc(user) + '">' +
          icon("i-download") + "<span>Import Cookie</span></button>" +
          "</div></div>";
      }).join("");
    }
  }

  function openSessionAlertPopup(issues) {
    renderSessionAlertPopup(issues);
    openModal("modalSessionAlert");
    window.setTimeout(() => {
      try {
        const focusEl = document.querySelector("#sessionAlertList [data-session-refresh]") ||
          $("sessionAlertOpenAccounts");
        if (focusEl) focusEl.focus();
      } catch (e) { /* noop */ }
    }, 80);
  }

  function notifySessionIssues(data) {
    const issues = Array.isArray(data && data.session_issues) ? data.session_issues : [];
    const activeSet = new Set(issues.map(sessionAlertKey));
    const stored = readSeenSessionAlerts();
    const kept = stored.filter((k) => activeSet.has(k));
    if (kept.length !== stored.length) writeSeenSessionAlerts(kept);
    const pop = $("modalSessionAlert");
    if (!issues.length) {
      if (pop && pop.classList.contains("open")) closeModal("modalSessionAlert");
      return;
    }
    const fresh = issues.filter((it) => kept.indexOf(sessionAlertKey(it)) === -1);
    if (!fresh.length) {
      if (pop && pop.classList.contains("open")) renderSessionAlertPopup(issues);
      return;
    }
    const nextSeen = kept.slice();
    fresh.forEach((it) => nextSeen.push(sessionAlertKey(it)));
    writeSeenSessionAlerts(nextSeen);
    openSessionAlertPopup(issues);
    const names = fresh.map((it) => "@" + String((it && it.username) || "?").replace(/^@+/, "")).join(", ");
    const held = fresh.some((it) => issueLooksHeld(it && it.reason));
    toast("Sesi Instagram " + names + (held
      ? " ditahan — verifikasi lalu Perbarui Cookie"
      : " ditolak — Perbarui Cookie di Akun Sosial"), "error");
  }

  function updateDiagnoseWarning(data) {
    const btn = $("topDiagnoseBtn");
    if (!btn) return;
    const health = (data && data.health) || null;
    const issues = Array.isArray(data && data.session_issues) ? data.session_issues : [];
    const accs = (data && data.accounts && Array.isArray(data.accounts.accounts)) ? data.accounts.accounts : [];
    const failedAcc = accs.filter((a) => String((a && a.check_status) || "").toLowerCase() === "failed");
    const healthBad = !!(health && (health.overall === "bad" || Number(health.bad) > 0));
    const healthWarn = !!(health && (health.overall === "warn" || Number(health.warn) > 0 || healthBad));
    const isBad = issues.length > 0 || healthBad;
    const hasWarn = healthWarn || issues.length > 0 || failedAcc.length > 0;
    btn.classList.toggle("has-warning", hasWarn && !isBad);
    btn.classList.toggle("has-danger", hasWarn && isBad);
    const score = health && health.score != null ? " · skor " + health.score : "";
    const warnCount = health
      ? (Number(health.bad) || 0) + (Number(health.warn) || 0)
      : issues.length + failedAcc.length;
    let title = "Diagnosa — analisa kesehatan sistem, worker & akun";
    if (hasWarn) {
      title = issues.length
        ? "Diagnosa — " + issues.length + " sesi Instagram perlu diperbaiki" + score
        : "Diagnosa — " + Math.max(warnCount, 1) + " peringatan" + score + " (klik untuk detail)";
    }
    btn.title = title;
    btn.setAttribute("aria-label", title);
  }

  function renderChrome(data) {
    data = simulatedEarningsData(data);
    const w = data.worker || {};
    const cfg = data.config || {};
    const paused = !!w.paused;
    const alive = !!w.alive;
    const cls = !alive ? "offline" : (paused ? "paused" : "running");
    const label = !alive ? "Worker berhenti" : (paused ? "Paused" : "Running");
    setStatus($("topStatusDot"), cls);
    setStatus($("sideStatusDot"), cls);
    setStatus($("dashStatusDot"), cls);
    const pill = $("statusPill");
    if (pill) {
      pill.classList.remove("running", "paused", "offline", "server-down");
      pill.classList.add(cls === "offline" ? "offline" : cls);
    }
    $("topStatusText").textContent = label;
    $("sideStatusText").textContent = label;
    $("dashStatusText").textContent = label;
    $("sideMode").textContent = "mode " + (w.mode || "all");
    $("dashModeChip").textContent = "mode " + (w.mode || "all");
    $("sideUptime").textContent = fmtUptime(w.uptime);
    $("sideVersion").textContent = "auto-pr-social v" + (data.version || "");
    const today = (data.stats && data.stats.today) || {};
    const session = (data.stats && data.stats.session) || {};
    const official = data.official || {};
    const offOk = !!(official.available && official.ok);
    const sideTodayVal = offOk ? (Number((official.today || {}).earned) || 0) : today.earned;
    $("sideToday").textContent = money(sideTodayVal);
    $("sideToday").title = offOk
      ? "Penghasilan resmi hari ini hasil scrape PR.Social"
      : "Cair langsung lokal hari ini (settlement instan API) — scrape PR.Social belum tersedia";
    $("sideToken").textContent = cfg.token_present ? (cfg.api_token_masked || "••••") : "—";
    const controlSub = $("dashControlSub");
    if (controlSub) {
      const subText =
        "Uptime " + fmtUptime(w.uptime) + " · " + (session.orders_settled || 0) +
        " cair langsung · " + (session.orders_on_check || 0) + " on_check · " +
        (cfg.token_present ? "token " + cfg.api_token_masked : "token belum diatur");
      controlSub.textContent = subText;
      controlSub.title = subText;
    }

    const pauseLabel = paused ? "Resume" : "Pause";
    const playIcon = paused ? "#i-play" : "#i-pause";
    [["sidePauseBtn", paused ? "Resume worker" : "Pause worker"], ["dashPauseBtn", pauseLabel],
     ["hubPauseBtn", pauseLabel]].forEach(([id, text]) => {
      const btn = $(id);
      if (!btn) return;
      const use = btn.querySelector("use");
      if (use) use.setAttribute("href", playIcon);
      const span = btn.querySelector("span");
      if (span) span.textContent = text;
    });
    const hubPause = $("hubPauseBtn");
    if (hubPause) {
      hubPause.title = paused ? "Lanjutkan worker" : "Pause worker";
      hubPause.setAttribute("aria-label", paused ? "Lanjutkan worker" : "Pause worker");
      hubPause.classList.toggle("is-paused", alive && paused);
    }
    const topBtn = $("topPauseBtn");
    if (topBtn) {
      const use = topBtn.querySelector("use");
      if (use) use.setAttribute("href", playIcon);
      topBtn.title = paused ? "Resume worker" : "Pause worker";
      topBtn.setAttribute("aria-label", paused ? "Resume worker" : "Pause worker");
      topBtn.classList.toggle("is-paused", alive && paused);
      topBtn.classList.toggle("is-running", alive && !paused);
    }

    if (document.activeElement !== $("strategySelect")) {
      $("strategySelect").value = w.strategy || "round_robin";
    }
    const tokenAlert = $("tokenAlert");
    if (tokenAlert) tokenAlert.classList.toggle("hidden", !!cfg.token_present);
    renderSessionAlerts(data);
    updateDiagnoseWarning(data);
    renderCookieRefreshStatus(data.ig_refresh);
    renderPrsocialSession(data);

    const accounts = (state.accountsBusy && state.accountsCache)
      ? state.accountsCache
      : (state.accountsCache || data.accounts || { accounts: [] });
    const accountList = accounts.accounts || [];
    const activeCount = accountList.filter((a) => (a.status || "active") === "active").length;
    $("svcStatAccounts").textContent = activeCount + " akun";

    // sidebar badges + live metrics
    const taskList = Array.isArray(data.tasks) ? data.tasks : [];
    const onCheckCount = taskList.filter((t) => String(t.status || "") === "on_check").length;
    const svcList = Array.isArray(data.services) ? data.services : [];
    const openSvcCount = svcList.filter((sv) => (Number(sv.available) || 0) > 0).length;
    const setSideBadge = (id, value, title) => {
      const el = $(id);
      if (!el) return;
      el.textContent = value > 99 ? "99+" : String(value);
      el.classList.toggle("empty", !value);
      el.title = title;
    };
    setSideBadge("navBadgeAccounts", activeCount,
      activeCount + " akun aktif dari " + accountList.length + " terhubung");
    setSideBadge("navBadgeTasks", onCheckCount,
      onCheckCount + " tugas on check · " + taskList.length + " total");
    setSideBadge("navBadgeServices", openSvcCount,
      openSvcCount + " layanan punya order · " + svcList.length + " layanan API");
    const extMeta = data.external || {};
    const extTotal = Number((extMeta.counts || {}).total) || 0;
    setSideBadge("navBadgeExternal", extTotal,
      extTotal + " tugas web ditemukan (eksperimental, Worker Web)");
    const sideCheck = $("sideCheck");
    if (sideCheck) {
      const hasReview = offOk && official.under_review && official.under_review.tasks != null;
      const reviewTasks = hasReview ? (Number(official.under_review.tasks) || 0) : onCheckCount;
      sideCheck.textContent = String(reviewTasks);
      sideCheck.title = hasReview
        ? "Tugas berstatus on_check resmi PR.Social (belum masuk saldo)"
        : "Tugas lokal berstatus on_check (estimasi, belum tentu semua diterima)";
    }
    const sideAccounts = $("sideAccounts");
    if (sideAccounts) sideAccounts.textContent = String(activeCount);
    const navLive = document.querySelector(".nav-badge-live");
    if (navLive) {
      navLive.classList.toggle("paused", alive && paused);
      navLive.classList.toggle("offline", !alive);
    }
  }

  /* ------------------------------ dashboard ------------------------------ */

  function platformMetaText(meta, forServices) {
    const total = meta.catalog_count || catalogCount();
    if (state.platformsBusy || meta.loading) {
      return "Menyinkronkan daftar jaringan live dari sesi PR.Social…";
    }
    if (meta.live_count) {
      return meta.live_count + " jaringan live dari cabinet PR.Social · " + total +
        " platform di katalog · sinkron " + fmtClock(meta.fetched_at);
    }
    if (meta.error) {
      return total + " platform di katalog · live belum tersambung: " + shorten(meta.error, 150);
    }
    return total + " platform di katalog PR.Social · " +
      (forServices ? "sinkronkan untuk melihat jaringan live." : "sinkronkan sesi live lewat tombol Sync.");
  }

  function renderNetworksRail(railEl, meta) {
    if (!railEl) return;
    const live = meta.live || [];
    if (!live.length) {
      if (state.platformsBusy || meta.loading) {
        railEl.innerHTML = '<div class="net-loading"><span class="spinner"></span>Menyinkronkan jaringan PR.Social…</div>';
        return;
      }
      const msg = meta.error
        ? "Live belum tersambung: " + shorten(meta.error, 170)
        : "Belum ada jaringan live. Sinkronkan sesi PR.Social dengan tombol Sync.";
      railEl.innerHTML = '<div class="net-empty">' + icon("i-layers") + "<span>" + esc(msg) + "</span></div>";
      return;
    }
    railEl.innerHTML = live.map((n) => {
      const slug = normalizePlatform(n.id || n.platform || "");
      const info = platformInfo(slug);
      const name = n.name || info.name;
      const color = safeColor(n.color || info.color);
      const count = Number(n.count) || 0;
      const linkedTxt = n.linked ? " · terhubung" : "";
      return '<button type="button" class="net-card" data-platform="' + esc(slug) + '" style="--brand:' +
        esc(color) + '" title="Hubungkan akun ' + esc(name) + '">' + platIcon(slug) +
        '<span class="net-card-body"><span class="net-card-name">' + esc(name) +
        '</span><span class="net-card-count"><b>' + count + "</b> order" + esc(linkedTxt) +
        "</span></span></button>";
    }).join("");
  }

  function renderPlatformsChrome(meta) {
    const metaEl = $("svcNetMeta");
    const countEl = $("svcNetCount");
    const hintEl = $("svcNetHint");
    if (metaEl) metaEl.textContent = platformMetaText(meta, true);
    if (countEl) countEl.textContent = meta.live_count ? (meta.live_count + " live") : ((meta.catalog_count || catalogCount()) + " katalog");
    if (hintEl) hintEl.textContent = meta.live_count
      ? "Klik kartu jaringan untuk menghubungkan akun; katalog lengkap tersedia di pemilih platform."
      : "Katalog lengkap tersedia di pemilih platform saat menghubungkan akun.";
    renderNetworksRail($("svcNetRail"), meta);
  }

  /* ------------------------------ live activity ------------------------------ */

  const FEED_KIND_ICONS = {
    info: "i-activity", success: "i-check", warn: "i-alert", error: "i-x", debug: "i-terminal",
  };
  const FEED_LEVEL_TITLES = {
    INFO: "Informasi", WARNING: "Peringatan", ERROR: "Kesalahan",
    CRITICAL: "Kesalahan kritis", DEBUG: "Debug",
  };

  function feedLevelGroup(level) {
    const lv = String(level || "INFO").toUpperCase();
    if (lv === "WARNING") return "WARNING";
    if (lv === "ERROR" || lv === "CRITICAL") return "ERROR";
    return "INFO";
  }

  function feedKind(level, msg) {
    const lv = String(level || "INFO").toUpperCase();
    if (lv === "ERROR" || lv === "CRITICAL") return "error";
    if (lv === "WARNING") return "warn";
    if (lv === "DEBUG") return "debug";
    const text = String(msg || "");
    if (/\b(berhasil|sukses|diperbarui|aktif kembali|dimuat|settled|tertaut|terverifikasi)\b/i.test(text)) return "success";
    if (/\b(gagal|tidak ditemukan|dijeda|dilepas|dilewati|kedaluwarsa|ditolak)\b/i.test(text)) return "warn";
    return "info";
  }

  function parseFeedScope(msg) {
    const text = String(msg || "");
    if (/^\[instagram\]\s*/i.test(text)) {
      return { scope: "instagram", cls: "scope-instagram", msg: text.replace(/^\[instagram\]\s*/i, "") };
    }
    const mode = text.match(/^(single|batch|traffic):\s*([\s\S]*)$/i);
    if (mode) {
      const name = mode[1].toLowerCase();
      return { scope: name, cls: "scope-" + name, msg: mode[2] };
    }
    if (/^login ulang\b/i.test(text)) return { scope: "sesi", cls: "scope-session", msg: text };
    if (/^mode\s+'/i.test(text)) return { scope: "mode", cls: "scope-mode", msg: text };
    if (/^platform PR\.Social\b/i.test(text)) return { scope: "platform", cls: "scope-platform", msg: text };
    if (/^worker\b/i.test(text)) return { scope: "worker", cls: "scope-worker", msg: text };
    if (/^executor=/i.test(text)) return { scope: "config", cls: "scope-config", msg: text };
    if (/^konfirmasi\b/i.test(text)) return { scope: "konfirmasi", cls: "scope-confirm", msg: text };
    if (/^akun\b/i.test(text)) return { scope: "akun", cls: "scope-account", msg: text };
    return { scope: "", cls: "", msg: text };
  }

  function formatFeedMessage(msg) {
    const text = String(msg || "");
    const re = /(https?:\/\/[^\s]+)|(@[A-Za-z0-9._]{2,})|(\b\d{5,}\b)|(\[[a-z0-9_]{2,}\])/gi;
    let out = "";
    let last = 0;
    let m;
    while ((m = re.exec(text))) {
      if (m.index > last) out += esc(text.slice(last, m.index));
      if (m[1]) {
        let url = m[1];
        let trail = "";
        const tm = url.match(/[).,;!?]+$/);
        if (tm) {
          trail = tm[0];
          url = url.slice(0, -trail.length);
        }
        const href = safeHttpUrl(url);
        if (href) {
          const label = shorten(url.replace(/^https?:\/\/(www\.)?/i, ""), 46);
          out += '<a class="feed-link" href="' + esc(href) + '" target="_blank" rel="noopener noreferrer" title="' +
            esc(url) + '">' + icon("i-external") + esc(label) + "</a>";
        } else {
          out += esc(m[1]);
        }
        if (trail) out += esc(trail);
      } else if (m[2]) {
        out += '<span class="feed-mention">' + esc(m[2]) + "</span>";
      } else if (m[3]) {
        out += '<span class="feed-num">' + esc(m[3]) + "</span>";
      } else if (m[4]) {
        out += '<span class="feed-reason">' + esc(m[4]) + "</span>";
      }
      last = re.lastIndex;
    }
    if (last < text.length) out += esc(text.slice(last));
    return out;
  }

  function parseFeedLine(raw) {
    const text = String(raw == null ? "" : raw);
    const m = text.match(/^(\d\d:\d\d:\d\d)\s+(\w+)\s+([\s\S]*)$/);
    let time = "";
    let level = "INFO";
    let msg = text;
    if (m) {
      time = m[1];
      level = m[2].toUpperCase();
      msg = m[3];
    }
    const sc = parseFeedScope(msg);
    return {
      raw: text,
      time: time,
      level: level,
      group: feedLevelGroup(level),
      kind: feedKind(level, sc.msg),
      scope: sc.scope,
      scopeCls: sc.cls,
      msg: sc.msg,
      html: formatFeedMessage(sc.msg),
    };
  }

  function syncFeedToolbar() {
    document.querySelectorAll("#feedFilters .feed-chip").forEach((btn) => {
      const on = (btn.dataset.level || "ALL") === state.feedFilter;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-pressed", on ? "true" : "false");
    });
    const followBtn = $("feedFollowBtn");
    if (followBtn) {
      const on = !!state.feedFollow;
      followBtn.classList.toggle("active", on);
      followBtn.setAttribute("aria-pressed", on ? "true" : "false");
      const label = followBtn.querySelector("span");
      if (label) label.textContent = on ? "Ikuti" : (state.feedUnseen > 0 ? "Ikuti · " + state.feedUnseen + " baru" : "Ikuti");
      followBtn.title = on ? "Auto-scroll aktif — klik untuk menjeda" : "Auto-scroll dijeda — klik untuk mengikuti log terbaru";
    }
    const hint = $("feedFollowHint");
    if (hint) {
      hint.textContent = state.feedFollow
        ? "Auto-scroll aktif · klik baris untuk menyalin"
        : "Auto-scroll dijeda · klik Ikuti untuk lanjut";
    }
  }

  function setFeedFollow(on) {
    state.feedFollow = !!on;
    if (state.feedFollow) state.feedUnseen = 0;
    syncFeedToolbar();
    if (state.feedFollow) {
      const el = $("feedList");
      if (el) el.scrollTop = el.scrollHeight;
    }
  }

  function renderFeed(data) {
    const feedEl = $("feedList");
    if (!feedEl) return;
    const rawLines = (data && Array.isArray(data.feed)) ? data.feed.slice(-120) : [];
    const parsed = rawLines.map(parseFeedLine);
    const counts = { ALL: parsed.length, INFO: 0, WARNING: 0, ERROR: 0 };
    parsed.forEach((e) => { counts[e.group] = (counts[e.group] || 0) + 1; });
    const countIds = { ALL: "feedCountAll", INFO: "feedCountInfo", WARNING: "feedCountWarning", ERROR: "feedCountError" };
    Object.keys(countIds).forEach((k) => {
      const el = $(countIds[k]);
      if (el) el.textContent = String(counts[k] || 0);
    });

    const lastRaw = rawLines.length ? String(rawLines[rawLines.length - 1]) : "";
    if (!state.feedFollow && state.feedPrevLast && lastRaw && lastRaw !== state.feedPrevLast) {
      const idx = rawLines.map(String).lastIndexOf(state.feedPrevLast);
      const added = idx >= 0 ? Math.max(1, rawLines.length - 1 - idx) : 1;
      state.feedUnseen += added;
    } else if (state.feedFollow) {
      state.feedUnseen = 0;
    }
    if (lastRaw) state.feedPrevLast = lastRaw;

    const q = String(state.feedQuery || "").trim().toLowerCase();
    const visible = parsed.filter((e) => {
      if (state.feedFilter !== "ALL" && e.group !== state.feedFilter) return false;
      if (!q) return true;
      return (e.time + " " + e.level + " " + e.scope + " " + e.msg).toLowerCase().indexOf(q) >= 0;
    });
    state.feedVisibleRaw = visible.map((e) => e.raw);

    const prevTop = feedEl.scrollTop;
    if (!parsed.length) {
      feedEl.innerHTML = '<div class="feed-empty">' + icon("i-activity") +
        "<strong>Menunggu aktivitas worker…</strong><span>Log real-time akan muncul di sini.</span></div>";
    } else if (!visible.length) {
      feedEl.innerHTML = '<div class="feed-empty">' + icon("i-search") +
        "<strong>Tidak ada log yang cocok</strong><span>Ubah filter level atau kata pencarian.</span></div>";
    } else {
      feedEl.innerHTML = visible.map((e) => {
        const ico = icon(FEED_KIND_ICONS[e.kind] || "i-activity");
        const scope = e.scope ? '<span class="feed-scope ' + esc(e.scopeCls) + '">' + esc(e.scope) + "</span>" : "";
        const time = e.time ? '<span class="feed-time">' + esc(e.time) + "</span>" : "";
        const lvlTitle = esc(FEED_LEVEL_TITLES[e.level] || e.level);
        return '<div class="feed-line feed-' + e.kind + '" data-level="' + esc(e.level) +
          '" tabindex="0" title="Klik untuk menyalin baris log ini">' +
          '<span class="feed-ico">' + ico + "</span>" +
          '<div class="feed-main"><div class="feed-top">' + time +
          '<span class="feed-level ' + esc(e.level) + '" title="' + lvlTitle + '">' + esc(e.level) + "</span>" +
          scope + "</div>" +
          '<div class="feed-msg">' + e.html + "</div></div></div>";
      }).join("");
    }
    if (state.feedFollow) feedEl.scrollTop = feedEl.scrollHeight;
    else feedEl.scrollTop = prevTop;

    const summary = $("feedSummary");
    if (summary) {
      if (!parsed.length) {
        summary.textContent = "Belum ada aktivitas";
      } else {
        const lastTime = parsed[parsed.length - 1].time || "";
        summary.innerHTML = "<strong>" + visible.length + "</strong> dari <strong>" + parsed.length +
          "</strong> baris" + (lastTime ? " · terbaru " + esc(lastTime) : "");
      }
    }
    syncFeedToolbar();
  }

  function renderDashSinglePicker(data) {
    const chipsEl = $("dashSingleChips");
    const countEl = $("dashSingleCount");
    if (!chipsEl || !countEl) return;
    const snap = accountsSnapshot(data);
    const accounts = snap.accounts || [];
    const selectedCount = accounts.filter((a) => !!a.single_selected).length;
    countEl.textContent = selectedCount + " dipilih";
    if (!accounts.length) {
      chipsEl.innerHTML = '<span class="single-picker-empty">Belum ada akun — hubungkan di Akun Sosial.</span>';
      return;
    }
    chipsEl.innerHTML = accounts.map((a) => {
      const user = String(a.username || "?");
      const selected = !!a.single_selected;
      const workerOff = a.worker_enabled === false;
      const inactive = String(a.status || "active").toLowerCase() !== "active";
      const title = inactive
        ? "Akun tidak aktif — tidak bisa dipilih untuk mode single"
        : (selected
          ? "Hapus @" + user + " dari mode single"
          : "Pilih @" + user + " untuk mode single") +
          (workerOff ? " (worker off — tetap dilewati sampai diaktifkan)" : "");
      return '<button class="single-chip js-dash-single' + (selected ? " is-selected" : "") +
        (workerOff ? " is-worker-off" : "") + '" type="button" data-username="' + esc(user) +
        '" data-selected="' + (selected ? "1" : "0") + '" aria-pressed="' + (selected ? "true" : "false") + '"' +
        (inactive ? " disabled" : "") + ' title="' + esc(title) + '" aria-label="' + esc(title) + '">' +
        '<span class="single-chip-dot" aria-hidden="true"></span>' +
        '<span class="single-chip-name">@' + esc(user) + "</span>" +
        (workerOff ? '<span class="single-chip-tag">off</span>' : "") +
        "</button>";
    }).join("");
  }

  async function refreshOfficialScrape() {
    const buttons = ["officialRefreshBtn", "hubScrapeRefreshBtn"].map((id) => $(id)).filter(Boolean);
    if (buttons.some((b) => b.disabled)) return;
    buttons.forEach((b) => { b.disabled = true; b.classList.add("is-busy"); });
    const loadToken = beginPageLoading("Scrape ulang data resmi PR.Social…");
    const label = $("officialRefreshLabel");
    const hubLabel = $("hubScrapeRefreshLabel");
    if (label) label.textContent = "Scraping…";
    if (hubLabel) hubLabel.textContent = "Scraping…";
    try {
      const res = await api("/api/prsocial/refresh", { method: "POST", body: "{}" });
      if (state.data && res && res.official) {
        state.data.official = res.official;
        renderActive();
      }
      toast("Scrape resmi PR.Social dimulai…", "info");
    } catch (err) {
      toast("Gagal memulai scrape: " + (err && err.message ? err.message : "error"), "error");
      if (state.data) renderActive();
    } finally {
      buttons.forEach((b) => { b.disabled = false; b.classList.remove("is-busy"); });
      await endPageLoading(loadToken, 650);
      if (state.data) renderActive();
    }
  }

  async function toggleOfficialAuto() {
    if (state.officialAutoBusy) return;
    const official = (state.data && state.data.official) || {};
    const nextEnabled = official.enabled === false;
    state.officialAutoBusy = true;
    if (state.data) renderActive();
    try {
      const res = await api("/api/prsocial/auto", {
        method: "POST",
        body: JSON.stringify({ enabled: nextEnabled }),
      });
      if (state.data && res && res.official) {
        state.data.official = res.official;
      }
      toast((res && res.message) || (nextEnabled ? "Auto scrape PR.Social ON" : "Auto scrape PR.Social OFF"),
        nextEnabled ? "success" : "info");
    } catch (err) {
      toast("Gagal mengubah auto scrape: " + (err && err.message ? err.message : "error"), "error");
    } finally {
      state.officialAutoBusy = false;
      if (state.data) renderActive();
      pollState();
    }
  }

  function renderEarningsNote(data, offOk) {
    const note = $("earningsSourceNote");
    const titleEl = $("earningsNoteTitle");
    const textEl = $("earningsNoteText");
    const btn = $("officialRefreshBtn");
    const btnLabel = $("officialRefreshLabel");
    const autoBtn = $("officialAutoToggle");
    const autoState = $("officialAutoState");
    if (!note || !titleEl || !textEl) return;
    const official = data.official || {};
    const autoOn = official.enabled !== false;
    const isSim = !!official.simulated;
    const loading = !!official.loading;
    const error = String(official.error || "");
    note.classList.toggle("is-loading", loading && !offOk);
    note.classList.toggle("is-error", !offOk && !!error && !loading);
    note.classList.toggle("is-stale", offOk && (!!official.stale || (!!error && !loading)));
    note.classList.toggle("is-auto-off", !autoOn);
    note.classList.toggle("is-sim", isSim);
    if (offOk) {
      const account = official.account ? " · @" + official.account : "";
      const today = official.today || {};
      const review = official.under_review || null;
      const next = official.next_withdrawable || null;
      titleEl.textContent = "Data resmi PR.Social" + account + ": saldo " + money(official.balance) +
        " · ditahan " + money(official.frozen) + " · bisa ditarik " + money(official.withdrawable_now) + ".";
      const bits = [
        "Penghasilan hari ini " + money(today.earned) + " (" + (Number(today.tasks) || 0) + " tugas)."
      ];
      if (!autoOn) bits.unshift("Auto scrape nonaktif — data ini tidak diperbarui berkala; klik Refresh scrape untuk ambil manual.");
      if (review) bits.push("On check resmi " + money(review.sum) + " (" + (Number(review.tasks) || 0) + " tugas) belum masuk saldo.");
      if (next && Number(next.amount) > 0) bits.push(money(next.amount) + " cair " + fmtFreeAt(next.free_at) + ".");
      if (official.total_earned != null) bits.push("Total resmi " + money(official.total_earned) + " dari " + (Number(official.total_tasks) || 0) + " tugas.");
      const fetched = Number(official.fetched_at) || 0;
      bits.push("Sumber: " + (official.source_label || "scrape PR.Social") +
        (fetched ? " · diperbarui " + fmtClock(fetched) : "") + ".");
      if (official.source === "cabinet-api-fallback") bits.push("Fallback API cepat (on_check resmi tidak tersedia).");
      if (error && !loading) bits.push("Refresh terakhir gagal: " + error + " (menampilkan data terakhir).");
      bits.push("Like/Follow dibayar setelah verifikasi PR.Social lalu ditahan 24–48 jam; status final & saldo resmi hanya di PR.Social.");
      textEl.textContent = bits.join(" ");
    } else if (loading) {
      titleEl.textContent = "Menyambungkan scrape data resmi PR.Social…";
      textEl.textContent = "Sedang mengambil penghasilan, saldo, hold, dan on_check resmi dari halaman Worker PR.Social. Kartu memakai ledger lokal sementara.";
    } else if (error) {
      titleEl.textContent = "Data resmi PR.Social belum bisa di-scrape.";
      textEl.textContent = (!autoOn ? "Auto scrape sedang nonaktif. " : "") + "Penyebab: " + error.replace(/[.\s]+$/, "") +
        ". Kartu memakai ledger lokal (settlement instan API) sementara — saldo resmi & status final tetap di PR.Social. Like/Follow dibayar setelah verifikasi (on_check) dan ditahan 24–48 jam sebelum bisa ditarik.";
    } else if (!autoOn) {
      titleEl.textContent = "Auto scrape PR.Social nonaktif.";
      textEl.textContent = "Scrape berkala dihentikan lewat saklar Auto scrape. Nyalakan saklar untuk mengaktifkan scrape otomatis lagi, atau klik Refresh scrape untuk mengambil data manual sekali sekarang.";
    } else {
      titleEl.textContent = "Saldo resmi & status final ada di PR.Social.";
      textEl.textContent = "Like/Follow Instagram dibayar setelah verifikasi PR.Social (on_check), lalu ditahan 24–48 jam sebelum bisa ditarik. Kartu memakai ledger lokal (settlement instan API) sampai scrape resmi tersedia.";
    }
    titleEl.title = titleEl.textContent;
    textEl.title = textEl.textContent;
    if (btn) {
      btn.disabled = loading;
      btn.classList.toggle("is-busy", loading);
      btn.title = loading
        ? "Sedang scrape data resmi PR.Social…"
        : (autoOn ? "Scrape ulang data resmi dari halaman Worker PR.Social"
                  : "Scrape manual sekali sekarang (auto scrape sedang nonaktif)");
    }
    if (btnLabel) {
      btnLabel.textContent = loading ? "Scraping…" : "Refresh scrape";
    }
    if (autoBtn) {
      autoBtn.setAttribute("aria-checked", autoOn ? "true" : "false");
      autoBtn.disabled = !!state.officialAutoBusy;
      autoBtn.classList.toggle("is-busy", !!state.officialAutoBusy);
      const autoTitle = autoOn
        ? "Auto scrape aktif — scrape berkala tiap " + (Number(official.interval_seconds) || 60) + " detik. Klik untuk mematikan."
        : "Auto scrape nonaktif — scrape berkala berhenti. Klik untuk mengaktifkan lagi.";
      autoBtn.title = autoTitle;
      autoBtn.setAttribute("aria-label", autoTitle);
    }
    if (autoState) autoState.textContent = autoOn ? "ON" : "OFF";

    const hubAuto = $("hubScrapeToggle");
    if (hubAuto) {
      hubAuto.setAttribute("aria-checked", autoOn ? "true" : "false");
      hubAuto.disabled = !!state.officialAutoBusy;
      hubAuto.classList.toggle("is-busy", !!state.officialAutoBusy);
      const hubTitle = autoOn
        ? "Auto scrape aktif — scrape berkala tiap " + (Number(official.interval_seconds) || 60) + " detik. Klik untuk mematikan."
        : "Auto scrape nonaktif — scrape berkala berhenti. Klik untuk mengaktifkan lagi.";
      hubAuto.title = hubTitle;
      hubAuto.setAttribute("aria-label", hubTitle);
    }
    const hubState = $("hubScrapeState");
    if (hubState) hubState.textContent = autoOn ? "ON" : "OFF";
    ["hubScrapeBadge", "hubScrapeCardBadge"].forEach((id) => {
      const hubBadge = $(id);
      if (!hubBadge) return;
      hubBadge.textContent = loading ? "SCRAPING" : (autoOn ? "AUTO ON" : "AUTO OFF");
      hubBadge.className = "badge " + (loading ? "cyan" : (autoOn ? "green" : "gray"));
    });
    const hubNote = $("hubScrapeNote");
    if (hubNote) {
      let note;
      if (loading) note = "Mengambil data resmi PR.Social…";
      else if (offOk) {
        const fetched = Number(official.fetched_at) || 0;
        note = "Resmi · saldo " + money(official.balance) + " · ditarik " + money(official.withdrawable_now) +
          (fetched ? " · " + fmtClock(fetched) : "");
      } else if (autoOn) {
        note = "Belum tersambung · scrape otomatis tiap " + (Number(official.interval_seconds) || 60) + " dtk";
      } else {
        note = "Auto nonaktif · refresh manual untuk data resmi";
      }
      if (error && !loading) note += " · error terakhir";
      hubNote.textContent = note;
      hubNote.title = note;
    }
    const hubRefresh = $("hubScrapeRefreshBtn");
    if (hubRefresh) {
      hubRefresh.disabled = loading;
      hubRefresh.classList.toggle("is-busy", loading);
      hubRefresh.title = loading
        ? "Sedang scrape data resmi PR.Social…"
        : (autoOn ? "Scrape ulang data resmi dari halaman Worker PR.Social"
                  : "Scrape manual sekali sekarang (auto scrape sedang nonaktif)");
    }
    const hubRefreshLabel = $("hubScrapeRefreshLabel");
    if (hubRefreshLabel) hubRefreshLabel.textContent = loading ? "Scraping…" : "Refresh";
  }

  function applyToolsAuto(auto) {
    if (!auto || typeof auto !== "object") return;
    state.tools.auto = auto;
    if (state.data) state.data.tools_auto = auto;
  }

  function renderToolsAuto(auto) {
    auto = (auto && typeof auto === "object") ? auto : null;
    const running = !!(auto && auto.running);
    const stopping = !!(auto && auto.stopping);
    const busy = !!state.tools.autoBusy;
    const sections = (auto && auto.sections) || {};
    const surf = sections.surf || {};
    const worker = sections.worker || {};
    const app = sections.app || {};

    const badge = $("hubToolsAutoBadge");
    if (badge) {
      badge.textContent = stopping ? "STOPPING" : (running ? "AUTO ON" : "AUTO OFF");
      badge.className = "badge " + (stopping ? "amber" : (running ? "green" : "gray"));
    }
    const pill = $("hubToolsBadge");
    if (pill) {
      pill.textContent = running ? "Alat ON" : "Alat OFF";
      pill.className = "badge " + (running ? "green" : "gray");
    }
    const note = $("hubToolsNote");
    if (note) {
      let text;
      if (stopping) {
        text = "Menghentikan auto Alat PR.Social…";
      } else if (running) {
        const bits = [];
        if (Number(surf.opened) > 0) bits.push(Number(surf.opened) + " situs PR Surf dibuka");
        if (Number(worker.resumed) > 0) bits.push(Number(worker.resumed) + " akun di-resume");
        if (Number(app.checked) > 0) bits.push("app dicek " + Number(app.checked) + "×");
        text = "Auto aktif" + (bits.length ? " · " + bits.join(" · ") : " · memantau antrean, akun & aplikasi");
        if (auto.last_error) text += " · error: " + String(auto.last_error);
      } else {
        text = "Auto off — nyalakan untuk buka PR Surf & urus akun otomatis";
      }
      note.textContent = text;
      note.title = text;
    }
    ["hubToolsAutoBtn", "toolsAutoToggle"].forEach((id) => {
      const btn = $(id);
      if (!btn) return;
      btn.setAttribute("aria-checked", running ? "true" : "false");
      btn.disabled = busy || stopping;
      btn.title = running
        ? "Matikan auto Alat PR.Social (tanpa konfirmasi)"
        : "Nyalakan auto: buka resmi PR Surf saat situs berikutnya siap + auto-resume akun Web Worker (butuh konfirmasi)";
    });
    ["hubToolsAutoState", "toolsAutoState"].forEach((id) => {
      const el = $(id);
      if (el) el.textContent = stopping ? "···" : (running ? "ON" : "OFF");
    });
    const card = $("hubToolsCard");
    if (card) {
      card.classList.toggle("is-auto-on", running && !stopping);
      card.classList.toggle("is-auto-stopping", stopping);
    }
    renderToolsAutoProgress(auto);
  }

  function updateToolsAutoNext(auto) {
    const el = $("toolsAutoNext");
    if (!el) return;
    const running = !!(auto && auto.running);
    const ts = Number(auto && auto.next_run_at) || 0;
    const now = Date.now() / 1000;
    if (!running || ts <= 0) {
      el.textContent = "";
      el.classList.add("hidden");
      return;
    }
    const sec = Math.max(0, Math.ceil(ts - now));
    el.textContent = sec > 0 ? ("cek berikutnya ±" + sec + " dtk") : "menjalankan siklus…";
    el.classList.remove("hidden");
  }

  function renderToolsAutoProgress(auto) {
    const panel = $("toolsAutoPanel");
    if (!panel) return;
    auto = (auto && typeof auto === "object") ? auto : {};
    const running = !!auto.running;
    const stopping = !!auto.stopping;
    const sections = (auto.sections && typeof auto.sections === "object") ? auto.sections : {};
    const events = Array.isArray(auto.events) ? auto.events : [];
    const setText = (id, value) => { const el = $(id); if (el) el.textContent = String(value); };

    const badge = $("toolsAutoPanelBadge");
    if (badge) {
      badge.textContent = stopping ? "STOPPING" : (running ? "RUNNING" : "AUTO OFF");
      badge.className = "badge " + (stopping ? "amber" : (running ? "green" : "gray"));
    }
    updateToolsAutoNext(auto);
    let summary;
    if (stopping) summary = "Menghentikan auto — menunggu langkah aktif selesai…";
    else if (running) {
      summary = "Aktif di latar belakang · siklus #" + toolsInt(auto.cycles) + " · " +
        String(auto.message || "memantau antrean, akun & aplikasi");
      if (auto.last_error) summary += " · error: " + String(auto.last_error);
    } else {
      summary = String(auto.message || "Auto nonaktif — nyalakan Auto untuk memantau antrean, akun, dan aplikasi.");
    }
    setText("toolsAutoSummary", summary);

    const sectionsEl = $("toolsAutoSections");
    if (sectionsEl) {
      sectionsEl.innerHTML = ["surf", "worker", "app"].map((key) => {
        const sec = (sections[key] && typeof sections[key] === "object") ? sections[key] : {};
        const label = TOOLS_AUTO_SECTION_LABEL[key] || key;
        const enabled = sec.enabled !== false;
        const flag = String(sec.flag || "");
        const flagMeta = TOOLS_AUTO_FLAG_LABEL[flag];
        const lines = [];
        if (key === "surf") {
          lines.push("Antrean: " + String(sec.queue_state || "—") +
            (sec.next_domain ? " · berikutnya " + String(sec.next_domain) : ""));
          lines.push("Hari ini: " + toolsNumLabel(sec.today_visits) + " kunjungan · " +
            money(sec.today_earned || 0));
          lines.push("Situs dibuka: " + toolsNumLabel(sec.opened) +
            (sec.last_open_domain ? " · " + String(sec.last_open_domain) : ""));
          if (toolsInt(sec.hour_limit) > 0) {
            lines.push("Batas jam: " + toolsNumLabel(sec.hour_used) + "/" + toolsNumLabel(sec.hour_limit));
          }
        } else if (key === "worker") {
          lines.push("Akun: " + toolsNumLabel(sec.accounts) + " · paused " +
            toolsNumLabel(sec.paused) + " · perlu login " + toolsNumLabel(sec.needs_login));
          lines.push("Di-resume: " + toolsNumLabel(sec.resumed) + " akun");
          if (toolsInt(sec.resume_after_seconds) > 0) {
            lines.push("Jeda resume: " + toolsNumLabel(sec.resume_after_seconds) + " dtk");
          }
        } else {
          lines.push("Dicek: " + toolsNumLabel(sec.checked) + "× · perangkat " +
            toolsNumLabel(sec.devices) + "/" + toolsNumLabel(sec.max_devices));
          lines.push("Versi: " + (sec.version ? ("v" + String(sec.version)) : "—"));
          lines.push("Penghasilan app hari ini: " + money(sec.today_earned || 0));
        }
        const statusBadge = flagMeta
          ? '<span class="badge ' + esc(flagMeta[1]) + '">' + esc(flagMeta[0]) + "</span>"
          : '<span class="badge ' + (enabled ? "green" : "gray") + '">' + (enabled ? "ON" : "OFF") + "</span>";
        const lastRun = sec.last_run_at
          ? ("Terakhir jalan " + fmtClock(sec.last_run_at))
          : "Belum jalan";
        const errLine = sec.last_error
          ? '<div class="tools-auto-sec-err">' + esc(String(sec.last_error)) + "</div>"
          : "";
        return '<div class="tools-auto-sec" data-tools-auto-section="' + esc(key) + '">' +
          '<div class="tools-auto-sec-head"><strong>' + esc(label) + "</strong>" + statusBadge + "</div>" +
          '<div class="tools-auto-sec-meta">' + lines.map((line) => "<span>" + esc(line) + "</span>").join("") + "</div>" +
          '<div class="tools-auto-sec-foot">' + esc(lastRun) +
          (toolsInt(sec.poll_seconds) > 0 ? " · tiap ±" + toolsNumLabel(sec.poll_seconds) + " dtk" : "") +
          "</div>" + errLine + "</div>";
      }).join("");
    }

    const eventsEl = $("toolsAutoEvents");
    const emptyEl = $("toolsAutoEventsEmpty");
    const metaEl = $("toolsAutoEventsMeta");
    if (metaEl) {
      metaEl.textContent = events.length
        ? (events.length + " kejadian · terbaru di atas")
        : "0 kejadian";
    }
    if (events.length) {
      if (emptyEl) emptyEl.classList.add("hidden");
      if (eventsEl) {
        eventsEl.innerHTML = events.slice(-40).reverse().map((ev) => {
          const item = (ev && typeof ev === "object") ? ev : {};
          const kind = String(item.kind || "info");
          const kindMeta = TOOLS_AUTO_KIND_META[kind] || [kind, "gray"];
          const section = TOOLS_AUTO_SECTION_LABEL[String(item.section || "")] || String(item.section || "Auto");
          const ts = item.ts ? fmtClock(item.ts) : fmtIsoTime(item.iso);
          return '<div class="tools-auto-ev" data-tools-auto-kind="' + esc(kind) + '">' +
            '<span class="tools-auto-ev-time">' + esc(ts) + "</span>" +
            '<span class="badge ' + esc(kindMeta[1]) + '">' + esc(kindMeta[0]) + "</span>" +
            '<span class="tools-auto-ev-sec">' + esc(section) + "</span>" +
            '<span class="tools-auto-ev-msg">' + esc(String(item.message || "")) + "</span></div>";
        }).join("");
      }
    } else {
      if (eventsEl) eventsEl.innerHTML = "";
      if (emptyEl) {
        emptyEl.textContent = running
          ? "Auto aktif — belum ada kejadian yang tercatat."
          : "Belum ada aktivitas auto.";
        emptyEl.classList.remove("hidden");
      }
    }
  }

  async function toggleToolsAuto() {
    if (state.tools.autoBusy) return;
    const auto = (state.data && state.data.tools_auto) || state.tools.auto || {};
    if (auto.running) {
      state.tools.autoBusy = true;
      if (state.data) renderActive();
      try {
        const res = await api("/api/tools/auto/stop", { method: "POST", body: "{}" });
        applyToolsAuto(res && res.auto);
        toast((res && res.message) || "Auto Alat PR.Social dihentikan.", "info");
      } catch (err) {
        toast("Gagal menghentikan auto Alat: " + ((err && err.message) ? err.message : String(err)), "error");
      } finally {
        state.tools.autoBusy = false;
        if (state.data) renderActive();
        pollState();
      }
      return;
    }
    openConfirm({
      title: "Nyalakan auto Alat PR.Social?",
      message: "Auto akan membuka halaman resmi PR Surf di browser kamu saat situs berikutnya siap " +
        "(kunjungan dan check tetap kamu kerjakan sendiri), me-resume akun Web Worker yang paused " +
        "setelah jeda, serta memantau status aplikasi secara read-only. Aksi akun memakai konfirmasi " +
        "yang sama seperti di halaman Alat.",
      confirmLabel: "Nyalakan auto",
      confirmIcon: "i-zap",
      onConfirm: async () => {
        state.tools.autoBusy = true;
        if (state.data) renderActive();
        try {
          const res = await api("/api/tools/auto/start", {
            method: "POST",
            body: JSON.stringify({ confirm: true }),
          });
          applyToolsAuto(res && res.auto);
          toast((res && res.message) || "Auto Alat PR.Social aktif.", "success");
        } catch (err) {
          toast("Gagal menyalakan auto Alat: " + ((err && err.message) ? err.message : String(err)), "error");
        } finally {
          state.tools.autoBusy = false;
          if (state.data) renderActive();
          pollState();
        }
      },
    });
  }

  function renderDashHub(data) {
    if (!$("dashAutomationHub")) return;
    const w = (data && data.worker) || {};
    const alive = !!w.alive;
    const paused = !!w.paused;
    const modes = Array.isArray(data && data.modes) ? data.modes : [];
    const activeModes = modes.filter((m) => m && m.enabled);
    const workerBadge = $("hubWorkerBadge");
    if (workerBadge) {
      workerBadge.textContent = !alive ? "Worker off" : (paused ? "Paused" : "Running");
      workerBadge.className = "badge " + (!alive ? "gray" : (paused ? "amber" : "green"));
    }
    const workerNote = $("hubWorkerNote");
    if (workerNote) {
      const names = activeModes.map((m) => String(m.name || "")).filter(Boolean);
      const note = (names.length ? "Mode " + names.join(" + ") : "Belum ada mode aktif") +
        " · strategi " + String(w.strategy || "—").replace(/_/g, " ");
      workerNote.textContent = note;
      workerNote.title = note;
    }
    const modeMap = {};
    modes.forEach((m) => { if (m && m.name) modeMap[String(m.name).toLowerCase()] = m; });
    document.querySelectorAll("#hubModes .js-hub-mode").forEach((btn) => {
      const key = String(btn.dataset.mode || "").toLowerCase();
      const rec = modeMap[key];
      const on = !!(rec && rec.enabled);
      btn.dataset.enabled = on ? "1" : "0";
      btn.setAttribute("aria-pressed", on ? "true" : "false");
      btn.classList.toggle("is-on", on);
      btn.disabled = !rec;
      const title = !rec ? "Mode belum tersedia"
        : (on ? "Nonaktifkan mode " + key : "Aktifkan mode " + key);
      btn.title = title;
      btn.setAttribute("aria-label", title);
    });

    const summary = (data && data.external) || {};
    const full = state.external.data && typeof state.external.data === "object" ? state.external.data : null;
    const ext = full ? Object.assign({}, full, summary) : summary;
    const hubState = state.dashHub;
    const supported = extSupportedPlatforms(ext);
    const platSel = $("hubExtPlatform");
    const psig = supported.join("|");
    if (platSel && hubState.platformSig !== psig) {
      extFillSelect(platSel, "all", "Semua platform", supported.map((slug) => ({
        value: slug, label: platformInfo(slug).name + " · " + slug,
      })), hubState.platform);
      hubState.platformSig = psig;
    }
    if (platSel) {
      if (hubState.platform !== "all" && supported.indexOf(hubState.platform) === -1) hubState.platform = "all";
      if (platSel.value !== hubState.platform) platSel.value = hubState.platform;
    }
    const actionsMap = (ext.supported_actions && typeof ext.supported_actions === "object")
      ? ext.supported_actions : {};
    const actionSet = [];
    Object.keys(actionsMap).forEach((plat) => {
      const list = Array.isArray(actionsMap[plat]) ? actionsMap[plat] : [];
      list.forEach((a) => { if (a && actionSet.indexOf(a) === -1) actionSet.push(a); });
    });
    if (!actionSet.length) {
      Object.keys(EXT_ACTION_LABELS).forEach((a) => {
        if (a !== "comment_custom" && actionSet.indexOf(a) === -1) actionSet.push(a);
      });
    }
    actionSet.sort();
    const asig = actionSet.join("|");
    const actSel = $("hubExtAction");
    if (actSel && hubState.actionSig !== asig) {
      extFillSelect(actSel, "all", "Semua aksi", actionSet.map((a) => ({
        value: a, label: extActionLabel(a),
      })), hubState.action);
      hubState.actionSig = asig;
    }
    if (actSel) {
      if (hubState.action !== "all" && actionSet.indexOf(hubState.action) === -1) hubState.action = "all";
      if (actSel.value !== hubState.action) actSel.value = hubState.action;
    }
    const limitInput = $("hubExtLimit");
    if (limitInput && document.activeElement !== limitInput) {
      const lim = String(hubState.limit == null ? "" : hubState.limit);
      if (limitInput.value !== lim) limitInput.value = lim;
    }

    const liveAllowed = !!ext.live_actions;
    const auto = (ext.auto && typeof ext.auto === "object") ? ext.auto : {};
    const live = (ext.live && typeof ext.live === "object") ? ext.live : {};
    const autoRunning = !!auto.running;
    const autoStopping = !!auto.stopping;
    const autoActive = autoRunning || autoStopping;
    const liveRunning = !!live.running;
    const connected = extConnectedPlatforms(ext);

    const autoBadge = $("hubExtAutoBadge");
    if (autoBadge) {
      autoBadge.textContent = autoStopping ? "STOPPING" : (autoRunning ? "AUTO ON" : "AUTO OFF");
      autoBadge.className = "badge " + (autoStopping ? "amber" : (autoRunning ? "green" : "gray"));
    }
    const extBadge = $("hubExtBadge");
    if (extBadge) {
      extBadge.textContent = liveAllowed ? "Live aktif" : "Live terkunci";
      extBadge.className = "badge " + (liveAllowed ? "amber" : "purple");
    }
    const liveBtn = $("hubExtLiveBtn");
    if (liveBtn) {
      liveBtn.disabled = !!state.external.gateBusy || liveRunning;
      liveBtn.className = "btn btn-sm hub-ext-live " + (liveAllowed ? "btn-ghost" : "btn-soft");
      liveBtn.innerHTML = icon(liveAllowed ? "i-lock" : "i-shield") + "<span>" +
        (liveAllowed ? "Kunci live" : "Aktifkan izin live") + "</span>";
      liveBtn.title = liveRunning ? "Izin live tidak bisa diubah saat run berjalan"
        : (liveAllowed ? "Kunci kembali izin live (dry-run)" : "Aktifkan izin live (butuh konfirmasi)");
    }
    const startBtn = $("hubExtAutoStartBtn");
    if (startBtn) {
      startBtn.classList.toggle("hidden", autoActive);
      startBtn.disabled = !liveAllowed || !!state.external.autoBusy || autoActive;
      startBtn.title = !liveAllowed ? "Aktifkan izin live dulu"
        : "Mulai auto eksekusi live dengan filter di atas (butuh konfirmasi)";
    }
    const stopBtn = $("hubExtAutoStopBtn");
    if (stopBtn) {
      stopBtn.classList.toggle("hidden", !autoActive);
      stopBtn.disabled = !!state.external.autoBusy || autoStopping;
    }
    const extCard = $("hubExtCard");
    if (extCard) {
      extCard.classList.toggle("is-auto-on", autoRunning && !autoStopping);
      extCard.classList.toggle("is-auto-stopping", autoStopping);
    }
    const extNote = $("hubExtNote");
    if (extNote) {
      let note;
      if (autoStopping) note = "Menghentikan auto — menunggu langkah aktif selesai…";
      else if (autoRunning) {
        const platName = String(auto.platform || "all") === "all" ? "semua platform" : platformInfo(auto.platform).name;
        const actName = String(auto.action || "all") === "all" ? "semua aksi" : extActionLabel(auto.action);
        const nextTs = Number(auto.next_run_at) || 0;
        const nowSec = Date.now() / 1000;
        const nextTxt = nextTs > nowSec ? " · ±" + Math.max(1, Math.ceil(nextTs - nowSec)) + " dtk" : "";
        note = (liveRunning ? "Run live berjalan · " : "Auto aktif · ") + platName + " · " + actName +
          " · " + extLimitRunLabel(auto.limit) + nextTxt;
      } else if (liveRunning) {
        note = "Run live berjalan di latar belakang…";
      } else {
        const connNames = connected.map((p) => platformInfo(p).name).join(", ");
        note = (liveAllowed ? "Live aktif" : "Live terkunci") +
          (connNames ? " · sesi " + connNames : " · belum ada sesi platform") +
          (liveAllowed ? " · siap dijalankan" : "");
      }
      extNote.textContent = note;
      extNote.title = note + (auto.last_error ? " · error: " + String(auto.last_error) : "");
    }

    renderToolsAuto(data.tools_auto);
  }

  function renderDashboard(data) {
    data = simulatedEarningsData(data);
    const st = data.stats || {};
    const today = st.today || {};
    const session = st.session || {};
    const allTime = st.all_time || {};
    const goal = Number(st.goal) || 0;
    const todayVal = Number(today.earned) || 0;
    const todayPending = Number(today.pending_estimated) || 0;
    const official = data.official || {};
    const offOk = !!(official.available && official.ok);
    const offLoading = !!official.loading;
    const oToday = official.today || {};
    const oReview = official.under_review || null;
    const oNext = official.next_withdrawable || null;
    const oFetched = Number(official.fetched_at) || 0;
    const oSim = !!official.simulated;
    const todayLabel = $("kpiTodayLabel");
    const sessionLabel = $("kpiSessionLabel");
    const allLabel = $("kpiAllLabel");
    const todayCard = $("kpiTodayCard");
    const sessionCard = $("kpiSessionCard");
    const allCard = $("kpiAllCard");

    const localTodaySub = (today.settled || 0) + " settlement instan · " +
      (today.on_check || 0) + " on_check" +
      (todayPending > 0 ? " (est. " + money(todayPending) + ")" : "") + " · UTC";
    const localSessionSub = (session.orders_settled || 0) + " settlement instan · " +
      (session.orders_on_check || 0) + " on_check" +
      (Number(session.pending_earnings) > 0 ? " (est. " + money(session.pending_earnings) + ")" : "") +
      " · " + (session.errors || 0) + " error";
    const localAllSub = (allTime.executed || 0) + " diproses · " +
      (allTime.on_check || 0) + " on_check" +
      (Number(allTime.pending_estimated) > 0 ? " (est. " + money(allTime.pending_estimated) + ")" : "");

    if (offOk) {
      const isSim = !!official.simulated;
      if (todayLabel) todayLabel.textContent = "Penghasilan hari ini";
      if (todayCard) todayCard.title = "Penghasilan resmi hari ini hasil scrape PR.Social (bukan estimasi lokal)";
      $("kpiToday").textContent = money(oToday.earned);
      const tbits = [(Number(oToday.tasks) || 0) + " tugas hari ini"];
      if (oReview) {
        tbits.push("+" + money(oReview.sum) + " on_check resmi (" + (Number(oReview.tasks) || 0) + " tugas)");
      }
      if (official.source === "cabinet-api-fallback") tbits.push("fallback API cepat");
      if (oFetched) tbits.push("scrape " + fmtClock(oFetched));
      $("kpiTodaySub").textContent = tbits.join(" · ");

      if (sessionLabel) sessionLabel.textContent = "Saldo PR.Social";
      if (sessionCard) sessionCard.title = "Saldo resmi PR.Social hasil scrape: saldo, dana ditahan, dan yang bisa ditarik";
      $("kpiSession").textContent = money(official.balance);
      const sbits = [
        "Ditahan " + money(official.frozen),
        "bisa ditarik " + money(official.withdrawable_now),
      ];
      if (oNext && Number(oNext.amount) > 0) {
        sbits.push(money(oNext.amount) + " cair " + fmtFreeAt(oNext.free_at));
      }
      $("kpiSessionSub").textContent = sbits.join(" · ");

      if (official.total_earned != null) {
        if (allLabel) allLabel.textContent = "Total resmi all-time";
        if (allCard) allCard.title = "Total penghasilan resmi all-time hasil scrape PR.Social";
        $("kpiAllTime").textContent = money(official.total_earned);
        const abits = [];
        if (Number(official.total_tasks) > 0) abits.push((Number(official.total_tasks) || 0) + " tugas resmi");
        abits.push("cair lokal API " + money(allTime.earned) + " (" + (allTime.executed || 0) + " diproses)");
        $("kpiAllSub").textContent = abits.join(" · ");
      } else {
        if (allLabel) allLabel.textContent = "Cair langsung all-time (lokal)";
        if (allCard) allCard.title = "Settlement instan lokal dari respons API; total resmi butuh scrape Playwright";
        $("kpiAllTime").textContent = money(allTime.earned);
        $("kpiAllSub").textContent = localAllSub + " · total resmi butuh browser";
      }
    } else {
      if (todayLabel) todayLabel.textContent = "Cair langsung hari ini";
      if (todayCard) todayCard.title = "Settlement instan lokal dari respons API — scrape resmi PR.Social belum tersedia";
      $("kpiToday").textContent = money(todayVal);
      $("kpiTodaySub").textContent = localTodaySub + (offLoading ? " · scrape…" : "");

      if (sessionLabel) sessionLabel.textContent = "Cair langsung sesi ini";
      if (sessionCard) sessionCard.title = "Settlement instan lokal dari respons API selama sesi ini — scrape resmi PR.Social belum tersedia";
      $("kpiSession").textContent = money(session.earnings);
      $("kpiSessionSub").textContent = localSessionSub;

      if (allLabel) allLabel.textContent = "Cair langsung all-time";
      if (allCard) allCard.title = "Settlement instan lokal dari respons API sejak pertama kali jalan";
      $("kpiAllTime").textContent = money(allTime.earned);
      $("kpiAllSub").textContent = localAllSub;
    }
    renderEarningsNote(data, offOk);
    renderDashHub(data);

    const goalCard = $("kpiGoalCard");
    const goalAction = String(st.goal_action || "notify").toLowerCase();
    const goalTodayVal = offOk ? (Number(oToday.earned) || 0) : todayVal;
    const goalSourceLabel = offOk
      ? "penghasilan resmi hari ini (scrape PR.Social)"
      : "cair langsung lokal (settlement instan API)";
    if (goal > 0) {
      const rawPct = (goalTodayVal / goal) * 100;
      const pct = Math.max(0, Math.min(100, rawPct));
      const reached = goalTodayVal >= goal;
      const remaining = Math.max(0, goal - goalTodayVal);
      if (goalCard) {
        goalCard.classList.toggle("reached", reached);
        goalCard.title = "Target " + money(goal) + " per hari dari " + goalSourceLabel + " · saat tercapai: " +
          (goalAction === "stop" ? "hentikan worker" : "notify / log");
      }
      $("kpiGoalLabel").textContent = "Goal " + money(goal);
      $("kpiGoalPct").textContent = Math.round(rawPct) + "%";
      $("kpiGoalBar").style.width = pct.toFixed(1) + "%";
      const unit = offOk ? "resmi hari ini" : "cair langsung";
      $("kpiGoalText").textContent = reached
        ? "Target tercapai · " + money(goalTodayVal) + " " + unit
        : money(goalTodayVal) + " / " + money(goal) + " " + unit + " · sisa " + money(remaining);
    } else {
      if (goalCard) { goalCard.classList.remove("reached"); goalCard.removeAttribute("title"); }
      $("kpiGoalLabel").textContent = "Goal harian";
      $("kpiGoalPct").textContent = "—";
      $("kpiGoalBar").style.width = "0%";
      $("kpiGoalText").textContent = "belum ada target · klik pensil untuk atur";
    }
    ["kpiTodaySub", "kpiSessionSub", "kpiAllSub", "kpiGoalText"].forEach((id) => {
      const el = $(id);
      if (el) el.title = el.textContent;
    });

    // modes
    const MODE_META = {
      batch: { desc: "Ambil & kerjakan order massal", ico: "i-layers", tone: "indigo" },
      single: { desc: "Kerjakan order satuan per akun", ico: "i-zap", tone: "cyan" },
      traffic: { desc: "Kunjungan profil ringan", ico: "i-activity", tone: "amber" },
    };
    const modes = data.modes || [];
    const modesBody = $("modesBody");
    modesBody.innerHTML = modes.map((m) => {
      const key = String(m.name || "").toLowerCase();
      const meta = MODE_META[key] || { desc: "Mode worker", ico: "i-layers", tone: "indigo" };
      const on = !!m.enabled;
      let badge;
      if (!on) badge = '<span class="badge">Nonaktif</span>';
      else if (data.worker.paused) badge = '<span class="badge amber">● Di-pause</span>';
      else badge = '<span class="badge green">● Berjalan</span>';
      const btnLabel = on ? "Aktif" : "Nonaktif";
      const btnTitle = on ? "Nonaktifkan mode " + m.name : "Aktifkan mode " + m.name;
      const ctrl = '<button class="mode-toggle js-mode-toggle" type="button" data-mode="' + esc(m.name) +
        '" data-enabled="' + (on ? "1" : "0") + '" aria-pressed="' + (on ? "true" : "false") +
        '" title="' + esc(btnTitle) + '">' +
        '<span class="mode-switch" aria-hidden="true"><span class="mode-switch-dot"></span></span>' +
        '<span class="mode-toggle-text">' + btnLabel + "</span></button>";
      return '<div class="mode-row' + (on ? " is-on" : "") + '">' +
        '<span class="mode-ico ' + meta.tone + '">' + icon(meta.ico) + "</span>" +
        '<div class="mode-main">' +
          '<div class="mode-title"><strong>' + esc(m.name) + "</strong>" + badge + "</div>" +
          '<div class="mode-desc">' + meta.desc + "</div>" +
          '<div class="mode-stats"><span><b>' + esc(m.cycles) + "</b> cycles</span>" +
            '<span class="dot"></span><span>terakhir ' + (m.ago == null ? "—" : esc(fmtAgo(m.ago))) + "</span></div>" +
        "</div>" + ctrl + "</div>";
    }).join("");
    const activeModes = modes.filter((m) => m && m.enabled).length;
    const modesCount = $("dashModesCount");
    if (modesCount) modesCount.textContent = activeModes + "/" + modes.length + " aktif";
    const modesWorker = $("dashModesWorker");
    if (modesWorker) {
      modesWorker.innerHTML = data.worker.paused
        ? '<span class="foot-dot paused"></span>Paused'
        : '<span class="foot-dot live"></span>Running';
    }
    const modesStrategy = $("dashModesStrategy");
    if (modesStrategy) modesStrategy.textContent = String(data.worker.strategy || "—").replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
    const modesUptime = $("dashModesUptime");
    if (modesUptime) modesUptime.textContent = fmtUptime(data.worker.uptime);
    renderDashSinglePicker(data);

    // feed
    renderFeed(data);

    // top accounts — dihitung ulang dari ledger lokal (settled + on_check)
    // setiap poll state, jadi kartu ikut berubah otomatis tanpa reload halaman.
    const top = (st.top_accounts || []).slice(0, 6);
    let accItems = top.map((a) => ({
      account: String(a.account || "?"),
      settled: Number(a.settled) || 0,
      earned: Number(a.earned) || 0,
      on_check: Number(a.on_check) || 0,
      pending: Number(a.pending) || 0,
    }));
    if (!accItems.length) {
      accItems = Object.entries(session.by_account || {})
        .map(([name, info]) => ({
          account: name,
          settled: Number(info && info.settled) || 0,
          earned: Number(info && info.earned) || 0,
          on_check: 0,
          pending: 0,
        }));
    }
    accItems = accItems
      .filter((a) => a.earned > 0 || a.pending > 0 || a.settled > 0 || a.on_check > 0)
      .map((a) => Object.assign({}, a, { value: a.earned + a.pending }))
      .sort((a, b) => (b.value - a.value) || (b.settled - a.settled) || a.account.localeCompare(b.account))
      .slice(0, 6);
    const accTotalEarned = accItems.reduce((sum, a) => sum + a.earned, 0);
    const accTotalPending = accItems.reduce((sum, a) => sum + a.pending, 0);
    const accTotalValue = accTotalEarned + accTotalPending;
    const accTotalSettled = accItems.reduce((sum, a) => sum + a.settled, 0);
    const accTotalOnCheck = accItems.reduce((sum, a) => sum + a.on_check, 0);
    const accMax = accItems.reduce((m, a) => Math.max(m, a.value), 0);
    const dashAcc = $("dashAccountsBody");
    if (accItems.length) {
      dashAcc.innerHTML = accItems.map((a, i) => {
        const barW = accMax > 0 ? Math.max(4, Math.min(100, (a.value / accMax) * 100)) : 0;
        const share = accTotalValue > 0 ? Math.round((a.value / accTotalValue) * 100) : 0;
        const rankCls = i < 3 ? " r" + (i + 1) : "";
        const subBits = [];
        if (a.settled > 0) subBits.push(a.settled + " cair");
        if (a.on_check > 0) subBits.push(a.on_check + " on_check");
        if (!subBits.length) subBits.push("belum ada tugas");
        const sideSub = a.on_check > 0
          ? "cair " + money(a.earned) + " · " + money(a.pending) + " on_check"
          : a.settled + " cair langsung";
        return '<div class="rank-row">' +
          '<span class="rank-pos' + rankCls + '">' + (i + 1) + "</span>" +
          '<span class="rank-avatar av' + (i % 6) + '" aria-hidden="true">' +
            esc(String(a.account || "?").charAt(0).toUpperCase()) + "</span>" +
          '<div class="rank-main">' +
            '<div class="rank-title"><strong>@' + esc(a.account) + "</strong></div>" +
            '<div class="rank-bar"><span style="width:' + barW.toFixed(1) + '%"></span></div>' +
            '<div class="rank-sub"><span>Kontribusi ' + share + '% · ' + esc(subBits.join(" · ")) + "</span></div>" +
          "</div>" +
          '<div class="rank-side"><strong class="mono">' + money(a.value) + "</strong>" +
            "<span>" + esc(sideSub) + "</span></div>" +
        "</div>";
      }).join("");
    } else {
      dashAcc.innerHTML = '<div class="rank-empty">' + icon("i-users") +
        "<span>Belum ada earnings — hubungkan akun dan biarkan worker berjalan.</span></div>";
    }
    const accFoot = $("dashAccountsFoot");
    if (accFoot) {
      accFoot.innerHTML =
        '<div class="dash-foot-cell"><span>Cair langsung</span><strong class="green">' + money(accTotalEarned) + " · " + accTotalSettled + "</strong></div>" +
        '<div class="dash-foot-cell"><span>On check (est.)</span><strong>' + money(accTotalPending) + " · " + accTotalOnCheck + "</strong></div>" +
        '<div class="dash-foot-cell"><span>Teratas</span><strong>' +
          (accItems.length ? "@" + esc(accItems[0].account) : "—") + "</strong></div>";
    }

    // top services snapshot
    const services = (data.services || []).slice().sort((a, b) =>
      (Number(b.available) || 0) - (Number(a.available) || 0) ||
      (Number(b.reward) || 0) - (Number(a.reward) || 0)).slice(0, 6);
    const svcTotalStock = services.reduce((sum, s) => sum + (Number(s.available) || 0), 0);
    const svcMaxStock = services.reduce((m, s) => Math.max(m, Number(s.available) || 0), 0);
    const svcTopReward = services.reduce((m, s) => Math.max(m, Number(s.reward) || 0), 0);
    const dashSvc = $("dashServicesBody");
    if (services.length) {
      dashSvc.innerHTML = services.map((s, i) => {
        const slug = normalizePlatform(s.platform || "");
        const info = platformInfo(slug);
        const avail = Number(s.available) || 0;
        const barW = svcMaxStock > 0 ? Math.max(4, Math.min(100, (avail / svcMaxStock) * 100)) : 0;
        const rankCls = i < 3 ? " r" + (i + 1) : "";
        return '<div class="rank-row svc-row">' +
          '<span class="rank-pos' + rankCls + '">' + (i + 1) + "</span>" +
          '<span class="svc-ico">' + platIcon(slug, "xs") + "</span>" +
          '<div class="rank-main">' +
            '<div class="rank-title"><strong>' + esc(info.name) + "</strong></div>" +
            '<div class="rank-bar"><span style="width:' + barW.toFixed(1) + '%"></span></div>' +
            '<div class="rank-sub"><span class="svc-action">' + esc(s.action || "?") + "</span>" +
              '<span class="plat-slug">' + esc(s.platform || slug) + "</span></div>" +
          "</div>" +
          '<div class="rank-side"><strong class="mono">' + money(s.reward) + "</strong>" +
            "<span>" + esc(avail) + " tersedia</span></div>" +
        "</div>";
      }).join("");
    } else {
      dashSvc.innerHTML = '<div class="rank-empty">' + icon("i-server") +
        "<span>Belum ada data layanan — klik Refresh layanan.</span></div>";
    }
    const svcFoot = $("dashServicesFoot");
    if (svcFoot) {
      svcFoot.innerHTML =
        '<div class="dash-foot-cell"><span>Total stok</span><strong>' + esc(svcTotalStock) + "</strong></div>" +
        '<div class="dash-foot-cell"><span>Layanan</span><strong>' + esc(services.length) + "</strong></div>" +
        '<div class="dash-foot-cell"><span>Reward maks</span><strong class="green">' + money(svcTopReward) + "</strong></div>";
    }
  }

  /* ------------------------------ tugas saya ------------------------------ */

  const TASK_STATUS_META = {
    assigned: { cls: "amber", label: "Diambil", ico: "i-clock" },
    working: { cls: "amber", label: "Dikerjakan", ico: "i-refresh" },
    on_check: { cls: "cyan", label: "On check", ico: "i-eye" },
    settled: { cls: "green", label: "Cair langsung", ico: "i-check" },
    ignored: { cls: "gray", label: "Dilepas", ico: "i-x" },
    failed: { cls: "red", label: "Gagal", ico: "i-alert" },
  };
  const TASK_ACTION_META = {
    like: { label: "Like", ico: "i-zap" },
    follow: { label: "Follow", ico: "i-user-plus" },
  };
  const TASK_PAGE_SIZE = 30;

  function taskStatusMeta(status) {
    const s = String(status || "assigned").toLowerCase();
    return TASK_STATUS_META[s] || { cls: "gray", label: s, ico: "i-tasks" };
  }

  function taskStatusBadge(status) {
    const meta = taskStatusMeta(status);
    return '<span class="badge task-badge ' + meta.cls + '">' + icon(meta.ico) + esc(meta.label) + "</span>";
  }

  function taskTimeParts(iso) {
    if (!iso) return { date: "—", clock: "", title: "—" };
    const d = new Date(iso);
    if (isNaN(d.getTime())) return { date: String(iso), clock: "", title: String(iso) };
    try {
      return {
        date: d.toLocaleDateString("id-ID", { day: "2-digit", month: "short" }),
        clock: d.toLocaleTimeString("id-ID", { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }),
        title: fmtIsoTime(iso),
      };
    } catch (e) {
      return { date: fmtIsoTime(iso), clock: "", title: String(iso) };
    }
  }

  function taskTargetType(url) {
    const path = String(url || "").toLowerCase();
    if (/\/reel(s)?\//.test(path)) return "Reel";
    if (/\/p\//.test(path)) return "Post";
    if (/\/stories\//.test(path)) return "Story";
    if (/\/tv\//.test(path)) return "Video";
    return "Profil";
  }

  function setTaskSegment(id, value, total) {
    const el = $(id);
    if (!el) return;
    const pct = total > 0 ? (value / total) * 100 : 0;
    el.style.width = pct > 0 ? Math.max(pct, 1.2) + "%" : "0%";
    el.classList.toggle("on", value > 0);
  }

  function renderTasks(data) {
    const tasks = Array.isArray(data.tasks) ? data.tasks : [];
    const counts = { total: tasks.length, assigned: 0, on_check: 0, settled: 0, ignored: 0, failed: 0 };
    let pendingEst = 0;
    let settledEarned = 0;
    tasks.forEach((t) => {
      const s = String(t.status || "assigned").toLowerCase();
      if (s === "assigned" || s === "working") counts.assigned += 1;
      else if (s === "on_check") {
        counts.on_check += 1;
        pendingEst += Number(t.reward) || 0;
      } else if (s === "settled") {
        counts.settled += 1;
        settledEarned += Number(t.earned != null ? t.earned : t.reward) || 0;
      } else if (s === "ignored") counts.ignored += 1;
      else counts.failed += 1;
    });
    const failedTotal = counts.failed + counts.ignored;

    $("taskStatTotal").textContent = counts.total;
    $("taskStatAssigned").textContent = counts.assigned;
    $("taskStatCheck").textContent = counts.on_check;
    $("taskStatSettled").textContent = counts.settled;
    $("taskStatFailed").textContent = failedTotal;
    $("taskStatPending").textContent = money(pendingEst);
    const failedSub = $("taskStatFailedSub");
    if (failedSub) failedSub.textContent = counts.failed + " gagal · " + counts.ignored + " dilepas";

    const chipCounts = {
      taskChipCountAll: counts.total,
      taskChipCountAssigned: counts.assigned,
      taskChipCountCheck: counts.on_check,
      taskChipCountSettled: counts.settled,
      taskChipCountIgnored: counts.ignored,
      taskChipCountFailed: counts.failed,
    };
    Object.keys(chipCounts).forEach((id) => {
      const el = $(id);
      if (el) el.textContent = String(chipCounts[id]);
    });

    setTaskSegment("taskSegSettled", counts.settled, counts.total);
    setTaskSegment("taskSegCheck", counts.on_check, counts.total);
    setTaskSegment("taskSegAssigned", counts.assigned, counts.total);
    setTaskSegment("taskSegFailed", failedTotal, counts.total);
    const legend = {
      taskLegendSettled: counts.settled,
      taskLegendCheck: counts.on_check,
      taskLegendAssigned: counts.assigned,
      taskLegendFailed: failedTotal,
    };
    Object.keys(legend).forEach((id) => {
      const el = $(id);
      if (el) el.textContent = String(legend[id]);
    });
    const overviewNote = $("taskOverviewNote");
    if (overviewNote) {
      overviewNote.textContent = counts.total
        ? counts.total + " tugas · " + money(settledEarned) + " cair langsung · " +
          money(pendingEst) + " estimasi on_check"
        : "Belum ada tugas";
    }

    const pendingAlert = $("tasksPendingAlert");
    if (pendingAlert) {
      pendingAlert.classList.toggle("hidden", counts.on_check === 0);
      const execMode = String((data.config && data.config.executor_mode) || "auto").toLowerCase();
      const textEl = $("tasksPendingText");
      if (textEl) {
        textEl.textContent = execMode === "auto"
          ? "Mode executor “auto” hanya mencatat & melaporkan order tanpa menjalankan like/follow sungguhan di platform. PR.Social tidak akan melihat aksi itu sehingga verifikasi bisa gagal dan bayaran $0.00. Pilih executor manual atau integrasi browser yang benar-benar menjalankan aksi."
          : "Tugas sudah dilaporkan dan berstatus on_check. Like/Follow Instagram dibayar setelah PR.Social melihat aksinya (like biasanya cepat, follow beberapa jam), lalu saldo ditahan 24–48 jam sebelum bisa ditarik. Aplikasi tidak bisa menarik status final per order lewat API — cek status diterima, riwayat, dan saldo di PR.Social.";
      }
    }

    const query = ($("tasksSearch").value || "").trim().toLowerCase();
    const filter = $("tasksStatusFilter").value || "";
    document.querySelectorAll("#taskQuickFilters .task-chip").forEach((btn) => {
      const on = (btn.dataset.status || "") === filter;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-pressed", on ? "true" : "false");
    });
    const filtered = tasks.filter((t) => {
      const s = String(t.status || "assigned").toLowerCase();
      if (filter) {
        if (filter === "assigned") {
          if (s !== "assigned" && s !== "working") return false;
        } else if (s !== filter) return false;
      }
      if (!query) return true;
      const hay = [t.account, t.platform, t.action, t.order_id, t.url, t.detail, t.source, t.status]
        .join(" ").toLowerCase();
      return hay.includes(query);
    });

    const pager = $("tasksPager");
    const hidePager = () => { if (pager) pager.classList.add("hidden"); };
    const visible = filtered.slice(0, state.tasksLimit);
    const resultInfo = $("tasksResultInfo");
    if (resultInfo) {
      resultInfo.textContent = counts.total
        ? "Menampilkan " + visible.length + " dari " + counts.total + " tugas" +
          (filtered.length < counts.total ? " · " + filtered.length + " cocok dengan filter" : "")
        : "Belum ada tugas tercatat";
    }

    const tbody = $("tasksTableBody");
    const tableWrap = tbody.closest(".table-wrap");
    const empty = $("tasksEmpty");
    const noMatch = $("tasksNoMatch");
    if (!tasks.length) {
      tbody.innerHTML = "";
      tableWrap.classList.add("hidden");
      empty.classList.remove("hidden");
      noMatch.classList.add("hidden");
      hidePager();
      return;
    }
    empty.classList.add("hidden");
    if (!filtered.length) {
      tbody.innerHTML = "";
      tableWrap.classList.add("hidden");
      noMatch.classList.remove("hidden");
      hidePager();
      return;
    }
    noMatch.classList.add("hidden");
    tableWrap.classList.remove("hidden");
    if (pager) {
      const remaining = filtered.length - visible.length;
      pager.classList.toggle("hidden", remaining <= 0);
      const pagerInfo = $("tasksPagerInfo");
      if (pagerInfo) pagerInfo.textContent = remaining > 0 ? "Masih ada " + remaining + " tugas lain" : "";
      const pagerBtn = $("tasksLoadMoreBtn");
      const pagerLabel = pagerBtn && pagerBtn.querySelector("span");
      if (pagerLabel) pagerLabel.textContent = "Muat " + Math.min(TASK_PAGE_SIZE, Math.max(1, remaining)) + " lagi";
    }
    tbody.innerHTML = visible.map((t) => {
      const slug = normalizePlatform(t.platform || "?");
      const st = String(t.status || "assigned").toLowerCase();
      const act = String(t.action || "").toLowerCase();
      const actMeta = TASK_ACTION_META[act] || { label: t.action || "—", ico: "i-zap" };
      const href = safeHttpUrl(t.url);
      const target = href
        ? '<a class="task-link" href="' + esc(href) + '" target="_blank" rel="noopener noreferrer" title="' + esc(href) + '">' +
          icon("i-external") + "<span>" + esc(shorten(href.replace(/^https?:\/\/(www\.)?/i, ""), 42)) + "</span></a>" +
          '<span class="task-target-type">' + esc(taskTargetType(href)) + "</span>"
        : '<span class="faint">—</span>';
      const rewardNum = st === "on_check"
        ? (Number(t.reward) || 0)
        : (Number(t.earned != null ? t.earned : t.reward) || 0);
      const rewardCell = st === "settled"
        ? '<span class="task-reward earned">+' + money(rewardNum) + "<small>cair langsung</small></span>"
        : st === "on_check"
          ? '<span class="task-reward pending">' + money(rewardNum) + "<small>estimasi</small></span>"
          : '<span class="task-reward none">—</span>';
      const tp = taskTimeParts(t.updated_at || t.created_at);
      const detail = t.detail ? esc(String(t.detail)) : "—";
      const orderId = t.order_id == null ? "" : String(t.order_id);
      return '<tr class="task-row task-row-' + esc(st) + '" data-status="' + esc(st) + '">' +
        '<td class="task-time-cell" data-label="Waktu" title="' + esc(tp.title) + '"><span class="task-date">' + esc(tp.date) +
        '</span><span class="task-clock">' + esc(tp.clock) + "</span></td>" +
        '<td data-label="Status">' + taskStatusBadge(st) + "</td>" +
        '<td data-label="Layanan"><div class="task-service">' + platformCell(slug) +
        '<span class="task-action task-action-' + esc(act) + '">' + icon(actMeta.ico) + esc(actMeta.label) + "</span></div></td>" +
        '<td data-label="Akun"><span class="task-account">@' + esc(t.account || "?") + "</span></td>" +
        '<td data-label="Order"><button class="task-order js-copy-order" type="button" data-copy="' + esc(orderId) +
        '" title="Salin order ID' + (orderId ? " #" + esc(orderId) : "") + '"><span>#' +
        esc(orderId || "—") + "</span>" + icon("i-copy") + "</button></td>" +
        '<td class="wrap task-target-cell" data-label="Target">' + target + "</td>" +
        '<td class="right" data-label="Reward">' + rewardCell + "</td>" +
        '<td class="wrap" data-label="Keterangan"><span class="task-detail task-detail-' + esc(st) + '" title="' +
        esc(t.detail || "") + '">' + detail + "</span></td>" +
        "</tr>";
    }).join("");
  }

  /* ------------------------------ accounts ------------------------------ */

  function accountsSnapshot(data) {
    if (state.accountsBusy && state.accountsCache) return state.accountsCache;
    if (state.accountsCache) return state.accountsCache;
    return (data && data.accounts) || { accounts: [], loaded: false, loading: false, error: null, updated_at: 0 };
  }

  function applyAccountsSnapshot(snapshot) {
    if (!snapshot) return;
    state.accountsCache = snapshot;
    if (state.data) state.data.accounts = snapshot;
  }

  async function setAccountWorker(btn) {
    const username = btn && btn.dataset ? (btn.dataset.username || "") : "";
    if (!username) return;
    const next = !(btn.dataset.enabled === "1");
    btn.disabled = true;
    try {
      const res = await api("/api/accounts/toggle", {
        method: "POST",
        body: JSON.stringify({ username: username, enabled: next }),
      });
      applyAccountsSnapshot(res.accounts);
      toast("@" + username + (next ? " diaktifkan untuk worker" : " dinonaktifkan dari worker"), "success");
      if (state.data) { renderAccounts(state.data); renderDashboard(state.data); }
      await pollState();
    } catch (err) {
      toast(err.message, "error");
      btn.disabled = false;
    }
  }

  async function setAccountSingle(btn) {
    const username = btn && btn.dataset ? (btn.dataset.username || "") : "";
    if (!username) return;
    const next = !(btn.dataset.selected === "1");
    btn.disabled = true;
    try {
      const res = await api("/api/accounts/single", {
        method: "POST",
        body: JSON.stringify({ username: username, selected: next }),
      });
      applyAccountsSnapshot(res.accounts);
      toast("@" + username + (next ? " dipilih untuk mode single" : " dihapus dari mode single"), "success");
      if (state.data) { renderAccounts(state.data); renderDashboard(state.data); }
      await pollState();
    } catch (err) {
      toast(err.message, "error");
      btn.disabled = false;
    }
  }

  function statusBadge(status) {
    const s = String(status || "").toLowerCase();
    const cls = s === "active" ? "green" : s === "unlinked" ? "amber" : s === "banned" ? "red" : "";
    return '<span class="badge ' + cls + '">' + esc(s || "?") + "</span>";
  }

  function checkBadge(value) {
    const s = String(value || "").toLowerCase();
    if (!s || s === "-") return '<span class="faint">—</span>';
    const cls = (s === "ok" || s === "active" || s === "verified") ? "green" :
      (s === "pending" || s === "on_check" || s === "queued") ? "amber" :
        (s === "failed" || s === "banned" || s === "invalid") ? "red" : "";
    return '<span class="badge ' + cls + '">' + esc(s) + "</span>";
  }
  function confirmState(a) {
    if (!a) return "";
    if (a.confirm && typeof a.confirm === "object") return String(a.confirm.state || "");
    return typeof a.confirm === "string" ? a.confirm : "";
  }
  function confirmBadge(a) {
    const s = confirmState(a).toLowerCase();
    if (!s) return '<span class="faint">—</span>';
    if (s === "confirmed") return '<span class="badge green">Terkonfirmasi</span>';
    if (s === "checking") return '<span class="badge cyan">Diperiksa</span>';
    if (s === "waiting") return '<span class="badge amber">Menunggu post</span>';
    if (s === "failed") return '<span class="badge red">Verifikasi gagal</span>';
    if (s === "none") return '<span class="badge amber" title="PR.Social belum melihat like pertama yang benar-benar dilakukan">Belum ada like</span>';
    return '<span class="badge">' + esc(s) + "</span>";
  }

  function renderLinkResult() {
    const host = $("linkResult");
    if (!host) return;
    const res = state.lastLinkResult;
    if (!res) { host.innerHTML = ""; return; }
    const rows = [];
    Object.entries(res.results || {}).forEach(([platform, payload]) => {
      const p = payload || {};
      const parts = [];
      parts.push('<span class="badge green">+' + esc(Number(p.added) || 0) + " baru</span>");
      if (Number(p.reactivated)) parts.push('<span class="badge cyan">' + esc(Number(p.reactivated)) + " reaktivasi</span>");
      if (Number(p.already_yours)) parts.push('<span class="badge">' + esc(Number(p.already_yours)) + " sudah milikmu</span>");
      const q = Array.isArray(p.check_queued) ? p.check_queued.length : Number(p.check_queued || 0);
      if (q) parts.push('<span class="badge amber">' + esc(q) + " check queued</span>");
      if (p.total_active != null) parts.push('<span class="badge">total aktif ' + esc(p.total_active) + "</span>");
      const extras = [];
      const onSite = Array.isArray(p.on_site) ? p.on_site : [];
      if (onSite.length) {
        const names = onSite.slice(0, 6).map(esc).join(", ") + (onSite.length > 6 ? "…" : "");
        extras.push("terhubung ke profil web PR.Social: " + names +
          " — bukan ke API key. Buka pr.social → Profil dan keamanan → klik akun → Lepaskan, lalu Hubungkan akun lagi di sini (atau di Worker → Akun → Tambah akun).");
      }
      [["taken", "sudah dipakai"], ["invalid", "invalid"], ["limit_reached", "limit tercapai"]].forEach(([key, label]) => {
        const arr = p[key];
        if (Array.isArray(arr) && arr.length) {
          extras.push(label + ": " + arr.slice(0, 6).map(esc).join(", ") + (arr.length > 6 ? "…" : ""));
        }
      });
      const slug = normalizePlatform(platform);
      rows.push('<div class="link-result-row"><strong class="link-result-platform">' + platIcon(slug, "xs") +
        " " + esc(platform) + "</strong>" + parts.join("") +
        (extras.length ? '<span class="link-result-error">' + esc(extras.join(" · ")) + "</span>" : "") + "</div>");
    });
    (res.errors || []).forEach((err) => {
      rows.push('<div class="link-result-row link-result-error">' + icon("i-alert") + " " + esc(err) + "</div>");
    });
    host.innerHTML = '<div class="link-result-card"><div class="link-result-head">' + icon("i-check") +
      "<span>Hasil menghubungkan akun</span>" +
      '<button class="btn btn-ghost btn-sm" type="button" id="dismissLinkResult" style="margin-left:auto">Tutup</button></div>' +
      '<div class="link-result-grid">' + rows.join("") + "</div></div>";
    const dismiss = $("dismissLinkResult");
    if (dismiss) dismiss.addEventListener("click", () => { state.lastLinkResult = null; renderLinkResult(); });
  }

  function renderAccounts(data) {
    const snap = accountsSnapshot(data);
    const accounts = snap.accounts || [];
    const counts = { active: 0, unlinked: 0, banned: 0 };
    accounts.forEach((a) => {
      const s = String(a.status || "active");
      counts[s] = (counts[s] || 0) + 1;
    });
    $("accStatTotal").textContent = accounts.length;
    $("accStatActive").textContent = counts.active || 0;
    $("accStatUnlinked").textContent = counts.unlinked || 0;
    $("accStatBanned").textContent = counts.banned || 0;
    $("accUpdated").textContent = snap.updated_at ? fmtClock(snap.updated_at) : "—";

    // hero summary: readiness = akun aktif yang sudah terkonfirmasi
    const readyCount = accounts.filter((a) => (a.status || "active") === "active" &&
      confirmState(a).toLowerCase() === "confirmed").length;
    const activeCount = accounts.filter((a) => (a.status || "active") === "active").length;
    const attentionCount = accounts.filter((a) => {
      const st = String(a.status || "active");
      if (st !== "active") return true;
      const cs = confirmState(a).toLowerCase();
      return !!(cs && cs !== "confirmed") || String(a.check_status || "").toLowerCase() === "failed";
    }).length;
    const pct = accounts.length ? Math.round((readyCount / accounts.length) * 100) : 0;
    if ($("accHeroActive")) $("accHeroActive").textContent = String(activeCount);
    if ($("accHeroTotal")) $("accHeroTotal").textContent = String(accounts.length);
    if ($("accHeroAttention")) $("accHeroAttention").textContent = String(attentionCount);
    if ($("accHeroPct")) $("accHeroPct").textContent = pct + "%";
    if ($("accHeroRing")) $("accHeroRing").style.setProperty("--pct", String(pct));
    if ($("accHeroNote")) {
      $("accHeroNote").textContent = accounts.length
        ? readyCount + " dari " + accounts.length + " akun siap menerima tugas"
        : "belum ada akun terhubung";
    }
    const workerOnCount = accounts.filter((a) => a.worker_enabled !== false).length;
    const workerOffCount = accounts.length - workerOnCount;
    const singleSelectedCount = accounts.filter((a) => !!a.single_selected).length;
    if ($("accWorkerOnCount")) $("accWorkerOnCount").textContent = String(workerOnCount);
    if ($("accWorkerOffCount")) $("accWorkerOffCount").textContent = String(workerOffCount);
    if ($("accSingleCount")) $("accSingleCount").textContent = String(singleSelectedCount);

    const errBox = $("accountsError");
    if (snap.error) {
      errBox.classList.remove("hidden");
      $("accountsErrorText").textContent = snap.error;
    } else {
      errBox.classList.add("hidden");
    }
    const unconfirmed = accounts.filter((a) => {
      const st = String(a.status || "active");
      const cs = confirmState(a).toLowerCase();
      return st === "active" && cs && cs !== "confirmed";
    });
    const confirmBox = $("accountsConfirmAlert");
    if (confirmBox) {
      confirmBox.classList.toggle("hidden", !unconfirmed.length);
      if (unconfirmed.length) {
        $("accountsConfirmText").textContent = unconfirmed.map((a) =>
          "@" + (a.username || "?") + " (" + (confirmState(a) || "none") + ")").join(", ") +
          " — PR.Social mensyaratkan like pertama yang benar-benar dilakukan & terverifikasi sebelum akun bisa mengerjakan tugas berbayar. Di mode executor auto, like tidak dijalankan sehingga tugas berstatus on_check dan dibayar $0.00.";
      }
    }
    $("accountsLoading").classList.toggle("hidden", !(snap.loading || state.accountsBusy));

    const query = ($("accountsSearch").value || "").trim().toLowerCase();
    const statusFilter = $("accountsStatusFilter").value || "";
    const filtered = accounts.filter((a) => {
      if (statusFilter && String(a.status || "active") !== statusFilter) return false;
      if (!query) return true;
      const info = platformInfo(a.platform);
      const hay = [a.username, a.platform, info.id, info.name].join(" ").toLowerCase();
      return hay.includes(query);
    });

    const tbody = $("accountsTableBody");
    const tableWrap = tbody.closest(".table-wrap");
    const empty = $("accountsEmpty");
    const noMatch = $("accountsNoMatch");
    const loading = snap.loading || state.accountsBusy;
    if (loading && !accounts.length) {
      tableWrap.classList.add("hidden");
      empty.classList.add("hidden");
      noMatch.classList.add("hidden");
    } else if (!accounts.length && !snap.error) {
      tableWrap.classList.add("hidden");
      empty.classList.remove("hidden");
      noMatch.classList.add("hidden");
    } else if (!filtered.length && accounts.length) {
      tableWrap.classList.add("hidden");
      empty.classList.add("hidden");
      noMatch.classList.remove("hidden");
    } else {
      tableWrap.classList.remove("hidden");
      empty.classList.add("hidden");
      noMatch.classList.add("hidden");
      tbody.innerHTML = filtered.map((a) => {
        const slug = normalizePlatform(a.platform || "?");
        const plat = a.platform || "?";
        const user = a.username || "?";
        const workerOn = a.worker_enabled !== false;
        const singleSelected = !!a.single_selected;
        const inactive = String(a.status || "active").toLowerCase() !== "active";
        const workerTitle = workerOn
          ? "Matikan worker untuk @" + user + " (dilewati mode batch & single)"
          : "Aktifkan worker untuk @" + user + " (dipakai mode batch & single)";
        const singleTitle = inactive
          ? "Akun tidak aktif — tidak bisa dipilih untuk mode single"
          : (singleSelected
            ? "Hapus @" + user + " dari mode single"
            : "Pilih @" + user + " untuk mode single");
        const ctrl =
          '<div class="acc-controls-inner">' +
            '<div class="acc-ctrl-line"><span class="acc-ctrl-name">Worker</span>' +
              '<button class="acc-switch js-acc-worker' + (workerOn ? " is-on" : "") + '" type="button" ' +
              'data-username="' + esc(user) + '" data-enabled="' + (workerOn ? "1" : "0") + '" ' +
              'aria-pressed="' + (workerOn ? "true" : "false") + '" title="' + esc(workerTitle) + '" ' +
              'aria-label="' + esc(workerTitle) + '">' +
                '<span class="acc-switch-track" aria-hidden="true"><span class="acc-switch-dot"></span></span>' +
                '<span class="acc-switch-text">' + (workerOn ? "On" : "Off") + "</span>" +
              "</button>" +
            "</div>" +
            '<div class="acc-ctrl-line"><span class="acc-ctrl-name">Single</span>' +
              '<button class="single-pick js-acc-single' + (singleSelected ? " is-selected" : "") + '" type="button" ' +
              'data-username="' + esc(user) + '" data-selected="' + (singleSelected ? "1" : "0") + '" ' +
              'aria-pressed="' + (singleSelected ? "true" : "false") + '"' +
              (inactive ? " disabled" : "") + ' title="' + esc(singleTitle) + '" aria-label="' + esc(singleTitle) + '">' +
                icon(singleSelected ? "i-check" : "i-plus") +
                "<span>" + (singleSelected ? "Dipilih" : "Pilih") + "</span>" +
              "</button>" +
            "</div>" +
          "</div>";
        return '<tr class="acc-row' + (workerOn ? "" : " acc-worker-off") + '"><td data-label="Platform" class="acc-platform">' + platformCell(slug) + "</td>" +
          '<td data-label="Username" class="acc-username"><span class="acc-user">' +
          '<span class="strong mono">@' + esc(user) + "</span>" +
          '<button class="mini-btn js-copy-acc" type="button" title="Salin username" aria-label="Salin username @' + esc(user) + '" ' +
          'data-username="' + esc(user) + '">' + icon("i-copy") + "</button></span></td>" +
          '<td data-label="Status" class="acc-status">' + statusBadge(a.status) + "</td>" +
          '<td data-label="Check" class="acc-check">' + checkBadge(a.check_status) + "</td>" +
          '<td data-label="Konfirmasi" class="acc-confirm">' + confirmBadge(a) + "</td>" +
          '<td data-label="Followers" data-short="Flw" class="right mono acc-metric" title="Followers: ' +
            esc(a.followers == null ? "—" : a.followers) + '">' + esc(a.followers == null ? "—" : a.followers) + "</td>" +
          '<td data-label="Posts" data-short="Post" class="right mono acc-metric" title="Posts: ' +
            esc(a.posts == null ? "—" : a.posts) + '">' + esc(a.posts == null ? "—" : a.posts) + "</td>" +
          '<td data-label="Tasks" data-short="Task" class="right mono acc-metric" title="Tasks: ' +
            esc(a.tasks_completed == null ? "—" : a.tasks_completed) + '">' + esc(a.tasks_completed == null ? "—" : a.tasks_completed) + "</td>" +
          '<td data-label="Worker & Single" class="acc-controls">' + ctrl + "</td>" +
          '<td data-label="" class="acc-actions"><div class="row-actions"><button class="icon-btn danger js-unlink" type="button" title="Lepas akun" ' +
          'aria-label="Lepas akun @' + esc(user) + '" data-platform="' + esc(plat) + '" data-username="' + esc(user) + '">' +
          icon("i-trash") + "</button></div></td></tr>";
      }).join("");
    }
    renderLinkResult();
    renderWebSocials();
  }

  function fmtWebStamp(value) {
    const s = String(value || "").trim();
    if (!s) return "—";
    const m = s.match(/^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})/);
    if (!m) return s;
    const months = ["Jan", "Feb", "Mar", "Apr", "Mei", "Jun", "Jul", "Agu", "Sep", "Okt", "Nov", "Des"];
    const month = months[Number(m[2]) - 1] || m[2];
    return m[3] + " " + month + " " + m[1] + ", " + m[4] + ":" + m[5];
  }

  function webSocStatusBadge(status) {
    const s = String(status || "").trim().toLowerCase();
    if (!s) return '<span class="badge">—</span>';
    if (s === "approved") return '<span class="badge green">Approved</span>';
    if (s === "pending" || s === "submitted" || s === "on_check") return '<span class="badge amber">Menunggu review</span>';
    if (s === "rejected" || s === "failed") return '<span class="badge red">Ditolak</span>';
    return '<span class="badge">' + esc(s) + "</span>";
  }

  function renderWebSocials() {
    const body = $("webSocialsBody");
    if (!body) return;
    const snap = state.webSocials.data || {};
    const socials = snap.socials || {};
    const accounts = Array.isArray(socials.accounts) ? socials.accounts : [];
    const busy = !!state.webSocials.busy;
    const error = String(snap.error || "");
    const approved = accounts.filter((a) => String((a && a.status) || "").toLowerCase() === "approved").length;
    const loadingRow = $("webSocialsLoading");
    const tableWrap = $("webSocialsTableWrap");
    const empty = $("webSocialsEmpty");
    const alertBox = $("webSocialsAlert");
    const alertText = $("webSocialsAlertText");
    const countEl = $("webSocialsCount");
    const metaEl = $("webSocialsMeta");
    const refreshBtn = $("webSocialsRefreshBtn");

    if (countEl) countEl.textContent = accounts.length + " akun";
    if (refreshBtn) refreshBtn.disabled = busy;
    if (loadingRow) loadingRow.classList.toggle("hidden", !busy);
    if (alertBox) {
      alertBox.classList.toggle("hidden", !error);
      if (alertText) alertText.textContent = error;
    }
    if (metaEl) {
      let copy = "Belum dimuat — akun web dibaca read-only dari sesi PR.Social, tanpa cookie/token.";
      if (snap.fetched_at && !error) {
        copy = accounts.length + " akun · " + approved + " approved · sumber: sesi web PR.Social (read-only) · diperbarui " + fmtClock(snap.fetched_at);
      } else if (snap.fetched_at) {
        copy = "Data terakhir " + fmtClock(snap.fetched_at) + " · pembaruan terakhir gagal (lihat pesan di atas).";
      }
      metaEl.innerHTML = icon("i-shield") + "<span>" + esc(copy) + "</span>";
    }

    if (busy && !accounts.length) {
      tableWrap.classList.add("hidden");
      empty.classList.add("hidden");
      return;
    }
    if (!accounts.length) {
      tableWrap.classList.add("hidden");
      empty.classList.toggle("hidden", !!error);
      return;
    }
    tableWrap.classList.remove("hidden");
    empty.classList.add("hidden");
    body.innerHTML = accounts.map((a) => {
      const plat = String(a.platform || "");
      const user = String(a.username || "?");
      const notes = [];
      if (a.is_default) notes.push('<span class="badge purple">Default</span>');
      if (String(a.status || "").toLowerCase() === "approved") notes.push('<span class="badge cyan">Worker Web</span>');
      const followersTxt = a.followers == null ? "—" : String(a.followers);
      const tasksTxt = a.task_count == null ? "0" : String(a.task_count);
      const verifiedTxt = fmtWebStamp(a.verified_at);
      return '<tr class="web-soc-row">' +
        '<td data-label="Platform" class="web-soc-platform">' + platformCell(normalizePlatform(plat) || plat || "?") + "</td>" +
        '<td data-label="Username" class="web-soc-user" title="@' + esc(user) + '"><span class="mono">@' + esc(user) + "</span></td>" +
        '<td data-label="Status" class="web-soc-status">' + webSocStatusBadge(a.status) + "</td>" +
        '<td data-label="Keterangan" class="web-soc-note">' + (notes.length ? notes.join(" ") : '<span class="faint">—</span>') + "</td>" +
        '<td data-label="Followers" data-short="Flw" class="right mono web-soc-followers" title="Followers: ' + esc(followersTxt) + '">' + esc(followersTxt) + "</td>" +
        '<td data-label="Tasks" data-short="Task" class="right mono web-soc-tasks" title="Tasks: ' + esc(tasksTxt) + '">' + esc(tasksTxt) + "</td>" +
        '<td data-label="Terverifikasi" class="web-soc-verified" title="Terverifikasi: ' + esc(verifiedTxt) + '">' + esc(verifiedTxt) + "</td>" +
        "</tr>";
    }).join("");
  }

  /* ------------------------------ accounts load / actions ------------------------------ */

  async function loadAccounts(force) {
    if (state.accountsBusy) return;
    state.accountsBusy = true;
    const loadToken = force ? beginPageLoading("Memuat ulang akun…") : 0;
    renderActive();
    try {
      const data = await api("/api/accounts" + (force ? "?refresh=1" : ""));
      state.accountsCache = data;
      if (state.data) state.data.accounts = data;
    } catch (err) {
      toast("Gagal memuat akun: " + err.message, "error");
      state.accountsCache = Object.assign({}, state.accountsCache || { accounts: [] }, { error: err.message });
    } finally {
      state.accountsBusy = false;
      renderActive();
      if (loadToken) await endPageLoading(loadToken, 550);
    }
  }

  async function loadWebSocials(force) {
    if (state.webSocials.busy) return;
    state.webSocials.busy = true;
    const loadToken = force ? beginPageLoading("Memuat ulang akun web PR.Social…") : 0;
    if (state.data && state.view === "accounts") renderAccounts(state.data);
    try {
      const res = await api("/api/external/socials?ts=" + Date.now() + (force ? "&refresh=1" : ""));
      const snap = res && res.web_socials ? res.web_socials : null;
      if (snap) {
        state.webSocials.data = snap;
        state.webSocials.loaded = true;
      }
      if (force) {
        if (snap && snap.ok) {
          const total = Number(((snap.socials || {}).total_accounts) || 0);
          toast("Akun web PR.Social dimuat: " + total + " akun terhubung", "success");
        } else if (snap && snap.error) {
          toast("Gagal memuat akun web: " + snap.error, "error");
        }
      }
    } catch (err) {
      if (force) toast("Gagal memuat akun web: " + err.message, "error");
      const prev = state.webSocials.data || {};
      state.webSocials.data = Object.assign({}, prev, {
        ok: false, error: err.message,
      });
      state.webSocials.loaded = true;
    } finally {
      state.webSocials.busy = false;
      if (state.data && state.view === "accounts") renderAccounts(state.data);
      if (loadToken) await endPageLoading(loadToken, 600);
    }
  }

  async function refreshServices() {
    if (state.servicesBusy) return;
    state.servicesBusy = true;
    const loadToken = beginPageLoading("Memuat ulang layanan PR.Social…");
    syncServiceButtons();
    renderActive();
    try {
      const res = await api("/api/control", {
        method: "POST",
        body: JSON.stringify({ action: "refresh_services" }),
      });
      if (res.ok === false) toast(res.error || "Gagal refresh layanan", "error");
      else toast("Daftar layanan diperbarui", "success");
      if (state.data && res.services) state.data.services = res.services;
      await pollState();
    } catch (err) {
      toast(err.message, "error");
    } finally {
      state.servicesBusy = false;
      syncServiceButtons();
      renderActive();
      await endPageLoading(loadToken, 550);
    }
  }

  function syncServiceButtons() {
    ["refreshServicesBtn", "servicesRefreshBtn", "servicesEmptyRefresh", "sideRefreshServices"].forEach((id) => {
      const btn = $(id);
      if (btn) btn.disabled = !!state.servicesBusy;
    });
  }

  async function togglePause() {
    try {
      const res = await api("/api/control", {
        method: "POST",
        body: JSON.stringify({ action: "toggle_pause" }),
      });
      toast(res.paused ? "Worker dijeda" : "Worker dilanjutkan", "success");
      await pollState();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  async function setModeEnabled(mode, enabled) {
    try {
      const res = await api("/api/control", {
        method: "POST",
        body: JSON.stringify({ action: "set_mode", mode: mode, enabled: !!enabled }),
      });
      toast("Mode " + res.mode + (res.enabled ? " diaktifkan" : " dinonaktifkan"), "success");
    } catch (err) {
      toast(err.message, "error");
    }
    await pollState();
  }

  async function setStrategy(value) {
    try {
      await api("/api/control", {
        method: "POST",
        body: JSON.stringify({ action: "set_strategy", strategy: value }),
      });
      toast("Strategi diubah ke " + value.replace(/_/g, " "), "success");
      await pollState();
    } catch (err) {
      toast(err.message, "error");
      if (state.data) $("strategySelect").value = state.data.worker.strategy;
    }
  }

  /* ------------------------------ goal harian ------------------------------ */

  function showGoalFormError(message) {
    const el = $("goalFormError");
    if (!el) return;
    if (message) {
      el.textContent = message;
      el.classList.remove("hidden");
    } else {
      el.textContent = "";
      el.classList.add("hidden");
    }
  }

  function openGoalModal() {
    const st = (state.data && state.data.stats) || {};
    const goal = Number(st.goal) || 0;
    const todayVal = Number((st.today || {}).earned) || 0;
    const input = $("goalInput");
    if (input) input.value = goal > 0 ? String(goal) : "";
    const sel = $("goalAction");
    if (sel) sel.value = String(st.goal_action || "notify").toLowerCase() === "stop" ? "stop" : "notify";
    const hint = $("goalCurrentHint");
    if (hint) hint.textContent = money(todayVal);
    showGoalFormError("");
    openModal("modalGoal");
    window.setTimeout(() => {
      try { if (input) { input.focus(); input.select(); } } catch (e) { /* noop */ }
    }, 40);
  }

  async function submitGoal(evt) {
    evt.preventDefault();
    const input = $("goalInput");
    const raw = String((input && input.value) || "").trim().replace(",", ".");
    const daily = raw === "" ? NaN : Number(raw);
    if (!isFinite(daily) || daily < 0 || daily > 1000000) {
      showGoalFormError("Target harus angka antara 0 dan 1.000.000 USD.");
      if (input) input.focus();
      return;
    }
    const btn = $("goalSaveBtn");
    const label = btn ? btn.querySelector("span") : null;
    if (btn) btn.disabled = true;
    if (label) label.textContent = "Menyimpan…";
    try {
      await api("/api/control", {
        method: "POST",
        body: JSON.stringify({
          action: "set_goal",
          daily_usd: daily,
          goal_action: ($("goalAction") && $("goalAction").value) || "notify",
        }),
      });
      closeModal("modalGoal");
      toast(daily > 0 ? "Goal harian diset ke " + money(daily) : "Goal harian dinonaktifkan", "success");
      await pollState();
      if (state.data) renderDashboard(state.data);
    } catch (err) {
      showGoalFormError(err.message || "Gagal menyimpan goal.");
    } finally {
      if (btn) btn.disabled = false;
      if (label) label.textContent = "Simpan target";
    }
  }

  /* ------------------------------ services ------------------------------ */

  function updatePlatformFilter(services) {
    const meta = platformMeta();
    const plats = new Set();
    services.forEach((s) => { const n = normalizePlatform(s.platform); if (n) plats.add(n); });
    (meta.live || []).forEach((n) => { const id = normalizePlatform(n.id || n.platform); if (id) plats.add(id); });
    catalogSlugs().forEach((slug) => plats.add(slug));
    const sorted = Array.from(plats).sort((a, b) => platformInfo(a).name.localeCompare(platformInfo(b).name));
    const key = sorted.join(",") + "|" + (meta.live_count || 0);
    if (key === state.platformOptionsKey) return;
    state.platformOptionsKey = key;
    const select = $("servicesPlatformFilter");
    const current = select.value;
    select.innerHTML = '<option value="">Semua platform</option>' +
      sorted.map((p) => '<option value="' + esc(p) + '">' + esc(platformInfo(p).name) + "</option>").join("");
    if (sorted.includes(current)) select.value = current;
  }

  function renderServices(data) {
    const services = data.services || [];
    updatePlatformFilter(services);
    const meta = platformMeta();
    renderPlatformsChrome(meta);
    $("svcStatTotal").textContent = services.length;
    const openCount = services.filter((s) => Number(s.available) > 0).length;
    const platformCount = new Set(services.map((s) => normalizePlatform(s.platform)).filter(Boolean)).size;
    $("svcStatOpen").textContent = openCount;
    $("svcStatPlatforms").textContent = platformCount;
    const totalStock = services.reduce((sum, sv) => sum + (Number(sv.available) || 0), 0);
    const maxReward = services.reduce((mx, sv) => Math.max(mx, Number(sv.reward) || 0), 0);
    const bestSvc = services.slice().sort((a, b) => (Number(b.reward) || 0) - (Number(a.reward) || 0))[0];
    if ($("svcHeroOpen")) $("svcHeroOpen").textContent = String(openCount);
    if ($("svcHeroStock")) $("svcHeroStock").textContent = String(totalStock);
    if ($("svcHeroPlatforms")) $("svcHeroPlatforms").textContent = String(platformCount);
    if ($("svcHeroReward")) $("svcHeroReward").textContent = money(maxReward);
    if ($("svcHeroNote")) {
      $("svcHeroNote").textContent = bestSvc
        ? "tertinggi saat ini · " + platformInfo(normalizePlatform(bestSvc.platform)).name + " / " + (bestSvc.action || "?")
        : "belum ada layanan dengan reward";
    }
    const errBox = $("servicesError");
    if (data.services_error) {
      errBox.classList.remove("hidden");
      $("servicesErrorText").textContent = data.services_error;
    } else {
      errBox.classList.add("hidden");
    }

    const query = ($("servicesSearch").value || "").trim().toLowerCase();
    const platform = $("servicesPlatformFilter").value || "";
    const linked = {};
    const snap = accountsSnapshot(data);
    (snap.accounts || []).forEach((a) => {
      if (String(a.status || "active") === "active") {
        const p = normalizePlatform(a.platform);
        linked[p] = (linked[p] || 0) + 1;
      }
    });
    const filtered = services.filter((s) => {
      const slug = normalizePlatform(s.platform);
      const hay = [s.service_id, s.platform, slug, platformInfo(slug).name, s.action, s.name].join(" ").toLowerCase();
      if (platform && slug !== platform) return false;
      return !query || hay.includes(query);
    }).slice().sort((a, b) =>
      (Number(b.available) > 0) - (Number(a.available) > 0) ||
      (Number(b.reward) || 0) - (Number(a.reward) || 0) ||
      (Number(b.available) || 0) - (Number(a.available) || 0));

    const tbody = $("servicesTableBody");
    const tableWrap = tbody.closest(".table-wrap");
    const empty = $("servicesEmpty");
    if (!services.length) {
      tableWrap.classList.add("hidden");
      empty.classList.remove("hidden");
      return;
    }
    empty.classList.add("hidden");
    tableWrap.classList.remove("hidden");
    if (!filtered.length) {
      tbody.innerHTML = '<tr><td colspan="9" class="empty-cell">Tidak ada layanan yang cocok dengan filter.</td></tr>';
      return;
    }
    tbody.innerHTML = filtered.map((s) => {
      const plat = String(s.platform || "?");
      const slug = normalizePlatform(plat);
      const avail = Number(s.available) || 0;
      const count = linked[slug] || 0;
      const actionRaw = String(s.action || "—");
      const actionKey = actionRaw.toLowerCase();
      const actionIco = actionKey === "like" ? "i-zap" : (actionKey === "follow" ? "i-user-plus" : "i-activity");
      return '<tr class="svc-row"><td data-label="ID" class="mono faint svc-id">#' + esc(s.service_id) + "</td>" +
        '<td data-label="Platform" class="svc-platform">' + platformCell(slug) + "</td>" +
        '<td data-label="Action" class="svc-action"><span class="svc-action-chip svc-action-' + esc(actionKey.replace(/[^a-z0-9_-]/g, "")) + '">' +
        icon(actionIco) + esc(actionRaw) + "</span></td>" +
        '<td data-label="Layanan" class="muted svc-name">' + esc(s.name || (platformInfo(slug).name + " / " + (s.action || ""))) + "</td>" +
        '<td data-label="Reward" class="right mono green svc-reward">' + money(s.reward) + "</td>" +
        '<td data-label="Available" class="svc-available"><span class="badge ' + (avail > 0 ? "green" : "") + '">' + avail + "</span></td>" +
        '<td data-label="Delay" class="right mono faint svc-delay">' + esc(s.delay == null ? "—" : s.delay + "s") + "</td>" +
        '<td data-label="Akun" class="right svc-linked"><span class="badge ' + (count ? "cyan" : "") + '">' + count + " akun</span></td>" +
        '<td data-label="" class="svc-actions"><div class="row-actions"><button class="btn btn-soft btn-sm js-link-service" type="button" ' +
        'data-platform="' + esc(slug) + '">' + icon("i-link") + "<span>Hubungkan</span></button></div></td></tr>";
    }).join("");
  }

  /* ------------------------------ worker web / external tasks ------------------------------ */

  const EXT_ACTION_LABELS = {
    follow: "Follow", like: "Like", star: "Star", fork: "Fork",
    retweet: "Retweet", repost: "Repost", comment: "Comment",
    comment_custom: "Comment",
    subscribe: "Subscribe", join: "Join", view: "View", share: "Share",
  };

  const EXT_SUPPORTED_FALLBACK = ["github", "twitter", "tiktok", "telegram"];

  function extActionLabel(action) {
    const key = String(action || "").trim().toLowerCase();
    if (!key) return "—";
    if (EXT_ACTION_LABELS[key]) return EXT_ACTION_LABELS[key];
    return key.charAt(0).toUpperCase() + key.slice(1);
  }

  function extSummaryOf(snap) {
    if (!snap || typeof snap !== "object") return null;
    const out = Object.assign({}, snap);
    delete out.tasks;
    delete out.platform_meta;
    delete out.plans;
    return out;
  }

  function extSupportedPlatforms(snap) {
    const raw = snap && Array.isArray(snap.supported_platforms) && snap.supported_platforms.length
      ? snap.supported_platforms
      : EXT_SUPPORTED_FALLBACK;
    const out = [];
    raw.forEach((item) => {
      const slug = String(item || "").trim().toLowerCase();
      if (slug && out.indexOf(slug) === -1) out.push(slug);
    });
    return out.length ? out : EXT_SUPPORTED_FALLBACK.slice();
  }

  function extCatalogPlatforms(snap) {
    const raw = snap && Array.isArray(snap.catalog_platforms) ? snap.catalog_platforms : [];
    const out = [];
    const seen = {};
    raw.forEach((item) => {
      const slug = String((item && (item.platform || item.id)) || "").trim().toLowerCase();
      if (!slug || seen[slug]) return;
      seen[slug] = true;
      const count = Number(item.count);
      const available = Number(item.available != null ? item.available : item.count);
      out.push({
        slug: slug,
        count: Number.isFinite(count) ? count : 0,
        available: Number.isFinite(available) ? available : 0,
        linked: !!item.linked,
        connected: !!item.connected,
        executable: item.executable == null ? true : !!item.executable,
        loaded: item.loaded == null ? true : !!item.loaded,
        real: true,
      });
    });
    if (out.length) return out;
    return extSupportedPlatforms(snap).map((slug) => ({
      slug: slug, count: 0, available: 0, linked: false, connected: false,
      executable: true, loaded: false, real: false,
    }));
  }

  function extCatalogEntry(catalog, slug) {
    for (let i = 0; i < catalog.length; i += 1) {
      if (catalog[i].slug === slug) return catalog[i];
    }
    return null;
  }

  function extSessionPlatforms(snap) {
    const supported = extSupportedPlatforms(snap);
    const catalog = extCatalogPlatforms(snap);
    const out = [];
    const seen = {};
    supported.forEach((slug) => {
      if (!slug || seen[slug]) return;
      seen[slug] = true;
      out.push({ slug: slug, supported: true, entry: extCatalogEntry(catalog, slug) });
    });
    catalog.forEach((entry) => {
      const slug = entry && entry.slug;
      if (!slug || seen[slug]) return;
      seen[slug] = true;
      out.push({ slug: slug, supported: false, entry: entry });
    });
    return out;
  }

  function extPlatformSupported(slug) {
    const key = normalizePlatform(slug);
    if (!key) return false;
    const extState = state.external.data;
    const summary = (extState && typeof extState === "object")
      ? extState
      : ((state.data && state.data.external) || {});
    return extSupportedPlatforms(summary).indexOf(key) !== -1;
  }

  function extFillSelect(sel, firstValue, firstLabel, items, current) {
    if (!sel) return;
    const cur = current == null ? "" : String(current);
    const hasCurrent = items.some((it) => it && it.value === cur);
    let html = '<option value="' + esc(firstValue) + '">' + esc(firstLabel) + "</option>";
    items.forEach((it) => {
      if (!it || !it.value) return;
      html += '<option value="' + esc(it.value) + '">' + esc(it.label) + "</option>";
    });
    sel.innerHTML = html;
    sel.value = hasCurrent ? cur : firstValue;
  }

  function extLedgerStatusBadge(rec) {
    const status = String((rec && rec.status) || "").toLowerCase();
    if (!status) return '<span class="badge gray">idle</span>';
    const map = {
      approved: ["green", "approved"],
      pending_review: ["amber", "review"],
      verify_pending: ["cyan", "cek ulang"],
      dom_verified: ["cyan", "terverifikasi"],
      started: ["cyan", "berjalan"],
      rejected: ["red", "ditolak"],
      cancelled: ["red", "dibatalkan"],
      cancelled_session: ["red", "sesi"],
      not_eligible: ["red", "ditolak"],
      not_active: ["amber", "nonaktif"],
      final: ["red", "final"],
      state_changed: ["amber", "berubah"],
      failed: ["red", "gagal"],
      blocked: ["amber", "dibatasi"],
      skipped: ["gray", "dilewati"],
    };
    const info = map[status] || ["gray", status.replace(/_/g, " ")];
    const reason = String((rec && rec.reason) || "");
    const title = reason || String((rec && rec.message) || status);
    return '<span class="badge ' + info[0] + '" title="' + esc(title) + '">' + esc(info[1]) + "</span>";
  }

  // Status for an item in the preview box: starts as "siap" and flips
  // automatically to selesai/review/cek ulang/gagal from the live ledger or
  // the current run results, so the preview is an all-in-one task list.
  function extPreviewTaskState(it, taskStatus, liveResults) {
    const id = String(it && it.id != null ? it.id : "");
    const rec = (taskStatus && typeof taskStatus === "object" && taskStatus[id]) || null;
    const liveRec = (liveResults && typeof liveResults === "object" && liveResults[id]) || null;
    const pick = rec || liveRec || {};
    const status = String(pick.status || "").toLowerCase();
    const reason = String(pick.reason || (liveRec && liveRec.reason) || "");
    const title = String(pick.message || (liveRec && liveRec.message) || reason || "");
    if (status === "approved") return { key: "done", label: "selesai", badge: "green", title };
    if (status === "pending_review") return { key: "review", label: "review", badge: "amber", title };
    if (status === "verify_pending") return { key: "recheck", label: "cek ulang", badge: "cyan", title };
    if (status === "dom_verified" || status === "started") {
      return { key: "live", label: "berjalan", badge: "cyan", title };
    }
    if (status === "rejected" || status === "cancelled" || status === "cancelled_session" ||
        status === "failed" || status === "not_eligible" || status === "final") {
      const label = status === "rejected" ? "ditolak" : (status === "failed" ? "gagal" : "batal");
      return { key: "fail", label: label, badge: "red", title };
    }
    if (status === "blocked") {
      if (reason === "kind_hourly_limit" || reason === "hourly_limit") {
        return { key: "blocked", label: "batas jam", badge: "amber", title };
      }
      if (reason === "kind_daily_limit" || reason === "daily_limit") {
        return { key: "blocked", label: "batas harian", badge: "amber", title };
      }
      return { key: "blocked", label: "dibatasi", badge: "amber", title };
    }
    if (status === "skipped" || status === "not_active") {
      return { key: "skip", label: "dilewati", badge: "gray", title };
    }
    if (it && it.eligible) {
      return { key: "ready", label: "siap", badge: "green", title: (it && it.skip_reason) || "" };
    }
    return {
      key: "skip", label: String((it && it.skip_code) || "skip"), badge: "amber",
      title: (it && it.skip_reason) || "",
    };
  }

  function extLimitValue(raw) {
    const text = raw == null ? "" : String(raw).trim();
    if (!text) return 0;
    const n = Number(text);
    if (!Number.isFinite(n) || n <= 0) return 0;
    return Math.floor(n);
  }

  function extLimitLabel(limit) {
    const n = extLimitValue(limit);
    return n > 0 ? ("maks " + n + " tugas") : "semua tugas (tanpa batas)";
  }

  function extLimitRunLabel(limit) {
    const n = extLimitValue(limit);
    return n > 0 ? ("maks " + n + " tugas/run") : "semua tugas/run (tanpa batas)";
  }

  function extCurrentRunFilters() {
    const rawLimit = $("extRunLimit") ? $("extRunLimit").value : "";
    return {
      platform: ($("extRunPlatform") && $("extRunPlatform").value) || "all",
      action: ($("extRunAction") && $("extRunAction").value) || "all",
      limit: extLimitValue(rawLimit),
    };
  }

  function hubFilters() {
    const hub = state.dashHub || {};
    return {
      platform: String(hub.platform || "all") || "all",
      action: String(hub.action || "all") || "all",
      limit: extLimitValue(hub.limit),
    };
  }

  function renderExternalSurfaces() {
    if (!state.data) return;
    if (state.view === "external") renderExternal(state.data);
    else if (state.view === "dashboard") renderDashboard(state.data);
  }

  function externalSummaryNow() {
    const fromState = (state.data && state.data.external) || {};
    const fromSnap = state.external.data ? extSummaryOf(state.external.data) : {};
    return Object.assign({}, fromSnap, fromState);
  }

  function extConnectedPlatforms(snap) {
    const summary = snap || {};
    const platforms = extSupportedPlatforms(summary);
    const sessions = (summary.sessions && typeof summary.sessions === "object") ? summary.sessions : {};
    const out = platforms.filter((slug) => !!(sessions[slug] && sessions[slug].valid));
    if (out.length) return out;
    if (Array.isArray(summary.connected_platforms)) {
      return platforms.filter((slug) => summary.connected_platforms.indexOf(slug) !== -1);
    }
    return out;
  }

  function maybeAutoLoadExternal(summary) {
    if (!summary || state.view !== "external") return;
    if (state.external.busy) return;
    const loaded = !!summary.loaded;
    const loading = !!summary.loading;
    if (!loaded && !loading) return;
    const fetched = String(summary.fetched_at || "");
    const platforms = Array.isArray(summary.platforms) ? summary.platforms.join(",") : "";
    const connected = Array.isArray(summary.connected_platforms) ? summary.connected_platforms.join(",") : "";
    const sig = [loaded ? "1" : "0", fetched, platforms, connected].join("|");
    if (sig === state.external.autoLoadSig) return;
    const full = state.external.data;
    const need = loaded && (!full || String(full.fetched_at || "") !== fetched ||
      (Array.isArray(full.platforms) ? full.platforms : []).join(",") !== platforms);
    if (!need) { state.external.autoLoadSig = sig; return; }
    const now = Date.now();
    if (now - (state.external.autoLoadAt || 0) < 700) return;
    state.external.autoLoadAt = now;
    state.external.autoLoadSig = sig;
    loadExternalSnapshot(false);
  }

  function renderExternal(data) {
    const summary = (data && data.external) || {};
    const full = state.external.data && typeof state.external.data === "object"
      ? state.external.data
      : null;
    const snap = full ? Object.assign({}, full, summary) : summary;
    const counts = snap.counts || {};
    const byPlat = counts.by_platform || {};
    const byAction = counts.by_action || {};
    const socials = snap.socials || {};
    const ledger = snap.ledger || {};
    const at = ledger.all_time || {};
    const tasks = full && Array.isArray(full.tasks) ? full.tasks : [];
    const supported = extSupportedPlatforms(snap);
    const catalog = extCatalogPlatforms(snap);
    const supportedSet = {};
    supported.forEach((slug) => { supportedSet[slug] = true; });
    const unsupportedCatalog = catalog.filter((x) => !supportedSet[x.slug]);
    const showCatalogUnsupported = !!state.external.catalogExpanded;
    const visibleCatalog = showCatalogUnsupported
      ? catalog
      : catalog.filter((x) => supportedSet[x.slug]);
    const visibleCatalogSlugs = visibleCatalog.map((x) => x.slug);
    const connected = extConnectedPlatforms(snap);
    const mode = String(snap.mode || "dry_run").toLowerCase();
    const liveAllowed = !!snap.live_actions;
    const loaded = !!snap.loaded;
    const loading = !!snap.loading;
    const busy = !!state.external.busy;
    const syncing = busy || loading;
    const err = String(snap.error || "");
    const linked = Array.isArray(socials.linked_platforms) ? socials.linked_platforms : [];
    const approved = Number(socials.approved_accounts) || 0;
    const totalTasks = tasks.length || Number(counts.total || 0) || 0;
    const setText = (id, value) => { const el = $(id); if (el) el.textContent = String(value); };

    let active = String(state.external.activePlatform || "");
    if (!active || visibleCatalogSlugs.indexOf(active) === -1) {
      active = connected.find((p) => visibleCatalogSlugs.indexOf(p) !== -1)
        || visibleCatalogSlugs[0] || supported[0] || "";
    }
    state.external.activePlatform = active;

    const actionSet = {};
    Object.keys(byAction).forEach((a) => { if (a) actionSet[a] = true; });
    tasks.forEach((t) => { if (t && t.action) actionSet[t.action] = true; });
    const actionItems = Object.keys(actionSet).sort().map((a) => ({
      value: a, label: extActionLabel(a),
    }));
    extFillSelect($("extActionFilter"), "", "Semua aksi", actionItems,
      $("extActionFilter") ? $("extActionFilter").value : "");

    setText("extHeroTasks", totalTasks);
    setText("extHeroPlatforms", catalog.length);
    setText("extHeroLinked", approved);
    setText("extHeroLive", Number(at.executed) || 0);
    setText("extHeroMode", mode === "live" ? "LIVE" : (mode === "manual" ? "MANUAL" : (mode === "off" ? "OFF" : "DRY-RUN")));
    setText("extHeroNote", loaded
      ? ("Eksperimental & tidak resmi · " + (liveAllowed ? "live aktif" : "live terkunci"))
      : (loading ? "Memuat katalog…" : "Eksperimental & tidak resmi"));

    setText("extStatTotal", totalTasks);
    setText("extStatPlatforms", catalog.length);
    setText("extStatLinked", approved);
    setText("extStatLedger", (Number(at.executed) || 0) + " / " + (Number(at.settled) || 0) +
      " · " + money(at.earned || 0));
    setText("extStatTotalHint", catalog.length
      ? ("dari " + catalog.length + " platform PR.Social")
      : "hubungkan sesi platform");
    setText("extStatPlatformsHint", connected.length
      ? connected.map((p) => platformInfo(p).name).join(", ")
      : "belum ada sesi");
    setText("extStatLinkedHint", linked.length
      ? ("platform: " + linked.map((p) => platformInfo(normalizePlatform(p)).name).join(", "))
      : "akun web PR.Social");

    const tabsEl = $("extPlatformTabs");
    if (tabsEl) {
      tabsEl.innerHTML = visibleCatalog.map((entry) => {
        const slug = entry.slug;
        const info = platformInfo(slug);
        const isConn = connected.indexOf(slug) !== -1;
        const liveCnt = tasks.filter((t) => normalizePlatform(t.platform || "") === slug).length;
        const cnt = liveCnt || Number(byPlat[slug]) || 0;
        const avail = entry.real ? (Number(entry.available) || 0) : 0;
        const isAct = slug === active;
        let sub = "";
        if (entry.real) {
          if (entry.loaded) sub = cnt ? (cnt + " tugas") : "0 tugas";
          else sub = avail ? (avail + " tersedia") : (loaded ? "belum dimuat" : "memuat…");
        } else {
          sub = isConn
            ? (cnt ? (cnt + " tugas") : (loaded ? "0 tugas" : "memuat…"))
            : "Belum terhubung";
        }
        const isOff = !isConn && !cnt && !avail;
        return '<button class="ext2-tab' + (isAct ? " active" : "") + (isOff ? " is-off" : "") +
          '" type="button" role="tab" data-platform="' + esc(slug) +
          '" aria-selected="' + (isAct ? "true" : "false") +
          '" title="' + esc(info.name + (entry.real ? " · read-only PR.Social" : "")) + '">' +
          platIcon(info.id, "sm") +
          '<span class="ext2-tab-copy"><strong>' + esc(info.name) + "</strong><small>" + esc(sub) + "</small></span>" +
          '<span class="ext2-tab-dot' + (isConn ? " ok" : "") + '"></span></button>';
      }).join("");
      const tabsToggle = $("extPlatformTabsToggleBtn");
      if (tabsToggle) {
        tabsToggle.classList.toggle("hidden", unsupportedCatalog.length === 0);
        tabsToggle.classList.toggle("is-open", showCatalogUnsupported);
        tabsToggle.setAttribute("aria-expanded", showCatalogUnsupported ? "true" : "false");
        tabsToggle.title = showCatalogUnsupported
          ? "Sembunyikan tab platform yang belum didukung"
          : "Tampilkan seluruh tab platform katalog PR.Social";
        const tabsToggleLabel = $("extPlatformTabsToggleLabel");
        if (tabsToggleLabel) {
          tabsToggleLabel.textContent = showCatalogUnsupported
            ? "Sembunyikan yang belum didukung"
            : "Tampilkan semua platform (" + unsupportedCatalog.length + ")";
        }
        const tabsToggleIcon = $("extPlatformTabsToggleIcon");
        if (tabsToggleIcon) {
          tabsToggleIcon.setAttribute("href", showCatalogUnsupported ? "#i-eye-off" : "#i-eye");
        }
      }
    }
    if ($("extCatalogSub")) {
      const connNames = connected.map((p) => platformInfo(p).name).join(", ");
      $("extCatalogSub").textContent = catalog.length
        ? (catalog.length + " platform nyata dari PR.Social" +
           (unsupportedCatalog.length && !showCatalogUnsupported
             ? (" · " + visibleCatalog.length + " tab ditampilkan") : "") +
           (connNames ? (" · sesi terhubung: " + connNames) : " · belum ada sesi platform terhubung") +
           " · katalog read-only.")
        : "Belum ada platform PR.Social terbaca — muat ulang katalog.";
    }
    const loadBar = $("extCatalogLoading");
    if (loadBar) loadBar.classList.toggle("hidden", !syncing);

    const metaEl = $("extMeta");
    if (metaEl) {
      let metaText = "";
      if (syncing) metaText = "Memuat katalog read-only untuk platform terhubung…";
      else if (loaded) {
        metaText = "Dimuat " + (snap.fetched_iso ? fmtIsoTime(snap.fetched_iso) : fmtClock(snap.fetched_at)) +
          " · " + totalTasks + " tugas · " + catalog.length + " platform PR.Social";
        if (connected.length) metaText += " · " + connected.length + " sesi terhubung";
        else metaText += " · belum ada sesi platform terhubung";
        if (snap.session_found) metaText += " · sesi web PR.Social terdeteksi";
        else metaText += " · sesi web PR.Social belum terdeteksi";
        if (snap.stale) metaText += " · data lama ditampilkan";
      } else if (snap.session_found === false) {
        metaText = "Sesi web PR.Social belum ditemukan — klik Perbarui Sesi PR.Social atau Import Sesi PR.Social di banner atas.";
      } else {
        metaText = "Belum dimuat — katalog jaringan PR.Social akan dimuat otomatis.";
      }
      metaEl.innerHTML = icon("i-info") + "<span>" + esc(metaText) + "</span>";
    }

    const alertBox = $("extAlert");
    if (alertBox) {
      if (err) {
        alertBox.classList.remove("hidden");
        if ($("extAlertTitle")) {
          $("extAlertTitle").textContent = loaded && tasks.length
            ? "Refresh gagal — menampilkan data lama."
            : "Gagal memuat katalog web.";
        }
        if ($("extAlertText")) $("extAlertText").textContent = err;
      } else {
        alertBox.classList.add("hidden");
      }
    }

    const site = String(snap.site_url || "https://pr.social").replace(/\/+$/, "");
    const openSite = $("extOpenSite");
    if (openSite) openSite.href = safeHttpUrl(site + "/tasks") || "https://pr.social/tasks";

    ["extRefreshBtn", "extEmptyRefresh"].forEach((id) => {
      const btn = $(id);
      if (!btn) return;
      btn.disabled = syncing;
      btn.classList.toggle("is-syncing", syncing);
      btn.setAttribute("aria-busy", syncing ? "true" : "false");
    });

    const query = String(($("extSearch") && $("extSearch").value) || "").trim().toLowerCase();
    const actFilter = ($("extActionFilter") && $("extActionFilter").value) || "";
    const activeConnected = connected.indexOf(active) !== -1;
    const activeEntry = extCatalogEntry(catalog, active);
    const activeTasks = tasks.filter((t) => t && typeof t === "object" &&
      normalizePlatform(t.platform || "") === active);
    const filtered = activeTasks.filter((t) => {
      if (actFilter && String(t.action || "") !== actFilter) return false;
      if (!query) return true;
      const slug = normalizePlatform(t.platform || "");
      const hay = [
        t.id, t.platform, slug, platformInfo(slug).name,
        t.action, extActionLabel(t.action), t.label, t.target,
      ].join(" ").toLowerCase();
      return hay.indexOf(query) !== -1;
    });

    const summaryEl = $("extTabSummary");
    if (summaryEl) {
      if (!loaded && loading) {
        summaryEl.innerHTML = '<span class="ext2-tab-hint">Memuat tugas ' + esc(platformInfo(active).name) + "…</span>";
      } else {
        const est = activeTasks.reduce((sum, t) => sum + (Number(t.reward) || 0), 0);
        const filterNote = filtered.length !== activeTasks.length
          ? " · " + filtered.length + " cocok filter" : "";
        let countText = activeTasks.length + " tugas";
        if (activeEntry && activeEntry.real && !activeEntry.loaded && !activeTasks.length) {
          countText = (Number(activeEntry.available) || 0) + " tersedia di PR.Social (belum dimuat)";
        }
        const hints = [];
        if (!activeConnected) hints.push("read-only · sesi " + platformInfo(active).name + " belum terhubung");
        if (activeEntry && activeEntry.real && !activeEntry.executable) hints.push("eksekusi live belum didukung");
        summaryEl.innerHTML = '<span class="ext2-tab-chip">' + platIcon(platformInfo(active).id, "xs") +
          " " + esc(platformInfo(active).name) + "</span>" +
          '<span class="ext2-tab-hint">' + esc(countText) + " · estimasi " +
          money(est) + esc(filterNote) + (hints.length ? " · " + esc(hints.join(" · ")) : "") + "</span>";
      }
    }

    const tbody = $("extTableBody");
    const tableWrap = tbody ? tbody.closest(".table-wrap") : null;
    const empty = $("extEmpty");
    if (tbody && tableWrap && empty) {
      const emptyTitle = $("extEmptyTitle");
      const emptyText = $("extEmptyText");
      const emptyBtn = $("extEmptyRefresh");
      const pendingSnapshot = loaded && !full;
      if ((!loaded && loading) || pendingSnapshot) {
        tableWrap.classList.add("hidden");
        empty.classList.remove("hidden");
        if (emptyTitle) emptyTitle.textContent = "Memuat tugas " + platformInfo(active).name + "…";
        if (emptyText) emptyText.textContent = "Katalog read-only dimuat dari jaringan PR.Social.";
        if (emptyBtn) emptyBtn.classList.add("hidden");
      } else if (!activeTasks.length) {
        tableWrap.classList.add("hidden");
        empty.classList.remove("hidden");
        if (emptyTitle) {
          emptyTitle.textContent = !loaded
            ? "Katalog web belum dimuat"
            : (err && !tasks.length ? "Katalog web gagal dimuat" : ("Belum ada tugas " + platformInfo(active).name));
        }
        if (emptyText) {
          emptyText.textContent = err || (loaded
            ? ("Katalog platform ini berhasil dibaca (read-only), tetapi belum ada tugas " +
               platformInfo(active).name + " yang tersedia untuk akun/sesi ini." +
               (activeConnected ? "" : " Hubungkan sesi platform lewat kartu Eksekutor agar bisa dieksekusi live."))
            : "Klik Refresh katalog untuk membaca daftar jaringan & tugas PR.Social (read-only).");
        }
        if (emptyBtn) emptyBtn.classList.toggle("hidden", loaded && !err);
      } else {
        empty.classList.add("hidden");
        tableWrap.classList.remove("hidden");
        if (!filtered.length) {
          tbody.innerHTML = '<tr><td colspan="6" class="empty-cell">Tidak ada tugas yang cocok dengan filter.</td></tr>';
        } else {
          const taskStatus = (ledger && ledger.task_status && typeof ledger.task_status === "object")
            ? ledger.task_status : {};
          const shown = filtered.slice(0, 150).map((t) => {
            const slug = normalizePlatform(t.platform || "");
            const remaining = Math.max(0, Number(t.remaining) || 0);
            const target = String(t.target || "").trim();
            const label = String(t.label || (extActionLabel(t.action) + " di " + platformInfo(slug).name));
            const liveRec = taskStatus[String(t.id)] || null;
            const targetText = !target ? ""
              : (/^https?:\/\//i.test(target) ? target : (target.indexOf("/") !== -1 ? target : "@" + target));
            return '<tr class="ext-row">' +
              '<td data-label="ID" class="mono faint ext-id">#' + esc(t.id) + "</td>" +
              '<td data-label="Aksi" class="ext-action"><span class="badge cyan">' + esc(extActionLabel(t.action)) + "</span></td>" +
              '<td data-label="Target / tugas" class="ext-target"><div class="ext-task-label">' + esc(label) + "</div>" +
                (targetText ? '<div class="ext-task-target">' + esc(targetText) + "</div>" : "") + "</td>" +
              '<td data-label="Reward" class="right mono green">' + money(t.reward) + "</td>" +
              '<td data-label="Sisa" class="right"><span class="badge ' + (remaining ? "" : "amber") + '">' + esc(remaining) + "</span></td>" +
              '<td data-label="Status" class="ext-status">' + extLedgerStatusBadge(liveRec) + "</td></tr>";
          }).join("");
          tbody.innerHTML = shown + (filtered.length > 150
            ? '<tr><td colspan="6" class="empty-cell">Menampilkan 150 dari ' + filtered.length + " tugas — persempit filter untuk melihat sisanya.</td></tr>"
            : "");
        }
      }
    }

    renderExtExecutor(snap);
    maybeAutoLoadExternal(summary);
  }

  /* ------------------------------ Alat PR.Social (/tools) ------------------------------ */

  const TOOLS_ACCOUNT_STATUS = {
    new: ["Baru", "gray"],
    checking: ["Diperiksa", "amber"],
    warming: ["Pemanasan", "cyan"],
    live: ["Aktif", "green"],
    working: ["Bekerja", "green"],
    paused: ["Dijeda", "amber"],
    needs_login: ["Perlu login ulang", "red"],
    rejected: ["Ditolak", "red"],
    dead: ["Mati", "red"],
    failed: ["Gagal", "red"],
    withdrawn: ["Diputus", "gray"],
    removed: ["Dihapus", "gray"],
  };
  const TOOLS_ACTION_LABEL = {
    pause: "Jeda", resume: "Lanjutkan", disconnect: "Putuskan", remove: "Hapus",
  };
  const TOOLS_ACTION_ICON = {
    pause: "i-pause", resume: "i-play", disconnect: "i-power", remove: "i-trash",
  };
  const TOOLS_WORKER_ACTION_LABEL = {
    comment: "Komentar", join: "Langganan saluran", bot: "Mulai bot", view: "Tayangan",
    react: "Reaksi", story: "Story", share: "Diteruskan", ads: "Tayangan iklan",
  };
  const TOOLS_REASON_LABEL = {
    farm_paused: "Dijeda pihak PR.Social",
    needs_login: "Perlu login ulang",
  };
  const TOOLS_AUTO_SECTION_LABEL = {
    surf: "Jelajah", worker: "Web Worker", app: "Aplikasi",
  };
  const TOOLS_AUTO_KIND_META = {
    site_opened: ["Situs dibuka", "green"],
    resumed: ["Akun di-resume", "green"],
    queue_moved: ["Antrean maju", "cyan"],
    needs_login: ["Perlu login", "amber"],
    version_change: ["Versi berubah", "purple"],
    app_off: ["App nonaktif", "amber"],
    device_limit: ["Batas perangkat", "amber"],
    error: ["Error", "red"],
  };
  const TOOLS_AUTO_FLAG_LABEL = {
    ok: ["OK", "green"],
    needs_login: ["Perlu login", "amber"],
    off: ["Nonaktif", "amber"],
    device_limit: ["Batas perangkat", "amber"],
  };

  function toolsInt(value) {
    const n = Number(value);
    return isFinite(n) ? Math.max(0, Math.round(n)) : 0;
  }
  function toolsNumLabel(value) {
    try { return toolsInt(value).toLocaleString("id-ID"); }
    catch (e) { return String(toolsInt(value)); }
  }
  function toolsSurfStatus(surf) {
    surf = surf || {};
    const stateCode = String(surf.state || "").toLowerCase();
    const waiting = toolsInt(surf.waiting);
    const pendingVisits = toolsInt((surf.pending && surf.pending.visits) || 0);
    const hasNext = !!(surf.next && (surf.next.domain || toolsInt(surf.next.order)));
    if (stateCode === "restricted") {
      return { label: "Dibatasi", cls: "red", hint: "Selama pembatasan berlaku, menjelajah dijeda." };
    }
    if (!stateCode || stateCode === "off") {
      return { label: stateCode ? "Nonaktif" : "Belum diketahui", cls: "gray", hint: "Jelajah belum aktif atau belum dimulai." };
    }
    if (surf.open) {
      return { label: "Bisa dijalankan", cls: "green", hint: "Buka PR Surf di tab browser kamu untuk menjalankan kunjungan." };
    }
    if (waiting > 0 || pendingVisits > 0) {
      return { label: "Situs menunggu", cls: "amber", hint: waiting + " situs menunggu di antrean Jelajah." };
    }
    if (stateCode === "ok" && hasNext) {
      return { label: "Siap", cls: "cyan", hint: "Ada situs berikutnya di antrean Jelajah." };
    }
    return { label: "Dijeda", cls: "amber", hint: "Jelajah sedang dijeda atau menunggu jadwal berikutnya." };
  }

  const TOOLS_TAB_KEY = "prs.toolsTab";

  function setToolsTab(tab, persist) {
    const allowed = ["surf", "worker", "app"];
    const next = allowed.indexOf(tab) !== -1 ? tab : "surf";
    state.tools.tab = next;
    document.querySelectorAll("#view-tools .tools-tab").forEach((btn) => {
      const on = btn.dataset.toolsTab === next;
      btn.classList.toggle("active", on);
      btn.setAttribute("aria-selected", on ? "true" : "false");
      btn.tabIndex = on ? 0 : -1;
    });
    document.querySelectorAll("#view-tools .tools-panel").forEach((panel) => {
      const on = panel.dataset.toolsPanel === next;
      panel.classList.toggle("active", on);
      panel.hidden = !on;
    });
    if (persist) {
      try { window.localStorage.setItem(TOOLS_TAB_KEY, next); } catch (e) { /* noop */ }
    }
  }

  function renderTools(data) {
    const snap = state.tools.data;
    const busy = !!state.tools.busy;
    const actionBusy = !!state.tools.actionBusy;
    const err = String(state.tools.error || (snap && (snap.error || snap.warning)) || "");
    const sig = JSON.stringify([
      snap ? [snap.fetched_at, snap.stale, snap.warning, snap.error, snap.ok, snap.session_found] : null,
      busy, actionBusy, err,
    ]);
    const setText = (id, value) => { const el = $(id); if (el) el.textContent = String(value); };
    const setBadge = (id, text, cls) => {
      const el = $(id);
      if (!el) return;
      el.textContent = text;
      el.className = "badge " + (cls || "gray");
    };
    const setHtml = (id, html) => { const el = $(id); if (el) el.innerHTML = html; };

    const autoNow = (state.data && state.data.tools_auto)
      || (snap && snap.auto) || state.tools.auto;
    const autoRunning = !!(autoNow && autoNow.running);
    renderToolsAuto(autoNow);

    const refreshBtn = $("toolsRefreshBtn");
    if (refreshBtn) {
      refreshBtn.disabled = busy;
      refreshBtn.classList.toggle("is-syncing", busy);
      refreshBtn.setAttribute("aria-busy", busy ? "true" : "false");
    }

    if (!snap) {
      setBadge("toolsSessionBadge", "SESI —", "gray");
      setBadge("toolsStateBadge", busy ? "MEMUAT" : "BELUM DIMUAT", busy ? "cyan" : "gray");
      setText("toolsHeroNote", busy ? "Mengambil data read-only dari PR.Social…" : "Read-only · tanpa bypass verifikasi");
      ["toolsStatSurf", "toolsStatWorker", "toolsStatApp", "toolsStatEarned"].forEach((id) => setText(id, "—"));
      setBadge("toolsSurfBadge", "—", "gray");
      setBadge("toolsWorkerBadge", "—", "gray");
      setBadge("toolsAppBadge", "—", "gray");
      const waitText = busy ? "Memuat data Alat PR.Social…" : "Belum dimuat.";
      ["toolsSurfNext", "toolsSurfUpcoming", "toolsSurfHistory", "toolsWorkerRates",
       "toolsWorkerLevels", "toolsWorkerAccounts"].forEach((id) => {
        setHtml(id, '<div class="tools-inline-empty">' + esc(waitText) + "</div>");
      });
      const alertBox = $("toolsAlert");
      if (alertBox) {
        if (err) {
          alertBox.classList.remove("hidden", "alert-warning");
          alertBox.classList.add("alert-danger");
          setText("toolsAlertTitle", "Gagal memuat Alat PR.Social.");
          setText("toolsAlertText", err);
        } else {
          alertBox.classList.add("hidden");
        }
      }
      const meta = $("toolsMeta");
      if (meta) meta.innerHTML = icon("i-info") + "<span>" + esc(waitText) + "</span>";
      state.tools.renderSig = sig;
      return;
    }
    if (sig === state.tools.renderSig) return;

    const site = String(snap.site_url || "https://pr.social").replace(/\/+$/, "");
    const toolsUrl = safeHttpUrl(snap.tools_url || (site + "/tools")) || "https://pr.social/tools";
    const surfUrl = safeHttpUrl(snap.surf_url || (site + "/surf/view")) || "https://pr.social/surf/view";
    ["toolsOpenSite", "toolsOpenWorker"].forEach((id) => {
      const link = $(id);
      if (link) link.href = toolsUrl;
    });
    const openSurf = $("toolsOpenSurf");
    if (openSurf) openSurf.href = surfUrl;

    const ok = !!snap.ok;
    setBadge("toolsSessionBadge",
      !snap.session_found ? "SESI BELUM ADA" : (ok ? "SESI OK" : "SESI ERROR"),
      !snap.session_found ? "red" : (ok ? "green" : "amber"));
    setBadge("toolsStateBadge",
      ok ? (snap.stale ? "DATA LAMA" : "TERHUBUNG") : "GAGAL",
      ok ? (snap.stale ? "amber" : "green") : "red");
    let heroNote = "Read-only · tanpa bypass verifikasi";
    if (ok) {
      heroNote = "Read-only · diperbarui " +
        (snap.fetched_iso ? fmtIsoTime(snap.fetched_iso) : fmtClock(snap.fetched_at)) +
        (snap.stale ? " · data terakhir" : "") +
        (autoRunning ? " · auto-sync aktif" : "");
    } else if (busy) {
      heroNote = "Memuat data read-only dari PR.Social…";
    }
    setText("toolsHeroNote", heroNote);

    const alertBox = $("toolsAlert");
    if (alertBox) {
      const alertMsg = err || snap.warning || "";
      if (alertMsg) {
        alertBox.classList.remove("hidden");
        if (err || snap.stale) {
          alertBox.classList.remove("alert-warning");
          alertBox.classList.add("alert-danger");
          setText("toolsAlertTitle", snap.stale
            ? "Refresh gagal — menampilkan data terakhir."
            : "Gagal memuat Alat PR.Social.");
        } else {
          alertBox.classList.remove("alert-danger");
          alertBox.classList.add("alert-warning");
          setText("toolsAlertTitle", "Sebagian data tidak termuat.");
        }
        setText("toolsAlertText", alertMsg);
      } else {
        alertBox.classList.add("hidden");
      }
    }

    /* ---- Jelajah / PR Surf ---- */
    const surf = (snap.surf && typeof snap.surf === "object") ? snap.surf : {};
    const surfStatus = toolsSurfStatus(surf);
    setBadge("toolsSurfBadge", surfStatus.label, surfStatus.cls);
    setText("toolsSurfSub", surfStatus.hint);
    const surfToday = surf.today || {};
    const surfPending = surf.pending || {};
    const surfLimit = surf.limit || {};
    const surfWorth = surf.worth || {};
    setText("toolsSurfToday", money(surfToday.earned || 0));
    setText("toolsSurfTodaySub", toolsNumLabel(surfToday.visits) + " kunjungan");
    setText("toolsSurfWaiting", toolsNumLabel(surf.waiting));
    setText("toolsSurfPendingSub", toolsInt(surfPending.visits)
      ? (toolsNumLabel(surfPending.visits) + " tertahan · " + toolsInt(surfPending.minutes) + " mnt")
      : (toolsNumLabel(surf.count) + " situs di antrean"));
    setText("toolsSurfHour", toolsInt(surfLimit.hour)
      ? (toolsNumLabel(surfLimit.used) + "/" + toolsNumLabel(surfLimit.hour)) : "—");
    setText("toolsSurfHourSub", surfLimit.reset_at
      ? ("reset " + fmtIsoTime(surfLimit.reset_at)) : "batas per jam");
    setText("toolsSurfDay", toolsInt(surfLimit.day)
      ? (toolsNumLabel(surfLimit.day_used) + "/" + toolsNumLabel(surfLimit.day)) : "—");
    setText("toolsSurfDaySub", "batas harian");
    setText("toolsStatSurf", toolsNumLabel(surfToday.visits) + " kunjungan");

    const next = surf.next && typeof surf.next === "object" ? surf.next : null;
    if (next && (next.domain || toolsInt(next.order))) {
      setHtml("toolsSurfNext",
        '<div class="tools-next-box"><span class="tools-next-ico">' + icon("i-globe") + "</span>" +
        '<div class="tools-next-copy"><span>Berikutnya</span><strong>' +
        esc(next.domain || ("Situs #" + toolsInt(next.order))) + "</strong><small>" +
        esc(toolsInt(next.seconds) + " detik · " + money(next.reward || 0)) + "</small></div></div>");
    } else {
      setHtml("toolsSurfNext", '<div class="tools-inline-empty">Belum ada situs berikutnya di antrean.</div>');
    }
    const upcoming = Array.isArray(surf.upcoming) ? surf.upcoming : [];
    setText("toolsSurfUpcomingMeta", upcoming.length
      ? (upcoming.length + " situs · total " + money(surfWorth.sum || 0)) : "—");
    if (upcoming.length) {
      setHtml("toolsSurfUpcoming", upcoming.map((item) => (
        '<div class="tools-up-row"><span class="tools-up-domain">' +
        esc((item && item.domain) || "Situs") + '</span><span class="tools-up-meta">' +
        esc(toolsInt(item && item.seconds) + " dtk · " + money((item && item.reward) || 0)) +
        "</span></div>"
      )).join(""));
    } else {
      setHtml("toolsSurfUpcoming", '<div class="tools-inline-empty">Tidak ada situs lain di antrean.</div>');
    }
    const history = surf.history && typeof surf.history === "object" ? surf.history : {};
    const days = Array.isArray(history.days) ? history.days : [];
    const histTotal = history.total || {};
    setText("toolsSurfHistoryMeta", toolsInt(histTotal.visits)
      ? (toolsNumLabel(histTotal.visits) + " kunjungan · " + money(histTotal.sum || 0)) : "—");
    if (days.length) {
      setHtml("toolsSurfHistory", days.map((day) => {
        const d = day && typeof day === "object" ? day : {};
        const label = String(d.day || "").trim() || "Hari";
        const title = label + " · " + money(d.sum || 0) + " · " + toolsInt(d.visits) + " kunjungan";
        return '<span class="tools-day-chip" title="' + esc(title) + '"><b>' +
          esc(money(d.sum || 0)) + "</b><small>" + esc(toolsInt(d.visits) + " kunj.") + "</small></span>";
      }).join(""));
    } else {
      setHtml("toolsSurfHistory", '<div class="tools-inline-empty">Belum ada kunjungan dalam 14 hari terakhir.</div>');
    }
    setText("toolsSurfHint", surf.open
      ? "Jelajah siap dibuka di tab browser kamu sendiri."
      : "Buka PR Surf di browser sendiri untuk menjalankan kunjungan.");

    /* ---- Web Worker Telegram ---- */
    const web = (snap.web && typeof snap.web === "object") ? snap.web : {};
    const accounts = Array.isArray(web.accounts) ? web.accounts : [];
    const counts = web.counts && typeof web.counts === "object" ? web.counts : {};
    const activeAccounts = accounts.filter((a) => a && (a.status === "live" || a.status === "warming")).length;
    setBadge("toolsWorkerBadge",
      web.open ? (web.allowed ? "TERBUKA" : "DIBATASI") : "TERTUTUP",
      web.open ? (web.allowed ? "green" : "amber") : "gray");
    setText("toolsWorkerSub", web.allowed
      ? "PR.Social menjalankan aksi Telegram di servernya setelah akun tertaut."
      : "Web Worker sedang tidak diizinkan untuk akun ini.");
    setText("toolsWorkerTasks", toolsNumLabel(web.tasks));
    setText("toolsWorkerTasksSub", "min " + toolsInt(web.min_tasks) + " tugas · " +
      toolsInt(web.pay_minutes) + " mnt verifikasi");
    setText("toolsWorkerShare", toolsInt(web.share) + "%");
    setText("toolsWorkerAccountsCount", toolsNumLabel(accounts.length));
    setText("toolsWorkerAccountsSub", activeAccounts + " aktif" +
      (web.accounts_truncated ? " · sebagian" : ""));
    setText("toolsWorkerEarned", money(web.earned || 0));
    setText("toolsWorkerEarnedSub", "hari ini " + money(web.today_earned || 0));
    setText("toolsStatWorker", toolsNumLabel(accounts.length) + " akun");
    setText("toolsStatEarned", money(web.earned || 0));

    const paidMap = web.paid && typeof web.paid === "object" ? web.paid : {};
    const rates = Array.isArray(web.rates) ? web.rates : [];
    const sharePct = Number(web.share) || 0;
    const paidEntries = Object.keys(paidMap).map((action) => ({
      action: action,
      avg: Number(paidMap[action]) || 0,
    }));
    if (!paidEntries.length) {
      rates.forEach((rate) => {
        const lo = Number(rate && rate.min) || 0;
        const hi = Number(rate && rate.max) || 0;
        paidEntries.push({
          action: String((rate && rate.action) || ""),
          avg: hi ? ((lo + hi) / 2) : lo,
        });
      });
    }
    setText("toolsWorkerRatesMeta", paidEntries.length
      ? (paidEntries.length + " aksi · bagian " + sharePct + "%") : "—");
    if (paidEntries.length) {
      setHtml("toolsWorkerRates", paidEntries.map((entry) => {
        const label = TOOLS_WORKER_ACTION_LABEL[entry.action] || entry.action || "Aksi";
        const mine = entry.avg * sharePct / 100;
        return '<span class="tools-chip tools-chip-rate"><b>' + esc(label) +
          "</b><small>rata-rata " + esc(money(entry.avg)) + " · kamu " + esc(money(mine)) +
          "</small></span>";
      }).join(""));
    } else {
      setHtml("toolsWorkerRates", '<span class="tools-chip-empty">Rata-rata bayaran belum tersedia.</span>');
    }
    const levels = Array.isArray(web.levels) ? web.levels : [];
    setText("toolsWorkerLevelsMeta", levels.length
      ? (levels.length + " level · maks " + toolsNumLabel(web.max) + " tugas") : "—");
    const levelChips = levels.map((pair) => {
      const threshold = Array.isArray(pair) ? toolsInt(pair[0]) : 0;
      const share = Array.isArray(pair) ? toolsInt(pair[1]) : 0;
      return '<span class="tools-chip"><b>&ge; ' + esc(toolsNumLabel(threshold)) +
        '</b><small>' + esc(share + "%") + "</small></span>";
    });
    if (web.max) {
      levelChips.push('<span class="tools-chip"><b>Maks</b><small>' + esc(toolsNumLabel(web.max)) + " tugas</small></span>");
    }
    if (web.max_mb) {
      levelChips.push('<span class="tools-chip"><b>File</b><small>' + esc(toolsInt(web.max_mb)) + " MB</small></span>");
    }
    if (web.login_ttl) {
      levelChips.push('<span class="tools-chip"><b>Login</b><small>' + esc(toolsInt(web.login_ttl)) + " mnt</small></span>");
    }
    if (web.lock_hours) {
      levelChips.push('<span class="tools-chip"><b>Kunci</b><small>' + esc(toolsInt(web.lock_hours)) + " jam</small></span>");
    }
    const countKeys = Object.keys(counts).filter((k) => toolsInt(counts[k]) > 0);
    countKeys.forEach((key) => {
      const info = TOOLS_ACCOUNT_STATUS[key] || [key, "gray"];
      levelChips.push('<span class="tools-chip"><b>' + esc(toolsInt(counts[key])) + "</b><small>" + esc(info[0]) + "</small></span>");
    });
    setHtml("toolsWorkerLevels", levelChips.length
      ? levelChips.join("")
      : '<span class="tools-chip-empty">Level &amp; batas belum tersedia.</span>');

    const accountsEl = $("toolsWorkerAccounts");
    const emptyEl = $("toolsWorkerEmpty");
    const accountsMeta = $("toolsWorkerAccountsMeta");
    if (accountsMeta) {
      accountsMeta.textContent = accounts.length
        ? (accounts.length + " akun" + (web.accounts_truncated ? " (sebagian)" : "") + " · data pribadi disamarkan")
        : "0 akun";
    }
    if (accounts.length) {
      if (emptyEl) emptyEl.classList.add("hidden");
      const listHtml = accounts.map((acc) => {
        const status = String((acc && acc.status) || "");
        const statusInfo = TOOLS_ACCOUNT_STATUS[status] || [status || "Tidak diketahui", "gray"];
        const reason = TOOLS_REASON_LABEL[String(acc.reason_code || "")] || "";
        const buttons = [];
        const actionBtn = (act, cls) => {
          const disabled = actionBusy ? " disabled" : "";
          return '<button class="btn ' + cls + ' btn-sm tools-acc-btn" type="button" data-tools-act="' +
            esc(act) + '" data-tools-id="' + esc(toolsInt(acc.id)) + '" data-tools-label="' +
            esc(acc.label || ("Akun #" + toolsInt(acc.id))) + '"' + disabled + ">" +
            icon(TOOLS_ACTION_ICON[act] || "i-zap") + "<span>" + esc(TOOLS_ACTION_LABEL[act] || act) + "</span></button>";
        };
        if (acc.can_stop) buttons.push(actionBtn("pause", "btn-soft"));
        if (acc.can_resume) buttons.push(actionBtn("resume", "btn-soft"));
        if (acc.can_disconnect) buttons.push(actionBtn("disconnect", "btn-ghost"));
        if (acc.can_remove) buttons.push(actionBtn("remove", "btn-danger"));
        const metaParts = [toolsNumLabel(acc.tasks_total) + " tugas", money(acc.earned || 0)];
        if (Number(acc.lock_hours_left) > 0) metaParts.push("kunci " + acc.lock_hours_left + " jam");
        if (reason) metaParts.push(reason);
        return '<div class="tools-acc" data-tools-account="' + esc(toolsInt(acc.id)) + '">' +
          '<div class="tools-acc-main"><div class="tools-acc-name"><strong>' +
          esc(acc.label || ("Akun #" + toolsInt(acc.id))) + "</strong>" +
          '<span class="badge ' + esc(statusInfo[1]) + '">' + esc(statusInfo[0]) + "</span>" +
          (acc.country ? '<span class="tools-acc-country">' + esc(acc.country) + "</span>" : "") +
          '</div><div class="tools-acc-meta">' + esc(metaParts.join(" · ")) + "</div></div>" +
          '<div class="tools-acc-actions">' +
          (buttons.length ? buttons.join("") : '<span class="tools-acc-note">Tidak ada aksi tersedia</span>') +
          "</div></div>";
      }).join("");
      if (accountsEl) accountsEl.innerHTML = listHtml;
    } else {
      if (accountsEl) accountsEl.innerHTML = "";
      if (emptyEl) emptyEl.classList.remove("hidden");
    }
    setText("toolsWorkerHint", "Aksi akun dikirim ke PR.Social hanya setelah konfirmasi.");

    /* ---- Aplikasi Android ---- */
    const app = (snap.app && typeof snap.app === "object") ? snap.app : {};
    const surfApp = (snap.surf_app && typeof snap.surf_app === "object") ? snap.surf_app : {};
    setBadge("toolsAppBadge", app.on ? "AKTIF" : "NONAKTIF", app.on ? "green" : "gray");
    setText("toolsStatApp", app.on ? ("v" + (app.version || "?")) : "—");
    setText("toolsAppVersion", app.version ? ("v" + app.version) : "—");
    setText("toolsAppOn", app.on ? (app.linked ? "tertaut ke akun" : "belum tertaut") : "tidak aktif");
    setText("toolsAppPhones", toolsNumLabel(app.phone_count));
    setText("toolsAppPhonesSub", "batas " + toolsInt(app.phone_limit) + " ponsel");
    setText("toolsAppEarned", money(app.earned || 0));
    setText("toolsAppEarnedSub", "hari ini " + money(app.today || 0));
    setText("toolsAppSurfVersion", surfApp.version ? ("v" + surfApp.version) : "—");
    setText("toolsAppSurfSub", surfApp.open
      ? (surfApp.allowed ? ("terbuka · " + toolsInt(surfApp.tasks) + " tugas") : "dibatasi")
      : "tertutup");
    const devices = Array.isArray(surfApp.devices) ? surfApp.devices : [];
    const deviceCount = devices.length || toolsInt(surfApp.device_count);
    setText("toolsAppDevices", toolsNumLabel(deviceCount));
    setText("toolsAppDevicesSub", "maks " + toolsInt(surfApp.max_devices) + " perangkat · sinkron otomatis");
    const devicesEl = $("toolsAppDevicesList");
    const devicesEmptyEl = $("toolsAppDevicesEmpty");
    setText("toolsAppDevicesMeta", deviceCount
      ? (toolsNumLabel(deviceCount) + " terhubung · maks " + toolsInt(surfApp.max_devices))
      : "0 terhubung");
    if (devices.length) {
      if (devicesEmptyEl) devicesEmptyEl.classList.add("hidden");
      if (devicesEl) {
        devicesEl.innerHTML = devices.map((dev) => {
          const item = (dev && typeof dev === "object") ? dev : {};
          const kindRaw = String(item.kind || "").toLowerCase();
          const kindLabel = kindRaw === "android" ? "Android"
            : (kindRaw === "browser" ? "Browser" : (kindRaw ? kindRaw : "Perangkat"));
          const stateRaw = String(item.state || "").toLowerCase();
          const stateLabel = stateRaw === "active" ? "Aktif"
            : (stateRaw === "revoked" || stateRaw === "blocked" ? "Diblokir"
              : (stateRaw ? stateRaw : "Terhubung"));
          const stateCls = stateRaw === "active" ? "green"
            : ((stateRaw === "revoked" || stateRaw === "blocked") ? "red" : "gray");
          const title = String(item.model || item.os || kindLabel);
          const metaParts = [];
          if (item.os && item.os !== title) metaParts.push(String(item.os));
          if (item.version) metaParts.push("app v" + String(item.version));
          if (item.seen) metaParts.push("terakhir " + String(item.seen));
          if (item.country) metaParts.push(String(item.country));
          const earnParts = [];
          if (Number(item.today) > 0) earnParts.push("hari ini " + money(item.today));
          if (Number(item.week) > 0) earnParts.push("minggu " + money(item.week));
          return '<div class="tools-device" data-tools-device="' + esc(kindRaw || "device") + '">' +
            '<div class="tools-device-main"><div class="tools-device-name"><strong>' +
            esc(title) + '</strong><span class="badge ' + esc(stateCls) + '">' + esc(stateLabel) + "</span>" +
            '<span class="tools-device-kind">' + esc(kindLabel) + "</span></div>" +
            '<div class="tools-device-meta">' + esc(metaParts.join(" · ") || "Perangkat PR Surf") + "</div></div>" +
            (earnParts.length ? '<div class="tools-device-earn">' + esc(earnParts.join(" · ")) + "</div>" : "") +
            "</div>";
        }).join("");
      }
    } else {
      if (devicesEl) devicesEl.innerHTML = "";
      if (devicesEmptyEl) {
        devicesEmptyEl.textContent = deviceCount
          ? "Detail perangkat belum tersedia dari PR.Social (" + toolsNumLabel(deviceCount) + " terhubung)."
          : "Belum ada perangkat PR Surf yang terhubung.";
        devicesEmptyEl.classList.remove("hidden");
      }
    }
    setText("toolsAppLimits", toolsInt(app.phone_limit) + " ponsel · " + toolsInt(app.per_phone) + "/ponsel");
    setText("toolsAppHint", app.on
      ? ("Ganti perangkat maks tiap " + toolsInt(app.change_days) + " hari. Pasang hanya dari tautan resmi PR.Social.")
      : "Aplikasi Android sedang tidak aktif untuk akun ini.");
    const openApp = $("toolsOpenApp");
    if (openApp) {
      const appUrl = safeHttpUrl(app.url || "");
      if (appUrl) {
        openApp.href = appUrl;
        openApp.classList.remove("hidden");
      } else {
        openApp.classList.add("hidden");
      }
    }

    /* ---- meta ---- */
    let metaText = "";
    if (busy) metaText = "Memuat data Alat PR.Social…";
    else if (ok) {
      metaText = "Dimuat " + (snap.fetched_iso ? fmtIsoTime(snap.fetched_iso) : fmtClock(snap.fetched_at));
      if (snap.stale) metaText += " · data lama ditampilkan";
      metaText += " · sumber: halaman resmi PR.Social /tools";
      metaText += " · sesi web " + (snap.session_found ? "terdeteksi" : "belum ada");
      metaText += " · email/telepon/OTP tidak pernah ditampilkan";
    } else {
      metaText = err || "Belum dimuat — data Alat PR.Social akan diambil otomatis saat menu ini dibuka.";
    }
    const metaEl = $("toolsMeta");
    if (metaEl) metaEl.innerHTML = icon("i-info") + "<span>" + esc(metaText) + "</span>";
    state.tools.renderSig = sig;
  }

  async function loadToolsSnapshot(force, quiet) {
    if (state.tools.busy) return;
    state.tools.busy = true;
    state.tools.lastSyncAt = Date.now();
    const loadToken = force ? beginPageLoading("Memuat Alat PR.Social (read-only)…") : 0;
    if (force && state.data && state.view === "tools") renderTools(state.data);
    try {
      const res = force
        ? await api("/api/tools/snapshot?refresh=1")
        : await api("/api/tools/snapshot");
      const snap = res && res.tools ? res.tools : null;
      if (snap) {
        state.tools.data = snap;
        state.tools.loaded = true;
        state.tools.error = snap.error || "";
        if (snap.auto && typeof snap.auto === "object") state.tools.auto = snap.auto;
      }
      if (force && !quiet) {
        if (snap && snap.ok) toast("Alat PR.Social dimuat ulang (read-only)", "success");
        else if (snap && snap.error) toast("Gagal memuat Alat PR.Social: " + snap.error, "error");
      }
    } catch (err) {
      state.tools.error = (err && err.message) ? err.message : String(err);
      state.tools.loaded = true;
      if (state.tools.data) {
        state.tools.data = Object.assign({}, state.tools.data, {
          stale: true, warning: state.tools.error,
        });
      }
      if (force && !quiet) toast("Gagal memuat Alat PR.Social: " + state.tools.error, "error");
    } finally {
      state.tools.busy = false;
      if (state.data && state.view === "tools") renderTools(state.data);
      if (loadToken) await endPageLoading(loadToken, 600);
    }
  }

  function confirmToolsAccountAction(accId, action, label) {
    const actionName = TOOLS_ACTION_LABEL[action] || action || "Aksi";
    const safeLabel = String(label || ("Akun #" + accId));
    const messages = {
      pause: "Akun " + safeLabel + " akan dijeda di PR.Social. Tugas yang sedang berjalan diselesaikan lebih dulu.",
      resume: "Akun " + safeLabel + " akan dilanjutkan dan kembali mengambil tugas Web Worker.",
      disconnect: "Putuskan sambungan akun " + safeLabel + " dari Web Worker PR.Social? Kamu perlu menambahkannya lagi untuk memakai akun ini.",
      remove: "Hapus akun " + safeLabel + " dari daftar Web Worker PR.Social? Tindakan ini tidak bisa dibatalkan.",
    };
    openConfirm({
      title: actionName + " akun?",
      message: (messages[action] || ("Kirim aksi " + actionName + " untuk akun " + safeLabel + "?")) +
        " Aksi baru dikirim ke PR.Social setelah kamu konfirmasi.",
      confirmLabel: actionName,
      confirmIcon: TOOLS_ACTION_ICON[action] || "i-check",
      danger: action === "disconnect" || action === "remove",
      onConfirm: async () => { await performToolsAccountAction(accId, action, safeLabel); },
    });
  }

  async function performToolsAccountAction(accId, action, label) {
    if (state.tools.actionBusy) return;
    state.tools.actionBusy = true;
    state.tools.renderSig = "";
    if (state.data && state.view === "tools") renderTools(state.data);
    try {
      const res = await api("/api/tools/account-action", {
        method: "POST",
        body: JSON.stringify({ id: Number(accId), action: action, confirm: true }),
      });
      toast((res && res.message) || ((TOOLS_ACTION_LABEL[action] || "Aksi") + " akun dikirim ke PR.Social."), "success");
      await loadToolsSnapshot(true, true);
    } catch (err) {
      toast("Aksi akun gagal: " + ((err && err.message) ? err.message : String(err)), "error");
    } finally {
      state.tools.actionBusy = false;
      if (state.data && state.view === "tools") renderTools(state.data);
    }
  }

  /* ------------------------------ Penarikan / Wallet PR.Social ------------------------------ */

  const WALLET_METHOD_META = {
    usdt_bep20: { label: "USDT · BEP20", short: "USDT BEP20", net: "BNB Smart Chain (BEP20)", unit: "USDT", note: "Biaya jaringan dari PR.Social ditambahkan ke nominal." },
    usdt_ton: { label: "USDT · TON", short: "USDT TON", net: "TON", unit: "USDT", note: "Biaya jaringan dari PR.Social ditambahkan ke nominal." },
    usdt_trc20: { label: "USDT · TRC20", short: "USDT TRC20", net: "Tron (TRC20)", unit: "USDT", note: "Biaya jaringan dari PR.Social ditambahkan ke nominal." },
    trx: { label: "TRX · Tron", short: "TRX", net: "Tron", unit: "TRX", note: "Nilai tukar TRX dihitung saat penarikan dikirim." },
    toncoin: { label: "GRAM · TON", short: "GRAM TON", net: "TON", unit: "GRAM", note: "Nilai tukar GRAM/TON dihitung saat penarikan dikirim." },
    card_rub: { label: "Kartu Bank · RUB", short: "Kartu RUB", net: "Kartu bank", unit: "RUB", note: "Nominal kartu mengikuti kurs resmi saat penarikan." },
  };
  const WALLET_ADDR_PATTERNS = {
    usdt_bep20: /^0x[a-fA-F0-9]{40}$/,
    usdt_trc20: /^T[1-9A-HJ-NP-Za-km-z]{33}$/,
    trx: /^T[1-9A-HJ-NP-Za-km-z]{33}$/,
    toncoin: /^(?:[EU]Q[A-Za-z0-9_-]{46}|0:[a-fA-F0-9]{64})$/,
    usdt_ton: /^(?:[EU]Q[A-Za-z0-9_-]{46}|0:[a-fA-F0-9]{64})$/,
  };
  const WALLET_ADDR_HINT = {
    usdt_bep20: "Alamat BEP20 diawali 0x dan panjangnya 42 karakter.",
    usdt_trc20: "Alamat TRC20 diawali T dan panjangnya 34 karakter.",
    trx: "Alamat TRX diawali T dan panjangnya 34 karakter.",
    toncoin: "Alamat TON diawali UQ/EQ (48 karakter) atau 0: diikuti 64 hex.",
    usdt_ton: "Alamat TON diawali UQ/EQ (48 karakter) atau 0: diikuti 64 hex.",
    card_rub: "Nomor kartu 16–19 digit dan lolos pemeriksaan Luhn.",
  };
  const WALLET_GATE_TEXT = {
    restricted: "Akun dibatasi PR.Social — penarikan tidak tersedia.",
    paused: "Penarikan sedang dijeda sementara oleh PR.Social.",
    no_methods: "Tidak ada metode penarikan yang sedang terbuka.",
    email_unverified: "Email akun PR.Social belum terverifikasi — verifikasi dulu di situs resmi.",
    cooldown: "Masih masa jeda setelah penarikan sebelumnya ditolak.",
    waiting_limit: "Batas penarikan yang menunggu sudah tercapai.",
    below_minimum: "Saldo bebas di bawah minimum penarikan.",
  };
  const WALLET_STATE_META = {
    hold: ["Ditahan", "amber"],
    queue: ["Antrean", "cyan"],
    sending: ["Dikirim", "cyan"],
    paid: ["Dibayar", "green"],
    rejected: ["Ditolak", "red"],
    cancelled: ["Dibatalkan", "gray"],
    unknown: ["Tidak diketahui", "gray"],
  };
  const WALLET_TX_BASE = {
    usdt_bep20: "https://bscscan.com/tx/",
    trx: "https://tronscan.org/#/transaction/",
    usdt_trc20: "https://tronscan.org/#/transaction/",
    toncoin: "https://tonviewer.com/transaction/",
    usdt_ton: "https://tonviewer.com/transaction/",
  };

  function wdUsd(value) {
    const n = Number(value);
    return "$" + (isFinite(n) ? Math.max(0, n) : 0).toFixed(4);
  }
  function wdInt(value) {
    const n = Number(value);
    return isFinite(n) ? Math.max(0, Math.round(n)) : 0;
  }
  function wdMethodMeta(id) {
    const key = String(id || "").toLowerCase();
    if (WALLET_METHOD_META[key]) return WALLET_METHOD_META[key];
    return { label: (key || "—").toUpperCase(), short: (key || "—").toUpperCase(), net: "—", unit: "", note: "" };
  }
  function wdMethodLabel(id) { return wdMethodMeta(id).label; }
  function wdMethodFromSnapshot(snap, id) {
    const list = (snap && Array.isArray(snap.methods)) ? snap.methods : [];
    const key = String(id || "").toLowerCase();
    for (let i = 0; i < list.length; i++) {
      if (list[i] && String(list[i].id || "").toLowerCase() === key) return list[i];
    }
    return null;
  }
  function wdMaskAddress(value, method) {
    const raw = String(value || "").trim();
    if (!raw) return "";
    const mid = String(method || "").toLowerCase();
    const compactDigits = raw.replace(/[\s-]/g, "");
    if (mid === "card_rub" || (/^\d+$/.test(compactDigits) && compactDigits.length >= 12 && compactDigits.length <= 19)) {
      const digits = raw.replace(/\D/g, "");
      return digits.length >= 4 ? "•••• " + digits.slice(-4) : "••••";
    }
    const compact = raw.replace(/\s+/g, "");
    if (compact.length <= 10) return "••••";
    return compact.slice(0, 6) + "…" + compact.slice(-4);
  }
  function wdLuhnOk(digits) {
    let total = 0, dbl = false;
    for (let i = digits.length - 1; i >= 0; i--) {
      let v = digits.charCodeAt(i) - 48;
      if (dbl) { v *= 2; if (v > 9) v -= 9; }
      total += v; dbl = !dbl;
    }
    return total % 10 === 0;
  }
  function wdAddressError(method, value) {
    const mid = String(method || "").toLowerCase();
    const text = String(value || "").replace(/\s+/g, "");
    if (!text) return "Alamat payout wajib diisi.";
    if (text.length > 160) return "Alamat payout terlalu panjang.";
    if (mid === "card_rub") {
      const digits = text.replace(/-/g, "");
      if (!/^\d{16,19}$/.test(digits)) return WALLET_ADDR_HINT.card_rub;
      if (!wdLuhnOk(digits)) return "Nomor kartu tidak valid.";
      return "";
    }
    const re = WALLET_ADDR_PATTERNS[mid];
    if (re) return re.test(text) ? "" : (WALLET_ADDR_HINT[mid] || "Alamat payout tidak valid untuk metode ini.");
    if (!/^[A-Za-z0-9:_-]{6,160}$/.test(text)) return "Masukkan alamat payout yang valid.";
    return "";
  }
  function wdNewKey() {
    const chars = "abcdefghijklmnopqrstuvwxyz0123456789";
    const out = [];
    try {
      const buf = new Uint8Array(24);
      window.crypto.getRandomValues(buf);
      for (let i = 0; i < 24; i++) out.push(chars.charAt(buf[i] % 36));
      return out.join("");
    } catch (e) {
      for (let i = 0; i < 24; i++) out.push(chars.charAt(Math.floor(Math.random() * 36)));
      return out.join("");
    }
  }
  function wdFormKey(f) {
    return JSON.stringify([f.method || "", String(f.amount || "").trim()]);
  }
  function wdTouchForm(forceKey) {
    const f = state.wallet.form;
    const sig = wdFormKey(f);
    if (forceKey || sig !== state.wallet.keySig || !state.wallet.key) {
      state.wallet.key = wdNewKey();
      state.wallet.keySig = sig;
    }
  }
  function wdMethods(snap) {
    const out = [];
    const seen = {};
    const list = (snap && Array.isArray(snap.methods)) ? snap.methods : [];
    list.forEach((m) => {
      const id = String((m && m.id) || "").toLowerCase();
      if (!id || seen[id]) return;
      seen[id] = true;
      out.push({ id: id, open: true, snap: m });
    });
    const addrs = (snap && snap.addresses && typeof snap.addresses === "object") ? snap.addresses : {};
    Object.keys(addrs).forEach((id) => {
      const key = String(id || "").toLowerCase();
      if (!key || seen[key]) return;
      seen[key] = true;
      out.push({ id: key, open: false, snap: null });
    });
    return out;
  }
  function wdMethodFeePct(snap, methodId) {
    const m = wdMethodFromSnapshot(snap, methodId);
    if (m && m.fee_pct != null) return Number(m.fee_pct) || 0;
    const rules = (snap && snap.rules) || {};
    return Number(rules.fee_pct) || 0;
  }
  function wdFeePreview(snap, methodId, amount) {
    const v = Number(String(amount == null ? "" : amount).replace(",", "."));
    const m = wdMethodFromSnapshot(snap, methodId);
    if (!m || !isFinite(v) || v <= 0) return { ok: false, fee: 0, net: 0, min: m ? Number(m.min_effective || m.min || 0) : 0 };
    const pct = wdMethodFeePct(snap, methodId);
    const fix = Number(m.fee) || 0;
    const fee = Math.round(v * 10000 * (pct / 100)) / 10000 + fix;
    return { ok: true, fee: fee, net: Math.max(0, v - fee), min: Number(m.min_effective || m.min || 0) };
  }
  function wdGateReasonText(code, snap) {
    const gates = (snap && snap.gates) || {};
    const rules = (snap && snap.rules) || {};
    if (code === "cooldown" && rules.cooldown_until) return WALLET_GATE_TEXT.cooldown + " Sampai " + fmtIsoTime(rules.cooldown_until) + ".";
    if (code === "waiting_limit") return WALLET_GATE_TEXT.waiting_limit + " (" + wdInt(gates.pending) + "/" + wdInt(gates.wait_max) + " menunggu).";
    if (code === "below_minimum") return WALLET_GATE_TEXT.below_minimum + " Saldo bebas " + wdUsd(gates.free_balance) + ", minimum " + wdUsd(gates.min_withdraw) + ".";
    return WALLET_GATE_TEXT[code] || ("Penarikan diblokir: " + String(code || "tidak diketahui") + ".");
  }
  function wdStateBadge(stateCode) {
    const meta = WALLET_STATE_META[String(stateCode || "").toLowerCase()] || WALLET_STATE_META.unknown;
    return '<span class="badge ' + meta[1] + '">' + esc(meta[0]) + "</span>";
  }

  function wdAdoptSnapshot(snap) {
    if (!snap || !snap.ok) return;
    const methods = wdMethods(snap);
    const f = state.wallet.form;
    if (!f.method || !methods.some((m) => m.id === f.method)) {
      const firstOpen = methods.find((m) => m.open);
      f.method = firstOpen ? firstOpen.id : (methods.length ? methods[0].id : "");
      f.amount = "";
      wdTouchForm(true);
    }
    const cur = state.wallet.addrMethod;
    if (!cur || !methods.some((m) => m.id === cur)) {
      state.wallet.addrMethod = f.method || (methods.length ? methods[0].id : "");
    }
  }

  function wdRenderMethodCards(snap) {
    const methods = wdMethods(snap);
    const open = methods.filter((m) => m.open);
    const addrs = (snap && snap.addresses && typeof snap.addresses === "object") ? snap.addresses : {};
    const f = state.wallet.form;
    const pending = state.wallet.pendingAddr;
    const sig = JSON.stringify([
      snap ? [snap.ok, snap.error, snap.rules && snap.rules.fee_pct] : null,
      methods.map((m) => [m.id, m.open, m.snap ? [m.snap.min, m.snap.min_effective, m.snap.fee, m.snap.fee_pct] : null]),
      addrs,
      pending ? [pending.method, pending.address_masked] : null,
      f.method, !!state.wallet.actionBusy,
    ]);
    if (sig === state.wallet.methodSig) return;
    state.wallet.methodSig = sig;

    const sel = $("walletMethod");
    if (sel) {
      sel.innerHTML = methods.length
        ? methods.map((m) => '<option value="' + esc(m.id) + '"' + (m.open ? "" : " disabled") + ">" +
            esc(wdMethodLabel(m.id) + (m.open ? "" : " — belum terbuka")) + "</option>").join("")
        : '<option value="">Belum ada metode</option>';
      sel.disabled = !open.length || !!state.wallet.actionBusy;
      if (f.method && open.some((m) => m.id === f.method)) sel.value = f.method;
    }

    const list = $("walletMethodList");
    if (!list) return;
    if (!snap || !snap.ok) {
      list.innerHTML = '<div class="wd-inline-empty">' + esc(snap ? (snap.error || "Metode penarikan belum bisa dimuat.") : "Metode penarikan belum dimuat.") + "</div>";
      return;
    }
    if (!open.length) {
      list.innerHTML = '<div class="wd-inline-empty">Belum ada metode penarikan yang terbuka di PR.Social.</div>';
      return;
    }
    list.innerHTML = open.map((m) => {
      const meta = wdMethodMeta(m.id);
      const mSnap = m.snap || {};
      const min = mSnap.min_effective != null ? mSnap.min_effective : mSnap.min;
      const bits = [];
      if (meta.net && meta.net !== "—") bits.push(meta.net);
      if (min != null) bits.push("min " + wdUsd(min));
      const fee = Number(mSnap.fee) || 0;
      const pct = mSnap.fee_pct != null ? Number(mSnap.fee_pct) || 0 : Number((snap.rules || {}).fee_pct) || 0;
      if (fee > 0) bits.push("biaya " + wdUsd(fee) + (pct > 0 ? " + " + pct + "%" : ""));
      else if (pct > 0) bits.push("biaya " + pct + "%");
      const saved = addrs[m.id];
      const isPending = !!(pending && pending.method === m.id);
      let stateCls = "is-missing";
      let stateText = "Belum ada";
      if (isPending) { stateCls = "is-pending"; stateText = "Kode"; }
      else if (saved && saved.review) { stateCls = "is-pending"; stateText = "Ditinjau"; }
      else if (saved && saved.refused) { stateCls = "is-bad"; stateText = "Ditolak"; }
      else if (saved) { stateCls = "is-ready"; stateText = "Siap"; }
      const on = f.method === m.id;
      return '<button class="wd-method-card' + (on ? " on" : "") + '" type="button" role="radio" aria-checked="' +
        (on ? "true" : "false") + '" data-wallet-method="' + esc(m.id) + '"' +
        (state.wallet.actionBusy ? " disabled" : "") + '>' +
        '<span class="wd-method-radio" aria-hidden="true"></span>' +
        '<span class="wd-method-body"><span class="wd-method-top"><strong>' + esc(meta.label) + '</strong>' +
        '<span class="wd-method-state ' + stateCls + '">' + esc(stateText) + "</span></span>" +
        '<small>' + esc(bits.join(" · ")) + "</small></span></button>";
    }).join("");
  }

  function syncWalletFormUI() {
    const snap = state.wallet.data;
    const f = state.wallet.form;
    const actBusy = !!state.wallet.actionBusy;
    const addrBusy = !!state.wallet.addrBusy;
    const amountEl = $("walletAmount");
    const maxBtn = $("walletMaxBtn");
    const submitBtn = $("walletWithdrawBtn");
    const feeHint = $("walletFeeHint");
    const note = $("walletFormNote");
    const ok = !!(snap && snap.ok);
    const gates = (snap && snap.gates) || {};
    const addrs = (snap && snap.addresses && typeof snap.addresses === "object") ? snap.addresses : {};
    const method = String(f.method || "").toLowerCase();
    const saved = method ? addrs[method] : null;
    const pending = state.wallet.pendingAddr && state.wallet.pendingAddr.method === method
      ? state.wallet.pendingAddr : null;
    const canReq = ok && !!gates.can_request && !actBusy;
    const canAddr = ok && !addrBusy;
    const methods = wdMethods(snap);
    const openIds = {};
    methods.forEach((m) => { if (m.open) openIds[m.id] = true; });
    const methodOpen = !!openIds[method];
    const meta = wdMethodMeta(method);
    const setText = (id, value) => { const el = $(id); if (el) el.textContent = String(value); };
    const setHtml = (id, html) => { const el = $(id); if (el) el.innerHTML = html; };

    wdRenderMethodCards(snap);
    if (amountEl) {
      amountEl.disabled = !canReq;
      if (amountEl.value !== (f.amount || "")) amountEl.value = f.amount || "";
    }
    if (maxBtn) maxBtn.disabled = !canReq || (Number(gates.free_balance) < Number(gates.min_withdraw));

    const savedWrap = $("walletSavedAddrWrap");
    const emptyWrap = $("walletPayoutEmpty");
    const showSaved = !!(saved || pending);
    if (savedWrap) savedWrap.classList.toggle("hidden", !showSaved);
    if (emptyWrap) emptyWrap.classList.toggle("hidden", showSaved || !snap);
    setText("walletPayoutMethod", meta.label);
    setText("walletPayoutEmptyMethod", meta.label);
    if (showSaved) {
      setText("walletSavedAddrMasked", saved ? (saved.address_masked || "—")
        : (pending && pending.address_masked ? pending.address_masked : "—"));
      const badges = [];
      if (saved && saved.review) badges.push('<span class="badge amber">Ditinjau</span>');
      if (saved && saved.refused) badges.push('<span class="badge red">Ditolak</span>');
      if (saved && saved.used) badges.push('<span class="badge cyan">Pernah dipakai</span>');
      if (pending) badges.push('<span class="badge purple">Menunggu kode</span>');
      if (!methodOpen) badges.push('<span class="badge gray">Belum terbuka</span>');
      setHtml("walletSavedAddrBadges", badges.join(""));
      const actions = [];
      if (pending) {
        actions.push('<button class="btn btn-primary btn-sm wd-addr-btn" type="button" data-wallet-addr-code="' + esc(method) + '"' + (addrBusy ? " disabled" : "") + ">Masukkan Kode</button>");
        actions.push('<button class="btn btn-ghost btn-sm wd-addr-btn" type="button" data-wallet-addr-cancel="' + esc(method) + '"' + (addrBusy ? " disabled" : "") + ">Batalkan</button>");
      } else if (saved && methodOpen) {
        actions.push('<button class="btn btn-soft btn-sm wd-addr-btn" type="button" data-wallet-addr-edit="' + esc(method) + '"' + (canAddr && !actBusy ? "" : " disabled") + ">Ganti</button>");
      }
      setHtml("walletSavedAddrActions", actions.join(""));
      let sNote = "Penarikan memakai alamat tersimpan ini; alamat lengkap hanya dibaca server saat konfirmasi.";
      if (pending) {
        sNote = "Kode 6 digit sudah dikirim ke email PR.Social untuk alamat baru " +
          (pending.address_masked || "—") + "." +
          (pending.former && pending.until ? " Email akun baru diubah, jadi kode dikirim ke email lama sampai " + fmtIsoTime(pending.until) + "." : "") +
          " Alamat tersimpan tetap dipakai sampai alamat baru diverifikasi.";
      } else if (saved && saved.review) {
        sNote = "Alamat ini masih dalam peninjauan PR.Social; payout bisa menunggu sampai lolos peninjauan.";
      } else if (saved && saved.refused) {
        sNote = "Alamat ini sebelumnya ditolak PR.Social — pertimbangkan mengganti alamat.";
      } else if (saved && saved.used) {
        sNote = "Alamat tersimpan ini pernah dipakai untuk payout.";
      }
      setText("walletSavedAddrNote", sNote);
      setHtml("walletPayoutEmptyActions", "");
      setHtml("walletPayoutEmptyBadges", "");
      const emptyTitle = $("walletPayoutEmptyTitle");
      if (emptyTitle) emptyTitle.textContent = "Belum ada alamat payout";
    } else {
      setHtml("walletSavedAddrBadges", "");
      setHtml("walletSavedAddrActions", "");
      setText("walletSavedAddrMasked", "—");
      setHtml("walletPayoutEmptyBadges", methodOpen ? "" : '<span class="badge gray">Belum terbuka</span>');
      const addBtn = methodOpen
        ? '<button class="btn btn-primary btn-sm wd-addr-btn" type="button" data-wallet-addr-edit="' + esc(method) + '"' + (canAddr && !actBusy ? "" : " disabled") + ">Tambah Alamat</button>"
        : "";
      setHtml("walletPayoutEmptyActions", addBtn);
      let eNote = "Belum ada alamat payout untuk metode ini.";
      if (!ok) eNote = "Data Wallet PR.Social belum dimuat.";
      else if (!method) eNote = "Belum ada metode penarikan yang tersedia.";
      else if (!methodOpen) eNote = "Metode ini belum terbuka di PR.Social.";
      else eNote = "Tambahkan alamat payout " + meta.label + " dulu sebelum menarik.";
      setText("walletPayoutEmptyTitle", eNote);
      setText("walletSavedAddrNote", methodOpen && ok
        ? "Alamat lengkap hanya dikirim ke PR.Social; setelah tersimpan, penarikan otomatis memakainya."
        : "Pilih metode yang terbuka lalu tambahkan alamat payout.");
    }

    if (snap && snap.ok) {
      const m = wdMethodFromSnapshot(snap, method);
      const minEff = m ? Number(m.min_effective != null ? m.min_effective : m.min) || 0 : 0;
      const prev = wdFeePreview(snap, method, f.amount);
      const hasAmount = String(f.amount || "").trim() !== "";
      let hint = "";
      if (m) {
        hint = "Minimal " + wdUsd(minEff);
        if (hasAmount && prev.ok) {
          hint += " · Biaya " + wdUsd(prev.fee) + " · Diterima " + wdUsd(prev.net);
        } else if (Number(m.fee) > 0 || wdMethodFeePct(snap, method) > 0) {
          hint += " · Biaya " + wdUsd(Number(m.fee) || 0) + (wdMethodFeePct(snap, method) ? " + " + wdMethodFeePct(snap, method) + "%" : "");
        }
        hint += " · " + ((WALLET_METHOD_META[method] && WALLET_METHOD_META[method].note) || "Nilai tukar bisa berubah saat dikirim.");
      } else {
        hint = "Pilih metode penarikan yang tersedia.";
      }
      if (feeHint) feeHint.textContent = hint;
    } else if (feeHint) {
      feeHint.textContent = "Minimal penarikan dan biaya akan muncul setelah data Wallet dimuat.";
    }

    const ck = wdWithdrawCheck(snap, f);
    let check = "";
    let checkErr = false;
    let checkOk = false;
    if (!snap) check = "Memuat data Wallet PR.Social…";
    else if (!snap.ok) {
      check = snap.error || "Wallet PR.Social belum bisa dimuat.";
      checkErr = true;
    } else if (!gates.can_request) {
      const reasons = Array.isArray(gates.reasons) ? gates.reasons : [];
      check = reasons.length ? wdGateReasonText(reasons[0], snap) : "Penarikan sedang tidak tersedia.";
    } else if (!method) check = "Belum ada metode penarikan.";
    else if (pending) {
      check = "Selesaikan verifikasi kode alamat payout dulu.";
      checkErr = true;
    } else if (!saved) {
      check = "Tambahkan alamat payout " + meta.label + " dulu sebelum menarik.";
      checkErr = hasAmountFor(f);
    } else if (!hasAmountFor(f)) check = "Isi nominal USD, contoh 2.50.";
    else if (ck.error) {
      check = ck.error;
      checkErr = true;
    } else {
      check = "Siap ditinjau · metode " + wdMethodLabel(method) + " · konfirmasi diperlukan.";
      checkOk = true;
    }
    if (note) {
      note.textContent = check;
      note.classList.toggle("is-error", checkErr);
      note.classList.toggle("is-ok", checkOk);
    }
    if (submitBtn) {
      const blocked = !!pending || !saved || !!ck.error;
      submitBtn.disabled = !ok || !gates.can_request || actBusy || blocked;
      const label = submitBtn.querySelector("span");
      if (label) label.textContent = actBusy ? "Mengirim…" : "Tinjau & Tarik";
    }
    if (snap && snap.ok) {
      const sub = $("walletWithdrawSub");
      if (sub) sub.textContent = "Metode " + wdMethodLabel(method) + " · saldo bisa ditarik " + wdUsd(snap.withdrawable) + ".";
    }
  }
  function hasAmountFor(f) {
    return String((f && f.amount) || "").replace(",", ".").trim() !== "";
  }
  function wdWithdrawCheck(snap, f) {
    const out = { ok: false, error: "", value: 0, amountRaw: "", method: "", meta: null, useSaved: true, saved: null, fee: 0, net: 0, min: 0 };
    if (!snap || !snap.ok) { out.error = (snap && snap.error) || "Wallet PR.Social belum dimuat."; return out; }
    const gates = snap.gates || {};
    if (!gates.can_request) {
      const reasons = Array.isArray(gates.reasons) ? gates.reasons : [];
      out.error = reasons.length ? wdGateReasonText(reasons[0], snap) : "Penarikan sedang tidak tersedia.";
      return out;
    }
    const method = String(f.method || "").toLowerCase();
    const m = wdMethodFromSnapshot(snap, method);
    if (!m) { out.error = "Pilih metode penarikan yang tersedia."; return out; }
    const pending = state.wallet.pendingAddr;
    if (pending && pending.method === method) {
      out.error = "Selesaikan verifikasi kode alamat payout dulu.";
      return out;
    }
    const saved = (snap.addresses && typeof snap.addresses === "object") ? snap.addresses[method] : null;
    if (!saved) {
      out.error = "Belum ada alamat payout untuk metode ini — tambahkan dulu lewat tombol Tambah Alamat.";
      return out;
    }
    const amountRaw = String(f.amount || "").replace(",", ".").trim();
    if (!amountRaw) { out.error = "Nominal penarikan wajib diisi."; return out; }
    if (!/^\d+(\.\d{1,2})?$/.test(amountRaw)) {
      out.error = "Masukkan nominal dolar dengan maksimal 2 desimal, contoh 2.50.";
      return out;
    }
    const v = Number(amountRaw);
    const minEff = Number(m.min_effective != null ? m.min_effective : m.min) || 0;
    if (!isFinite(v) || v <= 0) { out.error = "Nominal penarikan harus lebih dari 0."; return out; }
    if (v < minEff - 1e-9) {
      out.error = "Minimal penarikan " + wdMethodLabel(method) + " adalah " + wdUsd(minEff) + ".";
      return out;
    }
    if (v > Number(snap.balance) + 1e-9) {
      out.error = "Saldo total " + wdUsd(snap.balance) + " — masukkan nominal sebesar itu atau kurang.";
      return out;
    }
    if (v > Number(snap.withdrawable) + 1e-9) {
      const locks = snap.locks || {};
      let extra = "";
      if (Number(locks.sw) > 0) extra = " Sebagian penghasilan akun bermasalah masih ditahan PR.Social.";
      else if (Number(locks.fresh) > 0) extra = " Sebagian penghasilan akun baru masih ditahan sementara.";
      else if (Number(locks.promo) > 0) extra = " Bonus baru bisa ditarik setelah payout pertama.";
      else if (Number(locks.card) > 0) extra = " Dana dari kartu belum bisa ditarik.";
      out.error = "Saldo yang bisa ditarik saat ini " + wdUsd(snap.withdrawable) + "." + extra;
      return out;
    }
    const fee = wdFeePreview(snap, method, amountRaw);
    out.ok = true;
    out.value = v;
    out.amountRaw = amountRaw;
    out.method = method;
    out.meta = m;
    out.saved = saved;
    out.fee = fee.fee;
    out.net = fee.net;
    out.min = minEff;
    return out;
  }

  function renderWallet(data) {
    const snap = state.wallet.data;
    const busy = !!state.wallet.busy;
    const actBusy = !!state.wallet.actionBusy;
    const addrBusy = !!state.wallet.addrBusy;
    const err = String(state.wallet.error || (snap && (snap.error || snap.warning)) || "");
    const sig = JSON.stringify([
      snap ? [snap.fetched_at, snap.stale, snap.warning, snap.error, snap.ok, snap.session_found,
             snap.balance, snap.withdrawable, snap.locks, snap.gates, snap.methods, snap.addresses,
             snap.payouts, snap.history, snap.rules, snap.sw_hold, snap.fresh_hold, snap.fresh_hold && snap.fresh_hold.rows] : null,
      busy, actBusy, addrBusy, err, state.wallet.lastResult,
      state.wallet.form.method, state.wallet.addrSource,
      state.wallet.addrEditor, state.wallet.addrMethod, state.wallet.pendingAddr,
    ]);
    const setText = (id, value) => { const el = $(id); if (el) el.textContent = String(value); };
    const setBadge = (id, text, cls) => {
      const el = $(id);
      if (!el) return;
      el.textContent = text;
      el.className = "badge " + (cls || "gray");
    };
    const setHtml = (id, html) => { const el = $(id); if (el) el.innerHTML = html; };

    const refreshBtn = $("walletRefreshBtn");
    if (refreshBtn) {
      refreshBtn.disabled = busy;
      refreshBtn.classList.toggle("is-syncing", busy);
      refreshBtn.setAttribute("aria-busy", busy ? "true" : "false");
    }
    const alertBox = $("walletAlert");
    const showAlert = (msg, warn) => {
      if (!alertBox) return;
      if (msg) {
        alertBox.classList.remove("hidden");
        alertBox.classList.toggle("alert-warning", !!warn);
        alertBox.classList.toggle("alert-danger", !warn);
        setText("walletAlertTitle", warn ? "Sebagian data Wallet PR.Social perlu dicek." : "Gagal memuat Wallet PR.Social.");
        setText("walletAlertText", msg);
      } else {
        alertBox.classList.add("hidden");
      }
    };

    if (!snap) {
      setBadge("walletSessionBadge", "SESI —", "gray");
      setBadge("walletStateBadge", busy ? "MEMUAT" : "BELUM DIMUAT", busy ? "cyan" : "gray");
      setBadge("walletGateBadge", "—", "gray");
      setBadge("walletAddrBadge", "—", "gray");
      setBadge("walletHistoryBadge", "—", "gray");
      setText("walletHeroNote", busy ? "Mengambil data read-only dari PR.Social…" : "Read-only sampai kamu konfirmasi");
      ["walletStatBalance", "walletStatWithdrawable", "walletStatLocked", "walletStatMin", "walletStatPending"].forEach((id) => setText(id, "—"));
      setHtml("walletGateBox", '<div class="wd-gate-line"><span class="wd-gate-dot"></span><span>' + esc(busy ? "Memuat status penarikan…" : "Belum dimuat.") + "</span></div>");
      setHtml("walletLockGrid", "");
      setHtml("walletHoldDetails", "");
      setHtml("walletAddressList", '<div class="wd-inline-empty">' + esc(busy ? "Memuat alamat payout…" : "Belum dimuat.") + "</div>");
      setHtml("walletHistoryCounts", "");
      setHtml("walletHistoryBody", "");
      const empty = $("walletHistoryEmpty");
      if (empty) { empty.classList.remove("hidden"); const h = empty.querySelector("h3"); if (h) h.textContent = busy ? "Memuat riwayat payout…" : "Belum dimuat"; }
      const more = $("walletHistoryMore");
      if (more) more.classList.add("hidden");
      setHtml("walletWithdrawResult", "");
      const resBox = $("walletWithdrawResult");
      if (resBox) resBox.classList.add("hidden");
      if (err) showAlert(err, false); else showAlert("", false);
      const meta = $("walletMeta");
      if (meta) meta.innerHTML = icon("i-info") + "<span>" + esc(busy ? "Memuat Wallet PR.Social (read-only)…" : "Belum dimuat — data Wallet PR.Social diambil otomatis saat menu ini dibuka.") + "</span>";
      syncWalletFormUI();
      state.wallet.renderSig = sig;
      return;
    }
    if (sig === state.wallet.renderSig) return;

    const site = String(snap.site_url || "https://pr.social").replace(/\/+$/, "");
    const walletUrl = safeHttpUrl(snap.wallet_url || (site + "/wallet")) || "https://pr.social/wallet";
    ["walletOpenSite", "walletOpenAddrSite"].forEach((id) => {
      const link = $(id);
      if (link) link.href = walletUrl;
    });

    const ok = !!snap.ok;
    setBadge("walletSessionBadge",
      !snap.session_found ? "SESI BELUM ADA" : (ok ? "SESI OK" : "SESI ERROR"),
      !snap.session_found ? "red" : (ok ? "green" : "amber"));
    setBadge("walletStateBadge",
      ok ? (snap.stale ? "DATA LAMA" : "TERHUBUNG") : "GAGAL",
      ok ? (snap.stale ? "amber" : "green") : "red");
    let heroNote = "Read-only sampai kamu konfirmasi";
    if (ok) {
      heroNote = "Read-only · diperbarui " +
        (snap.fetched_iso ? fmtIsoTime(snap.fetched_iso) : fmtClock(snap.fetched_at)) +
        (snap.stale ? " · data terakhir" : "") +
        " · konfirmasi wajib untuk aksi nyata";
    } else if (busy) {
      heroNote = "Memuat data Wallet PR.Social…";
    }
    setText("walletHeroNote", heroNote);

    setText("walletStatBalance", ok ? wdUsd(snap.balance) : "—");
    setText("walletStatWithdrawable", ok ? wdUsd(snap.withdrawable) : "—");
    const locks = snap.locks || {};
    setText("walletStatLocked", ok ? wdUsd(locks.total) : "—");
    setText("walletStatMin", ok ? wdUsd(snap.min_withdraw) : "—");
    const payouts = snap.payouts || {};
    const waiting = payouts.waiting || {};
    const pending = wdInt(payouts.pending);
    const waitMax = wdInt((snap.rules || {}).wait_max);
    setText("walletStatPending", ok ? (pending + (waitMax ? "/" + waitMax : "") + " · " + wdUsd(waiting.sum)) : "—");

    if (snap.warning) showAlert(snap.warning, true);
    else if (!ok) showAlert(snap.error || "Gagal memuat Wallet PR.Social.", false);
    else showAlert("", false);

    /* ---- gates ---- */
    const gates = snap.gates || {};
    const reasons = Array.isArray(gates.reasons) ? gates.reasons : [];
    const gateOk = ok && !!gates.can_request;
    setBadge("walletGateBadge", !ok ? "GAGAL" : (gateOk ? "SIAP DITARIK" : "TERBLOKIR"), !ok ? "red" : (gateOk ? "green" : "amber"));
    const rules = snap.rules || {};
    let gateHtml = "";
    if (!ok) {
      gateHtml = '<div class="wd-gate-line is-bad"><span class="wd-gate-dot"></span><span>' + esc(snap.error || "Wallet PR.Social belum bisa dimuat.") + "</span></div>";
    } else if (gateOk) {
      gateHtml = '<div class="wd-gate-line is-ok"><span class="wd-gate-dot"></span><span><strong>Siap ditarik.</strong> Saldo bisa ditarik ' + esc(wdUsd(snap.withdrawable)) + " · minimum " + esc(wdUsd(snap.min_withdraw)) + ".</span></div>";
    } else {
      gateHtml = reasons.map((code) =>
        '<div class="wd-gate-line is-warn"><span class="wd-gate-dot"></span><span>' + esc(wdGateReasonText(code, snap)) + "</span></div>"
      ).join("") || '<div class="wd-gate-line is-warn"><span class="wd-gate-dot"></span><span>Penarikan sedang tidak tersedia.</span></div>';
    }
    const prob = rules.problem;
    if (prob) {
      const probBits = [];
      if (prob.kind) probBits.push("Jenis: " + prob.kind);
      if (prob.net) probBits.push("Jaringan: " + prob.net);
      if (prob.has_return) probBits.push("Ada penghasilan yang perlu dikembalikan/diselesaikan.");
      gateHtml += '<div class="wd-gate-line is-warn"><span class="wd-gate-dot"></span><span>Masalah akun terdeteksi — ' + esc(probBits.join(" · ")) + "</span></div>";
    }
    if (ok) {
      const extraBits = [];
      if (rules.paused) extraBits.push("Penarikan dijeda PR.Social");
      if (rules.cooldown_until && gates.cooldown_active) extraBits.push("Cooldown sampai " + fmtIsoTime(rules.cooldown_until));
      if (rules.wait_max) extraBits.push("Maks " + wdInt(rules.wait_max) + " menunggu · saat ini " + pending);
      if (rules.hold_minutes || rules.hold_hours) extraBits.push("Ditahan " + (rules.hold_minutes || Math.round((rules.hold_hours || 0) * 60)) + " menit");
      if (rules.fee_pct) extraBits.push("Biaya " + rules.fee_pct + "%");
      if (!gates.email_ok) extraBits.push("Email belum terverifikasi");
      if (extraBits.length) {
        gateHtml += '<div class="wd-gate-sub">' + esc(extraBits.join(" · ")) + "</div>";
      }
    }
    setHtml("walletGateBox", gateHtml);

    /* ---- locks ---- */
    const lockItems = [
      ["Kartu", locks.card, "Dana isi kartu"],
      ["Promo", locks.promo, "Bonus belum cair"],
      ["Akun bermasalah", locks.sw, "SW hold"],
      ["Akun baru", locks.fresh, "Fresh hold"],
    ];
    setText("walletLocksMeta", ok ? ("Total ditahan " + wdUsd(locks.total)) : "—");
    setHtml("walletLockGrid", lockItems.map((it) =>
      '<div class="wd-lock-item' + (Number(it[1]) > 0 ? " has-amt" : "") + '"><span>' + esc(it[0]) + "</span><strong>" + esc(ok ? wdUsd(it[1]) : "—") + "</strong><small>" + esc(it[2]) + "</small></div>"
    ).join(""));
    let holdHtml = "";
    const swDays = (snap.sw_hold && Array.isArray(snap.sw_hold.days)) ? snap.sw_hold.days : [];
    if (swDays.length) {
      holdHtml += '<div class="wd-hold-group"><div class="wd-list-head"><strong>Ditahan akun bermasalah per hari</strong><span>' + esc(wdUsd(snap.sw_hold.total)) + "</span></div><div class=\"wd-hold-rows\">" +
        swDays.slice(0, 12).map((d) =>
          '<div class="wd-hold-row"><span>' + esc(d.day || "—") + "</span><b>" + esc(wdUsd(d.amount)) + "</b><small>" + (d.free_at ? ("lepas " + esc(fmtFreeAt(d.free_at))) : "menunggu") + "</small></div>"
        ).join("") + "</div></div>";
    }
    const freshRows = (snap.fresh_hold && Array.isArray(snap.fresh_hold.rows)) ? snap.fresh_hold.rows : [];
    if (freshRows.length) {
      holdHtml += '<div class="wd-hold-group"><div class="wd-list-head"><strong>Ditahan akun baru</strong><span>' + esc(wdUsd(snap.fresh_hold.total)) + "</span></div><div class=\"wd-hold-rows\">" +
        freshRows.slice(0, 12).map((r) => {
          const st = r.state === "gone" ? "tidak dibayar" : (r.until ? ("sampai " + fmtFreeAt(r.until)) : "diperiksa");
          return '<div class="wd-hold-row"><span>@' + esc(r.username_masked || "•••") + "</span><b>" + esc(wdUsd(r.amount)) + "</b><small>" + esc(st) + "</small></div>";
        }).join("") + "</div></div>";
    }
    if (!holdHtml && ok) {
      holdHtml = '<div class="wd-inline-empty">Tidak ada rincian dana ditahan per hari saat ini.</div>';
    }
    setHtml("walletHoldDetails", holdHtml);

    /* ---- result ---- */
    const resBox = $("walletWithdrawResult");
    if (resBox) {
      const lr = state.wallet.lastResult;
      if (lr) {
        resBox.classList.remove("hidden");
        resBox.classList.toggle("is-ok", !!lr.ok);
        resBox.classList.toggle("is-bad", !lr.ok);
        if (lr.ok) {
          resBox.innerHTML = '<div class="wd-result-head">' + icon("i-check") + "<strong>Permintaan penarikan terkirim</strong></div>" +
            '<div class="wd-result-copy">' + esc(lr.message || "Permintaan penarikan dikirim ke PR.Social.") +
            (lr.withdrawalId ? " · ID " + esc(lr.withdrawalId) : "") +
            " · Nominal " + esc(wdUsd(lr.requestedAmount != null ? lr.requestedAmount : lr.amount)) +
            " · Metode " + esc(wdMethodLabel(lr.method)) +
            (lr.wallet_address_masked ? " · Alamat " + esc(lr.wallet_address_masked) : "") +
            (lr.holdUntil ? " · Ditahan sampai " + esc(fmtIsoTime(lr.holdUntil)) : "") + "</div>";
        } else {
          resBox.innerHTML = '<div class="wd-result-head">' + icon("i-alert") + "<strong>Penarikan belum berhasil</strong></div>" +
            '<div class="wd-result-copy">' + esc(lr.error || "Permintaan penarikan gagal.") + "</div>";
        }
      } else {
        resBox.classList.add("hidden");
        resBox.innerHTML = "";
      }
    }

    /* ---- address list ---- */
    const methods = wdMethods(snap);
    const addrs = (snap.addresses && typeof snap.addresses === "object") ? snap.addresses : {};
    const pendingAddr = state.wallet.pendingAddr;
    let addrHtml = "";
    if (!methods.length) {
      addrHtml = '<div class="wd-inline-empty">Belum ada metode payout yang terbuka.</div>';
    } else {
      addrHtml = methods.map((m) => {
        const meta = wdMethodMeta(m.id);
        const saved = addrs[m.id];
        const isPending = !!(pendingAddr && pendingAddr.method === m.id);
        let status = "";
        if (saved && saved.review) status += '<span class="badge amber">Ditinjau</span>';
        if (saved && saved.refused) status += '<span class="badge red">Ditolak</span>';
        if (saved && saved.used) status += '<span class="badge cyan">Pernah dipakai</span>';
        if (isPending) status += '<span class="badge purple">Menunggu kode</span>';
        if (!m.open) status += '<span class="badge gray">Belum terbuka</span>';
        const actions = [];
        if (isPending) {
          actions.push('<button class="btn btn-primary btn-sm wd-addr-btn" type="button" data-wallet-addr-code="' + esc(m.id) + '">Kode</button>');
          actions.push('<button class="btn btn-ghost btn-sm wd-addr-btn" type="button" data-wallet-addr-cancel="' + esc(m.id) + '"' + (addrBusy ? " disabled" : "") + ">Batalkan</button>");
        } else {
          actions.push('<button class="btn btn-soft btn-sm wd-addr-btn" type="button" data-wallet-addr-edit="' + esc(m.id) + '"' + (m.open ? "" : " disabled") + ">" + (saved ? "Ganti" : "Tambah") + "</button>");
          if (saved && saved.review) {
            actions.push('<button class="btn btn-ghost btn-sm wd-addr-btn" type="button" data-wallet-addr-cancel="' + esc(m.id) + '"' + (addrBusy ? " disabled" : "") + ">Batalkan</button>");
          }
        }
        const masked = saved ? (saved.address_masked || "—") : "Belum ada alamat tersimpan";
        return '<div class="wd-addr-row' + (saved ? "" : " is-empty") + '">' +
          '<div class="wd-addr-main"><div class="wd-addr-top"><strong>' + esc(meta.label) + "</strong>" + status + "</div>" +
          '<code class="wd-addr-value">' + esc(masked) + "</code>" +
          '<small class="wd-addr-sub">' + esc(meta.net || "") + (m.open && m.snap ? " · min " + wdUsd(m.snap.min_effective != null ? m.snap.min_effective : m.snap.min) : "") + "</small></div>" +
          '<div class="wd-addr-actions">' + actions.join("") + "</div></div>";
      }).join("");
    }
    setHtml("walletAddressList", addrHtml);
    const addrCount = Object.keys(addrs).length;
    setBadge("walletAddrBadge", ok ? (addrCount + "/" + methods.length + " TERSIMPAN") : "—", addrCount > 0 ? "green" : "gray");

    /* ---- address editor + code box ---- */
    const editor = $("walletAddrEditor");
    const addrInput = $("walletAddrInput");
    const addrSaveBtn = $("walletAddrSaveBtn");
    const addrCloseBtn = $("walletAddrCloseEditorBtn");
    const codeBox = $("walletAddrCodeBox");
    const editing = !!state.wallet.addrEditor || !!pendingAddr;
    const am = String((pendingAddr && pendingAddr.method) || state.wallet.addrMethod || state.wallet.form.method || "").toLowerCase();
    const savedForAm = am ? addrs[am] : null;
    const metaForAm = wdMethodMeta(am);
    if (editor) {
      editor.classList.toggle("is-visible", editing);
      const withdrawSlot = $("walletWithdrawAddrSlot");
      const cardSlot = $("walletAddrEditorSlot");
      const target = (editing && state.wallet.addrSource === "withdraw" && withdrawSlot) ? withdrawSlot : cardSlot;
      if (target && editor.parentElement !== target) target.appendChild(editor);
    }
    if (addrInput) {
      addrInput.disabled = !(ok && !addrBusy && !pendingAddr);
      if (addrInput.value !== (state.wallet.addrInput || "")) addrInput.value = state.wallet.addrInput || "";
      if (am === "card_rub") addrInput.placeholder = "Nomor kartu 16–19 digit";
      else if (am === "usdt_bep20") addrInput.placeholder = "0x…";
      else if (am === "trx" || am === "usdt_trc20") addrInput.placeholder = "T…";
      else if (am === "usdt_ton" || am === "toncoin") addrInput.placeholder = "UQ… / EQ…";
      else addrInput.placeholder = "Alamat payout baru";
    }
    const addrInputLabel = $("walletAddrInputLabel");
    if (addrInputLabel) addrInputLabel.textContent = am === "card_rub" ? "Nomor kartu bank" : "Alamat payout";
    const addrHint = $("walletAddrHint");
    if (addrHint) {
      const baseHint = WALLET_ADDR_HINT[am] || "Masukkan alamat payout yang valid (6–160 karakter, tanpa spasi).";
      addrHint.textContent = baseHint + " Alamat lengkap tidak ditampilkan lagi setelah disimpan.";
    }
    const editorNote = $("walletAddrEditorNote");
    if (editorNote) {
      editorNote.classList.toggle("hidden", !editing);
      if (pendingAddr) {
        editorNote.textContent = "Kode 6 digit diteruskan sekali ke PR.Social dan tidak disimpan di aplikasi ini.";
      } else if (savedForAm && savedForAm.used) {
        editorNote.textContent = "Alamat ini sudah pernah dipakai payout. Perubahan akan ditinjau tim PR.Social dulu, dan payout di metode ini menunggu keputusan. Jika diminta, masukkan kode 6 digit dari email.";
      } else if (savedForAm) {
        editorNote.textContent = "Belum ada payout ke alamat ini, jadi masih bisa diubah kapan saja. Jika PR.Social meminta verifikasi, masukkan kode 6 digit dari email.";
      } else {
        editorNote.textContent = "Alamat disimpan per metode. Sebelum payout pertama, alamat bisa diubah kapan saja; setelahnya perubahan ditinjau tim PR.Social.";
      }
    }
    const editorTitle = $("walletAddrEditorTitle");
    if (editorTitle) editorTitle.textContent = pendingAddr ? "Verifikasi alamat payout"
      : (savedForAm ? "Ubah alamat payout" : "Tambah alamat payout");
    const editorMeta = $("walletAddrEditorMeta");
    if (editorMeta) editorMeta.textContent = am ? (metaForAm.label + (metaForAm.net && metaForAm.net !== "—" ? " · " + metaForAm.net : "")) : "—";
    const currentEl = $("walletAddrEditorCurrent");
    if (currentEl) {
      const showCurrent = !!(savedForAm && !pendingAddr && editing);
      currentEl.classList.toggle("hidden", !showCurrent);
      if (showCurrent) {
        currentEl.innerHTML = "<span>Alamat sekarang:</span><code>" + esc(savedForAm.address_masked || "—") + "</code>";
      } else {
        currentEl.innerHTML = "";
      }
    }
    if (addrSaveBtn) addrSaveBtn.disabled = !(ok && !addrBusy && !pendingAddr && editing && am && String(state.wallet.addrInput || "").trim() !== "");
    if (addrCloseBtn) addrCloseBtn.classList.toggle("hidden", !!(pendingAddr || !editing));
    if (codeBox) {
      codeBox.classList.toggle("hidden", !(editing && pendingAddr));
      if (pendingAddr) {
        const info = $("walletAddrCodeInfo");
        if (info) {
          let text = "Kode verifikasi 6 digit dikirim PR.Social ke email akun untuk alamat " + (pendingAddr.address_masked || "baru") + " (" + wdMethodLabel(pendingAddr.method) + ").";
          if (pendingAddr.former && pendingAddr.until) text += " Email akun baru diubah, jadi kode dikirim ke email lama sampai " + fmtIsoTime(pendingAddr.until) + ".";
          if (pendingAddr.sends_left) text += " Sisa kirim ulang: " + wdInt(pendingAddr.sends_left) + ".";
          text += " Masukkan kode asli dari email — tidak ada bypass.";
          info.textContent = text;
        }
        const ci = $("walletAddrCodeInput");
        if (ci) ci.disabled = addrBusy;
        const cb = $("walletAddrCodeConfirmBtn");
        if (cb) cb.disabled = addrBusy;
        const cc = $("walletAddrCodeCancelBtn");
        if (cc) cc.disabled = addrBusy;
      } else {
        const errEl = $("walletAddrCodeErr");
        if (errEl) { errEl.classList.add("hidden"); errEl.textContent = ""; }
      }
    }
    const foot = $("walletAddrFootNote");
    if (foot) {
      if (pendingAddr) foot.textContent = "Alamat baru " + wdMethodLabel(pendingAddr.method) + " menunggu kode verifikasi — cek email PR.Social. Kode tidak disimpan.";
      else foot.textContent = ok
        ? "Tambah atau ubah alamat langsung dari baris metode. Jika diminta, masukkan kode 6 digit dari email PR.Social."
        : "Belum dimuat.";
    }

    /* ---- payout history ---- */
    const hist = snap.history || {};
    const histRows = Array.isArray(hist.rows) ? hist.rows : [];
    const counts = hist.counts || {};
    const totals = hist.totals || {};
    setBadge("walletHistoryBadge", ok ? (wdInt(hist.total) + " PAYOUT") : "—", histRows.length ? "green" : "gray");
    setHtml("walletHistoryCounts",
      '<span class="wd-count-chip">Menunggu <b>' + esc(wdInt(counts.wait)) + "</b></span>" +
      '<span class="wd-count-chip">Dibayar <b>' + esc(wdInt(counts.paid)) + "</b></span>" +
      '<span class="wd-count-chip">Ditolak <b>' + esc(wdInt(counts.rejected)) + "</b></span>" +
      '<span class="wd-count-chip">Dibatalkan <b>' + esc(wdInt(counts.cancelled)) + "</b></span>" +
      '<span class="wd-count-chip">Total dibayar <b>' + esc(wdUsd(totals.sum)) + "</b></span>"
    );
    const body = $("walletHistoryBody");
    if (body) {
      body.innerHTML = histRows.map((r) => {
        const meta = wdMethodMeta(r.method);
        const at = r.at ? fmtIsoTime(r.at) : "—";
        const amountCell = wdUsd(r.amount) + (r.net != null && Math.abs(Number(r.net) - Number(r.amount)) > 1e-9 ? "<small>net " + esc(wdUsd(r.net)) + "</small>" : "");
        const tx = String(r.tx || "");
        const base = WALLET_TX_BASE[String(r.method || "").toLowerCase()];
        let txCell = "—";
        if (tx) {
          if (base && /^[A-Za-z0-9:_-]{4,140}$/.test(tx)) {
            txCell = '<a class="wd-tx-link" href="' + esc(base + tx) + '" target="_blank" rel="noopener noreferrer" title="' + esc(tx) + '">' + esc(tx.slice(0, 10) + "…") + "</a>";
          } else {
            txCell = '<span class="wd-tx-id" title="' + esc(tx) + '">' + esc(tx.slice(0, 12) + (tx.length > 12 ? "…" : "")) + "</span>";
          }
        } else if (r.id) {
          txCell = '<span class="wd-tx-id">#' + esc(r.id) + "</span>";
        }
        const why = r.why ? '<small class="wd-why">' + esc(String(r.why).replace(/_/g, " ")) + "</small>" : "";
        return "<tr>" +
          '<td data-label="Waktu">' + esc(at) + (r.hold_until ? "<small>hold " + esc(fmtFreeAt(r.hold_until)) + "</small>" : "") + "</td>" +
          '<td data-label="Metode"><strong>' + esc(meta.label) + "</strong></td>" +
          '<td class="right" data-label="Nominal / Net">' + amountCell + "</td>" +
          '<td data-label="Status">' + wdStateBadge(r.state) + why + "</td>" +
          '<td data-label="Alamat"><code class="wd-addr-value">' + esc(r.address_masked || "—") + "</code></td>" +
          '<td data-label="TX / ID">' + txCell + "</td>" +
          "</tr>";
      }).join("");
    }
    const empty = $("walletHistoryEmpty");
    if (empty) {
      const emptyNow = histRows.length === 0;
      empty.classList.toggle("hidden", !emptyNow);
      if (emptyNow) {
        const h = empty.querySelector("h3");
        const p = empty.querySelector("p");
        if (h) h.textContent = ok ? "Belum ada riwayat payout" : "Riwayat payout belum tersedia";
        if (p) p.textContent = ok
          ? "Permintaan penarikan yang pernah dibuat akan tampil di sini beserta statusnya."
          : (snap.error || "Muat ulang data Wallet PR.Social untuk melihat riwayat payout.");
      }
    }
    const more = $("walletHistoryMore");
    if (more) {
      const moreNow = histRows.length > 0 && (!!hist.more || wdInt(hist.total) > histRows.length);
      more.classList.toggle("hidden", !moreNow);
      if (moreNow) more.textContent = "Menampilkan " + histRows.length + " dari " + wdInt(hist.total) + " payout. Lihat daftar lengkap di halaman Wallet PR.Social.";
    }

    /* ---- meta ---- */
    let metaText = "";
    if (busy) metaText = "Memuat data Wallet PR.Social…";
    else if (ok) {
      metaText = "Dimuat " + (snap.fetched_iso ? fmtIsoTime(snap.fetched_iso) : fmtClock(snap.fetched_at));
      if (snap.stale) metaText += " · data lama ditampilkan";
      metaText += " · sumber: halaman resmi PR.Social Wallet";
      metaText += " · sesi web " + (snap.session_found ? "terdeteksi" : "belum ada");
      metaText += " · email, kode verifikasi, alamat payout lengkap, & cookie tidak pernah ditampilkan";
      if (snap.warning) metaText += " · " + snap.warning;
    } else {
      metaText = err || "Belum dimuat — data Wallet PR.Social akan diambil otomatis saat menu ini dibuka.";
    }
    const metaEl = $("walletMeta");
    if (metaEl) metaEl.innerHTML = icon("i-info") + "<span>" + esc(metaText) + "</span>";

    state.wallet.renderSig = sig;
    syncWalletFormUI();
  }

  async function loadWalletSnapshot(force, quiet) {
    if (state.wallet.busy) return;
    state.wallet.busy = true;
    const loadToken = force ? beginPageLoading("Memuat Wallet PR.Social (read-only)…") : 0;
    if (state.data && state.view === "wallet") renderWallet(state.data);
    try {
      const res = force
        ? await api("/api/wallet/snapshot?refresh=1")
        : await api("/api/wallet/snapshot");
      const snap = res && res.wallet ? res.wallet : null;
      if (snap) {
        state.wallet.data = snap;
        state.wallet.loaded = true;
        state.wallet.error = snap.error || "";
        wdAdoptSnapshot(snap);
      }
      if (force && !quiet) {
        if (snap && snap.ok) toast("Wallet PR.Social dimuat ulang (read-only)", "success");
        else if (snap && snap.error) toast("Gagal memuat Wallet PR.Social: " + snap.error, "error");
      }
    } catch (err) {
      state.wallet.error = (err && err.message) ? err.message : String(err);
      state.wallet.loaded = true;
      if (state.wallet.data) {
        state.wallet.data = Object.assign({}, state.wallet.data, { stale: true, warning: state.wallet.error });
      }
      if (force && !quiet) toast("Gagal memuat Wallet PR.Social: " + state.wallet.error, "error");
    } finally {
      state.wallet.busy = false;
      if (state.data && state.view === "wallet") renderWallet(state.data);
      if (loadToken) await endPageLoading(loadToken, 600);
    }
  }

  function confirmWalletWithdraw() {
    if (state.wallet.actionBusy) return;
    const snap = state.wallet.data;
    const f = state.wallet.form;
    const ck = wdWithdrawCheck(snap, f);
    if (!ck.ok) {
      toast(ck.error || "Lengkapi form penarikan dulu.", "error");
      syncWalletFormUI();
      return;
    }
    wdTouchForm(false);
    const key = state.wallet.key;
    const addrText = "alamat tersimpan " + ((ck.saved && ck.saved.address_masked) || "—");
    const feeText = ck.fee > 0 ? (" biaya " + wdUsd(ck.fee) + " · diterima " + wdUsd(ck.net) + " ·") : "";
    openConfirm({
      title: "Konfirmasi penarikan nyata?",
      message: "Kamu akan membuat permintaan penarikan NYATA di PR.Social: " + wdUsd(ck.value) + " via " + wdMethodLabel(ck.method) +
        " ke " + addrText + "." + feeText + " Permintaan yang sudah dikirim tidak bisa dibatalkan dari aplikasi ini. " +
        "PR.Social dapat menahan atau menolak penarikan sesuai aturannya.",
      confirmLabel: "Kirim Penarikan",
      confirmIcon: "i-wallet",
      danger: true,
      onConfirm: async () => { await performWalletWithdraw(ck, key); },
    });
  }

  async function performWalletWithdraw(ck, key) {
    if (state.wallet.actionBusy) return;
    state.wallet.actionBusy = true;
    state.wallet.renderSig = "";
    if (state.data && state.view === "wallet") renderWallet(state.data);
    try {
      const payload = {
        amount: ck.amountRaw,
        method: ck.method,
        key: key,
        confirm: true,
        use_saved: true,
      };
      const res = await api("/api/wallet/withdraw", { method: "POST", body: JSON.stringify(payload) });
      state.wallet.lastResult = res || { ok: true };
      state.wallet.lastResult.ok = true;
      state.wallet.form.amount = "";
      wdTouchForm(true);
      toast((res && res.message) || "Permintaan penarikan dikirim ke PR.Social.", "success");
      await loadWalletSnapshot(true, true);
    } catch (err) {
      const msg = (err && err.message) ? err.message : String(err);
      state.wallet.lastResult = { ok: false, error: msg };
      toast("Penarikan gagal: " + msg, "error");
    } finally {
      state.wallet.actionBusy = false;
      state.wallet.renderSig = "";
      if (state.data && state.view === "wallet") renderWallet(state.data);
    }
  }

  function walletAddrEditorOpen(method, focusCode, source) {
    const snap = state.wallet.data;
    if (!snap || !snap.ok) return;
    let m = String(method || state.wallet.form.method || "").toLowerCase();
    const pending = state.wallet.pendingAddr;
    if (pending) {
      m = String(pending.method || m).toLowerCase();
      focusCode = true;
    }
    const methods = wdMethods(snap);
    if (!m) {
      const first = methods.find((x) => x.open);
      m = first ? first.id : "";
    }
    if (!pending && !methods.some((x) => x.id === m && x.open)) {
      toast("Metode ini belum terbuka di PR.Social.", "error");
      return;
    }
    state.wallet.addrEditor = true;
    state.wallet.addrMethod = m;
    state.wallet.addrSource = source === "withdraw" ? "withdraw" : "card";
    if (!pending) state.wallet.addrInput = "";
    state.wallet.renderSig = "";
    if (state.data && state.view === "wallet") renderWallet(state.data);
    window.setTimeout(() => {
      try {
        const el = focusCode ? $("walletAddrCodeInput") : $("walletAddrInput");
        if (el && !el.disabled) el.focus();
        if (el && el.scrollIntoView) el.scrollIntoView({ block: "nearest", behavior: "smooth" });
      } catch (e) { /* noop */ }
    }, 50);
  }

  function confirmWalletAddrSave() {
    if (state.wallet.addrBusy) return;
    const snap = state.wallet.data;
    if (!snap || !snap.ok) { toast("Wallet PR.Social belum siap.", "error"); return; }
    if (state.wallet.pendingAddr) { toast("Selesaikan atau batalkan kode verifikasi yang tertunda dulu.", "error"); return; }
    const method = String(state.wallet.addrMethod || "").toLowerCase();
    const address = String(state.wallet.addrInput || "").trim();
    const err = wdAddressError(method, address);
    if (err) { toast(err, "error"); return; }
    const masked = wdMaskAddress(address, method);
    openConfirm({
      title: "Simpan alamat payout?",
      message: "Alamat payout baru untuk " + wdMethodLabel(method) + " (" + masked + ") akan dikirim ke PR.Social. Jika PR.Social meminta verifikasi, kode 6 digit asli akan dikirim ke email akun dan harus kamu masukkan. Alamat lengkap tidak ditampilkan lagi setelah disimpan.",
      confirmLabel: "Simpan Alamat",
      confirmIcon: "i-shield",
      danger: true,
      onConfirm: async () => { await performWalletAddrSave(method, address); },
    });
  }

  async function performWalletAddrSave(method, address) {
    if (state.wallet.addrBusy) return;
    state.wallet.addrBusy = true;
    state.wallet.renderSig = "";
    if (state.data && state.view === "wallet") renderWallet(state.data);
    try {
      const res = await api("/api/wallet/address", {
        method: "POST",
        body: JSON.stringify({ method: method, address: address, confirm: true }),
      });
      if (res && res.code_required) {
        state.wallet.pendingAddr = {
          method: method,
          address: address,
          address_masked: res.address_masked || wdMaskAddress(address, method),
          until: res.until || "",
          sends_left: res.sends_left || 0,
          former: !!res.former,
        };
        state.wallet.addrInput = "";
        state.wallet.addrEditor = true;
        state.wallet.addrMethod = method;
        const ci = $("walletAddrCodeInput");
        if (ci) ci.value = "";
        toast(res.message || "Kode verifikasi dikirim ke email PR.Social.", "info");
      } else {
        state.wallet.pendingAddr = null;
        state.wallet.addrInput = "";
        state.wallet.addrEditor = false;
        state.wallet.lastResult = null;
        wdTouchForm(true);
        toast((res && res.message) || "Alamat payout disimpan.", "success");
        await loadWalletSnapshot(true, true);
      }
    } catch (err) {
      toast("Alamat payout gagal disimpan: " + ((err && err.message) ? err.message : String(err)), "error");
    } finally {
      state.wallet.addrBusy = false;
      state.wallet.renderSig = "";
      if (state.data && state.view === "wallet") renderWallet(state.data);
      if (state.wallet.pendingAddr) {
        window.setTimeout(() => {
          try {
            const ci = $("walletAddrCodeInput");
            if (ci) { ci.focus(); if (ci.scrollIntoView) ci.scrollIntoView({ block: "nearest", behavior: "smooth" }); }
          } catch (e) { /* noop */ }
        }, 50);
      }
    }
  }

  function confirmWalletAddrCode() {
    if (state.wallet.addrBusy) return;
    const pending = state.wallet.pendingAddr;
    if (!pending) { toast("Tidak ada verifikasi alamat yang tertunda.", "error"); return; }
    const codeEl = $("walletAddrCodeInput");
    const code = String((codeEl && codeEl.value) || "").replace(/\D/g, "");
    const errEl = $("walletAddrCodeErr");
    if (!/^\d{6}$/.test(code)) {
      if (errEl) { errEl.textContent = "Kode verifikasi harus 6 digit angka."; errEl.classList.remove("hidden"); }
      return;
    }
    if (errEl) { errEl.classList.add("hidden"); errEl.textContent = ""; }
    openConfirm({
      title: "Verifikasi alamat payout?",
      message: "Kode 6 digit akan dikirim sekali ke PR.Social untuk memverifikasi alamat " + (pending.address_masked || "baru") + " (" + wdMethodLabel(pending.method) + "). Kode tidak disimpan di aplikasi ini.",
      confirmLabel: "Verifikasi",
      confirmIcon: "i-shield",
      danger: false,
      onConfirm: async () => { await performWalletAddrConfirm(pending, code); },
    });
  }

  async function performWalletAddrConfirm(pending, code) {
    if (state.wallet.addrBusy) return;
    state.wallet.addrBusy = true;
    state.wallet.renderSig = "";
    if (state.data && state.view === "wallet") renderWallet(state.data);
    try {
      const res = await api("/api/wallet/address/confirm", {
        method: "POST",
        body: JSON.stringify({ method: pending.method, address: pending.address, code: code, confirm: true }),
      });
      state.wallet.pendingAddr = null;
      state.wallet.addrEditor = false;
      state.wallet.addrInput = "";
      wdTouchForm(true);
      const ci = $("walletAddrCodeInput");
      if (ci) ci.value = "";
      const errEl = $("walletAddrCodeErr");
      if (errEl) { errEl.classList.add("hidden"); errEl.textContent = ""; }
      toast((res && res.message) || "Alamat payout terverifikasi dan disimpan.", "success");
      await loadWalletSnapshot(true, true);
    } catch (err) {
      const msg = (err && err.message) ? err.message : String(err);
      const errEl = $("walletAddrCodeErr");
      if (errEl) { errEl.textContent = msg; errEl.classList.remove("hidden"); }
      if (err && (err.code === "BAD_CODE" || err.code === "EXPIRED" || err.code === "LOCKED")) {
        const ci = $("walletAddrCodeInput");
        if (ci) ci.value = "";
      }
      toast("Verifikasi gagal: " + msg, "error");
    } finally {
      state.wallet.addrBusy = false;
      state.wallet.renderSig = "";
      if (state.data && state.view === "wallet") renderWallet(state.data);
    }
  }

  function confirmWalletAddrCancel(method) {
    if (state.wallet.addrBusy) return;
    const mid = String(method || (state.wallet.pendingAddr && state.wallet.pendingAddr.method) || "").toLowerCase();
    if (!mid) { toast("Metode alamat tidak dikenal.", "error"); return; }
    openConfirm({
      title: "Batalkan perubahan alamat?",
      message: "Perubahan alamat payout " + wdMethodLabel(mid) + " yang tertunda akan dibatalkan di PR.Social.",
      confirmLabel: "Batalkan Perubahan",
      confirmIcon: "i-x",
      danger: true,
      onConfirm: async () => { await performWalletAddrCancel(mid); },
    });
  }

  async function performWalletAddrCancel(method) {
    if (state.wallet.addrBusy) return;
    state.wallet.addrBusy = true;
    state.wallet.renderSig = "";
    if (state.data && state.view === "wallet") renderWallet(state.data);
    try {
      const res = await api("/api/wallet/address/cancel", {
        method: "POST",
        body: JSON.stringify({ method: method, confirm: true }),
      });
      if (state.wallet.pendingAddr && state.wallet.pendingAddr.method === method) state.wallet.pendingAddr = null;
      state.wallet.addrEditor = false;
      state.wallet.addrInput = "";
      wdTouchForm(true);
      const ci = $("walletAddrCodeInput");
      if (ci) ci.value = "";
      const errEl = $("walletAddrCodeErr");
      if (errEl) { errEl.classList.add("hidden"); errEl.textContent = ""; }
      toast((res && res.message) || "Perubahan alamat payout dibatalkan.", "success");
      await loadWalletSnapshot(true, true);
    } catch (err) {
      toast("Gagal membatalkan perubahan alamat: " + ((err && err.message) ? err.message : String(err)), "error");
    } finally {
      state.wallet.addrBusy = false;
      state.wallet.renderSig = "";
      if (state.data && state.view === "wallet") renderWallet(state.data);
    }
  }

  function selectWalletMethod(method) {
    const snap = state.wallet.data;
    const m = String(method || "").toLowerCase();
    if (!m || !snap || !snap.ok || state.wallet.actionBusy) return;
    const methods = wdMethods(snap);
    if (!methods.some((x) => x.id === m && x.open)) return;
    if (state.wallet.form.method === m) return;
    state.wallet.form.method = m;
    if (!state.wallet.pendingAddr) {
      state.wallet.addrEditor = false;
      state.wallet.addrInput = "";
      state.wallet.addrSource = "card";
    }
    state.wallet.lastResult = null;
    wdTouchForm(true);
    state.wallet.renderSig = "";
    const sel = $("walletMethod");
    if (sel) sel.value = m;
    if (state.data && state.view === "wallet") renderWallet(state.data);
    else syncWalletFormUI();
  }

  function bindWalletEvents() {
    const refresh = $("walletRefreshBtn");
    if (refresh) refresh.addEventListener("click", () => loadWalletSnapshot(true));
    const methodList = $("walletMethodList");
    if (methodList) {
      methodList.addEventListener("click", (evt) => {
        const btn = evt.target.closest("[data-wallet-method]");
        if (!btn || btn.disabled) return;
        selectWalletMethod(btn.dataset.walletMethod);
      });
    }
    const methodSel = $("walletMethod");
    if (methodSel) {
      methodSel.addEventListener("change", () => selectWalletMethod(methodSel.value));
    }
    const amountEl = $("walletAmount");
    if (amountEl) {
      amountEl.addEventListener("input", () => {
        state.wallet.form.amount = amountEl.value;
        state.wallet.lastResult = null;
        wdTouchForm(false);
        syncWalletFormUI();
      });
    }
    const maxBtn = $("walletMaxBtn");
    if (maxBtn) {
      maxBtn.addEventListener("click", () => {
        const snap = state.wallet.data;
        if (!snap || !snap.ok) return;
        const val = Math.max(0, Math.floor((Number(snap.withdrawable) || 0) * 100 + 1e-6) / 100);
        state.wallet.form.amount = val > 0 ? val.toFixed(2) : "";
        state.wallet.lastResult = null;
        if (amountEl) amountEl.value = state.wallet.form.amount;
        wdTouchForm(false);
        syncWalletFormUI();
      });
    }
    const withdrawBtn = $("walletWithdrawBtn");
    if (withdrawBtn) withdrawBtn.addEventListener("click", confirmWalletWithdraw);

    const withdrawAddr = $("walletAddressBlock");
    if (withdrawAddr) {
      withdrawAddr.addEventListener("click", (evt) => {
        const editBtn = evt.target.closest("[data-wallet-addr-edit]");
        if (editBtn) { walletAddrEditorOpen(editBtn.dataset.walletAddrEdit, false, "withdraw"); return; }
        const codeBtn = evt.target.closest("[data-wallet-addr-code]");
        if (codeBtn) { walletAddrEditorOpen(codeBtn.dataset.walletAddrCode, true, "withdraw"); return; }
        const cancelBtn = evt.target.closest("[data-wallet-addr-cancel]");
        if (cancelBtn) { confirmWalletAddrCancel(cancelBtn.dataset.walletAddrCancel); return; }
      });
    }
    const addrList = $("walletAddressList");
    if (addrList) {
      addrList.addEventListener("click", (evt) => {
        const editBtn = evt.target.closest("[data-wallet-addr-edit]");
        if (editBtn) { walletAddrEditorOpen(editBtn.dataset.walletAddrEdit, false, "card"); return; }
        const codeBtn = evt.target.closest("[data-wallet-addr-code]");
        if (codeBtn) { walletAddrEditorOpen(codeBtn.dataset.walletAddrCode, true, "card"); return; }
        const cancelBtn = evt.target.closest("[data-wallet-addr-cancel]");
        if (cancelBtn) { confirmWalletAddrCancel(cancelBtn.dataset.walletAddrCancel); return; }
      });
    }
    const addrInput = $("walletAddrInput");
    if (addrInput) {
      addrInput.addEventListener("input", () => {
        state.wallet.addrInput = addrInput.value;
        const am = (state.wallet.pendingAddr && state.wallet.pendingAddr.method) ||
          state.wallet.addrMethod || state.wallet.form.method || "";
        const btn = $("walletAddrSaveBtn");
        if (btn) btn.disabled = !(state.wallet.data && state.wallet.data.ok && state.wallet.addrEditor &&
          !state.wallet.addrBusy && !state.wallet.pendingAddr && am &&
          String(state.wallet.addrInput || "").trim() !== "");
      });
      addrInput.addEventListener("keydown", (evt) => {
        if (evt.key === "Enter") { evt.preventDefault(); confirmWalletAddrSave(); }
      });
    }
    const addrSaveBtn = $("walletAddrSaveBtn");
    if (addrSaveBtn) addrSaveBtn.addEventListener("click", confirmWalletAddrSave);
    const addrCloseBtn = $("walletAddrCloseEditorBtn");
    if (addrCloseBtn) {
      addrCloseBtn.addEventListener("click", () => {
        if (state.wallet.pendingAddr) return;
        state.wallet.addrEditor = false;
        state.wallet.addrInput = "";
        state.wallet.renderSig = "";
        if (state.data && state.view === "wallet") renderWallet(state.data);
      });
    }
    const codeInput = $("walletAddrCodeInput");
    if (codeInput) {
      codeInput.addEventListener("input", () => {
        const clean = String(codeInput.value || "").replace(/\D/g, "").slice(0, 6);
        if (codeInput.value !== clean) codeInput.value = clean;
        const errEl = $("walletAddrCodeErr");
        if (errEl) { errEl.classList.add("hidden"); errEl.textContent = ""; }
      });
      codeInput.addEventListener("keydown", (evt) => {
        if (evt.key === "Enter") { evt.preventDefault(); confirmWalletAddrCode(); }
      });
    }
    const codeConfirm = $("walletAddrCodeConfirmBtn");
    if (codeConfirm) codeConfirm.addEventListener("click", confirmWalletAddrCode);
    const codeCancel = $("walletAddrCodeCancelBtn");
    if (codeCancel) {
      codeCancel.addEventListener("click", () => {
        const pending = state.wallet.pendingAddr;
        confirmWalletAddrCancel(pending ? pending.method : state.wallet.addrMethod);
      });
    }
  }

  function renderExtExecutor(snap) {
    const summary = snap || {};
    const liveAllowed = !!summary.live_actions;
    const sessions = (summary.sessions && typeof summary.sessions === "object") ? summary.sessions : {};
    const sessionJob = (summary.session_connect && typeof summary.session_connect === "object")
      ? summary.session_connect : {};
    const live = (summary.live && typeof summary.live === "object") ? summary.live : {};
    const auto = (summary.auto && typeof summary.auto === "object") ? summary.auto : {};
    const ledger = summary.ledger || {};
    const at = ledger.all_time || {};
    const supportedActions = (summary.supported_actions && typeof summary.supported_actions === "object")
      ? summary.supported_actions : {};
    const platforms = extSupportedPlatforms(summary);
    const flags = state.external;
    const running = !!live.running;
    const jobRunning = !!sessionJob.running;
    const setText = (id, value) => { const el = $(id); if (el) el.textContent = String(value); };

    const liveBadge = $("extLiveBadge");
    if (liveBadge) {
      liveBadge.textContent = liveAllowed ? "LIVE AKTIF" : "LIVE TERKUNCI";
      liveBadge.className = "badge " + (liveAllowed ? "amber" : "purple");
    }
    setText("extGateTitle", liveAllowed ? "Izin aksi live AKTIF" : "Izin aksi live belum aktif");
    setText("extGateText", liveAllowed
      ? "Tiap run tetap butuh konfirmasi dan hanya dihitung setelah verifikasi nyata."
      : "Aktifkan izin live lalu konfirmasi setiap run.");
    const gateBtn = $("extLiveToggleBtn");
    if (gateBtn) {
      gateBtn.disabled = !!flags.gateBusy || running;
      gateBtn.className = "btn btn-sm ext-gate-btn " + (liveAllowed ? "btn-ghost" : "btn-soft");
      gateBtn.innerHTML = icon(liveAllowed ? "i-lock" : "i-shield") + "<span>" +
        (liveAllowed ? "Kunci kembali (dry-run)" : "Aktifkan izin live") + "</span>";
      gateBtn.title = running ? "Tidak bisa diubah saat run live berjalan" : "";
    }

    const grid = $("extSessionsGrid");
    if (grid) {
      const sessionEntries = extSessionPlatforms(summary);
      const unsupportedEntries = sessionEntries.filter((item) => !item.supported);
      const showUnsupported = !!flags.sessionsExpanded;
      const visibleEntries = showUnsupported
        ? sessionEntries
        : sessionEntries.filter((item) => item.supported);
      grid.innerHTML = visibleEntries.map((item) => {
        const slug = item.slug;
        const supported = !!item.supported;
        const entry = item.entry || {};
        const info = supported ? (sessions[slug] || {}) : {};
        const labelInfo = platformInfo(slug);
        const connecting = jobRunning || !!flags.sessionBusy;
        if (!supported) {
          let countText = "Platform katalog PR.Social";
          let hasCount = false;
          if (entry.real) {
            if (entry.loaded) {
              const count = Math.max(0, Number(entry.count) || 0);
              countText = count + " tugas tersedia";
              hasCount = true;
            } else if (Number(entry.available) > 0) {
              countText = Math.max(0, Number(entry.available) || 0) + " tugas tersedia";
              hasCount = true;
            }
          }
          const sub = countText + (hasCount ? " · " : "") + "adapter eksekusi belum tersedia";
          const disabledTitle = "belum didukung — adapter eksekusi untuk " + labelInfo.name + " belum tersedia";
          return '<div class="ext-session-card is-unsupported" data-platform="' + esc(slug) +
            '" data-supported="false">' +
            '<div class="ext-session-top">' + platformCell(slug) +
              '<span class="badge gray">belum didukung</span></div>' +
            '<div class="ext-session-sub">' + esc(sub) + "</div>" +
            '<div class="ext-session-actions">' +
              '<button class="btn btn-soft btn-sm js-ext-connect" type="button" data-platform="' +
                esc(slug) + '" data-supported="false" disabled aria-disabled="true" title="' +
                esc(disabledTitle) + '">' + icon("i-user-plus") + "<span>Hubungkan</span></button>" +
              '<button class="btn btn-soft btn-sm js-ext-import" type="button" data-platform="' +
                esc(slug) + '" data-supported="false" disabled aria-disabled="true" title="' +
                esc(disabledTitle) + '">' + icon("i-download") + "<span>Import</span></button>" +
            "</div></div>";
        }
        const connected = !!info.valid;
        const present = !!info.present;
        const busy = connecting || !supported;
        const statusText = connected ? "Tersambung" : (present ? "Sesi tidak valid" : "Belum ada sesi");
        const statusClass = connected ? "green" : (present ? "amber" : "gray");
        let sub = "Butuh login manual sekali.";
        if (connected && info.updated_at) sub = "Diperbarui " + fmtIsoTime(info.updated_at);
        else if (info.error) sub = String(info.error);
        const connectDisabled = busy ? " disabled" : "";
        return '<div class="ext-session-card' + (connected ? " is-ok" : "") +
          '" data-platform="' + esc(slug) + '" data-supported="true">' +
          '<div class="ext-session-top">' + platformCell(slug) +
            '<span class="badge ' + statusClass + '">' + esc(statusText) + "</span></div>" +
          '<div class="ext-session-sub">' + esc(sub) + "</div>" +
          '<div class="ext-session-actions">' +
            '<button class="btn btn-soft btn-sm js-ext-connect" type="button" data-platform="' + esc(slug) + '"' + connectDisabled + ">" +
              icon("i-user-plus") + "<span>" + (connected ? "Hubungkan ulang" : "Hubungkan") + "</span></button>" +
            '<button class="btn btn-soft btn-sm js-ext-import" type="button" data-platform="' + esc(slug) + '"' + connectDisabled + ' title="Import cookie/sesi dari browser biasa yang sudah login">' +
              icon("i-download") + "<span>Import</span></button>" +
            (present
              ? '<button class="btn btn-ghost btn-sm js-ext-clear" type="button" data-platform="' + esc(slug) + '"' + connectDisabled + ">" +
                  icon("i-trash") + "<span>Putuskan</span></button>"
              : "") +
          "</div></div>";
      }).join("");
      const toggleBtn = $("extSessionsToggleBtn");
      if (toggleBtn) {
        const hiddenCount = unsupportedEntries.length;
        toggleBtn.classList.toggle("hidden", hiddenCount === 0);
        toggleBtn.classList.toggle("is-open", showUnsupported);
        toggleBtn.setAttribute("aria-expanded", showUnsupported ? "true" : "false");
        toggleBtn.title = showUnsupported
          ? "Sembunyikan platform yang belum didukung dari daftar"
          : "Tampilkan seluruh platform katalog PR.Social";
        const toggleLabel = $("extSessionsToggleLabel");
        if (toggleLabel) {
          toggleLabel.textContent = showUnsupported
            ? "Sembunyikan yang belum didukung"
            : "Tampilkan semua platform (" + hiddenCount + ")";
        }
        const toggleIcon = $("extSessionsToggleIcon");
        if (toggleIcon) toggleIcon.setAttribute("href", showUnsupported ? "#i-eye-off" : "#i-eye");
      }
    }

    const jobBox = $("extSessionJob");
    const cancelBtn = $("extSessionCancelBtn");
    if (jobBox) {
      const showJob = jobRunning || !!sessionJob.finished_at;
      jobBox.classList.toggle("hidden", !showJob);
      if (showJob) {
        const jobBadge = $("extSessionJobBadge");
        if (jobBadge) {
          jobBadge.textContent = jobRunning ? "login" : (sessionJob.ok ? "tersimpan" : (sessionJob.cancelled ? "dibatalkan" : "gagal"));
          jobBadge.className = "badge " + (jobRunning ? "cyan" : (sessionJob.ok ? "green" : (sessionJob.cancelled ? "gray" : "red")));
        }
        setText("extSessionJobMessage", (sessionJob.label ? sessionJob.label + " · " : "") +
          (sessionJob.message || (jobRunning ? "Menunggu login di browser…" : (sessionJob.error || "Selesai."))));
        const jobLog = $("extSessionJobLog");
        if (jobLog) {
          const lines = Array.isArray(sessionJob.log) ? sessionJob.log.slice(-8) : [];
          jobLog.innerHTML = lines.map((ln) => '<div class="ext-log-line"><span class="ext-log-time">' +
            esc(fmtClock(ln.ts)) + "</span><span>" + esc(ln.message || "") + "</span></div>").join("");
          jobLog.classList.toggle("hidden", !lines.length);
        }
      }
    }
    if (cancelBtn) {
      cancelBtn.classList.toggle("hidden", !jobRunning);
      cancelBtn.disabled = !jobRunning || !!flags.sessionBusy;
    }

    const platformItems = platforms.map((slug) => {
      const info = platformInfo(slug);
      return { value: slug, label: info.name + " · " + slug };
    });
    extFillSelect($("extRunPlatform"), "all", "Semua platform", platformItems,
      $("extRunPlatform") ? $("extRunPlatform").value : "all");
    const runActionSet = [];
    Object.keys(supportedActions).forEach((plat) => {
      const list = Array.isArray(supportedActions[plat]) ? supportedActions[plat] : [];
      list.forEach((a) => { if (a && runActionSet.indexOf(a) === -1) runActionSet.push(a); });
    });
    runActionSet.sort();
    extFillSelect($("extRunAction"), "all", "Semua aksi", runActionSet.map((a) => ({
      value: a, label: extActionLabel(a),
    })), $("extRunAction") ? $("extRunAction").value : "all");

    const filters = extCurrentRunFilters();
    const pv = flags.preview;
    const pvMatches = !!(pv && pv.filters &&
      pv.filters.platform === filters.platform &&
      pv.filters.action === filters.action &&
      Number(pv.filters.limit) === Number(filters.limit));
    const canRun = liveAllowed && pvMatches && pv && pv.ok && Number(pv.eligible_count) > 0;
    const previewBtn = $("extPreviewBtn");
    if (previewBtn) {
      previewBtn.disabled = !!flags.previewBusy || !!flags.runBusy;
      previewBtn.classList.toggle("is-syncing", !!flags.previewBusy);
      previewBtn.setAttribute("aria-busy", flags.previewBusy ? "true" : "false");
    }
    const runBtn = $("extRunBtn");
    if (runBtn) {
      runBtn.disabled = !canRun || running || !!flags.runBusy;
      runBtn.classList.toggle("is-syncing", !!flags.runBusy);
      runBtn.title = !liveAllowed ? "Aksi live terkunci — aktifkan izin live dulu"
        : running ? "Run live masih berjalan"
        : !pvMatches ? "Jalankan Preview (read-only) untuk filter ini dulu"
        : (pv && pv.error) ? String(pv.error)
        : (pv && !Number(pv.eligible_count)) ? "Tidak ada tugas eligible pada preview"
        : "Konfirmasi akan diminta sebelum aksi nyata dikirim";
    }
    const stopBtn = $("extStopBtn");
    if (stopBtn) {
      stopBtn.classList.toggle("hidden", !running);
      stopBtn.disabled = !!flags.runBusy;
    }

    const autoRunning = !!auto.running;
    const autoStopping = !!auto.stopping;
    const autoActive = autoRunning || autoStopping;
    const autoBadge = $("extAutoBadge");
    if (autoBadge) {
      autoBadge.textContent = autoStopping ? "STOPPING" : (autoRunning ? "AUTO ON" : "AUTO OFF");
      autoBadge.className = "badge " + (autoStopping ? "amber" : (autoRunning ? "green" : "gray"));
    }
    const autoBar = $("extAutoBar");
    if (autoBar) {
      autoBar.classList.toggle("is-running", autoRunning && !autoStopping);
      autoBar.classList.toggle("is-stopping", autoStopping);
      autoBar.classList.toggle("is-error", !autoActive && !!auto.last_error);
    }
    const heroAutoBadge = $("extHeroAutoBadge");
    if (heroAutoBadge) {
      heroAutoBadge.textContent = autoStopping ? "AUTO STOPPING" : (autoRunning ? "AUTO ON" : "AUTO OFF");
      heroAutoBadge.className = "badge " + (autoStopping ? "amber" : (autoRunning ? "green" : "gray"));
    }
    const autoSub = $("extAutoSub");
    if (autoSub) {
      autoSub.textContent = (autoRunning || auto.finished_at)
        ? (String(auto.platform || "all") + " · " + String(auto.action || "all") +
           " · " + extLimitRunLabel(auto.limit) + " · tiap " +
           (Number(auto.interval_seconds) || 30).toFixed(0) + " dtk")
        : "otomasi background · auto konfirmasi pending";
    }
    setText("extAutoMsg", auto.message || (liveAllowed
      ? "Siap dimulai — memakai filter di atas (0 = semua tugas)."
      : "Aktifkan izin live dulu untuk membuka auto."));

    const pendingInfo = (summary.pending || summary.pending_rechecks || auto.pending || {});
    const pendingTotal = Number(pendingInfo.total != null ? pendingInfo.total : auto.pending_total) || 0;
    const pendingDue = Number(pendingInfo.due != null ? pendingInfo.due : auto.pending_due) || 0;
    const pendingNextTs = Number(pendingInfo.next_check_ts != null
      ? pendingInfo.next_check_ts : auto.next_recheck_at) || 0;
    const nowSec = Date.now() / 1000;
    const isAutoConfirm = !!(summary.policy && summary.policy.auto_confirm_pending) ||
      auto.auto_confirm_pending === true;
    const nextRunTs = Number(auto.next_run_at) || 0;
    const nextRunText = autoStopping ? "menghentikan"
      : (autoRunning ? (nextRunTs > nowSec
        ? ("±" + Math.max(1, Math.ceil(nextRunTs - nowSec)) + " dtk")
        : "menunggu siklus") : (auto.finished_at ? "berhenti" : "—"));
    const nextRecheckText = pendingNextTs > nowSec
      ? ("±" + Math.max(1, Math.ceil(pendingNextTs - nowSec)) + " dtk")
      : (pendingDue > 0 ? "siap dicek sekarang" : "—");
    const autoStatusText = autoStopping ? "Menghentikan…"
      : (autoRunning ? (running ? "Run otomatis berjalan" : "Menunggu jadwal")
        : (auto.finished_at ? "Berhenti" : (liveAllowed ? "Siap dimulai" : "Terkunci")));
    const connectedCount = Array.isArray(summary.connected_platforms)
      ? summary.connected_platforms.length
      : extConnectedPlatforms(summary).length;
    const autoGridEl = $("extAutoGrid");
    if (autoGridEl) {
      const lastCounts = (auto.last_run_counts && typeof auto.last_run_counts === "object")
        ? auto.last_run_counts : {};
      const lastRan = Number(auto.runs) || 0;
      const lastRunStatus = lastRan <= 0 ? "belum ada run"
        : (auto.last_run_ok === false ? "gagal / terhenti" : "selesai");
      const pendingSub = (isAutoConfirm ? "aktif via api-check" : "nonaktif") +
        " · cek berikutnya " + nextRecheckText;
      const statusSub = [
        auto.started_at ? "mulai " + fmtClock(auto.started_at) : "belum dimulai",
        auto.finished_at ? "berhenti " + fmtClock(auto.finished_at) : ("siklus berikutnya " + nextRunText),
        "siklus terakhir " + (auto.last_cycle_at ? fmtClock(auto.last_cycle_at) : "—"),
      ].join(" · ");
      const lastSub = lastRan > 0
        ? ([auto.last_run_id || "",
            "settled " + (Number(lastCounts.settled) || 0),
            "submitted " + (Number(lastCounts.submitted) || 0),
            "ditolak " + (Number(lastCounts.rejected) || 0),
            "+" + money(lastCounts.earned || 0),
            auto.last_run_finished_at ? fmtClock(auto.last_run_finished_at) : ""].filter(Boolean).join(" · "))
        : "belum ada run otomatis";
      const lines = [
        '<div class="ext-auto-line"><span>Status</span><b>' + esc(autoStatusText) +
          '</b><em>' + esc(statusSub) + "</em></div>",
        '<div class="ext-auto-line"><span>Auto konfirmasi pending</span><b>' + pendingTotal +
          " tertunda · " + pendingDue + " jatuh tempo</b><em>" + esc(pendingSub) + "</em></div>",
        '<div class="ext-auto-line"><span>Run terakhir</span><b>' + esc(lastRunStatus) +
          '</b><em>' + esc(lastSub) + "</em></div>",
      ];
      if (auto.last_error) {
        lines.push('<div class="ext-auto-line is-warn"><span>Error terakhir</span><b>' +
          esc(String(auto.last_error).slice(0, 140)) + "</b><em>" +
          esc(String(auto.aborted_reason || "").slice(0, 160)) + "</em></div>");
      }
      autoGridEl.innerHTML = lines.join("");
    }
    const autoStatsEl = $("extAutoStats");
    if (autoStatsEl) {
      const chips = [];
      if (auto.job_id || auto.started_at || auto.finished_at) {
        const nextTs = Number(auto.next_run_at) || 0;
        const nowTs = Date.now() / 1000;
        chips.push("Siklus " + (Number(auto.cycles) || 0) + " · " + (Number(auto.runs) || 0) + " run");
        if (autoActive && nextTs > nowTs) {
          chips.push("±" + Math.max(1, Math.ceil(nextTs - nowTs)) + " dtk");
        } else if (pendingDue > 0) {
          chips.push(pendingDue + " jatuh tempo");
        }
        chips.push("Pending " + pendingTotal);
      } else {
        chips.push("Pending " + pendingTotal + (pendingDue ? " · jatuh tempo " + pendingDue : ""));
        chips.push(extLimitRunLabel(filters.limit));
      }
      autoStatsEl.innerHTML = chips.slice(0, 3).map((t) =>
        '<span class="ext-count-chip" title="' + esc(t) + '">' + esc(t) + "</span>").join("");
      autoStatsEl.title = auto.last_error ? String(auto.last_error).slice(0, 180) : "";
    }
    const autoStartBtn = $("extAutoStartBtn");
    if (autoStartBtn) {
      autoStartBtn.classList.toggle("hidden", autoActive);
      autoStartBtn.disabled = !liveAllowed || !!flags.autoBusy || autoActive;
      autoStartBtn.title = !liveAllowed ? "Aksi live terkunci — aktifkan izin live dulu"
        : "Mulai auto eksekusi dengan konfirmasi (loop background)";
    }
    const autoStopBtn = $("extAutoStopBtn");
    if (autoStopBtn) {
      autoStopBtn.classList.toggle("hidden", !autoActive);
      autoStopBtn.disabled = !!flags.autoBusy || autoStopping;
    }
    const autoLogEl = $("extAutoLog");
    if (autoLogEl) {
      const lines = Array.isArray(auto.log) ? auto.log.slice(-10) : [];
      autoLogEl.classList.toggle("hidden", !lines.length);
      autoLogEl.innerHTML = lines.map((ln) => '<div class="ext-log-line"><span class="ext-log-time">' +
        esc(fmtClock(ln.ts)) + "</span><span>" + esc(ln.message || "") + "</span></div>").join("");
      autoLogEl.scrollTop = autoLogEl.scrollHeight;
    }

    const pvBox = $("extPreviewBox");
    if (pvBox) {
      const showPv = !!(pv && pv.filters);
      pvBox.classList.toggle("hidden", !showPv);
      if (showPv) {
        const taskStatus = (ledger && ledger.task_status && typeof ledger.task_status === "object")
          ? ledger.task_status : {};
        const liveResults = {};
        (Array.isArray(live.results) ? live.results : []).forEach((r) => {
          const rid = String((r && (r.id != null ? r.id : r.order_id)) || "");
          if (rid) liveResults[rid] = r;
        });
        const items = Array.isArray(pv.items) ? pv.items.slice(0, 30) : [];
        const seen = { ready: 0, done: 0, review: 0, recheck: 0, live: 0 };
        const rows = items.map((it) => {
          const slug = normalizePlatform(it.platform || "");
          const st = extPreviewTaskState(it, taskStatus, liveResults);
          if (seen[st.key] != null) seen[st.key] += 1;
          const target = String(it.target || "").trim();
          return '<div class="ext-preview-item is-' + esc(st.key) + '" title="' + esc(st.title) + '">' +
            '<div class="ext-preview-main"><span class="mono faint">#' + esc(it.id) + "</span> " +
              platformCell(slug) + ' <span class="badge cyan">' + esc(extActionLabel(it.action)) + "</span> " +
              (it.account ? '<span class="ext-preview-acc">@' + esc(it.account) + "</span> " : "") +
              (target ? '<span class="ext-preview-target">' + esc(target) + "</span>" : "") + "</div>" +
            '<div class="ext-preview-side"><span class="ext-preview-reward">' + money(it.reward) +
              '</span> <span class="badge ' + esc(st.badge) + '">' + esc(st.label) + "</span></div></div>";
        }).join("");
        const pvBadge = $("extPreviewBadge");
        if (pvBadge) {
          const parts = [];
          if (pv.ok) {
            if (seen.done) parts.push(seen.done + " selesai");
            if (seen.ready) parts.push(seen.ready + " siap");
            if (seen.review) parts.push(seen.review + " review");
            if (seen.recheck) parts.push(seen.recheck + " cek ulang");
            if (seen.live) parts.push(seen.live + " berjalan");
          }
          pvBadge.textContent = pv.ok
            ? (parts.join(" · ") || (Number(pv.eligible_count) + " siap"))
            : "preview gagal";
          pvBadge.className = "badge " + (!pv.ok ? "red" : (seen.done && !seen.ready ? "green" : "purple"));
        }
        const summaryBits = [];
        if (items.length) summaryBits.push(items.length + " tugas");
        if (seen.done) summaryBits.push(seen.done + " selesai");
        if (seen.ready) summaryBits.push(seen.ready + " siap");
        if (seen.review) summaryBits.push(seen.review + " review");
        if (seen.recheck) summaryBits.push(seen.recheck + " cek ulang");
        const summaryText = (pvMatches ? "" : "Filter berubah — ") +
          (summaryBits.length ? summaryBits.join(" · ") : (pv.error || pv.message || "Preview selesai."));
        const summaryEl = $("extPreviewSummary");
        if (summaryEl) {
          summaryEl.textContent = summaryText;
          summaryEl.title = pv.message || pv.error || "";
        }
        const pvList = $("extPreviewList");
        if (pvList) {
          pvList.innerHTML = rows || '<div class="ext-preview-empty">Tidak ada item preview.</div>';
        }
      }
    }
    const activityCount = (Array.isArray(live.log) ? live.log.length : 0) +
      (Array.isArray(auto.log) ? auto.log.length : 0) +
      (Array.isArray(live.results) ? live.results.length : 0);
    ["extOpenActivityBtn", "extOpenAutoActivityBtn", "extOpenRunActivityBtn"].forEach((id) => {
      const btn = $(id);
      if (!btn) return;
      btn.classList.toggle("has-activity", activityCount > 0);
      btn.title = activityCount > 0
        ? ("Buka aktivitas tugas (" + activityCount + " event)")
        : "Buka aktivitas tugas";
    });

    const runBadge = $("extRunBadge");
    if (runBadge) {
      runBadge.textContent = running
        ? (live.trigger === "auto" ? "AUTO RUN" : "RUNNING")
        : (live.finished_at ? (live.ok ? "SELESAI" : "GAGAL") : "IDLE");
      runBadge.className = "badge " + (running ? "amber" : (live.finished_at ? (live.ok ? "green" : "red") : "gray"));
    }
    setText("extRunMessage", running
      ? ((live.progress && live.progress.message) || "Berjalan…")
      : (live.error || live.message || "Belum ada run live pada sesi ini."));
    const progEl = $("extRunProgress");
    if (progEl) {
      const progress = live.progress || {};
      const showProg = running || !!live.aborted_reason;
      progEl.classList.toggle("hidden", !showProg);
      if (showProg) {
        progEl.innerHTML = running
          ? icon("i-activity") + "<span>" + esc(progress.kind || "run") + " · " + esc(progress.message || "…") + "</span>"
          : icon("i-info") + "<span>Dihentikan/dihentikan otomatis: " + esc(live.aborted_reason || "run berhenti") + "</span>";
      }
    }
    const countsEl = $("extRunCounts");
    if (countsEl) {
      const dc = live.counts || {};
      const hasRunCounts = live.finished_at && live.counts && Object.keys(live.counts).length;
      const chips = [];
      if (hasRunCounts) {
        chips.push("Run ini: executed " + (Number(dc.executed) || 0) +
          " · submitted " + (Number(dc.submitted) || 0) +
          " · settled " + (Number(dc.settled) || 0) +
          " · ditolak " + (Number(dc.rejected) || 0) +
          " · dilewati " + (Number(dc.skipped) || 0) +
          " · error " + (Number(dc.errors) || 0) +
          " · +" + money(dc.earned || 0));
      }
      chips.push("Total ledger: executed " + (Number(at.executed) || 0) +
        " · submitted " + (Number(at.submitted) || 0) +
        " · settled " + (Number(at.settled) || 0) +
        " · earned " + money(at.earned || 0));
      countsEl.innerHTML = chips.map((t) => '<span class="ext-count-chip">' + esc(t) + "</span>").join("");
    }
    const logEl = $("extRunLog");
    if (logEl) {
      const lines = Array.isArray(live.log) ? live.log.slice(-12) : [];
      logEl.classList.toggle("hidden", !lines.length);
      logEl.innerHTML = lines.map((ln) => '<div class="ext-log-line"><span class="ext-log-time">' +
        esc(fmtClock(ln.ts)) + "</span><span>" + esc(ln.message || "") + "</span></div>").join("");
      logEl.scrollTop = logEl.scrollHeight;
    }
    const resultsEl = $("extRunResults");
    if (resultsEl) {
      const results = Array.isArray(live.results) ? live.results.slice(0, 15) : [];
      resultsEl.classList.toggle("hidden", !results.length);
      resultsEl.innerHTML = results.map((r) => {
        const slug = normalizePlatform(r.platform || "");
        const status = String(r.status || "");
        const cls = status === "approved" ? "green" : (status === "pending_review" ? "amber"
          : (status === "verify_pending" ? "cyan" : (status === "skipped" ? "gray" : "red")));
        const statusText = { approved: "approved", pending_review: "review", verify_pending: "cek ulang",
          skipped: "dilewati", rejected: "ditolak", failed: "gagal" }[status] || status || "—";
        return '<div class="ext-result-line"><span class="mono faint">#' + esc(r.id || r.order_id || "?") + "</span> " +
          platformCell(slug) + ' <span class="badge cyan">' + esc(extActionLabel(r.action)) + "</span> " +
          '<span class="badge ' + cls + '">' + esc(statusText) + "</span> " +
          '<span class="ext-result-msg">' + esc(r.message || r.reason || "") + "</span></div>";
      }).join("");
    }

    if (live.finished_at && flags.watchRunId && flags.watchRunId === live.run_id) {
      const runId = flags.watchRunId;
      flags.watchRunId = "";
      const dc = live.counts || {};
      if (live.ok) {
        toast("Run live selesai: " + (Number(live.processed) || 0) + " diproses · settled " +
          (Number(dc.settled) || 0) + " · +" + money(dc.earned || 0), "success");
      } else {
        toast("Run live: " + String(live.message || live.error || live.aborted_reason || "terhenti"), "error");
      }
      void runId;
    }
    if (sessionJob.finished_at && flags.watchSessionStarted &&
        Number(sessionJob.started_at) === Number(flags.watchSessionStarted)) {
      flags.watchSessionStarted = 0;
      if (sessionJob.ok) toast(sessionJob.message || "Sesi browser tersimpan.", "success");
      else if (sessionJob.cancelled) toast("Login sesi dibatalkan.", "info");
      else toast("Login sesi: " + String(sessionJob.error || sessionJob.message || "gagal"), "error");
    }
  }

  async function loadExternalSnapshot(force) {
    if (state.external.busy) return;
    state.external.busy = true;
    const loadToken = force ? beginPageLoading("Memuat katalog tugas web (read-only)…") : 0;
    if (state.data && state.view === "external") renderExternal(state.data);
    try {
      const res = force
        ? await api("/api/external/refresh", { method: "POST", body: "{}" })
        : await api("/api/external/tasks");
      const snap = res && res.external ? res.external : null;
      if (snap) {
        state.external.data = snap;
        state.external.loaded = true;
        if (state.data) {
          // Only merge catalog fields; keep live/auto/session/policy summary
          // from /api/state so mock or concurrent updates are not overwritten.
          state.data.external = Object.assign({}, state.data.external || {}, {
            loaded: !!snap.loaded,
            loading: !!snap.loading,
            fetched_at: snap.fetched_at,
            fetched_iso: snap.fetched_iso,
            platforms: snap.platforms,
            connected_platforms: snap.connected_platforms,
            counts: snap.counts,
            platform_meta: snap.platform_meta,
            caps: snap.caps,
            stale: !!snap.stale,
            error: snap.error || "",
            session_found: snap.session_found,
            site_url: snap.site_url,
          });
        }
      }
      if (force) {
        if (snap && snap.ok) {
          const total = Number(((snap.counts || {}).total) || 0);
          toast("Katalog web dimuat: " + total + " tugas (read-only)", "success");
          if (!total) toast("Belum ada tugas web tersedia untuk platform terpilih", "info");
        } else if (snap && snap.error) {
          toast("Gagal memuat katalog web: " + snap.error, "error");
        }
      }
    } catch (err) {
      toast("Gagal memuat katalog web: " + err.message, "error");
      if (force && state.external.data) {
        state.external.data = Object.assign({}, state.external.data, {
          stale: true, error: err.message,
        });
      }
    } finally {
      state.external.busy = false;
      if (state.data && state.view === "external") renderExternal(state.data);
      if (loadToken) await endPageLoading(loadToken, 600);
    }
  }

  function refreshExternalSoon() {
    if (!state.polling && !state.shuttingDown) pollState();
  }

  function extPatchLive(live, extra) {
    if (!state.data) return;
    state.data.external = state.data.external || {};
    if (live && typeof live === "object") state.data.external.live = live;
    if (extra && typeof extra === "object") Object.assign(state.data.external, extra);
    renderExternalSurfaces();
  }

  async function loadExternalPreview() {
    if (state.external.previewBusy) return;
    const payload = extCurrentRunFilters();
    state.external.previewBusy = true;
    const loadToken = beginPageLoading("Menyusun preview eksekutor (read-only)…");
    if (state.data && state.view === "external") renderExternal(state.data);
    try {
      const res = await api("/api/external/preview", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      const pv = res && res.preview ? res.preview : null;
      if (pv) {
        pv.filters = pv.filters || {
          platform: payload.platform, action: payload.action, limit: payload.limit,
        };
        state.external.preview = pv;
        if (pv.ok) {
          const ready = Number(pv.eligible_count) || 0;
          toast("Preview: " + ready + " tugas siap · " + (Number(pv.skipped_count) || 0) +
            " dilewati" + (ready ? "" : " (0 aksi dikirim)"), ready ? "success" : "info");
        } else {
          toast("Preview gagal: " + String(pv.error || "katalog web tidak terbaca"), "error");
        }
      }
    } catch (err) {
      state.external.preview = {
        ok: false, filters: payload, items: [], eligible_count: 0, skipped_count: 0,
        error: String((err && err.message) || err),
      };
      toast("Preview gagal: " + String((err && err.message) || err), "error");
    } finally {
      state.external.previewBusy = false;
      if (state.data && state.view === "external") renderExternal(state.data);
      await endPageLoading(loadToken, 600);
    }
  }

  async function performExternalRun(filters) {
    if (state.external.runBusy) return;
    state.external.runBusy = true;
    const loadToken = beginPageLoading("Memulai run live…");
    renderExternalSurfaces();
    try {
      const res = await api("/api/external/run", {
        method: "POST",
        body: JSON.stringify({
          confirm: true,
          platform: filters.platform,
          action: filters.action,
          limit: filters.limit,
        }),
      });
      if (res && res.live) {
        state.external.watchRunId = res.live.run_id || "";
        extPatchLive(res.live);
        toast("Run live dimulai — progress tampil di panel eksekutor", "info");
      }
    } catch (err) {
      toast("Gagal memulai run live: " + String((err && err.message) || err), "error");
    } finally {
      state.external.runBusy = false;
      renderExternalSurfaces();
      await endPageLoading(loadToken, 500);
      refreshExternalSoon();
    }
  }

  function startExternalRun() {
    if (state.external.runBusy) return;
    const ext = (state.data && state.data.external) || {};
    if (!ext.live_actions) {
      toast("Aksi live terkunci — aktifkan izin live dulu", "info");
      return;
    }
    if (ext.live && ext.live.running) {
      toast("Run live masih berjalan", "info");
      return;
    }
    const pv = state.external.preview;
    const filters = extCurrentRunFilters();
    if (!pv || !pv.ok || !Number(pv.eligible_count) ||
        !pv.filters || pv.filters.platform !== filters.platform ||
        pv.filters.action !== filters.action ||
        Number(pv.filters.limit) !== Number(filters.limit)) {
      toast("Jalankan Preview (read-only) untuk filter ini dulu", "info");
      return;
    }
    const platformName = filters.platform === "all"
      ? "semua platform" : platformInfo(filters.platform).name;
    const actionName = filters.action === "all"
      ? "semua aksi" : extActionLabel(filters.action);
    openConfirm({
      title: "Jalankan aksi live?",
      message: "Eksekutor akan mengirim aksi nyata ke PR.Social (" + platformName + " · " +
        actionName + " · " + extLimitLabel(filters.limit) + ", " + Number(pv.eligible_count) +
        " siap) memakai sesi browser platform tersimpan. Aksi hanya dihitung setelah " +
        "verifikasi halaman dan PR.Social.",
      confirmLabel: "Jalankan live",
      confirmIcon: "i-zap",
      onConfirm: () => performExternalRun(filters),
    });
  }

  async function stopExternalRun() {
    if (state.external.runBusy) return;
    state.external.runBusy = true;
    renderExternalSurfaces();
    try {
      const res = await api("/api/external/stop", { method: "POST", body: "{}" });
      if (res && res.live) {
        extPatchLive(res.live);
        toast("Permintaan berhenti dikirim — menunggu langkah aktif selesai", "info");
      }
    } catch (err) {
      toast("Gagal menghentikan run: " + String((err && err.message) || err), "error");
    } finally {
      state.external.runBusy = false;
      renderExternalSurfaces();
      refreshExternalSoon();
    }
  }

  async function performExternalAutoStart(filters) {
    if (state.external.autoBusy) return;
    state.external.autoBusy = true;
    const loadToken = beginPageLoading("Memulai auto eksekusi live…");
    renderExternalSurfaces();
    try {
      const res = await api("/api/external/auto/start", {
        method: "POST",
        body: JSON.stringify({
          confirm: true,
          platform: filters.platform,
          action: filters.action,
          limit: filters.limit,
        }),
      });
      if (res && res.auto && state.data) {
        state.data.external = state.data.external || {};
        state.data.external.auto = res.auto;
      }
      toast(res.message || "Auto eksekusi aktif", "success");
    } catch (err) {
      toast("Gagal memulai auto eksekusi: " + String((err && err.message) || err), "error");
    } finally {
      state.external.autoBusy = false;
      renderExternalSurfaces();
      await endPageLoading(loadToken, 500);
      refreshExternalSoon();
    }
  }

  function startExternalAuto(filtersOverride) {
    if (state.external.autoBusy) return;
    const ext = externalSummaryNow();
    if (!ext.live_actions) {
      toast("Aksi live terkunci — aktifkan izin live dulu", "info");
      return;
    }
    const auto = ext.auto || {};
    if (auto.running || auto.stopping) {
      toast("Auto eksekusi masih berjalan — hentikan dulu", "info");
      return;
    }
    const filters = filtersOverride || extCurrentRunFilters();
    const platformName = filters.platform === "all"
      ? "semua platform" : platformInfo(filters.platform).name;
    const actionName = filters.action === "all"
      ? "semua aksi" : extActionLabel(filters.action);
    openConfirm({
      title: "Mulai auto eksekusi live?",
      message: "Auto akan memeriksa katalog secara berkala dan otomatis menjalankan tugas siap " +
        "+ cek ulang / auto konfirmasi tugas pending PR.Social (" + platformName + " · " +
        actionName + " · " + extLimitRunLabel(filters.limit) + ") memakai sesi browser " +
        "tersimpan, sampai kamu klik Hentikan auto atau izin live dikunci. Konfirmasi ini " +
        "mencakup run berulang; counter hanya naik setelah verifikasi halaman + PR.Social.",
      confirmLabel: "Mulai auto",
      confirmIcon: "i-play",
      onConfirm: () => performExternalAutoStart(filters),
    });
  }

  async function stopExternalAuto() {
    if (state.external.autoBusy) return;
    state.external.autoBusy = true;
    const loadToken = beginPageLoading("Menghentikan auto eksekusi…");
    renderExternalSurfaces();
    try {
      const res = await api("/api/external/auto/stop", { method: "POST", body: "{}" });
      if (res && res.auto && state.data) {
        state.data.external = state.data.external || {};
        state.data.external.auto = res.auto;
      }
      const still = !!(res && res.auto && (res.auto.running || res.auto.stopping));
      toast(still
        ? "Permintaan berhenti auto dikirim — menunggu langkah aktif selesai"
        : "Auto eksekusi nonaktif", "info");
    } catch (err) {
      toast("Gagal menghentikan auto eksekusi: " + String((err && err.message) || err), "error");
    } finally {
      state.external.autoBusy = false;
      renderExternalSurfaces();
      await endPageLoading(loadToken, 500);
      refreshExternalSoon();
    }
  }

  async function setExternalLive(enabled) {
    if (state.external.gateBusy) return;
    state.external.gateBusy = true;
    const loadToken = beginPageLoading(enabled ? "Mengaktifkan izin live…" : "Mengunci aksi live…");
    renderExternalSurfaces();
    try {
      const res = await api("/api/external/live", {
        method: "POST",
        body: JSON.stringify({ enabled: !!enabled, confirm: !!enabled }),
      });
      if (res && res.external && state.data) {
        state.data.external = Object.assign({}, state.data.external || {}, res.external);
      }
      toast((res && res.message) || (enabled ? "Izin live aktif" : "Aksi live dikunci"), "success");
    } catch (err) {
      toast("Gagal mengubah izin live: " + String((err && err.message) || err), "error");
    } finally {
      state.external.gateBusy = false;
      renderExternalSurfaces();
      await endPageLoading(loadToken, 500);
      refreshExternalSoon();
    }
  }

  function toggleExternalLive() {
    if (state.external.gateBusy) return;
    const ext = externalSummaryNow();
    if (ext.live && ext.live.running) {
      toast("Izin live tidak bisa diubah saat run berjalan", "info");
      return;
    }
    if (ext.live_actions) {
      setExternalLive(false);
      return;
    }
    openConfirm({
      title: "Aktifkan izin aksi live?",
      message: "Izin ini membuka tombol eksekusi nyata (follow / like / star / fork) lewat " +
        "browser memakai sesi platform tersimpan. Setiap run tetap butuh konfirmasi terpisah, " +
        "dan semua aksi hanya dihitung setelah terverifikasi. Kamu bisa mengunci kembali kapan saja.",
      confirmLabel: "Aktifkan izin",
      confirmIcon: "i-shield",
      onConfirm: () => setExternalLive(true),
    });
  }

  async function connectExternalSession(platform) {
    const slug = normalizePlatform(String(platform || ""));
    if (!slug || state.external.sessionBusy) return;
    const ext = (state.data && state.data.external) || {};
    if (ext.session_connect && ext.session_connect.running) {
      toast("Proses login browser masih berjalan — selesaikan atau batalkan dulu", "info");
      return;
    }
    state.external.sessionBusy = true;
    const label = platformInfo(slug).name || slug;
    const loadToken = beginPageLoading("Membuka jendela login " + label + "…");
    if (state.data && state.view === "external") renderExternal(state.data);
    try {
      const res = await api("/api/external/session/connect", {
        method: "POST",
        body: JSON.stringify({ platform: slug }),
      });
      if (res && res.session_connect) {
        const job = res.session_connect;
        state.external.watchSessionStarted = Number(job.started_at) || 1;
        if (state.data) {
          state.data.external = state.data.external || {};
          state.data.external.session_connect = job;
        }
        toast("Jendela browser dibuka — login manual di jendela tersebut; sesi tersimpan otomatis", "info");
      }
    } catch (err) {
      toast("Gagal membuka login sesi: " + String((err && err.message) || err), "error");
    } finally {
      state.external.sessionBusy = false;
      if (state.data && state.view === "external") renderExternal(state.data);
      await endPageLoading(loadToken, 500);
      refreshExternalSoon();
    }
  }

  async function cancelExternalSession() {
    if (state.external.sessionBusy) return;
    state.external.sessionBusy = true;
    if (state.data && state.view === "external") renderExternal(state.data);
    try {
      const res = await api("/api/external/session/cancel", { method: "POST", body: "{}" });
      if (res && res.session_connect && state.data) {
        state.data.external = state.data.external || {};
        state.data.external.session_connect = res.session_connect;
        toast("Pembatalan login diminta…", "info");
      }
      state.external.watchSessionStarted = 0;
    } catch (err) {
      toast("Gagal membatalkan login: " + String((err && err.message) || err), "error");
    } finally {
      state.external.sessionBusy = false;
      if (state.data && state.view === "external") renderExternal(state.data);
      refreshExternalSoon();
    }
  }

  function clearExternalSession(platform) {
    const slug = normalizePlatform(String(platform || ""));
    if (!slug) return;
    const label = platformInfo(slug).name || slug;
    openConfirm({
      title: "Putuskan sesi browser?",
      message: "Hapus file sesi browser " + label + " (" + slug + ") dari folder sessions/? " +
        "Kamu perlu login ulang untuk menjalankan aksi live di platform ini.",
      confirmLabel: "Putuskan",
      confirmIcon: "i-trash",
      onConfirm: async () => {
        if (state.external.sessionBusy) return;
        state.external.sessionBusy = true;
        const loadToken = beginPageLoading("Menghapus sesi browser " + label + "…");
        if (state.data && state.view === "external") renderExternal(state.data);
        try {
          const res = await api("/api/external/session/clear", {
            method: "POST",
            body: JSON.stringify({ platform: slug, confirm: true }),
          });
          if (state.data && res && res.sessions) {
            state.data.external = state.data.external || {};
            state.data.external.sessions = res.sessions;
          }
          toast((res && res.message) || ("Sesi " + label + " dihapus"), "success");
        } catch (err) {
          toast("Gagal memutus sesi: " + String((err && err.message) || err), "error");
        } finally {
          state.external.sessionBusy = false;
          if (state.data && state.view === "external") renderExternal(state.data);
          await endPageLoading(loadToken, 500);
          refreshExternalSoon();
        }
      },
    });
  }

  const EXT_IMPORT_HINTS = {
    twitter: "X (Twitter) butuh cookie auth_token + ct0 dari domain x.com. Login dulu di Brave/Chrome biasa yang tidak terblokir.",
    github: "GitHub butuh cookie user_session (atau logged_in=yes) dari domain github.com.",
    tiktok: "TikTok butuh cookie sessionid / sessionid_ss / sid_tt dari domain tiktok.com.",
    telegram: "Telegram Web K menyimpan login di localStorage (account1…account4 / dcN_auth_key), bukan cookie. Login dulu di web.telegram.org/k/, lalu impor JSON storage state yang menyertakan origins localStorage — atau pakai Hubungkan untuk login manual.",
  };

  function updateExtImportHint() {
    const hint = $("extImportHint");
    const sel = $("extImportPlatform");
    if (!hint) return;
    const key = sel ? String(sel.value || "twitter") : "twitter";
    hint.textContent = EXT_IMPORT_HINTS[key] || "";
  }

  function openExternalSessionImport(platform) {
    const slug = normalizePlatform(String(platform || "twitter"));
    if (!extPlatformSupported(slug)) return;
    const form = $("extImportForm");
    if (form) form.reset();
    const sel = $("extImportPlatform");
    if (sel) sel.value = EXT_SUPPORTED_FALLBACK.indexOf(slug) !== -1 ? slug : "twitter";
    const err = $("extImportError");
    if (err) { err.textContent = ""; err.classList.add("hidden"); }
    updateExtImportHint();
    openModal("modalExtSessionImport");
    window.setTimeout(() => {
      try { $("extImportText").focus(); } catch (e) { /* noop */ }
    }, 60);
  }

  function readExtImportFile(evt) {
    const file = evt.target.files && evt.target.files[0];
    const errEl = $("extImportError");
    if (!file) return;
    if (file.size > 1000000) {
      errEl.textContent = "File sesi terlalu besar (maks 1 MB).";
      errEl.classList.remove("hidden");
      evt.target.value = "";
      return;
    }
    errEl.classList.add("hidden");
    errEl.textContent = "";
    file.text().then((text) => {
      $("extImportText").value = text;
    }).catch((e) => {
      errEl.textContent = "Gagal membaca file: " + (e && e.message ? e.message : "tidak diketahui");
      errEl.classList.remove("hidden");
    });
  }

  async function submitExternalSessionImport(evt) {
    evt.preventDefault();
    const errEl = $("extImportError");
    errEl.classList.add("hidden");
    errEl.textContent = "";
    const raw = ($("extImportText").value || "").trim();
    const platform = ($("extImportPlatform").value || "").trim();
    if (!raw) {
      errEl.textContent = "Tempel JSON sesi/cookie atau pilih file ekspor dulu.";
      errEl.classList.remove("hidden");
      try { $("extImportText").focus(); } catch (e) { /* noop */ }
      return;
    }
    const btn = $("extImportSubmitBtn");
    const label = btn.querySelector("span");
    btn.disabled = true;
    if (label) label.textContent = "Mengimpor sesi…";
    const loadToken = beginPageLoading("Mengimpor sesi browser…");
    try {
      const res = await api("/api/external/session/import", {
        method: "POST",
        body: JSON.stringify({ platform: platform, raw: raw }),
      });
      $("extImportText").value = "";
      $("extImportFile").value = "";
      closeModal("modalExtSessionImport");
      toast(res.message || "Sesi browser diimpor", "success");
      state.external.preview = null;
      if (state.data && res.sessions) {
        state.data.external = state.data.external || {};
        state.data.external.sessions = res.sessions;
      }
      if (state.data && state.view === "external") renderExternal(state.data);
      refreshExternalSoon();
    } catch (err) {
      errEl.textContent = String((err && err.message) || err);
      errEl.classList.remove("hidden");
      toast("Import sesi gagal: " + errEl.textContent, "error");
    } finally {
      btn.disabled = false;
      if (label) label.textContent = "Import & Simpan (0600)";
      await endPageLoading(loadToken, 500);
    }
  }

  /* ------------------------------ generate: PR.SOCIAL ------------------------------ */

  function updateGenEmailExtra() {
    const mode = state.currentEmailMode || normalizeEmailMode($("genMode").value);
    const tagField = $("genTagField");
    if (tagField) tagField.classList.toggle("hidden", mode !== "alias");
    const preview = $("genEmailPreview");
    if (preview) {
      preview.textContent = emailModePreview(
        mode,
        $("genEmailSource").value,
        $("genTag") ? $("genTag").value : state.emailTag,
        $("genCount") ? $("genCount").value : 1
      );
    }
  }

  function updateEmailField() {
    const mode = normalizeEmailMode($("genMode").value);
    state.currentEmailMode = mode;
    const meta = EMAIL_META[mode] || EMAIL_META.alias;
    $("genEmailLabel").textContent = meta[0];
    const input = $("genEmailSource");
    input.placeholder = meta[1];
    input.value = state.emailDrafts[mode] || "";
    $("genEmailHint").textContent = meta[2];
    if ($("genTag")) $("genTag").value = state.emailTag || "prs";
    updateGenEmailExtra();
  }

  function updateImapVisibility() {
    const imap = $("genVerify").value === "imap";
    $("imapFields").classList.toggle("hidden", !imap);
    if (state.data) {
      const info = (((state.data.config || {}).registration || {}).imap) || {};
      if (info.password_set && !$("genImapPass").value) {
        $("imapPassHint").textContent = "Password tersimpan — kosongkan untuk memakai yang ada";
      } else if (!info.password_set) {
        $("imapPassHint").textContent = "Disimpan hanya di memori sesi ini";
      }
    }
  }

  function initGenerateForm(reg) {
    if (state.genFormReady) return;
    state.genFormReady = true;
    $("genCount").value = reg.count || 1;
    $("genPrefix").value = reg.username_prefix || "user";
    const initialMode = normalizeEmailMode(reg.email_mode || "alias");
    $("genMode").value = initialMode;
    $("genVerify").value = reg.verify || "none";
    $("genReferral").value = reg.referral_code || "";
    state.emailTag = sanitizeEmailTag(reg.email_plus_prefix || "prs");
    state.emailDrafts = {
      alias: (initialMode === "alias" || initialMode === "real") ? (reg.email_base || "") : "",
      real: (initialMode === "alias" || initialMode === "real") ? (reg.email_base || "") : "",
      domain: initialMode === "domain" ? (reg.email_domain || "") : "",
      list: initialMode === "list" ? (reg.email_list_file || "emails.txt") : "emails.txt",
    };
    if (!state.emailDrafts.list) state.emailDrafts.list = "emails.txt";
    state.currentEmailMode = $("genMode").value;
    updateEmailField();
    const imap = reg.imap || {};
    $("genImapHost").value = imap.host || "";
    $("genImapPort").value = imap.port || 993;
    $("genImapUser").value = imap.user || "";
    $("genImapPass").value = "";
    $("genBrowserHeaded").checked = true;
    $("genBrowserHeadless").checked = false;
    $("genClaim").checked = reg.claim_api_key !== false;
    updateImapVisibility();
  }

  function genFormError(message) {
    const box = $("genFormError");
    if (!message) { box.classList.add("hidden"); box.textContent = ""; return; }
    box.textContent = message;
    box.classList.remove("hidden");
  }

  function renderGenerate(data) {
    const reg = data.config.registration;
    initGenerateForm(reg);
    $("genActiveToken").textContent = data.config.token_present ? data.config.api_token_masked : "belum ada";
    $("genOutputPath").textContent = reg.output;
    const genView = data.generate || { state: null, records: [] };
    const st = genView.state;
    const running = !!(st && st.running);
    const iconEl = $("genStatusIcon");
    const titleEl = $("genStatusTitle");
    const subEl = $("genStatusSub");
    const progEl = $("genProgress");
    const tokenEl = $("genTokenMsg");
    const logEl = $("genLog");
    iconEl.className = "gen-status-icon";
    progEl.classList.add("hidden");
    tokenEl.classList.add("hidden");
    if (running) {
      iconEl.classList.add("running");
      iconEl.innerHTML = icon("i-clock");
      titleEl.textContent = "Sedang berjalan";
      subEl.textContent = "Browser " + (st.headed ? "Tampil" : "Headless") +
        " — selesaikan Turnstile di jendela browser jika diminta. Proses berjalan di background.";
      progEl.classList.remove("hidden");
      $("genElapsed").textContent = (Number(st.elapsed) || 0).toFixed(1) + "s";
    } else if (st && st.error) {
      iconEl.classList.add("error");
      iconEl.innerHTML = icon("i-alert");
      titleEl.textContent = "Generate gagal";
      subEl.textContent = st.error;
    } else if (st && st.done) {
      const records = genView.records || [];
      const ok = records.filter((r) => r.status === "registered").length;
      const failed = records.filter((r) => r.status === "failed").length;
      iconEl.classList.add(ok ? "success" : "error");
      iconEl.innerHTML = icon(ok ? "i-check" : "i-alert");
      titleEl.textContent = "Selesai";
      subEl.textContent = ok + " berhasil · " + failed + " gagal · " +
        (Number(st.elapsed) || 0).toFixed(1) + "s";
      if (st.token_msg) {
        tokenEl.textContent = st.token_msg;
        tokenEl.classList.remove("hidden");
      }
    } else {
      iconEl.innerHTML = icon("i-wand");
      titleEl.textContent = "Siap";
      subEl.textContent = "Isi form lalu klik Mulai Generate. Playwright akan membuka browser dan menangani Turnstile otomatis.";
    }
    if (st) {
      const lines = (data.feed || []).slice(-4);
      logEl.textContent = lines.join("\n");
    } else {
      logEl.textContent = "";
    }

    const submit = $("genSubmitBtn");
    submit.disabled = running;
    const label = submit.querySelector("span");
    if (label) label.textContent = running ? "Sedang berjalan…" : "Mulai Generate";

    const records = genView.records || [];
    $("genRecordsTitle").textContent = "Akun hasil generate" + (records.length ? " (" + records.length + ")" : "");
    const tbody = $("genRecordsBody");
    const tableWrap = tbody.closest(".table-wrap");
    const empty = $("genRecordsEmpty");
    if (!records.length) {
      tableWrap.classList.add("hidden");
      empty.classList.remove("hidden");
    } else {
      tableWrap.classList.remove("hidden");
      empty.classList.add("hidden");
      tbody.innerHTML = records.map((r) => {
        const status = String(r.status || "?");
        const stCls = status === "registered" ? "green" : status === "failed" ? "red" : "amber";
        let keyCell = '<span class="faint">—</span>';
        if (r.has_token) {
          keyCell = '<span class="key-cell">' + icon("i-key") + esc(r.api_token_masked) + "</span>";
        } else if (r.api_key_status) {
          keyCell = '<span class="badge">' + esc(r.api_key_status) + "</span>";
        }
        let actionCell = "";
        if (r.is_active) actionCell = '<span class="badge green">' + icon("i-check") + " Aktif</span>";
        else if (r.has_token) {
          actionCell = '<button class="btn btn-soft btn-sm js-use-token" type="button" data-username="' +
            esc(r.username) + '">' + icon("i-key") + "<span>Pakai token</span></button>";
        }
        return '<tr class="gen-rec-row"><td data-label="Username" class="strong mono gen-rec-user">@' + esc(r.username || "—") + "</td>" +
          '<td data-label="Email" class="muted gen-rec-email">' + esc(r.email || "—") + "</td>" +
          '<td data-label="Status" class="gen-rec-status"><span class="badge ' + stCls + '">' + esc(status) + "</span></td>" +
          '<td data-label="Verifikasi" class="gen-rec-verify">' + (r.verified ? '<span class="badge green">terverifikasi</span>' : '<span class="badge amber">belum</span>') + "</td>" +
          '<td data-label="API key" class="gen-rec-key">' + keyCell + "</td>" +
          '<td data-label="" class="gen-rec-actions"><div class="row-actions">' + actionCell + "</div></td></tr>";
      }).join("");
    }

    renderPlatformGen(data);
  }

  async function loadGenerateHistory() {
    try {
      const data = await api("/api/generate/history");
      if (state.data) {
        state.data.generate = data;
        if (state.view === "generate") renderActive();
      }
    } catch (err) {
      toast("Gagal memuat riwayat akun: " + err.message, "error");
    }
  }

  async function submitGenerate(evt) {
    evt.preventDefault();
    genFormError("");
    const count = Number($("genCount").value);
    if (!Number.isInteger(count) || count < 1 || count > 50) {
      genFormError("Jumlah akun harus angka bulat 1–50.");
      return;
    }
    const mode = normalizeEmailMode($("genMode").value);
    const source = ($("genEmailSource").value || "").trim();
    if ((mode === "alias" || mode === "real") && source.indexOf("@") === -1) {
      genFormError("Email dasar wajib diisi, contoh: nama@gmail.com.");
      return;
    }
    if (mode === "real" && count > 1) {
      genFormError("Mode email asli hanya untuk 1 akun — pilih Plus addressing untuk banyak akun.");
      return;
    }
    if (mode === "domain" && !source) {
      genFormError("Domain catch-all wajib diisi, contoh: mail.domainmu.com.");
      return;
    }
    if (mode === "list" && !source) {
      genFormError("File daftar email wajib diisi, contoh: emails.txt.");
      return;
    }
    const verify = $("genVerify").value;
    const payload = {
      count: count,
      prefix: ($("genPrefix").value || "user").trim() || "user",
      email_mode: mode,
      email_source: source,
      email_tag: sanitizeEmailTag($("genTag") ? $("genTag").value : "prs"),
      referral: ($("genReferral").value || "").trim(),
      verify: verify,
      headed: $("genBrowserHeaded").checked,
      claim_api_key: $("genClaim").checked,
    };
    if (verify === "imap") {
      const host = ($("genImapHost").value || "").trim();
      const user = ($("genImapUser").value || "").trim();
      const password = $("genImapPass").value || "";
      const existingPass = state.data && state.data.config.registration.imap.password_set;
      if (!host || !user || (!password && !existingPass)) {
        genFormError("IMAP host, user, dan password wajib diisi untuk verifikasi imap.");
        return;
      }
      payload.imap_host = host;
      payload.imap_port = $("genImapPort").value || 993;
      payload.imap_user = user;
      payload.imap_password = password;
    }
    const btn = $("genSubmitBtn");
    btn.disabled = true;
    const loadToken = beginPageLoading("Memulai generate akun PR.SOCIAL…");
    try {
      const res = await api("/api/generate/start", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      if (state.data) state.data.generate = res;
      toast("Generate akun dimulai", "success");
      renderActive();
      await pollState();
    } catch (err) {
      genFormError(err.message);
      btn.disabled = false;
    } finally {
      await endPageLoading(loadToken, 650);
    }
  }

  async function activateToken(username, btn) {
    if (btn) btn.disabled = true;
    try {
      const res = await api("/api/generate/activate", {
        method: "POST",
        body: JSON.stringify({ username: username }),
      });
      toast(res.message || "Token aktif diganti", "success");
      await pollState();
    } catch (err) {
      toast(err.message, "error");
      if (btn) btn.disabled = false;
    }
  }

  /* ------------------------------ generate: platform bundles ------------------------------ */

  function updatePgenEmailExtra() {
    const mode = state.pgenEmailMode || normalizeEmailMode($("pgenMode").value);
    const tagField = $("pgenTagField");
    if (tagField) tagField.classList.toggle("hidden", mode !== "alias");
    const preview = $("pgenEmailPreview");
    if (preview) {
      preview.textContent = emailModePreview(
        mode,
        $("pgenEmailSource").value,
        $("pgenTag") ? $("pgenTag").value : state.pgenEmailTag,
        $("pgenCount") ? $("pgenCount").value : 1
      );
    }
  }

  function updatePgenEmailField() {
    const mode = normalizeEmailMode($("pgenMode").value);
    state.pgenEmailMode = mode;
    const meta = EMAIL_META[mode] || EMAIL_META.alias;
    $("pgenEmailLabel").textContent = meta[0];
    const input = $("pgenEmailSource");
    input.placeholder = meta[1];
    input.value = state.pgenEmailDrafts[mode] || "";
    $("pgenEmailHint").textContent = meta[2];
    if ($("pgenTag")) $("pgenTag").value = state.pgenEmailTag || "prs";
    updatePgenEmailExtra();
  }

  function pgenFormError(message) {
    const box = $("pgenError");
    if (!message) { box.classList.add("hidden"); box.textContent = ""; return; }
    box.textContent = message;
    box.classList.remove("hidden");
  }

  const PGEN_STATUS_META = {
    generated: { cls: "gray", label: "Belum daftar" },
    queued: { cls: "amber", label: "Antre" },
    running: { cls: "amber", label: "Mendaftar…" },
    registered: { cls: "green", label: "Terdaftar" },
    verification_pending: { cls: "cyan", label: "Perlu verifikasi" },
    manual_required: { cls: "amber", label: "Perlu tindakan" },
    failed: { cls: "red", label: "Gagal" },
    cancelled: { cls: "gray", label: "Dibatalkan" },
  };

  function pgenExecMode() {
    const el = $("pgenExecMode");
    return el ? el.value : "auto";
  }

  function pgenRunning() {
    return !!(state.pgen.run && state.pgen.run.running);
  }

  function pgenSummaryText(s) {
    s = s || {};
    const parts = [];
    if (Number(s.registered)) parts.push((Number(s.registered) || 0) + " terdaftar");
    if (Number(s.verification_pending)) parts.push((Number(s.verification_pending) || 0) + " perlu verifikasi");
    if (Number(s.manual_required)) parts.push((Number(s.manual_required) || 0) + " perlu tindakan");
    if (Number(s.failed)) parts.push((Number(s.failed) || 0) + " gagal");
    if (Number(s.cancelled)) parts.push((Number(s.cancelled) || 0) + " dibatalkan");
    return parts.length ? parts.join(" · ") : "0 terdaftar";
  }

  function updatePgenImapVisibility() {
    const el = $("pgenVerify");
    const box = $("pgenImapFields");
    if (!el || !box) return;
    const on = el.value === "imap";
    box.classList.toggle("hidden", !on);
    const hint = $("pgenImapPassHint");
    if (!hint) return;
    const info = (((state.data || {}).config || {}).registration || {}).imap || {};
    if (info.password_set && !$("pgenImapPass").value) {
      hint.textContent = "Password tersimpan — kosongkan untuk memakai yang ada";
    } else if (!info.password_set) {
      hint.textContent = "Disimpan hanya di memori sesi ini";
    }
  }

  function updatePgenModeUi() {
    const auto = pgenExecMode() === "auto";
    const wrap = $("pgenAutoOptions");
    if (wrap) wrap.classList.toggle("hidden", !auto);
    const badge = $("pgenBadge");
    if (badge) {
      badge.textContent = auto ? "otomatis" : "kredensial";
      badge.className = "badge " + (auto ? "green" : "purple");
    }
    const hint = $("pgenExecHint");
    if (hint) {
      hint.textContent = auto
        ? "Playwright mengisi formulir pendaftaran, mengambil kode/link verifikasi dari email lewat IMAP, dan melanjutkan otomatis setelah CAPTCHA diselesaikan di jendela browser tampil."
        : "Hanya membuat bundel kredensial lokal (username, email, password, URL profil) tanpa membuka browser atau mendaftar.";
    }
    renderPgenStatus();
  }

  function collectPgenAutoOptions() {
    const verify = $("pgenVerify") ? $("pgenVerify").value : "none";
    const opts = {
      headed: $("pgenHeaded") ? !!$("pgenHeaded").checked : true,
      verify: verify,
    };
    if (verify === "imap") {
      const host = ($("pgenImapHost").value || "").trim();
      const user = ($("pgenImapUser").value || "").trim();
      const password = $("pgenImapPass").value || "";
      const existing = (((state.data || {}).config || {}).registration || {}).imap || {};
      if (!host || !user || (!password && !existing.password_set)) {
        throw new Error("IMAP host, user, dan password wajib diisi untuk verifikasi imap.");
      }
      opts.imap_host = host;
      opts.imap_port = $("pgenImapPort").value || 993;
      opts.imap_user = user;
      opts.imap_password = password;
    }
    return opts;
  }

  function initPlatformGenForm(reg) {
    if (state.pgenFormReady) return;
    state.pgenFormReady = true;
    $("pgenCount").value = 1;
    $("pgenPrefix").value = reg.username_prefix || "user";
    $("pgenMode").value = "alias";
    $("pgenPasswordLength").value = 16;
    state.pgenEmailDrafts = {
      alias: reg.email_base || "",
      real: reg.email_base || "",
      domain: reg.email_domain || "",
      list: reg.email_list_file || "emails.txt",
    };
    state.pgenEmailTag = sanitizeEmailTag(reg.email_plus_prefix || "prs");
    state.pgenEmailMode = "alias";
    const imap = reg.imap || {};
    if ($("pgenExecMode")) $("pgenExecMode").value = "auto";
    if ($("pgenHeaded")) $("pgenHeaded").checked = true;
    if ($("pgenVerify")) $("pgenVerify").value = (imap.password_set || imap.password) ? "imap" : "none";
    if ($("pgenImapHost")) $("pgenImapHost").value = imap.host || "";
    if ($("pgenImapPort")) $("pgenImapPort").value = imap.port || 993;
    if ($("pgenImapUser")) $("pgenImapUser").value = imap.user || "";
    if ($("pgenImapPass")) $("pgenImapPass").value = "";
    updatePgenEmailField();
    updatePgenImapVisibility();
    updatePgenModeUi();
  }

  function applyPlatformGenView(view) {
    if (!view) return;
    state.pgen.records = Array.isArray(view.records) ? view.records : [];
    state.pgen.total = Number(view.total) || state.pgen.records.length;
    state.pgen.output = view.output || "";
    state.pgen.by_platform = view.by_platform || {};
    state.pgen.counts = view.counts || {};
    if (view.capabilities) state.pgen.capabilities = view.capabilities;
    if (view.statuses) state.pgen.statuses = view.statuses;
    if (view.state !== undefined) state.pgen.run = view.state || null;
    if (state.pgen.run) state.pgen.wasRunning = !!state.pgen.run.running;
    if (view.seq !== undefined && view.seq !== null) state.pgen.seq = Number(view.seq);
    state.pgen.loaded = true;
  }

  async function loadPlatformGenHistory(opts) {
    if (state.pgenLoading) return;
    state.pgenLoading = true;
    try {
      const res = await api("/api/platformgen/history");
      applyPlatformGenView(res);
      if (state.data && state.view === "generate") renderActive();
    } catch (err) {
      if (!(opts && opts.silent)) toast("Gagal memuat kredensial platform: " + err.message, "error");
    } finally {
      state.pgenLoading = false;
    }
  }

  function renderPgenStatus() {
    const iconEl = $("pgenStatusIcon");
    const titleEl = $("pgenStatusTitle");
    const subEl = $("pgenStatusSub");
    if (!iconEl || !titleEl || !subEl) return;
    const run = state.pgen.run;
    const running = !!(run && run.running);
    const busy = !!state.pgen.busy;
    const progEl = $("pgenProgress");
    const trackEl = $("pgenProgressTrack");
    const fillEl = $("pgenProgressFill");
    const curEl = $("pgenCurrent");
    const logEl = $("pgenLog");
    const stopBtn = $("pgenStopBtn");
    iconEl.className = "gen-status-icon purple";
    if (progEl) progEl.classList.add("hidden");
    if (trackEl) trackEl.classList.add("hidden");
    if (curEl) { curEl.classList.add("hidden"); curEl.innerHTML = ""; }
    if (logEl) logEl.textContent = "";
    if (stopBtn) stopBtn.classList.toggle("hidden", !running);

    if (running) {
      iconEl.classList.add("running");
      iconEl.innerHTML = icon("i-clock");
      const total = Number(run.total) || 0;
      const done = Math.max(0, Math.min(total || done0(run), Number(run.completed) || 0));
      const cur = run.current;
      titleEl.textContent = run.stopping ? "Menghentikan…" : "Auto daftar berjalan…";
      let sub = "Browser " + (run.headed ? "Tampil" : "Headless") +
        " · verifikasi " + (run.verify === "imap" ? "IMAP" : "manual");
      if (cur && cur.username) {
        sub += " · sedang mendaftarkan @" + cur.username + " (" + platformInfo(cur.platform).name + ")";
      } else if (run.summary) {
        sub += " · " + pgenSummaryText(run.summary);
      }
      subEl.textContent = sub + ".";
      if (progEl) {
        progEl.classList.remove("hidden");
        $("pgenElapsed").textContent = (Number(run.elapsed) || 0).toFixed(1) + "s";
        $("pgenProgressCount").textContent = done + "/" + total + " selesai";
      }
      if (trackEl) {
        trackEl.classList.remove("hidden");
        if (fillEl) fillEl.style.width = (total ? Math.round((done * 100) / total) : 0) + "%";
      }
      if (curEl && cur && cur.username) {
        curEl.classList.remove("hidden");
        curEl.innerHTML = "Sedang diproses: <strong>@" + esc(cur.username) + "</strong> di " +
          esc(platformInfo(cur.platform).name);
      }
      if (logEl) {
        const lines = Array.isArray(run.log) ? run.log.slice(-12) : [];
        logEl.textContent = lines.join("\n");
      }
    } else if (busy) {
      iconEl.classList.add("running");
      iconEl.innerHTML = icon("i-clock");
      const auto = pgenExecMode() === "auto";
      titleEl.textContent = auto ? "Menyiapkan kredensial…" : "Membuat kredensial…";
      subEl.textContent = auto
        ? "Menyusun kredensial lalu memulai browser otomasi."
        : "Menyusun username unik, email, dan password acak kuat.";
    } else if (state.pgen.error) {
      iconEl.classList.add("error");
      iconEl.innerHTML = icon("i-alert");
      titleEl.textContent = "Generate gagal";
      subEl.textContent = state.pgen.error;
    } else if (state.pgen.lastResult) {
      const r = state.pgen.lastResult;
      iconEl.classList.add("success");
      iconEl.innerHTML = icon("i-check");
      titleEl.textContent = "Kredensial siap";
      subEl.textContent = r.created + " bundel untuk " + platformInfo(r.platform).name +
        " berhasil dibuat dan disimpan lokal. Password tersembunyi — klik ikon mata untuk melihat.";
    } else if (run && run.done) {
      const summary = run.summary || {};
      const ok = Number(summary.registered) || 0;
      const hasError = !!run.error;
      iconEl.classList.add(hasError ? "error" : (ok || Number(summary.verification_pending) ? "success" : "purple"));
      iconEl.innerHTML = icon(hasError ? "i-alert" : (ok ? "i-check" : "i-user-plus"));
      titleEl.textContent = hasError ? "Auto daftar gagal" : "Auto daftar selesai";
      subEl.textContent = hasError
        ? run.error
        : pgenSummaryText(summary) + " · " + (Number(run.elapsed) || 0).toFixed(1) + "s";
      if (logEl) {
        const lines = Array.isArray(run.log) ? run.log.slice(-12) : [];
        logEl.textContent = lines.join("\n");
      }
    } else {
      iconEl.innerHTML = icon("i-sparkles");
      titleEl.textContent = "Siap";
      subEl.textContent = "Pilih platform lalu klik Mulai Auto Daftar. Atau pilih mode Kredensial saja untuk membuat bundel tanpa mendaftar.";
    }

    const btn = $("pgenSubmitBtn");
    if (btn) {
      const auto = pgenExecMode() === "auto";
      btn.disabled = busy || running;
      const label = btn.querySelector("span");
      if (label) {
        label.textContent = running ? "Sedang berjalan…"
          : busy ? (auto ? "Menyiapkan…" : "Membuat kredensial…")
          : (auto ? "Mulai Auto Daftar" : "Generate Kredensial");
      }
    }
    if (stopBtn) stopBtn.disabled = !running || !!(run && run.stopping);
    const pendBtn = $("pgenSignupPendingBtn");
    if (pendBtn) pendBtn.disabled = busy || running;
  }

  function done0(run) {
    return Number(run && run.completed) || 0;
  }

  function renderPgenCapability(slug) {
    const el = $("pgenCapability");
    if (!el) return;
    const cap = (state.pgen.capabilities || {})[slug];
    if (!cap) {
      el.className = "pgen-capability";
      el.innerHTML = "";
      return;
    }
    if (!cap.auto) {
      el.className = "pgen-capability show warn";
      el.innerHTML = icon("i-alert") + " <strong>" + esc(platformInfo(slug).name) + ":</strong> " +
        esc(cap.note || "Platform ini butuh verifikasi manual.");
    } else {
      el.className = "pgen-capability show";
      el.innerHTML = icon("i-sparkles") + " <strong>" + esc(platformInfo(slug).name) + ":</strong> " +
        esc(cap.note || "Browser otomatis + verifikasi email.");
    }
  }

  function renderPgenMeta() {
    const host = $("pgenMetaStatus");
    if (!host) return;
    const slug = normalizePlatform($("pgenPlatform").value);
    const mode = $("pgenMode").value;
    const meta = EMAIL_META[mode] || [mode];
    const total = state.pgen.loaded
      ? state.pgen.total
      : ((state.data && state.data.platformgen && state.data.platformgen.total) || 0);
    const regCount = state.pgen.loaded
      ? (Number((state.pgen.counts || {}).registered) || 0)
      : ((state.data && state.data.platformgen && state.data.platformgen.registered) || 0);
    const cap = (state.pgen.capabilities || {})[slug];
    host.innerHTML =
      '<div class="pgen-meta-row"><span>Platform terpilih</span><strong class="pgen-meta-platform">' +
      platIcon(slug, "xs") + " " + esc(platformInfo(slug).name) + "</strong></div>" +
      '<div class="pgen-meta-row"><span>Kredensial tersimpan</span><strong>' + esc(total) + " bundel</strong></div>" +
      '<div class="pgen-meta-row"><span>Terdaftar otomatis</span><strong>' + esc(regCount) + " akun</strong></div>" +
      (cap ? '<div class="pgen-meta-row"><span>Dukungan otomatis</span><strong>' +
        esc(cap.auto ? "Browser + IMAP" : "Butuh nomor HP") + "</strong></div>" : "") +
      '<div class="pgen-meta-row"><span>Mode email</span><strong>' + esc(meta[0]) + "</strong></div>";
    renderPgenCapability(slug);
  }

  function renderPgenRecords() {
    const records = state.pgen.records || [];
    const tbody = $("pgenRecordsBody");
    const tableWrap = tbody.closest(".table-wrap");
    const empty = $("pgenRecordsEmpty");
    $("pgenRecordsTitle").textContent = "Kredensial platform" + (records.length ? " (" + records.length + ")" : "");
    if (!records.length) {
      tableWrap.classList.add("hidden");
      empty.classList.remove("hidden");
      tbody.innerHTML = "";
      return;
    }
    tableWrap.classList.remove("hidden");
    empty.classList.add("hidden");
    tbody.innerHTML = records.map((rec) => {
      const slug = normalizePlatform(rec.platform || "?");
      const info = platformInfo(slug);
      const username = String(rec.username || "");
      const key = slug + "::" + username;
      const revealed = !!state.pgen.revealed[key];
      const pw = revealed ? (rec.password || "") : "••••••••••••";
      const signup = rec.signup_url || signupUrl(slug);
      const hasProfile = !!rec.profile_url;
      const statusKey = String(rec.status || "generated");
      const statusMeta = PGEN_STATUS_META[statusKey] || { cls: "gray", label: statusKey };
      const statusNote = rec.signup_message || rec.signup_error || "";
      const running = pgenRunning();
      const copyAttrs = ' data-platform="' + esc(slug) + '" data-username="' + esc(username) + '"';
      const autoBtn = statusKey === "registered" ? "" :
        '<button class="mini-btn js-pgen-signup" type="button"' + copyAttrs +
        (running ? " disabled" : "") +
        ' title="Daftarkan otomatis dengan browser" aria-label="Daftarkan otomatis @' + esc(username) + '">' +
        icon("i-play") + "</button>";
      return '<tr class="pgen-row" data-platform="' + esc(slug) + '" data-username="' + esc(username) +
        '" data-status="' + esc(statusKey) + '">' +
        '<td data-label="Platform" class="pgen-c-platform">' + platformCell(slug) + "</td>" +
        '<td data-label="Username" class="pgen-c-user"><span class="cred-cell"><span class="mono strong">@' + esc(username || "—") + "</span>" +
        '<button class="mini-btn js-copy" type="button" data-copy="username"' + copyAttrs +
        ' title="Salin username" aria-label="Salin username">' + icon("i-copy") + "</button></span></td>" +
        '<td data-label="Email" class="pgen-c-email"><span class="cred-cell"><span class="mono cred-email">' + esc(rec.email || "—") + "</span>" +
        '<button class="mini-btn js-copy" type="button" data-copy="email"' + copyAttrs +
        ' title="Salin email" aria-label="Salin email">' + icon("i-copy") + "</button></span></td>" +
        '<td data-label="Password" class="pgen-c-pass"><span class="password-cell"><span class="pw-text' + (revealed ? "" : " masked") + '">' +
        esc(pw) + "</span>" +
        '<button class="mini-btn js-pgen-reveal" type="button"' + copyAttrs +
        ' title="' + (revealed ? "Sembunyikan password" : "Tampilkan password") + '" aria-label="' +
        (revealed ? "Sembunyikan password" : "Tampilkan password") + '" aria-pressed="' + (revealed ? "true" : "false") + '">' +
        icon(revealed ? "i-eye-off" : "i-eye") + "</button>" +
        '<button class="mini-btn js-copy" type="button" data-copy="password"' + copyAttrs +
        ' title="Salin password" aria-label="Salin password">' + icon("i-copy") + "</button></span></td>" +
        '<td data-label="Status" class="pgen-c-status"><span class="badge ' + statusMeta.cls + ' js-pgen-status" data-status="' + esc(statusKey) + '"' +
        (statusNote ? ' title="' + esc(statusNote) + '"' : "") + ">" + esc(statusMeta.label) + "</span>" +
        (statusNote ? '<span class="pgen-status-note">' + esc(statusNote) + "</span>" : "") + "</td>" +
        '<td data-label="" class="pgen-c-actions"><div class="cred-actions">' + autoBtn +
        (hasProfile
          ? '<button class="mini-btn js-copy" type="button" data-copy="profile"' + copyAttrs +
            ' title="Salin URL profil" aria-label="Salin URL profil">' + icon("i-link") + "</button>"
          : "") +
        '<a class="signup-link" href="' + esc(signup) + '" target="_blank" rel="noopener noreferrer" title="Buka pendaftaran resmi ' +
        esc(info.name) + '">' + icon("i-external") + "<span>Daftar</span></a>" +
        '<button class="mini-btn danger js-pgen-delete" type="button"' + copyAttrs +
        ' title="Hapus kredensial" aria-label="Hapus kredensial">' + icon("i-trash") + "</button>" +
        "</div></td></tr>";
    }).join("");
  }

  function renderPlatformGen(data) {
    const reg = data.config.registration || {};
    initPlatformGenForm(reg);
    if (typeof initPgenPicker === "function" && (!pickers.pgen || !pickers.pgen.initialized)) initPgenPicker();
    const total = state.pgen.loaded
      ? state.pgen.total
      : ((data.platformgen && data.platformgen.total) || 0);
    const regCount = state.pgen.loaded
      ? (Number((state.pgen.counts || {}).registered) || 0)
      : ((data.platformgen && data.platformgen.registered) || 0);
    $("pgenOutputPath").textContent = state.pgen.output || reg.platform_output || "generated_platform_accounts.json";
    $("pgenTotal").textContent = total;
    if ($("pgenRegisteredCount")) $("pgenRegisteredCount").textContent = regCount;
    renderPgenStatus();
    renderPgenMeta();
    renderPgenRecords();
  }

  async function submitPlatformGen(evt) {
    evt.preventDefault();
    pgenFormError("");
    const platform = normalizePlatform($("pgenPlatform").value);
    if (!platform || !CATALOG[platform]) {
      pgenFormError("Pilih platform yang tersedia di PR.Social.");
      return;
    }
    const count = Number($("pgenCount").value);
    if (!Number.isInteger(count) || count < 1 || count > 50) {
      pgenFormError("Jumlah akun harus angka bulat 1–50.");
      return;
    }
    const mode = normalizeEmailMode($("pgenMode").value);
    let source = ($("pgenEmailSource").value || "").trim();
    if ((mode === "alias" || mode === "real") && source.indexOf("@") === -1) {
      pgenFormError("Email dasar wajib diisi, contoh: nama@gmail.com.");
      return;
    }
    if (mode === "real" && count > 1) {
      pgenFormError("Mode email asli hanya untuk 1 akun — pilih Plus addressing untuk banyak akun.");
      return;
    }
    if (mode === "domain") {
      source = source.replace(/^@+/, "").trim();
      if (!source) {
        pgenFormError("Domain catch-all wajib diisi, contoh: mail.domainmu.com.");
        return;
      }
    }
    if (mode === "list" && !source) source = "emails.txt";
    const passwordLength = Number($("pgenPasswordLength").value);
    if (!Number.isInteger(passwordLength) || passwordLength < 8 || passwordLength > 64) {
      pgenFormError("Panjang password harus angka bulat 8–64.");
      return;
    }
    const prefix = ($("pgenPrefix").value || "user").trim() || "user";
    const execMode = pgenExecMode();
    const payload = {
      platform: platform,
      count: count,
      prefix: prefix,
      email_mode: mode,
      email_source: source,
      email_tag: sanitizeEmailTag($("pgenTag") ? $("pgenTag").value : "prs"),
      password_length: passwordLength,
      mode: execMode,
    };
    if (execMode === "auto") {
      try {
        Object.assign(payload, collectPgenAutoOptions());
      } catch (err) {
        pgenFormError(err.message);
        return;
      }
    }
    state.pgen.busy = true;
    state.pgen.error = "";
    state.pgen.lastResult = null;
    const loadToken = beginPageLoading("Memulai generate akun platform…");
    renderActive();
    try {
      const res = await api("/api/platformgen/start", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      applyPlatformGenView(res.view);
      state.pgen.error = "";
      if (execMode === "auto") {
        state.pgen.lastResult = null;
        toast("Auto daftar dimulai untuk " + (res.created || []).length + " akun " +
          platformInfo(platform).name, "success");
        window.setTimeout(() => loadPlatformGenHistory({ silent: true }), 350);
      } else {
        state.pgen.lastResult = {
          created: (res.created || []).length,
          platform: platform,
          at: Date.now(),
        };
        toast((res.created || []).length + " kredensial " + platformInfo(platform).name + " dibuat", "success");
      }
      renderActive();
    } catch (err) {
      state.pgen.error = err.message;
      state.pgen.lastResult = null;
      pgenFormError(err.message);
      renderActive();
    } finally {
      state.pgen.busy = false;
      renderActive();
      await endPageLoading(loadToken, 650);
    }
  }

  async function stopPlatformGen() {
    const btn = $("pgenStopBtn");
    if (btn) btn.disabled = true;
    try {
      const res = await api("/api/platformgen/stop", {
        method: "POST",
        body: JSON.stringify({}),
      });
      applyPlatformGenView(res.view);
      toast(res.message || "Menghentikan auto daftar…", "info");
      renderActive();
      window.setTimeout(() => loadPlatformGenHistory({ silent: true }), 400);
    } catch (err) {
      toast("Gagal menghentikan auto daftar: " + err.message, "error");
      renderActive();
    }
  }

  async function signupPlatformGen(platform, username) {
    pgenFormError("");
    let opts;
    try {
      opts = collectPgenAutoOptions();
    } catch (err) {
      pgenFormError(err.message);
      toast(err.message, "error");
      return;
    }
    const payload = Object.assign({
      platform: platform || "",
      username: username || "",
    }, opts);
    try {
      const res = await api("/api/platformgen/signup", {
        method: "POST",
        body: JSON.stringify(payload),
      });
      applyPlatformGenView(res.view);
      toast("Auto daftar dimulai untuk " + (res.queued || 0) + " akun", "success");
      renderActive();
      window.setTimeout(() => loadPlatformGenHistory({ silent: true }), 350);
    } catch (err) {
      pgenFormError(err.message);
      toast("Gagal memulai auto daftar: " + err.message, "error");
      renderActive();
    }
  }

  function findPgenRecord(platform, username) {
    const slug = normalizePlatform(platform);
    return (state.pgen.records || []).find((r) =>
      normalizePlatform(r.platform) === slug && String(r.username || "") === String(username || ""));
  }

  function legacyCopy(text) {
    try {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.top = "-1000px";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      let ok = false;
      try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
      document.body.removeChild(ta);
      return ok;
    } catch (e) { return false; }
  }

  async function copyText(text, btn, label) {
    const value = String(text == null ? "" : text);
    if (!value) { toast("Tidak ada data untuk disalin", "error"); return; }
    let ok = false;
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(value);
        ok = true;
      }
    } catch (e) { ok = false; }
    if (!ok) ok = legacyCopy(value);
    if (btn) {
      btn.classList.add("copied");
      window.setTimeout(() => { if (btn.isConnected) btn.classList.remove("copied"); }, 1400);
    }
    toast(label + (ok ? " disalin ke clipboard" : " siap disalin"), ok ? "success" : "info");
  }

  async function deletePlatformGen(payload, message) {
    const res = await api("/api/platformgen/delete", {
      method: "POST",
      body: JSON.stringify(payload),
    });
    applyPlatformGenView(res.view);
    state.pgen.revealed = {};
    state.pgen.lastResult = null;
    state.pgen.error = "";
    toast(message || "Kredensial dihapus", "success");
    if (state.data) renderActive();
  }

  /* ------------------------------ platform pickers ------------------------------ */

  const PICKERS = {
    link: {
      root: "linkPicker", trigger: "linkPickerTrigger", value: "linkPickerValue",
      select: "linkPlatform", panel: "linkPickerPanel", search: "linkPickerSearch",
      liveWrap: "linkPickerLiveWrap", live: "linkPickerLive", liveCount: "linkLiveCount",
      grid: "linkPickerGrid", gridCount: "linkGridCount", empty: "linkPickerEmpty",
    },
    pgen: {
      root: "pgenPicker", trigger: "pgenPickerTrigger", value: "pgenPickerValue",
      select: "pgenPlatform", panel: "pgenPickerPanel", search: "pgenPickerSearch",
      liveWrap: "pgenPickerLiveWrap", live: "pgenPickerLive", liveCount: "pgenLiveCount",
      grid: "pgenPickerGrid", gridCount: "pgenGridCount", empty: "pgenPickerEmpty",
    },
  };

  const pickers = {
    link: { initialized: false, options: [], value: "", query: "" },
    pgen: { initialized: false, options: [], value: "", query: "" },
  };

  function renderPickerValue(key) {
    const st = pickers[key];
    const cfg = PICKERS[key];
    const host = $(cfg.value);
    if (!host) return;
    if (!st.value) {
      host.innerHTML = '<span class="picker-placeholder">Pilih platform…</span>';
      return;
    }
    const info = platformInfo(st.value);
    const live = platformMeta().live.find((x) => normalizePlatform(x.id || x.platform) === st.value);
    let sub = "";
    let liveTag = "";
    if (live) {
      sub = "live · " + (Number(live.count) || 0) + " order";
      liveTag = '<span class="picker-live-dot"></span>';
    } else if (CATALOG[st.value]) {
      sub = "katalog PR.Social";
    }
    host.innerHTML = platIcon(st.value, "sm") + liveTag +
      '<span class="picker-name">' + esc(info.name) + "</span>" +
      (sub ? '<span class="picker-sub">' + esc(sub) + "</span>" : "");
  }

  function syncPgenQuickSelection() {
    const host = $("pgenQuickChips");
    const select = $("pgenPlatform");
    if (!host || !select) return;
    const val = normalizePlatform(pickers.pgen.value || select.value);
    host.querySelectorAll(".quick-chip[data-platform]").forEach((btn) => {
      btn.classList.toggle("selected", btn.dataset.platform === val);
    });
  }

  function renderPickerSelected(key) {
    const st = pickers[key];
    const cfg = PICKERS[key];
    const root = $(cfg.root);
    if (!root) return;
    root.querySelectorAll(".picker-option, .picker-live-chip").forEach((el) => {
      const on = el.dataset.platform === st.value;
      el.classList.toggle("selected", on);
      if (el.classList.contains("picker-option")) el.setAttribute("aria-selected", on ? "true" : "false");
    });
    if (key === "pgen") syncPgenQuickSelection();
  }

  function renderPickerChoices(key) {
    const st = pickers[key];
    const cfg = PICKERS[key];
    const q = String(st.query || "").trim().toLowerCase();
    const meta = platformMeta();
    const liveMap = liveCountsMap();
    const normLive = (meta.live || []).map((n) => {
      const slug = normalizePlatform(n.id || n.platform || "");
      const info = platformInfo(slug);
      return {
        slug: slug,
        name: n.name || info.name,
        color: safeColor(n.color || info.color),
        count: Number(n.count) || 0,
      };
    }).filter((x) => x.slug);
    const liveFiltered = normLive.filter((x) => !q || (x.slug + " " + x.name).toLowerCase().includes(q));

    const liveHost = $(cfg.live);
    const liveCountEl = $(cfg.liveCount);
    const liveWrap = $(cfg.liveWrap);
    if (liveCountEl) liveCountEl.textContent = String(normLive.length);
    if (liveWrap) liveWrap.classList.remove("hidden");
    if (liveHost) {
      if (!normLive.length) {
        liveHost.innerHTML = '<div class="picker-live-empty">Belum ada jaringan live — klik Sync platform untuk memuat dari sesi PR.Social.</div>';
      } else if (!liveFiltered.length) {
        liveHost.innerHTML = '<div class="picker-live-empty">Tidak ada jaringan live yang cocok dengan pencarian.</div>';
      } else {
        liveHost.innerHTML = liveFiltered.map((x) =>
          '<button class="picker-live-chip" type="button" data-platform="' + esc(x.slug) +
          '" style="--brand:' + esc(x.color) + '" title="Pilih ' + esc(x.name) + '">' +
          platIcon(x.slug) + "<span>" + esc(x.name) + "</span><b>" + x.count + "</b></button>").join("");
      }
    }

    const opts = st.options.filter((slug) => {
      if (!q) return true;
      return (slug + " " + platformInfo(slug).name).toLowerCase().includes(q);
    });
    const grid = $(cfg.grid);
    const empty = $(cfg.empty);
    const gridCount = $(cfg.gridCount);
    if (grid) {
      grid.innerHTML = opts.map((slug) => {
        const info = platformInfo(slug);
        const count = liveMap[slug];
        return '<button class="picker-option" type="button" role="option" aria-selected="false" data-platform="' +
          esc(slug) + '" title="' + esc(info.name) + '">' + platIcon(slug) +
          '<span class="picker-option-name">' + esc(info.name) + "</span>" +
          (count ? '<span class="picker-option-count">' + count + "</span>" : "") + "</button>";
      }).join("");
    }
    if (gridCount) gridCount.textContent = q ? (opts.length + "/" + st.options.length) : String(st.options.length);
    if (empty) empty.classList.toggle("hidden", opts.length > 0);
    if (grid) grid.classList.toggle("hidden", opts.length === 0);
    renderPickerSelected(key);
  }

  function afterPickerChange(key) {
    if (key === "pgen") renderPgenMeta();
  }

  function setPickerOptions(key, slugs, selected) {
    const cfg = PICKERS[key];
    const st = pickers[key];
    if (!st.initialized) initPicker(key);
    const seen = new Set();
    const uniq = [];
    (slugs || []).forEach((raw) => {
      const n = normalizePlatform(raw);
      if (n && !seen.has(n)) { seen.add(n); uniq.push(n); }
    });
    st.options = uniq;
    const sel = $(cfg.select);
    if (sel) {
      sel.innerHTML = uniq.length
        ? uniq.map((slug) => '<option value="' + esc(slug) + '">' + esc(platformInfo(slug).name) + "</option>").join("")
        : '<option value="">—</option>';
    }
    renderPickerChoices(key);
    if (selected) setPickerValue(key, selected);
  }

  function setPickerValue(key, raw) {
    const cfg = PICKERS[key];
    const st = pickers[key];
    const slug = normalizePlatform(raw);
    if (!slug) return;
    if (!st.options.includes(slug)) {
      st.options.push(slug);
      const sel = $(cfg.select);
      if (sel) {
        const opt = document.createElement("option");
        opt.value = slug;
        opt.textContent = platformInfo(slug).name;
        sel.appendChild(opt);
      }
    }
    const sel = $(cfg.select);
    if (sel) sel.value = slug;
    st.value = slug;
    renderPickerValue(key);
    renderPickerSelected(key);
    afterPickerChange(key);
  }

  function selectPickerOption(key, slug) {
    setPickerValue(key, slug);
    closePicker(key);
    const trigger = $(PICKERS[key].trigger);
    if (trigger) { try { trigger.focus(); } catch (e) { /* noop */ } }
  }

  function closePicker(key) {
    const cfg = PICKERS[key];
    if (!cfg) return;
    const root = $(cfg.root);
    if (root) root.classList.remove("open");
    const trigger = $(cfg.trigger);
    if (trigger) trigger.setAttribute("aria-expanded", "false");
  }

  function closeAllPickers(except) {
    Object.keys(PICKERS).forEach((key) => {
      if (key !== except) closePicker(key);
    });
  }

  function openPicker(key) {
    const cfg = PICKERS[key];
    const st = pickers[key];
    const root = $(cfg.root);
    if (!root) return;
    closeAllPickers(key);
    root.classList.add("open");
    const trigger = $(cfg.trigger);
    if (trigger) trigger.setAttribute("aria-expanded", "true");
    st.query = "";
    const search = $(cfg.search);
    if (search) search.value = "";
    renderPickerChoices(key);
    if (search) {
      window.setTimeout(() => { try { search.focus(); } catch (e) { /* noop */ } }, 30);
    }
  }

  function initPicker(key) {
    const cfg = PICKERS[key];
    const st = pickers[key];
    if (!cfg || !st || st.initialized) return;
    st.initialized = true;
    const trigger = $(cfg.trigger);
    const search = $(cfg.search);
    const grid = $(cfg.grid);
    const live = $(cfg.live);
    const sel = $(cfg.select);
    if (trigger) {
      trigger.addEventListener("click", (evt) => {
        evt.stopPropagation();
        const root = $(cfg.root);
        if (root && root.classList.contains("open")) closePicker(key);
        else openPicker(key);
      });
    }
    if (search) {
      search.addEventListener("input", () => {
        st.query = search.value || "";
        renderPickerChoices(key);
      });
      search.addEventListener("keydown", (evt) => {
        if (evt.key === "Enter") {
          evt.preventDefault();
          const first = grid && grid.querySelector(".picker-option[data-platform]");
          if (first) selectPickerOption(key, first.dataset.platform);
        }
      });
    }
    if (grid) {
      grid.addEventListener("click", (evt) => {
        const btn = evt.target.closest(".picker-option[data-platform]");
        if (btn) selectPickerOption(key, btn.dataset.platform);
      });
    }
    if (live) {
      live.addEventListener("click", (evt) => {
        const btn = evt.target.closest(".picker-live-chip[data-platform]");
        if (btn) selectPickerOption(key, btn.dataset.platform);
      });
    }
    if (sel) {
      sel.addEventListener("change", () => setPickerValue(key, sel.value));
    }
    if (key === "pgen") {
      setPickerOptions(key, catalogSlugs(), "instagram");
    }
  }

  function initPgenQuickChips() {
    const host = $("pgenQuickChips");
    if (!host) return;
    const seen = new Set();
    const slugs = [];
    POPULAR.forEach((raw) => {
      const slug = normalizePlatform(raw);
      if (slug && CATALOG[slug] && !seen.has(slug)) { seen.add(slug); slugs.push(slug); }
    });
    host.innerHTML = '<span class="picker-quick-label">' + icon("i-zap") + " Populer</span>" +
      slugs.map((slug) =>
        '<button class="quick-chip" type="button" data-platform="' + esc(slug) +
        '" title="Pilih ' + esc(platformInfo(slug).name) + '">' + platIcon(slug) +
        "<span>" + esc(platformInfo(slug).name) + "</span></button>").join("");
    syncPgenQuickSelection();
  }

  function initPgenPicker() {
    initPicker("pgen");
    initPgenQuickChips();
  }

  function refreshPickersFromState(force) {
    const meta = platformMeta();
    const stamp = [meta.fetched_at || 0, meta.live_count || 0, meta.error || "",
      meta.source || "", state.platformsBusy ? "1" : "0", meta.loading ? "1" : "0"].join("|");
    if (!force && stamp === state.pickerStamp) return;
    state.pickerStamp = stamp;
    ["link", "pgen"].forEach((key) => {
      if (!pickers[key] || !pickers[key].initialized) return;
      renderPickerValue(key);
      renderPickerChoices(key);
    });
    const hint = meta.live_count
      ? meta.live_count + " jaringan live PR.Social aktif · sinkron " + fmtClock(meta.fetched_at)
      : (meta.error
        ? "Live belum tersambung — katalog lengkap tetap tersedia."
        : "Pilih dari katalog lengkap platform PR.Social.");
    ["linkLiveHint", "pgenLiveHint"].forEach((id) => {
      const el = $(id);
      if (el) el.textContent = hint;
    });
  }

  /* ------------------------------ platform sync ------------------------------ */

  function adoptPlatforms(res) {
    if (!state.data || !res) return;
    const live = Array.isArray(res.live) ? res.live : [];
    state.data.platforms = {
      catalog_count: Number(res.catalog_count) || catalogCount(),
      live: live,
      live_count: Number(res.live_count != null ? res.live_count : live.length) || 0,
      fetched_at: Number(res.fetched_at) || 0,
      source: res.source || "catalog",
      error: res.error || null,
      loading: !!res.loading,
    };
  }

  async function refreshPlatforms() {
    if (state.platformsBusy) return;
    state.platformsBusy = true;
    syncPlatformButtons();
    const loadToken = beginPageLoading("Menyinkronkan platform live PR.Social…");
    if (state.data) renderActive();
    try {
      const res = await api("/api/platforms?refresh=1");
      adoptPlatforms(res);
      state.pickerStamp = "__force__";
      if (res.error) toast("Sinkronisasi live gagal: " + res.error, "error");
      else toast("Platform live disinkronkan: " + (res.live_count || 0) + " jaringan", "success");
      await pollState();
    } catch (err) {
      toast("Gagal memuat daftar platform: " + err.message, "error");
    } finally {
      state.platformsBusy = false;
      syncPlatformButtons();
      if (state.data) renderActive();
      await endPageLoading(loadToken, 700);
    }
  }

  /* ------------------------------ diagnosa ------------------------------ */

  const DIAG_STEPS = [
    "Memeriksa konfigurasi, token & endpoint…",
    "Memeriksa proses worker & siklus mode…",
    "Memeriksa akun PR.Social & sesi Instagram…",
    "Memeriksa layanan & platform live…",
    "Memeriksa aktivitas, pembayaran & keamanan file…",
  ];
  let diagStepTimer = null;
  let diagStepIndex = 0;

  function diagApplyStep() {
    const txt = DIAG_STEPS[diagStepIndex % DIAG_STEPS.length];
    const a = $("diagLoadStep");
    const b = $("diagRefreshStep");
    if (a) a.textContent = txt;
    if (b) b.textContent = txt;
  }

  function startDiagSteps() {
    stopDiagSteps();
    diagStepIndex = 0;
    diagApplyStep();
    diagStepTimer = window.setInterval(() => {
      diagStepIndex = (diagStepIndex + 1) % DIAG_STEPS.length;
      diagApplyStep();
    }, 380);
  }

  function stopDiagSteps() {
    if (diagStepTimer) {
      window.clearInterval(diagStepTimer);
      diagStepTimer = null;
    }
  }

  function diagTone(value) {
    const v = String(value || "").toLowerCase();
    if (v === "bad" || v === "warn" || v === "ok" || v === "off" || v === "info") return v;
    return "info";
  }

  function diagToneColor(tone) {
    if (tone === "bad") return "#f87171";
    if (tone === "warn") return "#fbbf24";
    if (tone === "ok") return "#34d399";
    return "#60a5fa";
  }

  function diagStateIcon(tone) {
    if (tone === "ok") return "i-check";
    if (tone === "warn" || tone === "bad") return "i-alert";
    if (tone === "off") return "i-power";
    return "i-info";
  }

  function diagPill(tone, label) {
    return '<span class="diag-state-pill tone-' + tone + '">' +
      icon(diagStateIcon(tone)) + esc(label || tone) + "</span>";
  }

  function diagFixButton(fix) {
    if (!fix) return "";
    if (fix.action) {
      const ic = fix.action === "chmod600" ? "i-lock" : "i-zap";
      return '<button class="btn btn-soft btn-sm diag-fix diag-fix-action" type="button" data-diag-fix="' +
        esc(fix.action) + '" data-diag-target="' + esc(fix.target || "") + '">' +
        icon(ic) + esc(fix.label || "Perbaiki") + "</button>";
    }
    if (!fix.view) return "";
    return '<button class="btn btn-soft btn-sm diag-fix" type="button" data-diag-goto="' +
      esc(fix.view) + '">' + esc(fix.label || "Buka") + icon("i-arrow") + "</button>";
  }

  function diagCheckRow(c) {
    const tone = diagTone(c.state);
    const labels = { ok: "Lulus", warn: "Peringatan", bad: "Masalah", info: "Info" };
    return '<div class="diag-check tone-' + tone + '">' +
      '<span class="diag-check-dot"></span>' +
      '<div class="diag-check-copy">' +
        '<div class="diag-check-title">' + esc(c.title) + "</div>" +
        '<div class="diag-check-detail">' + esc(c.detail) + "</div>" +
        (c.hint ? '<div class="diag-check-hint">' + esc(c.hint) + "</div>" : "") +
        (c.fix ? diagFixButton(c.fix) : "") +
      "</div>" +
      diagPill(tone, labels[tone] || "Info") +
      "</div>";
  }

  function buildDiagReport(data) {
    const lines = [];
    lines.push("Diagnosa Sistem — auto-pr-social v" + (data.version || ""));
    let when = "-";
    try { when = new Date((Number(data.generated_at) || 0) * 1000).toLocaleString("id-ID", { hour12: false }); } catch (e) { when = "-"; }
    lines.push("Waktu: " + when);
    lines.push("Status: " + (data.overall_label || "-") + " (skor " + (data.score != null ? data.score : "-") + "/100)");
    lines.push((data.overall_message || "").trim());
    lines.push("");
    (data.groups || []).forEach((g) => {
      lines.push("[" + (g.label || g.id || "Grup") + "]");
      (g.checks || []).forEach((c) => {
        lines.push(" - " + String(c.state || "info").toUpperCase() + " | " + c.title + ": " + c.detail);
        if (c.hint) lines.push("   saran: " + c.hint);
      });
      lines.push("");
    });
    const accounts = Array.isArray(data.accounts) ? data.accounts : [];
    if (accounts.length) {
      lines.push("[Kesehatan Akun]");
      accounts.forEach((a) => {
        lines.push(" - @" + a.username + " (" + (a.label || a.state) + ")");
        (a.notes || []).forEach((n) => lines.push("   * " + n.text));
      });
      lines.push("");
    }
    lines.push("Laporan read-only — tidak memuat token, cookie, atau password.");
    return lines.join("\n");
  }

  async function copyTextToClipboard(text) {
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
        return true;
      }
    } catch (e) { /* fallback di bawah */ }
    try {
      const ta = document.createElement("textarea");
      ta.value = text;
      ta.setAttribute("readonly", "");
      ta.style.position = "fixed";
      ta.style.opacity = "0";
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand("copy");
      document.body.removeChild(ta);
      return ok;
    } catch (e) { return false; }
  }

  async function copyDiagnoseReport() {
    const data = state.diag.data;
    if (!data) { toast("Belum ada hasil diagnosa", "info"); return; }
    const ok = await copyTextToClipboard(buildDiagReport(data));
    if (ok) toast("Laporan diagnosa disalin", "success");
    else toast("Gagal menyalin laporan diagnosa", "error");
  }

  function renderDiagnose(data) {
    const host = $("diagResult");
    if (!host) return;
    const tone = diagTone(data.overall);
    const color = diagToneColor(tone);
    const score = Math.max(0, Math.min(100, Math.round(Number(data.score) || 0)));
    const sum = data.summary || {};
    const groups = Array.isArray(data.groups) ? data.groups : [];
    const accounts = Array.isArray(data.accounts) ? data.accounts : [];
    const accSum = data.account_summary || {};
    const ts = $("diagTimestamp");
    if (ts) {
      ts.textContent = "Dianalisa " + fmtClock(data.generated_at) + " · auto-pr-social v" + (data.version || "");
    }

    const chips = [
      ["ok", "lulus", sum.ok || 0],
      ["warn", "peringatan", sum.warn || 0],
      ["bad", "masalah", sum.bad || 0],
      ["info", "info", sum.info || 0],
    ].map(([k, label, n]) => '<span class="diag-chip ' + k + '"><b>' + n + "</b> " + label + "</span>").join("");

    const hero = '<div class="diag-hero tone-' + tone + '">' +
      '<div class="diag-ring" style="--p:' + score + ';--tone:' + color + '">' +
        '<div class="diag-ring-in"><strong>' + score + "</strong><span>skor</span></div></div>" +
      '<div class="diag-hero-main">' +
        '<span class="diag-overall tone-' + tone + '">' + icon(tone === "ok" ? "i-check" : "i-alert") +
          esc(data.overall_label || "Selesai") + "</span>" +
        '<div class="diag-hero-msg">' + esc(data.overall_message || "") + "</div>" +
        '<div class="diag-chips">' + chips + "</div>" +
      "</div></div>";

    const attention = [];
    groups.forEach((g) => {
      (g.checks || []).forEach((c) => {
        if (c.state === "warn" || c.state === "bad") attention.push(c);
      });
    });
    attention.sort((a, b) => (a.state === "bad" ? 0 : 1) - (b.state === "bad" ? 0 : 1));
    let issuesHtml;
    if (attention.length) {
      issuesHtml = '<div class="diag-sec-head"><h3>Perlu ditangani</h3><span>' +
        attention.length + " hal ditemukan</span></div>" +
        '<div class="diag-issues">' + attention.map((c) => {
          const t = diagTone(c.state);
          return '<div class="diag-issue tone-' + t + '">' + icon("i-alert") +
            '<div class="diag-issue-copy"><strong>' + esc(c.title) + "</strong><span>" + esc(c.detail) + "</span>" +
            (c.hint ? "<small>" + esc(c.hint) + "</small>" : "") + "</div>" +
            (c.fix ? diagFixButton(c.fix) : "") + "</div>";
        }).join("") + "</div>";
    } else {
      issuesHtml = '<div class="diag-sec-head"><h3>Hasil</h3><span>tidak ada masalah</span></div>' +
        '<div class="diag-clear">' + icon("i-check") +
        "<span>Tidak ada masalah atau peringatan yang terdeteksi. Semua pemeriksaan utama lulus.</span></div>";
    }

    const groupsHtml = '<div class="diag-sec-head"><h3>Pemeriksaan detail</h3><span>' +
      groups.length + " grup</span></div>" +
      '<div class="diag-groups">' + groups.map((g) => {
        const counts = { ok: 0, warn: 0, bad: 0, info: 0 };
        (g.checks || []).forEach((c) => { const t = diagTone(c.state); counts[t] = (counts[t] || 0) + 1; });
        const bits = [];
        if (counts.ok) bits.push(counts.ok + " lulus");
        if (counts.warn) bits.push(counts.warn + " peringatan");
        if (counts.bad) bits.push(counts.bad + " masalah");
        if (counts.info) bits.push(counts.info + " info");
        const gt = diagTone(g.state);
        const glabel = gt === "ok" ? "Lulus" : gt === "warn" ? "Peringatan" : gt === "bad" ? "Masalah" : "Info";
        return '<section class="diag-group tone-' + gt + '">' +
          '<header class="diag-group-head"><span class="diag-group-ico">' + icon(g.icon || "i-server") + "</span>" +
          "<div><strong>" + esc(g.label) + "</strong><small>" + esc(bits.join(" · ")) + "</small></div>" +
          diagPill(gt, glabel) + "</header>" +
          '<div class="diag-checks">' + (g.checks || []).map(diagCheckRow).join("") + "</div></section>";
      }).join("") + "</div>";

    let accountsHtml = "";
    if (accounts.length) {
      const accBits = [];
      if (accSum.ok) accBits.push(accSum.ok + " sehat");
      if (accSum.warn) accBits.push(accSum.warn + " peringatan");
      if (accSum.bad) accBits.push(accSum.bad + " bermasalah");
      if (accSum.off) accBits.push(accSum.off + " nonaktif");
      accountsHtml = '<div class="diag-sec-head"><h3>Kesehatan akun</h3><span>' +
        esc(accBits.join(" · ") || (accounts.length + " akun")) + "</span></div>" +
        '<div class="diag-accounts">' + accounts.map((a) => {
          const t = diagTone(a.state);
          const uname = String(a.username || "").replace(/^@/, "");
          const initial = (uname.charAt(0) || "?").toUpperCase();
          const singleTxt = a.single_effective ? "efektif" : (a.single_selected ? "tidak efektif" : "tidak dipilih");
          const facts = '<span class="diag-fact ' + (a.worker_enabled ? "on" : "off") + '">' +
              icon("i-zap") + "Worker " + (a.worker_enabled ? "aktif" : "nonaktif") + "</span>" +
            '<span class="diag-fact ' + (a.single_effective ? "on" : "") + '">' +
              icon("i-play") + "Single " + singleTxt + "</span>" +
            '<span class="diag-fact">' + icon("i-globe") + "PR.Social: " + esc(a.check_status || "—") + "</span>" +
            '<span class="diag-fact">' + icon("i-tasks") + esc(String(a.tasks_completed || 0)) + " tugas</span>";
          const notes = (a.notes || []).map((n) => {
            const nt = diagTone(n.tone);
            return '<li class="tone-' + nt + '">' + icon(diagStateIcon(nt)) + "<span>" + esc(n.text) + "</span></li>";
          }).join("");
          return '<article class="diag-acc tone-' + t + '">' +
            '<div class="diag-acc-top"><div class="diag-acc-id">' +
              '<span class="diag-acc-avatar">' + esc(initial) + "</span>" +
              '<div><strong>@' + esc(uname || "?") + "</strong><small>" +
                esc(a.platform || "platform") + " · " + esc(a.label || t) + "</small></div>" +
            "</div>" + diagPill(t, a.label || t) + "</div>" +
            '<div class="diag-acc-facts">' + facts + "</div>" +
            '<ul class="diag-notes">' + notes + "</ul></article>";
        }).join("") + "</div>";
    }

    host.innerHTML = hero + issuesHtml + groupsHtml + accountsHtml;
    const foot = $("diagFootNote");
    if (foot) foot.textContent = (sum.checks || 0) + " pemeriksaan · read-only — tidak mengubah konfigurasi atau akun.";
  }

  function setDiagLoading(on) {
    const loading = $("diagLoading");
    const result = $("diagResult");
    const errEl = $("diagError");
    const refreshing = $("diagRefreshing");
    const refreshBtn = $("diagRefreshBtn");
    const copyBtn = $("diagCopyBtn");
    const dlg = document.querySelector("#modalDiagnose .diag-dialog");
    if (on) {
      if (state.diag.data) {
        if (loading) loading.classList.add("hidden");
        if (result) result.classList.remove("hidden");
        if (refreshing) refreshing.classList.remove("hidden");
      } else {
        if (loading) loading.classList.remove("hidden");
        if (refreshing) refreshing.classList.add("hidden");
        if (result) result.classList.add("hidden");
      }
      if (errEl) errEl.classList.add("hidden");
      if (refreshBtn) { refreshBtn.disabled = true; refreshBtn.classList.add("is-busy"); }
      if (copyBtn) copyBtn.disabled = true;
      if (dlg) dlg.classList.add("is-scanning");
      startDiagSteps();
    } else {
      if (loading) loading.classList.add("hidden");
      if (refreshing) refreshing.classList.add("hidden");
      if (dlg) dlg.classList.remove("is-scanning");
      stopDiagSteps();
      if (refreshBtn) { refreshBtn.disabled = false; refreshBtn.classList.remove("is-busy"); }
      if (copyBtn) copyBtn.disabled = !state.diag.data;
    }
  }

  async function loadDiagnose(notify) {
    if (state.diag.loading) return;
    state.diag.loading = true;
    const startedAt = Date.now();
    setDiagLoading(true);
    try {
      const data = await api("/api/diagnose?t=" + Date.now());
      state.diag.data = data;
      state.diag.error = "";
      renderDiagnose(data);
      const result = $("diagResult");
      if (result) result.classList.remove("hidden");
      const errEl = $("diagError");
      if (errEl) errEl.classList.add("hidden");
      if (notify) {
        const type = data.overall === "ok" ? "success" : data.overall === "bad" ? "error" : "info";
        toast("Diagnosa selesai — " + (data.overall_label || "selesai"), type);
      }
    } catch (err) {
      state.diag.error = err && err.message ? err.message : String(err);
      if (state.diag.data) {
        if (notify) toast("Gagal memperbarui diagnosa: " + state.diag.error, "error");
      } else {
        const errEl = $("diagError");
        const txt = $("diagErrorText");
        if (txt) txt.textContent = state.diag.error;
        if (errEl) errEl.classList.remove("hidden");
      }
    } finally {
      // beri jeda minimum agar animasi scanning tetap terlihat halus
      const wait = Math.max(0, 650 - (Date.now() - startedAt));
      if (wait > 0) await new Promise((resolve) => window.setTimeout(resolve, wait));
      state.diag.loading = false;
      setDiagLoading(false);
    }
  }

  async function runDiagnoseFix(btn) {
    if (!btn || state.diag.fixing) return;
    state.diag.fixing = true;
    const prev = btn.innerHTML;
    btn.disabled = true;
    btn.classList.add("is-busy");
    btn.innerHTML = icon("i-refresh") + "<span>Memperbaiki…</span>";
    try {
      const res = await api("/api/diagnose/fix", {
        method: "POST",
        body: JSON.stringify({ action: btn.dataset.diagFix, target: btn.dataset.diagTarget || "" }),
      });
      if (res && res.ok) {
        toast(res.message || "Perbaikan selesai", "success");
      } else {
        const parts = [];
        if (res && res.message) parts.push(res.message);
        if (res && Array.isArray(res.failed) && res.failed.length) {
          parts.push(res.failed.map((f) => (f.file || "file") + ": " + (f.error || "gagal")).join(", "));
        }
        toast(parts.join(" ") || "Perbaikan gagal dijalankan", "error");
      }
    } catch (err) {
      toast("Perbaikan gagal: " + (err && err.message ? err.message : String(err)), "error");
    } finally {
      state.diag.fixing = false;
      if (btn.isConnected) {
        btn.disabled = false;
        btn.classList.remove("is-busy");
        btn.innerHTML = prev;
      }
    }
    await loadDiagnose(false);
  }

  function openDiagnoseModal() {
    openModal("modalDiagnose");
    const scroll = document.querySelector("#modalDiagnose .diag-scroll");
    if (scroll) scroll.scrollTop = 0;
    const refreshing = $("diagRefreshing");
    if (refreshing) refreshing.classList.add("hidden");
    if (state.diag.data) {
      renderDiagnose(state.diag.data);
      const loading = $("diagLoading");
      if (loading) loading.classList.add("hidden");
      const result = $("diagResult");
      if (result) result.classList.remove("hidden");
    } else {
      const loading = $("diagLoading");
      if (loading) loading.classList.remove("hidden");
      const result = $("diagResult");
      if (result) result.classList.add("hidden");
    }
    loadDiagnose(false);
  }

  /* ------------------------------ help ------------------------------ */

  const HELP_TOPIC_LABELS = {
    all: "semua", mulai: "mulai cepat", akun: "akun & sesi", generate: "generate",
    jaringan: "platform", keamanan: "keamanan", masalah: "solusi masalah",
  };

  function helpReadyTile(item) {
    const cls = "help-ready-tile tone-" + (item.tone || "neutral");
    const tag = item.goto ? "button" : (item.href ? "a" : "div");
    const attrs = item.goto
      ? ' type="button" data-goto="' + esc(item.goto) + '"'
      : (item.href ? ' href="' + esc(item.href) + '" target="_blank" rel="noopener noreferrer"' : "");
    return "<" + tag + ' class="' + cls + '"' + attrs + ">" +
      '<div class="help-ready-top"><span class="help-ready-label">' + icon(item.icon) + esc(item.title) + "</span>" +
      '<span class="help-ready-dot"></span></div>' +
      '<strong class="help-ready-value">' + esc(item.value) + "</strong>" +
      '<span class="help-ready-desc">' + esc(item.desc) + "</span>" +
      (item.cta ? '<span class="help-ready-cta">' + esc(item.cta) + icon("i-arrow") + "</span>" : "") +
      "</" + tag + ">";
  }

  function renderHelpReadiness(data) {
    const host = $("helpReadinessGrid");
    if (!host) return;
    const w = data.worker || {};
    const c = data.config || {};
    const reg = c.registration || {};
    const accWrap = data.accounts || {};
    const accounts = Array.isArray(accWrap.accounts) ? accWrap.accounts : [];
    const activeAccounts = accounts.filter((a) => String(a.status || "active") === "active");
    const disabled = Array.isArray(accWrap.worker_disabled) ? accWrap.worker_disabled : [];
    const issues = Array.isArray(data.session_issues) ? data.session_issues : [];
    const modes = Array.isArray(data.modes) ? data.modes : [];
    const enabledModes = modes.filter((m) => m.enabled).map((m) => String(m.name || "").toLowerCase());
    const executor = String(c.executor_mode || "auto").toLowerCase();
    const imap = reg.imap || {};
    const tiles = [];

    tiles.push({
      title: "Token PR.Social", icon: "i-key",
      tone: c.token_present ? "ok" : "bad",
      value: c.token_present ? (c.api_token_masked || "Tersimpan") : "Belum diatur",
      desc: c.token_present
        ? "Token aktif tersimpan di " + (c.path || "config.json") + "."
        : "Generate akun PR.SOCIAL atau isi token di config.json.",
      cta: c.token_present ? "Kelola token" : "Generate akun",
      goto: "generate",
    });

    tiles.push({
      title: "Akun terhubung", icon: "i-users",
      tone: activeAccounts.length ? "ok" : "bad",
      value: activeAccounts.length + " akun aktif",
      desc: activeAccounts.length
        ? (disabled.length ? disabled.length + " akun dimatikan dari worker." : "Semua akun aktif siap dipakai worker.")
        : "Belum ada akun aktif yang ditautkan ke PR.Social.",
      cta: "Kelola akun", goto: "accounts",
    });

    if (executor === "instagram") {
      tiles.push({
        title: "Executor", icon: "i-zap", tone: "ok",
        value: "instagram — aksi nyata",
        desc: "Like/follow dijalankan lewat browser + sesi Instagram tersimpan.",
        cta: "Atur sesi IG", goto: "accounts",
      });
    } else if (executor === "manual") {
      tiles.push({
        title: "Executor", icon: "i-zap", tone: "warn",
        value: "manual",
        desc: "Order tidak dieksekusi otomatis oleh worker.",
        cta: "Buka Akun Sosial", goto: "accounts",
      });
    } else {
      tiles.push({
        title: "Executor", icon: "i-zap", tone: "warn",
        value: "auto — hanya lapor",
        desc: "Belum ada like/follow nyata sehingga pembayaran $0.00. Set executor.mode = instagram.",
        cta: "Buka Akun Sosial", goto: "accounts",
      });
    }

    if (issues.length) {
      const users = issues.map((it) => "@" + (it.username || "?")).join(", ");
      tiles.push({
        title: "Sesi Instagram", icon: "i-shield", tone: "bad",
        value: issues.length + " sesi perlu diperbarui",
        desc: users + " — selesaikan verifikasi di Instagram lalu Perbarui Cookie.",
        cta: "Perbaiki sesi", goto: "accounts",
      });
    } else {
      tiles.push({
        title: "Sesi Instagram", icon: "i-shield", tone: "ok",
        value: "Tidak ada sesi ditolak",
        desc: "Sesi diverifikasi otomatis saat worker mengambil order Instagram.",
        cta: "Kelola sesi", goto: "accounts",
      });
    }

    let workerTone = "ok";
    let workerValue = "Berjalan";
    let workerDesc = "";
    if (!w.alive) {
      workerTone = "bad";
      workerValue = "Berhenti";
      workerDesc = "Worker tidak aktif. Buka Dashboard untuk memulai.";
    } else if (w.paused) {
      workerTone = enabledModes.length ? "warn" : "bad";
      workerValue = "Dijeda";
      workerDesc = enabledModes.length
        ? "Mode aktif: " + enabledModes.join(", ") + ". Tekan Lanjutkan untuk mulai mengambil order."
        : "Belum ada mode aktif dan worker dijeda. Aktifkan Batch/Single/Traffic lalu lanjutkan.";
    } else if (!enabledModes.length) {
      workerTone = "warn";
      workerDesc = "Worker berjalan tetapi belum ada mode (Batch/Single/Traffic) yang aktif.";
    } else {
      workerDesc = "Mode aktif: " + enabledModes.join(", ") + " · strategi " +
        String(w.strategy || "").replace(/_/g, " ") + ".";
    }
    tiles.push({
      title: "Worker", icon: "i-activity", tone: workerTone,
      value: workerValue, desc: workerDesc,
      cta: "Buka Dashboard", goto: "dashboard",
    });

    const imapOn = !!imap.password_set;
    tiles.push({
      title: "Email IMAP", icon: "i-mail",
      tone: imapOn ? "ok" : "neutral",
      value: imapOn ? "Aktif" : "Belum diatur (opsional)",
      desc: imapOn
        ? "Kode OTP/verifikasi diambil otomatis dari kotak masuk."
        : "Verifikasi email otomatis nonaktif. Isi IMAP bila generate akun butuh OTP.",
      cta: "Atur IMAP", goto: "generate",
    });

    const sig = JSON.stringify(tiles);
    if (host.dataset.sig !== sig) {
      host.innerHTML = tiles.map(helpReadyTile).join("");
      host.dataset.sig = sig;
    }
    const badge = $("helpReadinessBadge");
    if (badge) {
      const attention = tiles.filter((t) => t.tone === "warn" || t.tone === "bad").length;
      const hasBad = tiles.some((t) => t.tone === "bad");
      badge.className = "badge " + (attention ? (hasBad ? "red" : "amber") : "green");
      badge.textContent = attention ? attention + " perlu dicek" : "Semua siap";
    }
  }

  function updateHelpTopicCounts() {
    const items = Array.from(document.querySelectorAll(
      "#helpGrid .help-card, #helpFaqList .help-faq, #helpGlossaryList .help-term"
    ));
    const counts = { all: items.length };
    items.forEach((el) => {
      const t = el.dataset.topic || "";
      if (t) counts[t] = (counts[t] || 0) + 1;
    });
    document.querySelectorAll("[data-topic-count]").forEach((el) => {
      const key = el.dataset.topicCount || "all";
      el.textContent = String(counts[key] || 0);
    });
  }

  function renderHelp(data) {
    const c = data.config || {};
    const w = data.worker || {};
    const reg = c.registration || {};
    const imap = reg.imap || {};
    const meta = platformMeta();
    const executor = String(c.executor_mode || "auto");
    const rows = [
      ["Versi aplikasi", "auto-pr-social v" + data.version],
      ["Status worker", w.alive ? (w.paused ? "Dijeda (paused)" : "Berjalan (running)") : "Berhenti"],
      ["Mode worker", w.mode + " · strategi " + String(w.strategy || "").replace(/_/g, " ")],
      ["Mode executor", executor === "instagram" ? "instagram — like/follow nyata" : executor],
      ["Base URL API", c.base_url || "—"],
      ["Token aktif", c.token_present ? c.api_token_masked : "belum diatur"],
      ["Verifikasi email (IMAP)", imap.password_set ? "aktif (app password di memori)" : "belum diatur (opsional)"],
      ["Config", c.path || "—"],
      ["State file", c.state_file || "—"],
      ["Output akun PR.SOCIAL", reg.output || "—"],
      ["Output kredensial platform", reg.platform_output || "generated_platform_accounts.json"],
      ["Katalog platform", catalogCount() + " platform · " + meta.live_count + " live"],
      ["Sumber data platform", meta.live_count
        ? ("cabinet PR.Social · sinkron " + fmtClock(meta.fetched_at))
        : (meta.error ? "katalog PR.Social (live belum tersambung)" : "katalog PR.Social")],
    ];
    const infoHost = $("helpConfigInfo");
    if (infoHost) {
      const sig = JSON.stringify(rows);
      if (infoHost.dataset.sig !== sig) {
        infoHost.innerHTML = rows.map(([k, v]) =>
          '<div class="info-line"><span>' + esc(k) + "</span><strong>" + esc(v) + "</strong></div>").join("");
        infoHost.dataset.sig = sig;
      }
    }
    const hc = $("helpCatalogCount");
    if (hc) hc.textContent = String(catalogCount());

    // lokasi file dinamis (aman: hanya path, tanpa isi rahasia)
    const setTxt = (id, value) => { const el = $(id); if (el) el.textContent = value || "—"; };
    setTxt("helpPathConfig", c.path || "config.json");
    setTxt("helpPathState", c.state_file || "state.json");
    setTxt("helpPathSessions", String(reg.session_dir || "sessions").replace(/\/+$/, "") + "/instagram_<akun>.json");
    setTxt("helpPathOutput", reg.output || "registered_accounts.json");
    setTxt("helpPathPlatformOutput", reg.platform_output || "generated_platform_accounts.json");

    renderHelpReadiness(data);
    updateHelpTopicCounts();
    applyHelpFilter();
  }

  function applyHelpFilter() {
    const query = String(state.helpQuery || "").trim().toLowerCase();
    const terms = query ? query.split(/\s+/).filter(Boolean) : [];
    const topic = String(state.helpTopic || "all");
    const filtering = !!query || topic !== "all";

    const groups = [
      { sel: "#helpGrid .help-card", section: "helpGuideSection", visible: 0, total: 0 },
      { sel: "#helpFaqList .help-faq", section: "helpFaqSection", visible: 0, total: 0 },
      { sel: "#helpGlossaryList .help-term", section: "helpGlossarySection", visible: 0, total: 0 },
    ];
    let visibleTotal = 0;
    groups.forEach((g) => {
      const items = Array.from(document.querySelectorAll(g.sel));
      g.total = items.length;
      items.forEach((el) => {
        const elTopic = el.dataset.topic || "";
        const matchTopic = topic === "all" || elTopic === topic;
        const hay = ((el.textContent || "") + " " + String(el.dataset.keywords || "")).toLowerCase();
        const matchQuery = !terms.length || terms.every((t) => hay.includes(t));
        const show = matchTopic && matchQuery;
        el.classList.toggle("hidden", !show);
        if (show) g.visible += 1;
      });
      const section = $(g.section);
      if (section) section.classList.toggle("hidden", g.visible === 0);
      visibleTotal += g.visible;
    });

    const empty = filtering && visibleTotal === 0;
    const noMatch = $("helpNoMatch");
    if (noMatch) noMatch.classList.toggle("hidden", !empty);

    // sembunyikan bagian statis saat memfilter agar hasil fokus
    const readiness = $("helpReadiness");
    if (readiness) readiness.classList.toggle("hidden", filtering);
    const start = $("helpStartSection");
    if (start) {
      const hideStart = !!query || (topic !== "all" && topic !== "mulai") || empty;
      start.classList.toggle("hidden", hideStart);
    }
    ["helpSecurity", "helpAdvanced"].forEach((id) => {
      const el = $(id);
      if (el) el.classList.toggle("hidden", filtering);
    });
    const helpInfo = document.querySelector("#view-help .help-info");
    if (helpInfo) helpInfo.classList.toggle("hidden", filtering);

    const counter = $("helpFilterCount");
    if (counter) {
      if (!filtering) {
        counter.textContent = groups[0].total + " panduan · " + groups[1].total + " tanya jawab";
      } else {
        let text = visibleTotal + " hasil";
        if (!query && topic !== "all") text += " · " + (HELP_TOPIC_LABELS[topic] || topic);
        counter.textContent = text;
      }
    }

    const reset = $("helpResetFilter");
    if (reset) reset.classList.toggle("hidden", !empty);

    const input = $("helpSearch");
    const clear = $("helpSearchClear");
    if (clear) clear.classList.toggle("hidden", !query);
    if (input) {
      const wrap = input.closest(".help-search");
      if (wrap) wrap.classList.toggle("has-query", !!query);
    }
  }

  function toggleHelpAccordion(btn) {
    if (!btn) return;
    const host = btn.closest(".help-card, .help-faq");
    if (!host) return;
    const open = !host.classList.contains("open");
    host.classList.toggle("open", open);
    btn.setAttribute("aria-expanded", open ? "true" : "false");
    const label = btn.querySelector(".help-toggle span");
    if (label) {
      if (!btn.dataset.label) btn.dataset.label = label.textContent;
      label.textContent = open ? "Tutup" : btn.dataset.label;
    }
  }

  async function copyHelpCommand(btn) {
    const text = String(btn.dataset.copy || "");
    if (!text) return;
    let ok = false;
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(text);
        ok = true;
      }
    } catch (e) { ok = false; }
    if (!ok) {
      try {
        const ta = document.createElement("textarea");
        ta.value = text;
        ta.setAttribute("readonly", "");
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        ok = document.execCommand("copy");
        document.body.removeChild(ta);
      } catch (e) { ok = false; }
    }
    if (ok) {
      toast("Perintah disalin", "success");
      const span = btn.querySelector("span");
      if (span && !btn.dataset.resetTimer) {
        const original = span.textContent;
        span.textContent = "Tersalin";
        btn.dataset.resetTimer = "1";
        window.setTimeout(() => {
          span.textContent = original;
          delete btn.dataset.resetTimer;
        }, 1700);
      }
    } else {
      toast("Gagal menyalin — salin manual dari teks perintah", "error");
    }
  }

  /* ------------------------------ modals & actions ------------------------------ */

  function openFeedFloat() {
    const modal = $("modalFeedFloat");
    const body = $("feedFloatBody");
    const card = $("liveFeedCard");
    const panel = $("feedFloatPanel");
    if (!modal || !body || !card) return;
    state.feedFloatOffset = { x: 0, y: 0 };
    if (panel) {
      panel.style.transform = "";
      panel.classList.remove("is-dragging");
    }
    body.appendChild(card);
    card.classList.add("is-floating");
    modal.classList.add("open");
    modal.setAttribute("aria-hidden", "false");
    document.body.classList.add("feed-float-open");
    if (state.data) renderFeed(state.data);
    else syncFeedToolbar();
    const list = $("feedList");
    if (list && state.feedFollow) list.scrollTop = list.scrollHeight;
    window.setTimeout(() => {
      try { const closeBtn = $("feedFloatCloseBtn"); if (closeBtn) closeBtn.focus(); } catch (e) { /* noop */ }
    }, 40);
  }

  function closeFeedFloat() {
    const modal = $("modalFeedFloat");
    const body = $("feedFloatBody");
    const card = $("liveFeedCard");
    const anchor = $("feedFloatAnchor");
    const panel = $("feedFloatPanel");
    if (card) {
      card.classList.remove("is-floating");
      if (anchor && anchor.parentNode) anchor.parentNode.insertBefore(card, anchor.nextSibling);
      else if (body && body.parentNode && !body.contains(card)) body.parentNode.appendChild(card);
    }
    if (body) body.innerHTML = "";
    state.feedFloatOffset = { x: 0, y: 0 };
    if (panel) {
      panel.style.transform = "";
      panel.classList.remove("is-dragging");
    }
    if (modal) {
      modal.classList.remove("open");
      modal.setAttribute("aria-hidden", "true");
    }
    document.body.classList.remove("feed-float-open");
    if (state.data) renderFeed(state.data);
    try { const btn = $("feedFloatBtn"); if (btn) btn.focus(); } catch (e) { /* noop */ }
  }

  function initFeedFloatDrag() {
    const panel = $("feedFloatPanel");
    const handle = $("feedFloatDragHandle");
    if (!panel || !handle) return;
    let drag = null;
    const onEnd = (evt) => {
      if (!drag) return;
      if (evt && evt.pointerId !== undefined && evt.pointerId !== drag.id) return;
      const id = drag.id;
      drag = null;
      panel.classList.remove("is-dragging");
      try { if (handle.hasPointerCapture(id)) handle.releasePointerCapture(id); } catch (e) { /* noop */ }
    };
    handle.addEventListener("pointerdown", (evt) => {
      if (evt.button !== 0 || evt.pointerType === "touch") return;
      if (window.matchMedia("(max-width: 700px)").matches) return;
      if (evt.target.closest("button, a, input, select, textarea")) return;
      const modal = $("modalFeedFloat");
      if (!modal || !modal.classList.contains("open")) return;
      const rect = panel.getBoundingClientRect();
      const off = state.feedFloatOffset || { x: 0, y: 0 };
      drag = {
        id: evt.pointerId,
        startX: evt.clientX,
        startY: evt.clientY,
        baseLeft: rect.left - off.x,
        baseTop: rect.top - off.y,
        baseRight: rect.right - off.x,
        baseBottom: rect.bottom - off.y,
        offX: off.x,
        offY: off.y,
      };
      try { handle.setPointerCapture(evt.pointerId); } catch (e) { /* noop */ }
      panel.classList.add("is-dragging");
      evt.preventDefault();
    });
    handle.addEventListener("pointermove", (evt) => {
      if (!drag || evt.pointerId !== drag.id) return;
      const margin = 8;
      let nx = drag.offX + (evt.clientX - drag.startX);
      let ny = drag.offY + (evt.clientY - drag.startY);
      const minX = margin - drag.baseLeft;
      const maxX = window.innerWidth - margin - drag.baseRight;
      const minY = margin - drag.baseTop;
      const maxY = window.innerHeight - margin - drag.baseBottom;
      nx = minX <= maxX ? Math.min(maxX, Math.max(minX, nx)) : (minX + maxX) / 2;
      ny = minY <= maxY ? Math.min(maxY, Math.max(minY, ny)) : (minY + maxY) / 2;
      state.feedFloatOffset = { x: nx, y: ny };
      panel.style.transform = "translate(" + nx.toFixed(1) + "px, " + ny.toFixed(1) + "px)";
    });
    handle.addEventListener("pointerup", onEnd);
    handle.addEventListener("pointercancel", onEnd);
    handle.addEventListener("lostpointercapture", () => {
      if (!drag) return;
      drag = null;
      panel.classList.remove("is-dragging");
    });
  }

  function openModal(id) {
    const el = $(id);
    if (!el) return;
    el.classList.add("open");
    el.setAttribute("aria-hidden", "false");
    if (id === "modalEarningsSim" && $("earningsSimBtn")) {
      $("earningsSimBtn").setAttribute("aria-expanded", "true");
    }
  }

  function closeModal(id) {
    if (id === "modalFeedFloat") { closeFeedFloat(); return; }
    const el = $(id);
    if (!el) return;
    el.classList.remove("open");
    el.setAttribute("aria-hidden", "true");
    if (id === "modalLink") closePicker("link");
    if (id === "modalEarningsSim" && $("earningsSimBtn")) {
      $("earningsSimBtn").setAttribute("aria-expanded", "false");
    }
  }

  function anyModalOpen() {
    return !!document.querySelector(".modal.open");
  }

  function closeTopModal() {
    const open = Array.from(document.querySelectorAll(".modal.open"));
    if (open.length) closeModal(open[open.length - 1].id);
  }

  function openConfirm(opts) {
    opts = opts || {};
    const old = $("confirmDialog");
    if (old) old.parentNode.removeChild(old);
    const wrap = document.createElement("div");
    wrap.className = "modal open";
    wrap.id = "confirmDialog";
    wrap.setAttribute("aria-hidden", "false");
    wrap.innerHTML = '<div class="modal-backdrop" data-close="confirmDialog"></div>' +
      '<div class="modal-dialog modal-sm" role="dialog" aria-modal="true" aria-labelledby="confirmTitle">' +
      '<div class="modal-head"><div><div class="eyebrow danger">Konfirmasi</div>' +
      '<h2 id="confirmTitle"></h2></div>' +
      '<button class="btn btn-ghost btn-icon-only" type="button" data-close="confirmDialog" aria-label="Tutup">' +
      icon("i-x") + "</button></div>" +
      '<p class="modal-text" id="confirmText"></p>' +
      '<div class="modal-actions"><button class="btn btn-ghost" type="button" data-close="confirmDialog">Batal</button>' +
      '<button class="btn btn-danger" id="confirmDialogOk" type="button">' +
      icon(opts.confirmIcon || (opts.danger === false ? "i-check" : "i-trash")) + "<span></span></button></div></div>";
    document.body.appendChild(wrap);
    $("confirmTitle").textContent = opts.title || "Konfirmasi";
    $("confirmText").textContent = opts.message || "";
    const okBtn = $("confirmDialogOk");
    const okLabel = okBtn.querySelector("span");
    if (okLabel) okLabel.textContent = opts.confirmLabel || "Lanjut";
    okBtn.addEventListener("click", async () => {
      okBtn.disabled = true;
      closeModal("confirmDialog");
      try {
        if (typeof opts.onConfirm === "function") await opts.onConfirm();
      } catch (err) {
        toast(err.message || String(err), "error");
      }
    });
    window.setTimeout(() => { try { okBtn.focus(); } catch (e) { /* noop */ } }, 40);
  }

  function platformChoices(preferred) {
    const list = [];
    const seen = new Set();
    const add = (raw) => {
      const n = normalizePlatform(raw);
      if (!n || seen.has(n)) return;
      seen.add(n);
      list.push(n);
    };
    if (preferred) add(preferred);
    if (state.data) {
      platformMeta().live.forEach((n) => add(n.id || n.platform));
      (state.data.services || []).forEach((s) => add(s.platform));
    }
    POPULAR.forEach(add);
    catalogSlugs().forEach(add);
    if (state.data) {
      ((state.data.config && state.data.config.known_platforms) || []).forEach(add);
      (state.data.services || []).forEach((s) => add(s.platform));
      platformMeta().live.forEach((n) => add(n.id || n.platform));
    }
    return list;
  }

  function openLinkModal(preferred) {
    if (!state.data) return;
    closeAllPickers();
    const choices = platformChoices(preferred);
    if (!choices.length) choices.push("instagram");
    pickers.link.query = "";
    const search = $("linkPickerSearch");
    if (search) search.value = "";
    setPickerOptions("link", choices, "");
    const preferNorm = preferred ? normalizePlatform(preferred) : "";
    let chosen = "";
    if (preferNorm && choices.includes(preferNorm)) chosen = preferNorm;
    else if (choices.includes("instagram")) chosen = "instagram";
    else chosen = choices[0];
    setPickerValue("link", chosen);
    closePicker("link");
    $("linkUsernames").value = "";
    $("linkError").classList.add("hidden");
    $("linkError").textContent = "";
    const btn = $("linkSubmitBtn");
    btn.disabled = false;
    const btnLabel = btn.querySelector("span");
    if (btnLabel) btnLabel.textContent = "Hubungkan akun";
    openModal("modalLink");
    window.setTimeout(() => { try { $("linkUsernames").focus(); } catch (e) { /* noop */ } }, 60);
  }

  async function submitLink(evt) {
    evt.preventDefault();
    const errEl = $("linkError");
    errEl.classList.add("hidden");
    const platform = normalizePlatform($("linkPlatform").value);
    const raw = ($("linkUsernames").value || "").trim();
    if (!raw) {
      errEl.textContent = "Masukkan minimal satu username atau URL profil.";
      errEl.classList.remove("hidden");
      $("linkUsernames").focus();
      return;
    }
    const btn = $("linkSubmitBtn");
    const label = btn.querySelector("span");
    btn.disabled = true;
    if (label) label.textContent = "Menghubungkan…";
    try {
      const res = await api("/api/accounts/add", {
        method: "POST",
        body: JSON.stringify({ platform: platform, usernames: raw }),
      });
      state.lastLinkResult = res;
      if (res.accounts) {
        state.accountsCache = res.accounts;
        if (state.data) state.data.accounts = res.accounts;
      }
      closeModal("modalLink");
      $("linkUsernames").value = "";
      if (res.ok) toast("Akun berhasil dihubungkan", "success");
      else if (Array.isArray(res.on_site) && res.on_site.length) {
        toast("Akun terhubung ke profil web PR.Social, bukan API key — lihat petunjuk", "error");
      } else if (Object.keys(res.results || {}).length) toast("Akun belum bisa dihubungkan — cek detail di halaman Akun", "error");
      else toast("Gagal menghubungkan akun", "error");
      if (activeViewName() !== "accounts") setView("accounts");
      else {
        renderActive();
        pollState();
      }
    } catch (err) {
      errEl.textContent = err.message;
      errEl.classList.remove("hidden");
    } finally {
      btn.disabled = false;
      if (label) label.textContent = "Hubungkan akun";
    }
  }

  function openCookieImportModal(username) {
    const errEl = $("cookieImportError");
    if (errEl) { errEl.textContent = ""; errEl.classList.add("hidden"); }
    const resEl = $("cookieImportResult");
    if (resEl) resEl.innerHTML = "";
    const form = $("cookieImportForm");
    if (form) form.reset();
    const wanted = String(username || "").trim().replace(/^@+/, "");
    const userEl = $("cookieImportUser");
    if (userEl && wanted) userEl.value = wanted;
    openModal("modalCookieImport");
    window.setTimeout(() => {
      try { (wanted ? $("cookieImportText") : $("cookieImportUser")).focus(); } catch (e) { /* noop */ }
    }, 60);
  }

  function renderPrsocialSessionCurrent(info) {
    const box = $("prsocialSessionCurrent");
    const title = $("prsocialSessionCurrentTitle");
    const text = $("prsocialSessionCurrentText");
    if (!box || !title || !text) return;
    if (!info) {
      title.textContent = "Memeriksa sesi PR.Social…";
      text.textContent = "—";
      return;
    }
    const ok = !!info.valid;
    box.classList.toggle("alert-warning", ok);
    box.classList.toggle("alert-danger", !ok);
    if (ok) {
      title.textContent = "Sesi PR.Social aktif";
      const bits = [];
      if (info.expires_at) bits.push("berlaku sampai " + fmtIsoTime(info.expires_at));
      else bits.push("token tersedia");
      if (info.session_file) bits.push("file " + info.session_file);
      bits.push("izin 0600");
      text.textContent = bits.join(" · ");
    } else if (info.expired) {
      title.textContent = "Sesi PR.Social kedaluwarsa";
      text.textContent = "Kedaluwarsa " + fmtIsoTime(info.expired_at || info.expires_at) +
        ". Tools, Wallet, Worker Web & sinkron platform tidak bisa memuat sampai sesi diperbarui atau diimpor.";
    } else {
      title.textContent = "Sesi PR.Social belum tersedia";
      text.textContent = info.error || "Sesi web PR.Social belum ditemukan — lakukan login manual atau impor sesi.";
    }
  }

  function renderPrsocialRefreshStatus(refresh) {
    const host = $("prsocialRefreshStatus");
    const startBtn = $("prsocialLoginStartBtn");
    const cancelBtn = $("prsocialLoginCancelBtn");
    const errEl = $("prsocialRefreshError");
    const r = refresh || {};
    if (errEl) {
      if (r.ok === false && !r.cancelled && r.error) {
        errEl.textContent = r.error;
        errEl.classList.remove("hidden");
      } else {
        errEl.textContent = "";
        errEl.classList.add("hidden");
      }
    }
    if (host) {
      if (r.running) {
        host.innerHTML = '<div class="link-result-card"><div class="link-result-row"><span class="spinner"></span> ' +
          "<strong>Login manual PR.Social</strong> — " + esc(r.message || "Menunggu login di jendela browser…") +
          '</div><div class="link-result-row faint">Selesaikan login/verifikasi sendiri di jendela browser. Status akan diperbarui otomatis; menutup modal ini tidak membatalkan login.</div></div>';
      } else if (r.ok === true && r.finished_at) {
        host.innerHTML = '<div class="link-result-card"><div class="link-result-row"><span class="badge green">Berhasil</span> ' +
          esc(r.message || "Sesi PR.Social diperbarui.") + "</div>" +
          (r.session_file ? '<div class="link-result-row faint">sesi: ' + esc(r.session_file) +
            (r.cookie_count ? " · " + esc(r.cookie_count) + " cookie" : "") + " (0600)</div>" : "") +
          "</div>";
      } else if (r.ok === false && r.finished_at) {
        host.innerHTML = '<div class="link-result-card"><div class="link-result-row"><span class="badge ' +
          (r.cancelled ? "amber" : "red") + '">' + (r.cancelled ? "Dibatalkan" : "Gagal") +
          "</span> " + esc(r.message || r.error || "Login PR.Social gagal") + "</div></div>";
      } else {
        host.innerHTML = "";
      }
    }
    if (startBtn) startBtn.disabled = !!r.running;
    if (cancelBtn) cancelBtn.classList.toggle("hidden", !r.running);
  }

  function renderPrsocialRefreshEnv() {
    const host = $("prsocialRefreshEnv");
    if (!host) return;
    const b = (state.data && state.data.browser) || null;
    if (!b || !b.termux) { host.classList.add("hidden"); host.innerHTML = ""; return; }
    const bits = [];
    if (!b.playwright || !b.chromium) {
      bits.push("Browser otomatis Termux belum lengkap. Jalankan di Termux: <code>pkg update -y &amp;&amp; pkg install -y x11-repo &amp;&amp; pkg update -y &amp;&amp; pkg install -y chromium nodejs python-playwright</code>, lalu restart server.");
    }
    if (!b.display) {
      bits.push("Layar X (Termux:X11/VNC) belum aktif — tombol login tampil tidak bisa membuka jendela browser. Gunakan <strong>Import Sesi PR.Social</strong>.");
    }
    if (!bits.length) { host.classList.add("hidden"); host.innerHTML = ""; return; }
    host.innerHTML = "<strong>Mode Termux:</strong> " + bits.join(" ");
    host.classList.remove("hidden");
  }

  function afterPrsocialSessionUpdated() {
    state.tools.data = null;
    state.tools.error = "";
    state.tools.loaded = false;
    state.tools.busy = false;
    state.tools.renderSig = "";
    state.wallet.data = null;
    state.wallet.error = "";
    state.wallet.loaded = false;
    state.wallet.busy = false;
    state.wallet.renderSig = "";
    state.webSocials.data = null;
    state.webSocials.loaded = false;
    state.external.data = null;
    state.external.loaded = false;
    state.external.autoLoadSig = "";
    state.external.preview = null;
    pollState();
    if (state.view === "tools") loadToolsSnapshot(true, true);
    else if (state.view === "wallet") loadWalletSnapshot(true, true);
    else if (state.view === "external") loadExternalSnapshot(false);
    else if (state.view === "accounts") loadWebSocials(true);
  }

  function renderPrsocialSession(data) {
    const info = (data && data.prsocial_session) || null;
    const refresh = (data && data.prsocial_refresh) || null;
    const banner = $("prsocialSessionBanner");
    if (banner) {
      const bad = !!(info && info.valid !== true);
      banner.classList.toggle("hidden", !bad);
      const textEl = $("prsocialSessionBannerText");
      if (bad && textEl) {
        let msg = "";
        if (info && info.expired) {
          msg = "Sesi web PR.Social kedaluwarsa sejak " +
            fmtIsoTime(info.expired_at || info.expires_at) +
            ". Tools, Wallet, Worker Web, dan sinkron platform tidak bisa memuat. Login ulang manual di browser (password tidak disimpan) atau impor sesi dari browser yang sudah login.";
        } else {
          msg = (info && info.error) ||
            "Sesi web PR.Social belum ditemukan — Tools, Wallet, Worker Web, dan sinkron platform membutuhkan sesi web PR.Social.";
        }
        textEl.textContent = msg;
      }
    }
    renderPrsocialSessionCurrent(info);
    renderPrsocialRefreshStatus(refresh);
    const firstSeen = !state.prsocialSeen;
    state.prsocialSeen = true;
    if (!firstSeen && refresh && refresh.running === false && refresh.ok === true &&
        refresh.finished_at && state.prsocialRefreshDone !== refresh.finished_at) {
      state.prsocialRefreshDone = refresh.finished_at;
      window.setTimeout(afterPrsocialSessionUpdated, 0);
    }
  }

  function openPrsocialSessionModal(mode) {
    const importErr = $("prsocialImportError");
    if (importErr) { importErr.textContent = ""; importErr.classList.add("hidden"); }
    const importRes = $("prsocialImportResult");
    if (importRes) importRes.innerHTML = "";
    renderPrsocialRefreshEnv();
    if (state.data) renderPrsocialSession(state.data);
    openModal("modalPrsocialSession");
    window.setTimeout(() => {
      try {
        if (mode === "import") $("prsocialImportText").focus();
        else $("prsocialLoginStartBtn").focus();
      } catch (e) { /* noop */ }
    }, 60);
  }

  async function startPrsocialLogin() {
    const errEl = $("prsocialRefreshError");
    if (errEl) { errEl.textContent = ""; errEl.classList.add("hidden"); }
    const btn = $("prsocialLoginStartBtn");
    if (btn) btn.disabled = true;
    try {
      const res = await api("/api/prsocial-session/start", {
        method: "POST",
        body: JSON.stringify({}),
      });
      if (state.data) state.data.prsocial_refresh = res.prsocial_refresh;
      renderPrsocialRefreshStatus(res.prsocial_refresh);
      toast("Jendela login PR.Social dibuka — selesaikan login di jendela browser", "info");
      pollState();
    } catch (err) {
      if (errEl) {
        errEl.textContent = err.message;
        errEl.classList.remove("hidden");
      }
      if (btn) btn.disabled = false;
    }
  }

  async function cancelPrsocialLogin() {
    try {
      const res = await api("/api/prsocial-session/cancel", {
        method: "POST",
        body: JSON.stringify({}),
      });
      if (state.data) state.data.prsocial_refresh = res.prsocial_refresh;
      renderPrsocialRefreshStatus(res.prsocial_refresh);
      toast("Pembatalan login PR.Social diminta — jendela browser akan ditutup", "info");
      pollState();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  function readPrsocialImportFile(evt) {
    const file = evt.target.files && evt.target.files[0];
    const errEl = $("prsocialImportError");
    if (!file) return;
    if (file.size > 1000000) {
      if (errEl) {
        errEl.textContent = "File sesi terlalu besar (maks 1 MB).";
        errEl.classList.remove("hidden");
      }
      evt.target.value = "";
      return;
    }
    if (errEl) { errEl.classList.add("hidden"); errEl.textContent = ""; }
    file.text().then((text) => {
      const area = $("prsocialImportText");
      if (area) area.value = text;
    }).catch((e) => {
      if (errEl) {
        errEl.textContent = "Gagal membaca file: " + (e && e.message ? e.message : "tidak diketahui");
        errEl.classList.remove("hidden");
      }
    });
  }

  function renderPrsocialImportResult(res) {
    const host = $("prsocialImportResult");
    if (!host) return;
    if (!res) { host.innerHTML = ""; return; }
    const info = res.prsocial_session || res.session || {};
    const bits = [];
    if (res.cookie_count) bits.push(esc(res.cookie_count) + " cookie");
    if (res.origin_count) bits.push(esc(res.origin_count) + " origin");
    if (res.session_file) bits.push("sesi: " + esc(res.session_file) + " (0600)");
    if (info.expires_at) bits.push("berlaku sampai " + esc(fmtIsoTime(info.expires_at)));
    host.innerHTML = '<div class="link-result-card"><div class="link-result-row"><span class="badge green">Berhasil</span> ' +
      esc(res.message || "Sesi PR.Social diimpor.") + "</div>" +
      (bits.length ? '<div class="link-result-row faint">' + bits.join(" · ") + "</div>" : "") +
      "</div>";
  }

  async function submitPrsocialImport(evt) {
    evt.preventDefault();
    const errEl = $("prsocialImportError");
    const btn = $("prsocialImportSubmitBtn");
    if (errEl) { errEl.textContent = ""; errEl.classList.add("hidden"); }
    const area = $("prsocialImportText");
    const raw = String((area && area.value) || "").trim();
    if (!raw) {
      if (errEl) {
        errEl.textContent = "Tempel JSON sesi/cookie PR.Social atau pilih file ekspor dulu.";
        errEl.classList.remove("hidden");
      }
      if (area) { try { area.focus(); } catch (e) { /* noop */ } }
      return;
    }
    if (btn) btn.disabled = true;
    try {
      const res = await api("/api/prsocial-session/import", {
        method: "POST",
        body: JSON.stringify({ cookies: raw }),
      });
      if (state.data) {
        state.data.prsocial_session = res.prsocial_session;
        state.data.prsocial_refresh = res.prsocial_refresh;
      }
      renderPrsocialImportResult(res);
      if (area) area.value = "";
      const fileEl = $("prsocialImportFile");
      if (fileEl) fileEl.value = "";
      if (state.data && state.data.prsocial_refresh) {
        state.prsocialRefreshDone = state.data.prsocial_refresh.finished_at || 0;
      }
      state.prsocialSeen = true;
      if (state.data) renderPrsocialSession(state.data);
      afterPrsocialSessionUpdated();
      toast(res.message || "Sesi PR.Social diimpor", "success");
    } catch (err) {
      if (errEl) {
        errEl.textContent = err.message;
        errEl.classList.remove("hidden");
      }
    } finally {
      if (btn) btn.disabled = false;
    }
  }

  function renderCookieRefreshStatus(ig) {
    const host = $("cookieRefreshStatus");
    if (!host) return;
    const startBtn = $("cookieRefreshStartBtn");
    const cancelBtn = $("cookieRefreshCancelBtn");
    const userInput = $("cookieRefreshUser");
    if (!ig) {
      host.innerHTML = "";
      if (startBtn) startBtn.disabled = false;
      if (cancelBtn) cancelBtn.classList.add("hidden");
      if (userInput) userInput.disabled = false;
      return;
    }
    const user = esc(ig.username || "?");
    if (ig.running) {
      host.innerHTML = '<div class="link-result-card"><div class="link-result-row"><span class="spinner"></span> ' +
        "<strong>@" + user + "</strong> — " + esc(ig.message || "Menunggu login di jendela browser…") +
        '</div><div class="link-result-row faint">Selesaikan login di jendela browser yang terbuka. Status akan diperbarui otomatis; menutup modal ini tidak membatalkan login.</div></div>';
    } else if (ig.ok === true) {
      host.innerHTML = '<div class="link-result-card"><div class="link-result-row"><span class="badge green">Berhasil</span> ' +
        "<strong>@" + user + "</strong> " + esc(ig.message || "Sesi diperbarui") + "</div>" +
        (ig.session_file ? '<div class="link-result-row faint">sesi: ' + esc(ig.session_file) + " (0600)</div>" : "") +
        (ig.error ? '<div class="link-result-row link-result-error">' + esc(ig.error) + "</div>" : "") +
        "</div>";
    } else if (ig.ok === false) {
      host.innerHTML = '<div class="link-result-card"><div class="link-result-row"><span class="badge ' +
        (ig.cancelled ? "amber" : "red") + '">' + (ig.cancelled ? "Dibatalkan" : "Gagal") +
        "</span> " + esc(ig.message || ig.error || "Login ulang gagal") + "</div></div>";
    } else {
      host.innerHTML = "";
    }
    if (startBtn) startBtn.disabled = !!ig.running;
    if (cancelBtn) cancelBtn.classList.toggle("hidden", !ig.running);
    if (userInput) userInput.disabled = !!ig.running;
  }

  function renderCookieRefreshEnv() {
    const host = $("cookieRefreshEnv");
    if (!host) return;
    const b = (state.data && state.data.browser) || null;
    if (!b || !b.termux) { host.classList.add("hidden"); host.innerHTML = ""; return; }
    const bits = [];
    if (!b.playwright || !b.chromium) {
      bits.push("Browser otomatis Termux belum lengkap. Jalankan di Termux: <code>pkg update -y &amp;&amp; pkg install -y x11-repo &amp;&amp; pkg update -y &amp;&amp; pkg install -y chromium nodejs python-playwright</code>, lalu restart server.");
    }
    if (!b.display) {
      bits.push("Layar X (Termux:X11/VNC) belum aktif — tombol login tampil tidak bisa membuka jendela browser. Gunakan <strong>Import Cookie IG</strong>.");
    }
    if (!bits.length) { host.classList.add("hidden"); host.innerHTML = ""; return; }
    host.innerHTML = "<strong>Mode Termux:</strong> " + bits.join(" ");
    host.classList.remove("hidden");
  }

  function openCookieRefreshModal(username) {
    const errEl = $("cookieRefreshError");
    if (errEl) { errEl.textContent = ""; errEl.classList.add("hidden"); }
    renderCookieRefreshEnv();
    const form = $("cookieRefreshForm");
    if (form) form.reset();
    const wanted = String(username || "").trim().replace(/^@+/, "");
    const userEl = $("cookieRefreshUser");
    if (userEl && wanted) userEl.value = wanted;
    renderCookieRefreshStatus((state.data && state.data.ig_refresh) || null);
    openModal("modalCookieRefresh");
    window.setTimeout(() => {
      try {
        const ig = (state.data && state.data.ig_refresh) || {};
        if (!ig.running) (wanted ? $("cookieRefreshStartBtn") : $("cookieRefreshUser")).focus();
      } catch (e) { /* noop */ }
    }, 60);
  }

  async function submitCookieRefresh(evt) {
    evt.preventDefault();
    const errEl = $("cookieRefreshError");
    if (errEl) { errEl.textContent = ""; errEl.classList.add("hidden"); }
    const username = ($("cookieRefreshUser").value || "").trim();
    if (!username) {
      if (errEl) {
        errEl.textContent = "Username Instagram wajib diisi.";
        errEl.classList.remove("hidden");
      }
      try { $("cookieRefreshUser").focus(); } catch (e) { /* noop */ }
      return;
    }
    try {
      const res = await api("/api/accounts/refresh-cookie", {
        method: "POST",
        body: JSON.stringify({ username: username }),
      });
      if (state.data) state.data.ig_refresh = res.ig_refresh;
      renderCookieRefreshStatus(res.ig_refresh);
      toast("Jendela login Instagram dibuka — selesaikan login di jendela browser",
        "info");
      pollState();
    } catch (err) {
      if (errEl) {
        errEl.textContent = err.message;
        errEl.classList.remove("hidden");
      }
    }
  }

  async function cancelCookieRefresh() {
    try {
      const res = await api("/api/accounts/refresh-cookie", {
        method: "POST",
        body: JSON.stringify({ action: "cancel" }),
      });
      if (state.data) state.data.ig_refresh = res.ig_refresh;
      renderCookieRefreshStatus(res.ig_refresh);
      toast("Pembatalan login ulang diminta — jendela browser akan ditutup", "info");
      pollState();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  function readCookieImportFile(evt) {
    const file = evt.target.files && evt.target.files[0];
    const errEl = $("cookieImportError");
    if (!file) return;
    if (file.size > 1000000) {
      errEl.textContent = "File cookie terlalu besar (maks 1 MB).";
      errEl.classList.remove("hidden");
      evt.target.value = "";
      return;
    }
    errEl.classList.add("hidden");
    errEl.textContent = "";
    file.text().then((text) => {
      $("cookieImportText").value = text;
    }).catch((e) => {
      errEl.textContent = "Gagal membaca file: " + (e && e.message ? e.message : "tidak diketahui");
      errEl.classList.remove("hidden");
    });
  }

  function renderCookieImportResult(res) {
    const host = $("cookieImportResult");
    if (!host) return;
    const items = (res && res.results) || [];
    const rows = [];
    if (!items.length) {
      ((res && res.errors) || []).forEach((err) => {
        rows.push('<div class="link-result-row link-result-error">' + icon("i-alert") + " " + esc(err) + "</div>");
      });
    }
    items.forEach((it) => {
      const badges = [it.ok
        ? '<span class="badge green">OK</span>'
        : '<span class="badge red">Gagal</span>'];
      if (it.verified === true) badges.push('<span class="badge green">Login terverifikasi</span>');
      else if (it.verified === false) badges.push('<span class="badge red">Verifikasi gagal</span>');
      else badges.push('<span class="badge amber">Verifikasi tidak pasti</span>');
      if (it.linked === true) badges.push('<span class="badge cyan">Tertaut PR.Social</span>');
      else if (it.linked === false) badges.push('<span class="badge red">Belum tertaut</span>');

      const details = [];
      if (it.cookie_count) details.push(esc(it.cookie_count) + " cookie (" + esc(it.format || "?") + ")");
      if (it.verify_reason && it.verified !== true) details.push(esc(it.verify_reason));
      const link = it.link || {};
      if (it.linked === true) {
        details.push("PR.Social: " + esc(link.status || "tertaut") +
          " · added " + esc(link.added || 0) +
          " · already_yours " + esc(link.already_yours || 0));
      }
      if (it.session_file) details.push("sesi: " + esc(it.session_file) + " (0600)");
      if (it.config_updated) details.push("ditambahkan ke single.accounts");
      if (it.config_error) details.push("config gagal: " + esc(it.config_error));
      if (it.error) details.push(esc(it.error));

      let extra = "";
      const confirm = link.confirm;
      if (confirm && confirm.state && confirm.state !== "confirmed") {
        extra = '<div class="link-result-row" style="padding-left:18px">Konfirmasi: ' +
          '<span class="badge amber">' + esc(confirm.state) + "</span>" +
          (confirm.post_url ? " · post: <code>" + esc(confirm.post_url) + "</code>" : "") +
          "</div>";
      }
      rows.push('<div class="link-result-row"><strong>@' + esc(it.username || "?") + "</strong>" +
        badges.join("") + "</div>" +
        (details.length ? '<div class="link-result-row" style="padding-left:18px">' +
          details.join(" · ") + "</div>" : "") + extra);
    });
    host.innerHTML = '<div class="link-result-card"><div class="link-result-head">' + icon("i-check") +
      "<span>Hasil import cookie</span>" +
      '<button class="btn btn-ghost btn-sm" type="button" id="dismissCookieImportResult" style="margin-left:auto">Bersihkan</button></div>' +
      '<div class="link-result-grid">' + rows.join("") + "</div></div>";
    const dismiss = $("dismissCookieImportResult");
    if (dismiss) dismiss.addEventListener("click", () => { host.innerHTML = ""; });
  }

  async function submitCookieImport(evt) {
    evt.preventDefault();
    const errEl = $("cookieImportError");
    errEl.classList.add("hidden");
    errEl.textContent = "";
    const raw = ($("cookieImportText").value || "").trim();
    const username = ($("cookieImportUser").value || "").trim();
    if (!raw) {
      errEl.textContent = "Tempel JSON cookie atau pilih file ekspor terlebih dahulu.";
      errEl.classList.remove("hidden");
      $("cookieImportText").focus();
      return;
    }
    const btn = $("cookieImportSubmitBtn");
    const label = btn.querySelector("span");
    const resHost = $("cookieImportResult");
    btn.disabled = true;
    if (label) label.textContent = "Mengimpor & verifikasi…";
    resHost.innerHTML = '<div class="link-result-row"><span class="spinner"></span> Menyimpan sesi, verifikasi login & menghubungkan ke PR.Social…</div>';
    try {
      const res = await api("/api/accounts/import-cookie", {
        method: "POST",
        body: JSON.stringify({
          username: username,
          cookies: raw,
          verify: $("cookieImportVerify").checked,
          link: $("cookieImportLink").checked,
        }),
      });
      if (res.accounts) {
        state.accountsCache = res.accounts;
        if (state.data) state.data.accounts = res.accounts;
      }
      renderCookieImportResult(res);
      if (res.ok) {
        toast("Cookie diimpor & akun ditautkan ke PR.Social", "success");
        $("cookieImportText").value = "";
        $("cookieImportFile").value = "";
        $("cookieImportUser").value = "";
      } else {
        toast("Import selesai dengan catatan — cek hasil", "error");
      }
      if (state.data) renderAccounts(state.data);
      pollState();
    } catch (err) {
      resHost.innerHTML = "";
      errEl.textContent = err.message;
      errEl.classList.remove("hidden");
    } finally {
      btn.disabled = false;
      if (label) label.textContent = "Import & Tautkan";
    }
  }

  function openUnlink(platform, username) {
    state.unlinkTarget = { platform: platform, username: username };
    const slug = normalizePlatform(platform);
    $("unlinkText").textContent = "Lepas @" + username + " (" + platformInfo(slug).name +
      ") dari API key ini? Akun tidak akan mengerjakan tugas sampai dihubungkan kembali.";
    $("unlinkError").classList.add("hidden");
    $("unlinkError").textContent = "";
    const btn = $("unlinkConfirmBtn");
    btn.disabled = false;
    openModal("modalUnlink");
  }

  async function submitUnlink() {
    if (!state.unlinkTarget) return;
    const btn = $("unlinkConfirmBtn");
    const errEl = $("unlinkError");
    errEl.classList.add("hidden");
    btn.disabled = true;
    try {
      const res = await api("/api/accounts/unlink", {
        method: "POST",
        body: JSON.stringify(state.unlinkTarget),
      });
      if (res.accounts) {
        state.accountsCache = res.accounts;
        if (state.data) state.data.accounts = res.accounts;
      }
      const target = state.unlinkTarget;
      state.unlinkTarget = null;
      closeModal("modalUnlink");
      toast("Akun @" + target.username + " dilepas", "success");
      await pollState();
      renderActive();
    } catch (err) {
      errEl.textContent = err.message;
      errEl.classList.remove("hidden");
      btn.disabled = false;
    }
  }

  async function shutdownApp() {
    const btn = $("shutdownConfirmBtn");
    btn.disabled = true;
    try {
      await api("/api/shutdown", { method: "POST", body: "{}" });
      state.shuttingDown = true;
      closeModal("modalShutdown");
      showShutdownScreen();
    } catch (err) {
      btn.disabled = false;
      toast("Gagal mematikan aplikasi: " + err.message, "error");
    }
  }

  function showShutdownScreen() {
    document.body.innerHTML =
      '<div style="min-height:100vh;display:grid;place-items:center;padding:24px">' +
      '<div class="card" style="max-width:430px;text-align:center;padding:34px">' +
      '<div class="brand-logo" style="margin:0 auto 18px;width:52px;height:52px;border-radius:16px">' +
      '<svg viewBox="0 0 32 32" style="width:34px;height:34px"><path d="M7 21l6-9 3.5 6 3.5-5 5 8" fill="none" stroke="white" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round"/></svg></div>' +
      '<h2 style="font-size:20px;margin-bottom:8px">Aplikasi dimatikan</h2>' +
      '<p style="color:var(--muted);font-size:13px;line-height:1.6;margin-bottom:18px">Worker sudah dihentikan dan server GUI sudah ditutup. Kamu bisa menutup jendela atau tab ini.</p>' +
      '<button class="btn btn-soft" type="button" onclick="window.close()">Tutup jendela</button>' +
      "</div></div>";
  }

  /* ------------------------------ polling & events ------------------------------ */

  function pollDelayMs() {
    if (state.serverDown) return isLiteOn() ? 2500 : 1800;
    const pgRunning = !!(state.data && state.data.platformgen && state.data.platformgen.running);
    const igRunning = !!(state.data && state.data.ig_refresh && state.data.ig_refresh.running);
    if (pgRunning || igRunning || state.pgen.busy || pgenRunning()) return 1200;
    const ext = (state.data && state.data.external) || {};
    const autoActive = !!(ext.auto && (ext.auto.running || ext.auto.stopping));
    const extBusy = !!(
      (ext.live && ext.live.running) ||
      (ext.session_connect && ext.session_connect.running) ||
      state.external.runBusy || state.external.sessionBusy ||
      state.external.previewBusy || state.external.gateBusy ||
      state.external.autoBusy || (autoActive && ext.auto && ext.auto.stopping)
    );
    if (extBusy) return isLiteOn() ? 1500 : 900;
    if (autoActive) return isLiteOn() ? 2000 : 1500;
    return isLiteOn() ? 2500 : 1500;
  }

  function stateSignature(data) {
    try {
      const copy = JSON.parse(JSON.stringify(data));
      delete copy.now;
      if (copy.worker) delete copy.worker.uptime;
      if (Array.isArray(copy.modes)) copy.modes.forEach((m) => { delete m.ago; });
      if (copy.platformgen) {
        delete copy.platformgen.seq;
        if (copy.platformgen.run) {
          delete copy.platformgen.run.elapsed;
          delete copy.platformgen.run.seq;
        }
      }
      if (copy.tools_auto) {
        delete copy.tools_auto.next_run_at;
        const secs = copy.tools_auto.sections;
        if (secs && typeof secs === "object") {
          Object.keys(secs).forEach((key) => { delete secs[key].last_run_at; });
        }
      }
      return JSON.stringify(copy);
    } catch (e) {
      return String(Date.now());
    }
  }

  function updateVolatileTexts(data) {
    const w = (data && data.worker) || {};
    updateToolsAutoNext(data && data.tools_auto);
    const sideUptime = $("sideUptime");
    if (sideUptime) sideUptime.textContent = fmtUptime(w.uptime);
    const dashSub = $("dashControlSub");
    if (dashSub) {
      const cfg = (data && data.config) || {};
      const session = (data && data.stats && data.stats.session) || {};
      dashSub.textContent =
        "Uptime " + fmtUptime(w.uptime) + " · " + (session.orders_settled || 0) +
        " cair langsung · " + (session.orders_on_check || 0) + " on_check · " +
        (cfg.token_present ? "token " + cfg.api_token_masked : "token belum diatur");
    }
    const run = data && data.platformgen && data.platformgen.run;
    const elapsedEl = $("pgenElapsed");
    if (run && run.running && elapsedEl) {
      elapsedEl.textContent = (Number(run.elapsed) || 0).toFixed(1) + "s";
    }
  }

  function scheduleNextPoll(ms) {
    if (state.pollTimer) {
      window.clearTimeout(state.pollTimer);
      state.pollTimer = null;
    }
    if (state.shuttingDown || document.hidden) return;
    state.pollTimer = window.setTimeout(() => {
      state.pollTimer = null;
      pollState();
    }, ms);
  }

  async function pollState() {
    if (state.polling || state.shuttingDown) return;
    if (state.pollTimer) {
      window.clearTimeout(state.pollTimer);
      state.pollTimer = null;
    }
    state.polling = true;
    try {
      const data = await api("/api/state");
      state.data = data;
      notifySessionIssues(data);
      const wasServerDown = state.serverDown;
      state.serverDown = false;
      if (!state.accountsBusy) state.accountsCache = data.accounts;
      const pg = data.platformgen || {};
      const wasRunning = !!state.pgen.wasRunning;
      const nowRunning = !!pg.running;
      state.pgen.wasRunning = nowRunning;
      if (pg.run) {
        const prevLog = state.pgen.run && Array.isArray(state.pgen.run.log) ? state.pgen.run.log : null;
        const merged = Object.assign({}, state.pgen.run || {}, pg.run);
        if (!Array.isArray(merged.log) || !merged.log.length) merged.log = prevLog || [];
        state.pgen.run = merged;
      }
      const pgSeq = Number(pg.seq);
      if (Number.isFinite(pgSeq) && pg.seq !== undefined) {
        if (pgSeq !== state.pgen.seq || wasRunning !== nowRunning) {
          loadPlatformGenHistory({ silent: true });
        }
      } else if (nowRunning || wasRunning) {
        loadPlatformGenHistory({ silent: true });
      }
      updateVolatileTexts(data);
      if (activeViewName() === "tools" && !state.tools.busy && !document.hidden) {
        const autoRunning = !!(data.tools_auto && data.tools_auto.running);
        const syncEvery = autoRunning ? 6000 : 12000;
        if ((Date.now() - (state.tools.lastSyncAt || 0)) >= syncEvery) {
          loadToolsSnapshot(false, true);
        }
      }
      const sig = stateSignature(data);
      if (sig !== state.renderSig) {
        state.renderSig = sig;
        renderActive();
      } else if (wasServerDown) {
        renderChrome(data);
      }
    } catch (err) {
      state.serverDown = true;
      const labelEl = $("topStatusText");
      if (labelEl) labelEl.textContent = "Server terputus";
      const pill = $("statusPill");
      if (pill) {
        pill.classList.remove("running", "paused", "offline");
        pill.classList.add("server-down");
      }
      setStatus($("topStatusDot"), "offline");
      const sideDot = $("sideStatusDot");
      if (sideDot) setStatus(sideDot, "offline");
    } finally {
      state.polling = false;
      scheduleNextPoll(pollDelayMs());
    }
  }

  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      if (state.pollTimer) {
        window.clearTimeout(state.pollTimer);
        state.pollTimer = null;
      }
      return;
    }
    if (state.polling) {
      scheduleNextPoll(300);
    } else if (!state.shuttingDown) {
      pollState();
    }
  });

  /* ============================== pretty select ============================== */
  let psMenu = null;
  let psBackdrop = null;
  let psSel = null;
  let psList = null;
  let psSearch = null;
  let psItems = [];
  let psVisible = [];
  let psActiveIdx = -1;
  let psSheet = false;
  let psOpenedAt = 0;
  let psClosedAt = 0;
  let psUid = 0;
  let psPrevOverflow = null;
  let psTypeBuf = "";
  let psTypeAt = 0;
  let psObserver = null;

  function psEligible(sel) {
    if (!sel || sel.tagName !== "SELECT") return false;
    if (sel.multiple || (sel.size && sel.size > 1)) return false;
    if (sel.classList.contains("sr-select") || sel.hasAttribute("data-ps-skip")) return false;
    if (sel.getAttribute("aria-hidden") === "true") return false;
    return true;
  }

  function psSetActive(pos, scroll) {
    if (!psVisible.length) { psActiveIdx = -1; return; }
    pos = Math.max(0, Math.min(psVisible.length - 1, pos));
    psActiveIdx = pos;
    psVisible.forEach((item, i) => item.el.classList.toggle("is-active", i === pos));
    const current = psVisible[pos];
    if (psSearch) psSearch.setAttribute("aria-activedescendant", current.el.id);
    else if (psList) psList.setAttribute("aria-activedescendant", current.el.id);
    if (scroll && current.el.scrollIntoView) {
      try { current.el.scrollIntoView({ block: "nearest" }); } catch (e) { /* noop */ }
    }
  }

  function psMoveActive(delta) {
    if (!psVisible.length) return;
    let i = psActiveIdx < 0 ? (delta > 0 ? -1 : 0) : psActiveIdx;
    for (let step = 0; step < psVisible.length; step++) {
      i = (i + delta + psVisible.length) % psVisible.length;
      if (!psVisible[i].el.disabled) { psSetActive(i, true); return; }
    }
  }

  function psMoveEdge(toEnd) {
    if (!psVisible.length) return;
    for (let i = 0; i < psVisible.length; i++) {
      const idx = toEnd ? psVisible.length - 1 - i : i;
      if (!psVisible[idx].el.disabled) { psSetActive(idx, true); return; }
    }
  }

  function psRenderList(query) {
    if (!psList) return;
    const q = String(query || "").trim().toLowerCase();
    psList.innerHTML = "";
    psVisible = [];
    let lastGroup = null;
    psItems.forEach((item) => {
      if (q) {
        const hay = (item.title + " " + item.sub + " " + item.full).toLowerCase();
        if (hay.indexOf(q) === -1) return;
      }
      if (item.group && item.group !== lastGroup) {
        const g = document.createElement("div");
        g.className = "ps-group";
        g.textContent = item.group;
        psList.appendChild(g);
      }
      lastGroup = item.group || null;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "ps-item";
      btn.id = psList.id + "-opt-" + item.idx;
      btn.dataset.psIdx = String(item.idx);
      btn.setAttribute("role", "option");
      const disabled = !!(item.opt.disabled || (item.opt.parentElement && item.opt.parentElement.tagName === "OPTGROUP" && item.opt.parentElement.disabled));
      if (disabled) { btn.disabled = true; btn.setAttribute("aria-disabled", "true"); }
      const selected = item.idx === psSel.selectedIndex;
      if (selected) { btn.classList.add("is-selected"); btn.setAttribute("aria-selected", "true"); }
      else btn.setAttribute("aria-selected", "false");
      const text = document.createElement("span");
      text.className = "ps-item-text";
      const title = document.createElement("span");
      title.className = "ps-item-title";
      title.textContent = item.title;
      text.appendChild(title);
      if (item.sub) {
        const sub = document.createElement("span");
        sub.className = "ps-item-sub";
        sub.textContent = item.sub;
        text.appendChild(sub);
      }
      const check = document.createElement("span");
      check.className = "ps-item-check";
      check.setAttribute("aria-hidden", "true");
      check.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="3" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12.5l4.2 4.2L19 7"/></svg>';
      btn.appendChild(text);
      btn.appendChild(check);
      item.el = btn;
      psList.appendChild(btn);
      psVisible.push(item);
    });
    if (!psVisible.length) {
      const empty = document.createElement("div");
      empty.className = "ps-empty";
      empty.textContent = q ? "Tidak ada opsi yang cocok." : "Tidak ada pilihan.";
      psList.appendChild(empty);
      psActiveIdx = -1;
      return;
    }
    let start = -1;
    for (let i = 0; i < psVisible.length; i++) {
      if (psVisible[i].idx === psSel.selectedIndex) { start = i; break; }
    }
    if (start < 0 || psVisible[start].el.disabled) {
      start = 0;
      for (let i = 0; i < psVisible.length; i++) {
        if (!psVisible[i].el.disabled) { start = i; break; }
      }
    }
    psActiveIdx = -1;
    psSetActive(start, true);
  }

  function psChoose(idx) {
    const sel = psSel;
    if (!sel) return;
    const item = psItems.find((it) => it.idx === idx);
    if (!item) return;
    const disabled = !!(item.opt.disabled || (item.opt.parentElement && item.opt.parentElement.tagName === "OPTGROUP" && item.opt.parentElement.disabled));
    if (disabled) return;
    const changed = sel.selectedIndex !== idx;
    sel.selectedIndex = idx;
    closePrettySelect(true);
    if (changed) sel.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function closePrettySelect(refocus) {
    const sel = psSel;
    psClosedAt = Date.now();
    if (sel) {
      sel.classList.remove("ps-open");
      sel.setAttribute("aria-expanded", "false");
      sel.removeAttribute("aria-activedescendant");
    }
    if (psObserver) {
      try { psObserver.disconnect(); } catch (e) { /* noop */ }
      psObserver = null;
    }
    if (psMenu && psMenu.parentNode) psMenu.parentNode.removeChild(psMenu);
    if (psBackdrop && psBackdrop.parentNode) psBackdrop.parentNode.removeChild(psBackdrop);
    if (psPrevOverflow !== null) {
      document.body.style.overflow = psPrevOverflow;
      psPrevOverflow = null;
    }
    psMenu = null;
    psBackdrop = null;
    psList = null;
    psSearch = null;
    psSel = null;
    psItems = [];
    psVisible = [];
    psActiveIdx = -1;
    psSheet = false;
    psTypeBuf = "";
    if (refocus && sel && document.body.contains(sel)) {
      try { sel.focus({ preventScroll: true }); } catch (e) { try { sel.focus(); } catch (e2) { /* noop */ } }
    }
  }

  function psPositionMenu() {
    if (!psMenu || !psSel || psSheet) return;
    const rect = psSel.getBoundingClientRect();
    const vw = document.documentElement.clientWidth || window.innerWidth;
    const vh = window.innerHeight || document.documentElement.clientHeight;
    const width = Math.min(Math.max(Math.round(rect.width), 244), 400, vw - 16);
    psMenu.style.width = width + "px";
    psMenu.style.maxHeight = (vh - 16) + "px";
    const natural = psMenu.offsetHeight;
    const gap = 6;
    const below = vh - rect.bottom - gap - 8;
    const above = rect.top - gap - 8;
    const openUp = below < Math.min(natural, 250) && above > below;
    const avail = Math.max(140, Math.min(vh - 16, openUp ? above : below));
    psMenu.style.maxHeight = avail + "px";
    const finalH = Math.min(psMenu.offsetHeight, avail);
    let left = Math.min(Math.max(8, rect.left), vw - width - 8);
    let top = openUp ? rect.top - gap - finalH : rect.bottom + gap;
    top = Math.max(8, Math.min(top, vh - finalH - 8));
    psMenu.style.left = Math.round(left) + "px";
    psMenu.style.top = Math.round(top) + "px";
  }

  function openPrettySelect(sel) {
    if (psSel === sel && psMenu) return;
    if (psSel) closePrettySelect(false);
    psSel = sel;
    psOpenedAt = Date.now();
    psSheet = !!(window.matchMedia && window.matchMedia("(max-width: 640px)").matches);
    const listId = "psList" + (++psUid);
    const items = [];
    Array.from(sel.options || []).forEach((opt, idx) => {
      if (opt.hidden) return;
      const parent = opt.parentElement;
      if (parent && parent.tagName === "OPTGROUP" && parent.hidden) return;
      const full = String(opt.textContent || "").replace(/\s+/g, " ").trim() || String(opt.value || "");
      const parts = full.split(/\s+—\s+/);
      items.push({
        idx,
        opt,
        el: null,
        full,
        title: parts[0],
        sub: parts.slice(1).join(" — "),
        group: (parent && parent.tagName === "OPTGROUP" && parent.label) ? parent.label : "",
      });
    });
    psItems = items;
    psVisible = [];
    psActiveIdx = -1;

    const menu = document.createElement("div");
    menu.className = "ps-menu open" + (psSheet ? " ps-sheet" : "");
    menu.setAttribute("role", "dialog");
    menu.setAttribute("aria-label", "Pilih opsi");
    if (!psSheet) menu.tabIndex = -1;
    const grab = document.createElement("div");
    grab.className = "ps-grab";
    menu.appendChild(grab);
    if (psSheet) {
      const head = document.createElement("div");
      head.className = "ps-sheet-head";
      const title = document.createElement("span");
      title.className = "ps-sheet-title";
      title.textContent = "Pilih opsi";
      const closeBtn = document.createElement("button");
      closeBtn.type = "button";
      closeBtn.className = "ps-sheet-close";
      closeBtn.setAttribute("aria-label", "Tutup pilihan");
      closeBtn.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"><path d="M6 6l12 12M18 6L6 18"/></svg>';
      closeBtn.addEventListener("click", (evt) => { evt.preventDefault(); evt.stopPropagation(); closePrettySelect(true); });
      head.appendChild(title);
      head.appendChild(closeBtn);
      menu.appendChild(head);
    }
    let search = null;
    if (items.length > 7) {
      const searchWrap = document.createElement("div");
      searchWrap.className = "ps-search";
      searchWrap.innerHTML = '<svg class="icon"><use href="#i-search"/></svg>';
      search = document.createElement("input");
      search.type = "search";
      search.placeholder = "Cari opsi…";
      search.autocomplete = "off";
      search.spellcheck = false;
      search.setAttribute("aria-label", "Cari opsi");
      search.setAttribute("role", "combobox");
      search.setAttribute("aria-expanded", "true");
      search.setAttribute("aria-controls", listId);
      search.addEventListener("input", () => { psRenderList(search.value); });
      searchWrap.appendChild(search);
      menu.appendChild(searchWrap);
    }
    const list = document.createElement("div");
    list.className = "ps-list";
    list.id = listId;
    list.setAttribute("role", "listbox");
    list.setAttribute("aria-label", "Pilihan opsi");
    list.tabIndex = search ? -1 : 0;
    if (search) search.setAttribute("aria-controls", listId);
    menu.appendChild(list);
    if (!psSheet) {
      const foot = document.createElement("div");
      foot.className = "ps-foot";
      const hint = document.createElement("span");
      hint.innerHTML = '<kbd>↑</kbd> <kbd>↓</kbd> navigasi <span class="ps-dot">·</span> <kbd>Enter</kbd> pilih';
      const count = document.createElement("span");
      count.style.marginLeft = "auto";
      count.style.flex = "none";
      count.textContent = items.length + " opsi";
      foot.appendChild(hint);
      foot.appendChild(count);
      menu.appendChild(foot);
    }

    psMenu = menu;
    psList = list;
    psSearch = search;

    if (psSheet) {
      psBackdrop = document.createElement("div");
      psBackdrop.className = "ps-backdrop open";
      psBackdrop.addEventListener("click", (evt) => { evt.preventDefault(); evt.stopPropagation(); closePrettySelect(true); });
      document.body.appendChild(psBackdrop);
      if (psPrevOverflow === null) {
        psPrevOverflow = document.body.style.overflow;
        document.body.style.overflow = "hidden";
      }
    }
    document.body.appendChild(menu);

    if (psSheet) {
      menu.style.left = "";
      menu.style.top = "";
      menu.style.width = "";
    } else {
      psPositionMenu();
    }

    psRenderList("");

    menu.addEventListener("click", (evt) => {
      const btn = evt.target.closest ? evt.target.closest(".ps-item") : null;
      if (!btn || !menu.contains(btn)) return;
      evt.preventDefault();
      evt.stopPropagation();
      if (btn.disabled) return;
      psChoose(Number(btn.dataset.psIdx));
    });
    menu.addEventListener("mousedown", (evt) => {
      // keep the menu open while interacting inside it
      if (evt.target && evt.target.tagName !== "INPUT") evt.stopPropagation();
    });

    sel.classList.add("ps-open");
    sel.setAttribute("aria-haspopup", "listbox");
    sel.setAttribute("aria-expanded", "true");
    try {
      psObserver = new MutationObserver(() => {
        if (psSel === sel) closePrettySelect(true);
      });
      psObserver.observe(sel, { childList: true, subtree: true, characterData: true });
    } catch (e) { psObserver = null; }
    try { sel.focus({ preventScroll: true }); } catch (e) { /* noop */ }
    if (search) {
      try { search.focus({ preventScroll: true }); } catch (e) { /* noop */ }
    } else {
      if (psActiveIdx >= 0 && psVisible[psActiveIdx]) {
        psList.setAttribute("aria-activedescendant", psVisible[psActiveIdx].el.id);
      }
      try { psList.focus({ preventScroll: true }); } catch (e) { /* noop */ }
    }
  }

  function psHandleKey(evt) {
    if (!psSel || !psMenu) return;
    const inMenu = psMenu.contains(evt.target);
    const onTrigger = evt.target === psSel;
    if (evt.key === "Escape") {
      evt.preventDefault();
      evt.stopPropagation();
      closePrettySelect(true);
      return;
    }
    if (evt.key === "Tab") {
      evt.stopPropagation();
      closePrettySelect(true);
      return;
    }
    if (!inMenu && !onTrigger) return;
    const inSearch = !!(psSearch && evt.target === psSearch);
    if (evt.key === "ArrowDown") {
      evt.preventDefault(); evt.stopPropagation(); psMoveActive(1); return;
    }
    if (evt.key === "ArrowUp") {
      evt.preventDefault(); evt.stopPropagation(); psMoveActive(-1); return;
    }
    if (evt.key === "Home" && !inSearch) {
      evt.preventDefault(); evt.stopPropagation(); psMoveEdge(false); return;
    }
    if (evt.key === "End" && !inSearch) {
      evt.preventDefault(); evt.stopPropagation(); psMoveEdge(true); return;
    }
    if (evt.key === "Enter") {
      evt.preventDefault(); evt.stopPropagation();
      if (psActiveIdx >= 0 && psVisible[psActiveIdx] && !psVisible[psActiveIdx].el.disabled) {
        psChoose(psVisible[psActiveIdx].idx);
      }
      return;
    }
    if (evt.key === " " || evt.key === "Spacebar") {
      if (inSearch) return;
      evt.preventDefault(); evt.stopPropagation();
      if (psActiveIdx >= 0 && psVisible[psActiveIdx] && !psVisible[psActiveIdx].el.disabled) {
        psChoose(psVisible[psActiveIdx].idx);
      }
      return;
    }
    if (!inSearch && evt.key.length === 1 && !evt.ctrlKey && !evt.metaKey && !evt.altKey) {
      const now = Date.now();
      psTypeBuf = (now - psTypeAt > 650 ? "" : psTypeBuf) + evt.key.toLowerCase();
      psTypeAt = now;
      const buf = psTypeBuf;
      const total = psVisible.length;
      if (total) {
        const startAt = psActiveIdx < 0 ? 0 : (psActiveIdx + (buf.length > 1 ? 0 : 1)) % total;
        for (let step = 0; step < total; step++) {
          const idx = (startAt + step) % total;
          const it = psVisible[idx];
          if (it.el.disabled) continue;
          if ((it.title || "").toLowerCase().indexOf(buf) === 0) {
            psSetActive(idx, true);
            break;
          }
        }
      }
      evt.preventDefault();
      evt.stopPropagation();
    }
  }

  function initPrettySelects() {
    document.querySelectorAll("select").forEach((sel) => {
      if (!psEligible(sel)) return;
      sel.setAttribute("aria-haspopup", "listbox");
      if (!sel.hasAttribute("aria-expanded")) sel.setAttribute("aria-expanded", "false");
    });

    document.addEventListener("mousedown", (evt) => {
      if (evt.button !== 0) return;
      const target = evt.target;
      if (psSel) {
        if (psMenu && target && psMenu.contains(target)) return;
        const sel = target && target.closest ? target.closest("select") : null;
        if (sel === psSel) {
          evt.preventDefault();
          if (Date.now() - psOpenedAt > 300) closePrettySelect(true);
          return;
        }
        if (sel && psEligible(sel) && !sel.disabled) {
          evt.preventDefault();
          openPrettySelect(sel);
          return;
        }
        closePrettySelect(false);
        return;
      }
      const sel = target && target.closest ? target.closest("select") : null;
      if (!sel || !psEligible(sel) || sel.disabled) return;
      evt.preventDefault();
      openPrettySelect(sel);
    }, true);

    document.addEventListener("click", (evt) => {
      const target = evt.target;
      const sel = target && target.closest ? target.closest("select") : null;
      if (!sel || !psEligible(sel) || sel.disabled) return;
      if (Date.now() - psClosedAt < 280) { evt.preventDefault(); return; }
      if (psSel === sel) {
        evt.preventDefault();
        if (Date.now() - psOpenedAt > 300) closePrettySelect(true);
        return;
      }
      evt.preventDefault();
      openPrettySelect(sel);
    }, true);

    document.addEventListener("keydown", (evt) => {
      if (psSel) { psHandleKey(evt); return; }
      const target = evt.target;
      const sel = target && target.closest ? target.closest("select") : null;
      if (!sel || !psEligible(sel) || sel.disabled) return;
      if (evt.key === "ArrowDown" || evt.key === "ArrowUp" || evt.key === "Enter" || evt.key === " " || evt.key === "Spacebar") {
        evt.preventDefault();
        evt.stopPropagation();
        openPrettySelect(sel);
      }
    }, true);

    window.addEventListener("scroll", (evt) => {
      if (!psSel) return;
      if (psMenu && evt.target && evt.target.nodeType === 1 && psMenu.contains(evt.target)) return;
      closePrettySelect(false);
    }, true);
    window.addEventListener("resize", () => {
      if (psSel) closePrettySelect(false);
    });
  }

  function bindEvents() {
    // pickers first (builds catalog options for pgen)
    initPicker("link");
    initPgenPicker();

    const mobileNavBtn = $("mobileSidebarBtn");
    if (mobileNavBtn) mobileNavBtn.addEventListener("click", toggleMobileNav);
    const sidebarScrim = $("sidebarScrim");
    if (sidebarScrim) sidebarScrim.addEventListener("click", () => setMobileNavOpen(false));
    document.querySelectorAll(".nav-subitem[data-gentab]").forEach((btn) => {
      btn.addEventListener("click", () => setMobileNavOpen(false));
    });
    document.querySelectorAll(".side-tool").forEach((el) => {
      el.addEventListener("click", () => setMobileNavOpen(false));
    });
    const closeMobileNavOnResize = () => {
      if (window.innerWidth > MOBILE_NAV_BREAKPOINT) setMobileNavOpen(false);
    };
    if (window.matchMedia) {
      const mobileNavMq = window.matchMedia("(max-width: " + MOBILE_NAV_BREAKPOINT + "px)");
      if (mobileNavMq.addEventListener) mobileNavMq.addEventListener("change", closeMobileNavOnResize);
      else if (mobileNavMq.addListener) mobileNavMq.addListener(closeMobileNavOnResize);
    }
    window.addEventListener("resize", closeMobileNavOnResize);
    window.addEventListener("orientationchange", closeMobileNavOnResize);

    document.querySelectorAll(".nav-item").forEach((btn) => {
      btn.addEventListener("click", () => {
        if (btn.id === "navGenerate" || btn.dataset.view === "generate") state.genTab = "prsocial";
        setView(btn.dataset.view);
      });
    });
    const navGenToggle = $("navGenerateToggle");
    if (navGenToggle) {
      navGenToggle.addEventListener("click", (evt) => {
        evt.stopPropagation();
        setGenMenuCollapsed(!state.genMenuCollapsed);
      });
    }
    setGenMenuCollapsed(false);

    // Alat cepat sidebar bisa di-hide/show; ruang scroll Workspace ikut meluas.
    const sideToolsToggle = $("sideToolsToggle");
    const sideToolsPanel = $("sideToolsPanel");
    const sideBottom = document.querySelector(".side-bottom");
    if (sideToolsToggle && sideToolsPanel && sideBottom) {
      const setSideToolsCollapsed = (collapsed, persist) => {
        sideBottom.classList.toggle("tools-collapsed", collapsed);
        sideToolsToggle.setAttribute("aria-expanded", collapsed ? "false" : "true");
        sideToolsToggle.title = collapsed ? "Tampilkan alat cepat" : "Sembunyikan alat cepat";
        if (persist) {
          try { localStorage.setItem("prs.sideToolsCollapsed", collapsed ? "1" : "0"); } catch (e) { /* noop */ }
        }
      };
      let saved = null;
      try { saved = localStorage.getItem("prs.sideToolsCollapsed"); } catch (e) { /* noop */ }
      const startCollapsed = saved == null ? window.innerHeight < 860 : saved === "1";
      setSideToolsCollapsed(startCollapsed, false);
      sideToolsToggle.addEventListener("click", () => {
        setSideToolsCollapsed(!sideBottom.classList.contains("tools-collapsed"), true);
      });
    }

    document.addEventListener("click", (evt) => {
      const accBtn = evt.target.closest(".help-accordion");
      if (accBtn) { toggleHelpAccordion(accBtn); return; }
      const copyBtn = evt.target.closest(".help-copy");
      if (copyBtn) { copyHelpCommand(copyBtn); return; }
      const scrollBtn = evt.target.closest("[data-scroll]");
      if (scrollBtn) {
        const target = $(scrollBtn.dataset.scroll);
        if (target) target.scrollIntoView({ behavior: isLiteOn() ? "auto" : "smooth", block: "start" });
        return;
      }
      const refreshBtn = evt.target.closest(".js-refresh-session");
      if (refreshBtn) { openCookieRefreshModal(refreshBtn.dataset.username || ""); return; }
      const importBtn = evt.target.closest(".js-import-session");
      if (importBtn) { openCookieImportModal(importBtn.dataset.username || ""); return; }
      const sessRefresh = evt.target.closest("[data-session-refresh]");
      if (sessRefresh) {
        closeModal("modalSessionAlert");
        openCookieRefreshModal(sessRefresh.dataset.sessionRefresh || "");
        return;
      }
      const sessImport = evt.target.closest("[data-session-import]");
      if (sessImport) {
        closeModal("modalSessionAlert");
        openCookieImportModal(sessImport.dataset.sessionImport || "");
        return;
      }
      const diagFix = evt.target.closest("[data-diag-fix]");
      if (diagFix) { runDiagnoseFix(diagFix); return; }
      const diagGoto = evt.target.closest("[data-diag-goto]");
      if (diagGoto) { closeModal("modalDiagnose"); setView(diagGoto.dataset.diagGoto); return; }
      const gotoBtn = evt.target.closest("[data-goto]");
      if (gotoBtn) { setView(gotoBtn.dataset.goto); return; }
      const closeBtn = evt.target.closest("[data-close]");
      if (closeBtn) { closeModal(closeBtn.dataset.close); return; }
      const genTabBtn = evt.target.closest("[data-gentab]");
      if (genTabBtn) { goGenTab(genTabBtn.dataset.gentab); return; }
      const netBtn = evt.target.closest(".net-card[data-platform]");
      if (netBtn) { openLinkModal(netBtn.dataset.platform); return; }
      ["link", "pgen"].forEach((key) => {
        const cfg = PICKERS[key];
        const root = $(cfg.root);
        if (root && root.classList.contains("open") && !root.contains(evt.target)) closePicker(key);
      });
    });

    $("openLinkBtn").addEventListener("click", () => openLinkModal());
    $("openCookieImportBtn").addEventListener("click", () => openCookieImportModal());
    $("openCookieRefreshBtn").addEventListener("click", () => openCookieRefreshModal());
    $("cookieRefreshForm").addEventListener("submit", submitCookieRefresh);
    $("cookieRefreshCancelBtn").addEventListener("click", cancelCookieRefresh);
    $("cookieImportFile").addEventListener("change", readCookieImportFile);
    $("cookieImportForm").addEventListener("submit", submitCookieImport);
    const psRefreshBtn = $("prsocialSessionRefreshBtn");
    if (psRefreshBtn) psRefreshBtn.addEventListener("click", () => openPrsocialSessionModal("login"));
    const psImportBtn = $("prsocialSessionImportBtn");
    if (psImportBtn) psImportBtn.addEventListener("click", () => openPrsocialSessionModal("import"));
    const psLoginStart = $("prsocialLoginStartBtn");
    if (psLoginStart) psLoginStart.addEventListener("click", startPrsocialLogin);
    const psLoginCancel = $("prsocialLoginCancelBtn");
    if (psLoginCancel) psLoginCancel.addEventListener("click", cancelPrsocialLogin);
    const psImportForm = $("prsocialImportForm");
    if (psImportForm) psImportForm.addEventListener("submit", submitPrsocialImport);
    const psImportFile = $("prsocialImportFile");
    if (psImportFile) psImportFile.addEventListener("change", readPrsocialImportFile);
    const feedFilters = $("feedFilters");
    if (feedFilters) {
      feedFilters.addEventListener("click", (evt) => {
        const chip = evt.target.closest(".feed-chip");
        if (!chip) return;
        state.feedFilter = chip.dataset.level || "ALL";
        if (state.data) renderFeed(state.data);
        else syncFeedToolbar();
      });
    }
    const feedSearch = $("feedSearch");
    if (feedSearch) {
      feedSearch.addEventListener("input", () => {
        state.feedQuery = feedSearch.value || "";
        if (state.data) renderFeed(state.data);
      });
    }
    const feedFollowBtn = $("feedFollowBtn");
    if (feedFollowBtn) feedFollowBtn.addEventListener("click", () => setFeedFollow(!state.feedFollow));
    const feedFloatBtn = $("feedFloatBtn");
    if (feedFloatBtn) feedFloatBtn.addEventListener("click", openFeedFloat);
    const feedCopyBtn = $("feedCopyBtn");
    if (feedCopyBtn) {
      feedCopyBtn.addEventListener("click", () => {
        if (!state.feedVisibleRaw.length) { toast("Tidak ada log untuk disalin", "info"); return; }
        copyText(state.feedVisibleRaw.join("\n"), feedCopyBtn, "Log");
      });
    }
    const feedList = $("feedList");
    if (feedList) {
      feedList.addEventListener("scroll", () => {
        if (!state.feedFollow) return;
        const atBottom = (feedList.scrollHeight - feedList.scrollTop - feedList.clientHeight) < 24;
        if (!atBottom) setFeedFollow(false);
      });
      feedList.addEventListener("click", (evt) => {
        if (evt.target.closest("a")) return;
        const line = evt.target.closest(".feed-line");
        if (!line) return;
        const idx = Array.prototype.indexOf.call(feedList.querySelectorAll(".feed-line"), line);
        const raw = state.feedVisibleRaw[idx];
        if (raw) copyText(raw, null, "Baris log");
      });
      feedList.addEventListener("keydown", (evt) => {
        if (evt.key !== "Enter" && evt.key !== " ") return;
        if (evt.target.closest("a")) return;
        const line = evt.target.closest(".feed-line");
        if (!line) return;
        evt.preventDefault();
        line.click();
      });
    }
    syncFeedToolbar();
    $("accountsRefreshBtn").addEventListener("click", () => loadAccounts(true));
    const webSocRefresh = $("webSocialsRefreshBtn");
    if (webSocRefresh) webSocRefresh.addEventListener("click", () => loadWebSocials(true));
    const accountsSearch = $("accountsSearch");
    accountsSearch.addEventListener("input", () => { if (state.data) { renderAccounts(state.data); renderLinkResult(); } });
    $("accountsStatusFilter").addEventListener("change", () => { if (state.data) renderAccounts(state.data); });
    $("accountsTableBody").addEventListener("click", (evt) => {
      const copyBtn = evt.target.closest(".js-copy-acc");
      if (copyBtn) {
        copyText(copyBtn.dataset.username || "", copyBtn, "Username");
        return;
      }
      const workerBtn = evt.target.closest(".js-acc-worker");
      if (workerBtn) {
        setAccountWorker(workerBtn);
        return;
      }
      const singleBtn = evt.target.closest(".js-acc-single");
      if (singleBtn) {
        setAccountSingle(singleBtn);
        return;
      }
      const btn = evt.target.closest(".js-unlink");
      if (btn) openUnlink(btn.dataset.platform, btn.dataset.username);
    });
    const dashSingleChips = $("dashSingleChips");
    if (dashSingleChips) {
      dashSingleChips.addEventListener("click", (evt) => {
        const chip = evt.target.closest(".js-dash-single");
        if (chip) setAccountSingle(chip);
      });
    }
    const helpSearch = $("helpSearch");
    if (helpSearch) {
      helpSearch.addEventListener("input", () => {
        state.helpQuery = helpSearch.value || "";
        applyHelpFilter();
      });
      helpSearch.addEventListener("keydown", (evt) => {
        if (evt.key === "Escape" && helpSearch.value) {
          evt.preventDefault();
          evt.stopPropagation();
          helpSearch.value = "";
          state.helpQuery = "";
          applyHelpFilter();
        }
      });
    }
    const helpClear = $("helpSearchClear");
    if (helpClear) {
      helpClear.addEventListener("click", (evt) => {
        evt.preventDefault();
        state.helpQuery = "";
        if (helpSearch) { helpSearch.value = ""; try { helpSearch.focus(); } catch (e) { /* noop */ } }
        applyHelpFilter();
      });
    }
    const helpTopics = $("helpTopics");
    if (helpTopics) {
      helpTopics.addEventListener("click", (evt) => {
        const chip = evt.target.closest(".help-topic");
        if (!chip) return;
        state.helpTopic = chip.dataset.topic || "all";
        helpTopics.querySelectorAll(".help-topic").forEach((btn) => {
          const on = btn === chip;
          btn.classList.toggle("active", on);
          btn.setAttribute("aria-pressed", on ? "true" : "false");
        });
        applyHelpFilter();
      });
    }
    const helpReset = $("helpResetFilter");
    if (helpReset) {
      helpReset.addEventListener("click", () => {
        state.helpQuery = "";
        state.helpTopic = "all";
        const input = $("helpSearch");
        if (input) input.value = "";
        if (helpTopics) {
          helpTopics.querySelectorAll(".help-topic").forEach((btn) => {
            const on = (btn.dataset.topic || "all") === "all";
            btn.classList.toggle("active", on);
            btn.setAttribute("aria-pressed", on ? "true" : "false");
          });
        }
        applyHelpFilter();
      });
    }

    ["topPauseBtn", "dashPauseBtn", "sidePauseBtn", "hubPauseBtn"].forEach((id) => {
      const btn = $(id);
      if (btn) btn.addEventListener("click", togglePause);
    });
    $("strategySelect").addEventListener("change", (evt) => setStrategy(evt.target.value));
    $("modesBody").addEventListener("click", (evt) => {
      const btn = evt.target.closest(".js-mode-toggle");
      if (!btn) return;
      btn.disabled = true;
      setModeEnabled(btn.dataset.mode, btn.dataset.enabled !== "1");
    });
    const hubModes = $("hubModes");
    if (hubModes) {
      hubModes.addEventListener("click", async (evt) => {
        const btn = evt.target.closest(".js-hub-mode");
        if (!btn || btn.disabled) return;
        btn.disabled = true;
        await setModeEnabled(btn.dataset.mode, btn.dataset.enabled !== "1");
        if (state.data) renderActive();
      });
    }

    ["refreshServicesBtn", "servicesRefreshBtn", "servicesEmptyRefresh", "sideRefreshServices"].forEach((id) => {
      const btn = $(id);
      if (btn) btn.addEventListener("click", refreshServices);
    });
    ["topRefreshPlatformsBtn", "svcNetRefresh", "sideSyncPlatforms"].forEach((id) => {
      const btn = $(id);
      if (btn) btn.addEventListener("click", refreshPlatforms);
    });

    $("servicesSearch").addEventListener("input", () => { if (state.data) renderServices(state.data); });
    $("tasksSearch").addEventListener("input", () => {
      state.tasksLimit = TASK_PAGE_SIZE;
      if (state.data) renderTasks(state.data);
    });
    $("tasksStatusFilter").addEventListener("change", () => {
      state.tasksLimit = TASK_PAGE_SIZE;
      if (state.data) renderTasks(state.data);
    });
    const taskQuickFilters = $("taskQuickFilters");
    if (taskQuickFilters) {
      taskQuickFilters.addEventListener("click", (evt) => {
        const chip = evt.target.closest(".task-chip");
        if (!chip) return;
        const sel = $("tasksStatusFilter");
        if (sel) sel.value = chip.dataset.status || "";
        state.tasksLimit = TASK_PAGE_SIZE;
        if (state.data) renderTasks(state.data);
      });
    }
    const tasksLoadMoreBtn = $("tasksLoadMoreBtn");
    if (tasksLoadMoreBtn) {
      tasksLoadMoreBtn.addEventListener("click", () => {
        state.tasksLimit += TASK_PAGE_SIZE;
        if (state.data) renderTasks(state.data);
      });
    }
    $("tasksTableBody").addEventListener("click", (evt) => {
      const btn = evt.target.closest(".js-copy-order");
      if (!btn) return;
      const id = btn.dataset.copy || "";
      if (!id) { toast("Order ID tidak tersedia", "error"); return; }
      copyText(id, btn, "Order ID #" + id);
    });
    $("tasksRefreshBtn").addEventListener("click", async () => {
      const loadToken = beginPageLoading("Memuat ulang tugas…");
      try {
        await pollState();
        if (state.data) renderTasks(state.data);
      } finally {
        await endPageLoading(loadToken, 550);
      }
    });
    $("servicesPlatformFilter").addEventListener("change", () => { if (state.data) renderServices(state.data); });
    $("servicesTableBody").addEventListener("click", (evt) => {
      const btn = evt.target.closest(".js-link-service");
      if (btn) openLinkModal(btn.dataset.platform);
    });

    $("linkForm").addEventListener("submit", submitLink);
    $("unlinkConfirmBtn").addEventListener("click", submitUnlink);
    const goalEditBtn = $("goalEditBtn");
    if (goalEditBtn) goalEditBtn.addEventListener("click", openGoalModal);
    const goalForm = $("goalForm");
    if (goalForm) goalForm.addEventListener("submit", submitGoal);
    $("quitBtn").addEventListener("click", () => openModal("modalShutdown"));
    $("shutdownConfirmBtn").addEventListener("click", shutdownApp);

    $("genMode").addEventListener("change", () => {
      const prev = normalizeEmailMode(state.currentEmailMode);
      const next = normalizeEmailMode($("genMode").value);
      const current = $("genEmailSource").value;
      state.emailDrafts[prev] = current;
      if ((prev === "alias" && next === "real") || (prev === "real" && next === "alias")) {
        state.emailDrafts[next] = current;
      }
      updateEmailField();
    });
    ["genEmailSource", "genCount", "genTag"].forEach((id) => {
      const el = $(id);
      if (!el) return;
      el.addEventListener("input", () => {
        if (id === "genTag") {
          state.emailTag = sanitizeEmailTag(el.value);
          if (!el.value) state.emailTag = "prs";
        }
        updateGenEmailExtra();
      });
    });
    $("genVerify").addEventListener("change", updateImapVisibility);
    $("generateForm").addEventListener("submit", submitGenerate);
    $("genHistoryRefresh").addEventListener("click", async () => {
      const loadToken = beginPageLoading("Memuat ulang akun hasil generate…");
      try {
        await loadGenerateHistory();
      } finally {
        await endPageLoading(loadToken, 550);
      }
    });
    $("genRecordsBody").addEventListener("click", (evt) => {
      const btn = evt.target.closest(".js-use-token");
      if (btn) activateToken(btn.dataset.username, btn);
    });

    $("pgenMode").addEventListener("change", () => {
      const prev = normalizeEmailMode(state.pgenEmailMode);
      const next = normalizeEmailMode($("pgenMode").value);
      const current = $("pgenEmailSource").value;
      state.pgenEmailDrafts[prev] = current;
      if ((prev === "alias" && next === "real") || (prev === "real" && next === "alias")) {
        state.pgenEmailDrafts[next] = current;
      }
      updatePgenEmailField();
      renderPgenMeta();
    });
    ["pgenEmailSource", "pgenCount", "pgenTag"].forEach((id) => {
      const el = $(id);
      if (!el) return;
      el.addEventListener("input", () => {
        if (id === "pgenTag") {
          state.pgenEmailTag = sanitizeEmailTag(el.value);
          if (!el.value) state.pgenEmailTag = "prs";
        }
        updatePgenEmailExtra();
      });
    });
    if ($("pgenExecMode")) $("pgenExecMode").addEventListener("change", updatePgenModeUi);
    if ($("pgenVerify")) $("pgenVerify").addEventListener("change", updatePgenImapVisibility);
    if ($("pgenStopBtn")) $("pgenStopBtn").addEventListener("click", stopPlatformGen);
    if ($("pgenSignupPendingBtn")) {
      $("pgenSignupPendingBtn").addEventListener("click", () => signupPlatformGen("", ""));
    }
    $("platformGenForm").addEventListener("submit", submitPlatformGen);
    $("pgenHistoryRefresh").addEventListener("click", async () => {
      const loadToken = beginPageLoading("Memuat ulang kredensial platform…");
      try {
        await loadPlatformGenHistory();
      } finally {
        await endPageLoading(loadToken, 550);
      }
    });
    $("pgenQuickChips").addEventListener("click", (evt) => {
      const btn = evt.target.closest(".quick-chip[data-platform]");
      if (!btn) return;
      setPickerValue("pgen", btn.dataset.platform);
      closePicker("pgen");
    });
    $("pgenRecordsBody").addEventListener("click", (evt) => {
      const autoBtn = evt.target.closest(".js-pgen-signup");
      if (autoBtn) {
        signupPlatformGen(autoBtn.dataset.platform, autoBtn.dataset.username);
        return;
      }
      const revealBtn = evt.target.closest(".js-pgen-reveal");
      if (revealBtn) {
        const rec = findPgenRecord(revealBtn.dataset.platform, revealBtn.dataset.username);
        if (!rec) return;
        const key = normalizePlatform(rec.platform) + "::" + String(rec.username || "");
        state.pgen.revealed[key] = !state.pgen.revealed[key];
        renderPgenRecords();
        return;
      }
      const copyBtn = evt.target.closest(".js-copy");
      if (copyBtn) {
        const rec = findPgenRecord(copyBtn.dataset.platform, copyBtn.dataset.username);
        if (!rec) return;
        const kind = copyBtn.dataset.copy;
        let value = "";
        let label = "";
        if (kind === "username") { value = rec.username || ""; label = "Username"; }
        else if (kind === "email") { value = rec.email || ""; label = "Email"; }
        else if (kind === "password") { value = rec.password || ""; label = "Password"; }
        else if (kind === "profile") { value = rec.profile_url || ""; label = "URL profil"; }
        copyText(value, copyBtn, label);
        return;
      }
      const delBtn = evt.target.closest(".js-pgen-delete");
      if (delBtn) {
        const platform = normalizePlatform(delBtn.dataset.platform);
        const username = delBtn.dataset.username || "";
        openConfirm({
          title: "Hapus kredensial?",
          message: "Hapus bundel kredensial @" + username + " untuk " + platformInfo(platform).name +
            "? Tindakan ini tidak bisa dibatalkan.",
          confirmLabel: "Hapus",
          onConfirm: () => deletePlatformGen({ platform: platform, username: username },
            "Kredensial @" + username + " dihapus"),
        });
      }
    });
    $("pgenClearBtn").addEventListener("click", () => {
      const total = state.pgen.loaded ? state.pgen.total : ((state.data && state.data.platformgen && state.data.platformgen.total) || 0);
      if (!total) { toast("Belum ada kredensial untuk dihapus", "info"); return; }
      openConfirm({
        title: "Hapus semua kredensial?",
        message: "Semua " + total + " bundel kredensial platform akan dihapus dari file lokal. Tindakan ini tidak bisa dibatalkan.",
        confirmLabel: "Hapus semua",
        onConfirm: () => deletePlatformGen({ all: true }, "Semua kredensial platform dihapus"),
      });
    });

    if ($("earningsNoteToggle") && $("earningsSourceNote")) {
      const note = $("earningsSourceNote");
      const noteToggle = $("earningsNoteToggle");
      const noteToggleLabel = $("earningsNoteToggleLabel");
      const setNoteCollapsed = (collapsed, persist) => {
        note.classList.toggle("is-collapsed", collapsed);
        noteToggle.setAttribute("aria-expanded", collapsed ? "false" : "true");
        const label = collapsed ? "Tampilkan" : "Sembunyikan";
        const title = collapsed
          ? "Tampilkan catatan sumber penghasilan"
          : "Sembunyikan catatan sumber penghasilan";
        if (noteToggleLabel) noteToggleLabel.textContent = label;
        noteToggle.title = title;
        noteToggle.setAttribute("aria-label", title);
        if (persist) {
          try { localStorage.setItem("prs.earningsNoteCollapsed", collapsed ? "1" : "0"); } catch (e) { /* noop */ }
        }
      };
      let noteCollapsed = false;
      try { noteCollapsed = localStorage.getItem("prs.earningsNoteCollapsed") === "1"; } catch (e) { /* noop */ }
      setNoteCollapsed(noteCollapsed, false);
      noteToggle.addEventListener("click", () => {
        setNoteCollapsed(!note.classList.contains("is-collapsed"), true);
      });
    }
    if ($("earningsSimBtn")) {
      $("earningsSimBtn").addEventListener("click", openEarningsSimModal);
    }
    if ($("earningsSimEnabled")) {
      $("earningsSimEnabled").addEventListener("change", (evt) => {
        state.earningsSim.enabled = !!evt.target.checked;
        state.earningsSim.updatedAt = state.earningsSim.enabled ? Date.now() / 1000 : 0;
        syncEarningsSimForm(true);
        renderActive();
        toast(state.earningsSim.enabled
          ? "Pengaturan data diterapkan"
          : "Pengaturan data dimatikan", "info");
      });
    }
    SIM_FIELDS.forEach(([key, id, kind]) => {
      const input = $(id);
      if (!input) return;
      input.addEventListener("input", () => {
        if (!earningsSimActive()) return;
        state.earningsSim.values[key] = simCleanValue(kind, input.value);
        state.earningsSim.updatedAt = Date.now() / 1000;
        updateEarningsSimPreview();
        renderActive();
      });
    });
    if ($("earningsSimReset")) {
      $("earningsSimReset").addEventListener("click", () => {
        state.earningsSim.enabled = false;
        state.earningsSim.updatedAt = 0;
        state.earningsSim.values = defaultEarningsSimValues();
        syncEarningsSimForm(true);
        renderActive();
        toast("Pengaturan direset", "info");
      });
    }
    ["officialRefreshBtn", "hubScrapeRefreshBtn"].forEach((id) => {
      const btn = $(id);
      if (btn) btn.addEventListener("click", refreshOfficialScrape);
    });
    ["officialAutoToggle", "hubScrapeToggle"].forEach((id) => {
      const btn = $(id);
      if (btn) btn.addEventListener("click", toggleOfficialAuto);
    });
    ["hubToolsAutoBtn", "toolsAutoToggle"].forEach((id) => {
      const btn = $(id);
      if (btn) btn.addEventListener("click", toggleToolsAuto);
    });
    if ($("topDiagnoseBtn")) {
      $("topDiagnoseBtn").addEventListener("click", openDiagnoseModal);
    }
    if ($("sessionAlertOpenAccounts")) {
      $("sessionAlertOpenAccounts").addEventListener("click", () => {
        closeModal("modalSessionAlert");
        setView("accounts");
      });
    }
    if ($("sessionAlertOpenDiag")) {
      $("sessionAlertOpenDiag").addEventListener("click", () => {
        closeModal("modalSessionAlert");
        openDiagnoseModal();
      });
    }
    if ($("diagRefreshBtn")) {
      $("diagRefreshBtn").addEventListener("click", () => loadDiagnose(true));
    }
    if ($("diagCopyBtn")) {
      $("diagCopyBtn").addEventListener("click", copyDiagnoseReport);
    }
    if ($("liteToggle")) {
      $("liteToggle").addEventListener("click", () => setLite(!isLiteOn()));
    }
    const toolsRefreshBtn = $("toolsRefreshBtn");
    if (toolsRefreshBtn) toolsRefreshBtn.addEventListener("click", () => loadToolsSnapshot(true));
    const toolsTabsEl = document.querySelector("#view-tools .tools-tabs");
    if (toolsTabsEl) {
      toolsTabsEl.addEventListener("click", (evt) => {
        const tab = evt.target.closest(".tools-tab[data-tools-tab]");
        if (tab) setToolsTab(tab.dataset.toolsTab, true);
      });
      toolsTabsEl.addEventListener("keydown", (evt) => {
        if (["ArrowLeft", "ArrowRight", "Home", "End"].indexOf(evt.key) === -1) return;
        const tabs = Array.from(toolsTabsEl.querySelectorAll(".tools-tab[data-tools-tab]"));
        const idx = tabs.indexOf(document.activeElement);
        if (idx === -1) return;
        evt.preventDefault();
        let nextIdx = idx;
        if (evt.key === "ArrowRight") nextIdx = (idx + 1) % tabs.length;
        else if (evt.key === "ArrowLeft") nextIdx = (idx - 1 + tabs.length) % tabs.length;
        else if (evt.key === "Home") nextIdx = 0;
        else nextIdx = tabs.length - 1;
        tabs[nextIdx].focus();
        setToolsTab(tabs[nextIdx].dataset.toolsTab, true);
      });
    }
    let initialToolsTab = "surf";
    try { initialToolsTab = window.localStorage.getItem(TOOLS_TAB_KEY) || "surf"; } catch (e) { /* noop */ }
    setToolsTab(initialToolsTab, false);
    const toolsWorkerAccounts = $("toolsWorkerAccounts");
    if (toolsWorkerAccounts) {
      toolsWorkerAccounts.addEventListener("click", (evt) => {
        const btn = evt.target.closest("[data-tools-act]");
        if (!btn || btn.disabled || btn.hasAttribute("disabled")) return;
        confirmToolsAccountAction(
          Number(btn.dataset.toolsId) || 0,
          String(btn.dataset.toolsAct || ""),
          String(btn.dataset.toolsLabel || "")
        );
      });
    }
    bindWalletEvents();
    const extRefresh = $("extRefreshBtn");
    if (extRefresh) extRefresh.addEventListener("click", () => loadExternalSnapshot(true));
    const extEmptyRefresh = $("extEmptyRefresh");
    if (extEmptyRefresh) extEmptyRefresh.addEventListener("click", () => loadExternalSnapshot(true));
    const extSearch = $("extSearch");
    if (extSearch) {
      extSearch.addEventListener("input", () => {
        if (state.data && state.view === "external") renderExternal(state.data);
      });
    }
    const extActionFilter = $("extActionFilter");
    if (extActionFilter) {
      extActionFilter.addEventListener("change", () => {
        if (state.data && state.view === "external") renderExternal(state.data);
      });
    }
    const extPlatformTabs = $("extPlatformTabs");
    if (extPlatformTabs) {
      extPlatformTabs.addEventListener("click", (evt) => {
        const tab = evt.target.closest(".ext2-tab[data-platform]");
        if (!tab) return;
        state.external.activePlatform = String(tab.dataset.platform || "");
        if (state.data && state.view === "external") renderExternal(state.data);
      });
    }
    const extPlatformTabsToggleBtn = $("extPlatformTabsToggleBtn");
    if (extPlatformTabsToggleBtn) {
      extPlatformTabsToggleBtn.addEventListener("click", () => {
        state.external.catalogExpanded = !state.external.catalogExpanded;
        try {
          localStorage.setItem("prs.extCatalogExpanded", state.external.catalogExpanded ? "1" : "0");
        } catch (e) { /* noop */ }
        if (state.data && state.view === "external") renderExternal(state.data);
      });
    }
    const extPreviewBtn = $("extPreviewBtn");
    if (extPreviewBtn) extPreviewBtn.addEventListener("click", () => loadExternalPreview());
    const extRunBtn = $("extRunBtn");
    if (extRunBtn) extRunBtn.addEventListener("click", () => startExternalRun());
    const extStopBtn = $("extStopBtn");
    if (extStopBtn) extStopBtn.addEventListener("click", () => stopExternalRun());
    const extAutoStartBtn = $("extAutoStartBtn");
    if (extAutoStartBtn) extAutoStartBtn.addEventListener("click", () => startExternalAuto());
    const extAutoStopBtn = $("extAutoStopBtn");
    if (extAutoStopBtn) extAutoStopBtn.addEventListener("click", () => stopExternalAuto());
    [["extOpenActivityBtn", "extActivityRunSec"],
     ["extOpenRunActivityBtn", "extActivityRunSec"],
     ["extOpenAutoActivityBtn", "extActivityAutoSec"]].forEach((pair) => {
      const btn = $(pair[0]);
      if (!btn) return;
      btn.addEventListener("click", () => {
        openModal("modalExtActivity");
        const sec = $(pair[1]);
        if (sec && sec.scrollIntoView) {
          try {
            sec.scrollIntoView({ block: "nearest", behavior: isLiteOn() ? "auto" : "smooth" });
          } catch (e) { /* noop */ }
        }
      });
    });
    const extLiveToggleBtn = $("extLiveToggleBtn");
    if (extLiveToggleBtn) extLiveToggleBtn.addEventListener("click", () => toggleExternalLive());

    const hubExtLiveBtn = $("hubExtLiveBtn");
    if (hubExtLiveBtn) hubExtLiveBtn.addEventListener("click", () => toggleExternalLive());
    const hubExtAutoStartBtn = $("hubExtAutoStartBtn");
    if (hubExtAutoStartBtn) hubExtAutoStartBtn.addEventListener("click", () => startExternalAuto(hubFilters()));
    const hubExtAutoStopBtn = $("hubExtAutoStopBtn");
    if (hubExtAutoStopBtn) hubExtAutoStopBtn.addEventListener("click", () => stopExternalAuto());
    const hubExtPlatform = $("hubExtPlatform");
    if (hubExtPlatform) {
      hubExtPlatform.addEventListener("change", () => {
        state.dashHub.platform = hubExtPlatform.value || "all";
      });
    }
    const hubExtAction = $("hubExtAction");
    if (hubExtAction) {
      hubExtAction.addEventListener("change", () => {
        state.dashHub.action = hubExtAction.value || "all";
      });
    }
    const hubExtLimit = $("hubExtLimit");
    if (hubExtLimit) {
      hubExtLimit.addEventListener("input", () => {
        state.dashHub.limit = hubExtLimit.value;
      });
    }
    const extSessionCancelBtn = $("extSessionCancelBtn");
    if (extSessionCancelBtn) extSessionCancelBtn.addEventListener("click", () => cancelExternalSession());
    const extSessionsToggleBtn = $("extSessionsToggleBtn");
    if (extSessionsToggleBtn) {
      extSessionsToggleBtn.addEventListener("click", () => {
        state.external.sessionsExpanded = !state.external.sessionsExpanded;
        try {
          localStorage.setItem("prs.extSessionsExpanded", state.external.sessionsExpanded ? "1" : "0");
        } catch (e) { /* noop */ }
        if (state.data) renderActive();
      });
    }
    const extSessionsGrid = $("extSessionsGrid");
    if (extSessionsGrid) {
      extSessionsGrid.addEventListener("click", (evt) => {
        const connectBtn = evt.target.closest(".js-ext-connect");
        if (connectBtn && !connectBtn.disabled && !connectBtn.hasAttribute("disabled")
            && extPlatformSupported(connectBtn.dataset.platform)) {
          connectExternalSession(connectBtn.dataset.platform);
          return;
        }
        const importBtn = evt.target.closest(".js-ext-import");
        if (importBtn && !importBtn.disabled && !importBtn.hasAttribute("disabled")
            && extPlatformSupported(importBtn.dataset.platform)) {
          openExternalSessionImport(importBtn.dataset.platform);
          return;
        }
        const clearBtn = evt.target.closest(".js-ext-clear");
        if (clearBtn && !clearBtn.disabled) {
          clearExternalSession(clearBtn.dataset.platform);
        }
      });
    }
    const extImportForm = $("extImportForm");
    if (extImportForm) extImportForm.addEventListener("submit", submitExternalSessionImport);
    const extImportFile = $("extImportFile");
    if (extImportFile) extImportFile.addEventListener("change", readExtImportFile);
    const extImportPlatform = $("extImportPlatform");
    if (extImportPlatform) extImportPlatform.addEventListener("change", updateExtImportHint);
    syncLiteToggle();
    document.addEventListener("keydown", (evt) => {
      if (evt.key === "Escape") {
        if (document.body.classList.contains("nav-open")) { setMobileNavOpen(false); return; }
        if (document.querySelector(".picker.open")) { closeAllPickers(); return; }
        if (anyModalOpen()) { closeTopModal(); return; }
        return;
      }
      const tag = (evt.target && evt.target.tagName) || "";
      if (anyModalOpen()) return;
      if (["INPUT", "TEXTAREA", "SELECT"].includes(tag) || (evt.target && evt.target.isContentEditable)) return;
      if (evt.key === "/" && !evt.ctrlKey && !evt.metaKey && !evt.altKey && state.view === "help") {
        const hs = $("helpSearch");
        if (hs) { evt.preventDefault(); hs.focus(); hs.select(); }
        return;
      }
      const map = { "1": "dashboard", "2": "accounts", "3": "tasks", "4": "services", "5": "external", "6": "generate", "7": "help", "8": "tools", "9": "wallet" };
      if (map[evt.key] && !evt.ctrlKey && !evt.metaKey && !evt.altKey) {
        setView(map[evt.key]);
      }
    });
  }

  initPrettySelects();
  bindEvents();
  initFeedFloatDrag();
  syncTopbarHeight();
  window.addEventListener("resize", syncTopbarHeight);
  if (window.ResizeObserver) {
    const tb = document.querySelector(".topbar");
    if (tb) {
      try { new ResizeObserver(syncTopbarHeight).observe(tb); } catch (e) { /* noop */ }
    }
  }
  pollState();
})();
