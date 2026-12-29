"""Per-platform DOM adapters for the experimental Worker Web executor.

Each adapter opens a PR.Social target URL in a logged-in platform browser
session, clicks the real control (Follow / Star / Fork / Like), and only
returns success when the page DOM confirms the new state.  Language support
covers English + Indonesian labels.
"""

import re
import time
import urllib.parse

from .external_sessions import allowed_host, _safe_error as _safe_msg

_CLICK_MARKED_JS = r"""
() => {
  const el = document.querySelector('[data-prs-ext-mark="1"]');
  if (!el) return false;
  try { el.scrollIntoView({block: 'center', inline: 'center'}); } catch (e) {}
  try { el.click(); return true; } catch (e) { return false; }
}
"""

_TW_STATE_JS = r"""
() => {
  const clear = () => document.querySelectorAll('[data-prs-ext-mark]').forEach((el) => el.removeAttribute('data-prs-ext-mark'));
  clear();
  const norm = (v) => String(v || '').replace(/\s+/g, ' ').trim().toLowerCase();
  const visible = (el) => {
    if (!el || !el.getBoundingClientRect) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    const s = getComputedStyle(el);
    return s && s.display !== 'none' && s.visibility !== 'hidden';
  };
  const scope = document.querySelector('[data-testid="primaryColumn"]')
    || document.querySelector('main') || document.body;
  const buttons = Array.from(scope.querySelectorAll('button, [role="button"]')).filter(visible);
  const seg = String(location.pathname || '').split('/').filter(Boolean)[0] || '';
  const handle = norm(seg.replace(/^@/, ''));
  if (!handle) return {state: 'none'};
  const at = '@' + handle;
  const isTarget = (b) => {
    const aria = norm(b.getAttribute('aria-label'));
    const txt = norm(b.innerText);
    const tid = norm(b.getAttribute('data-testid'));
    if (aria.includes(at) || txt.includes(at)) return true;
    return tid === 'follow' || tid === 'unfollow'
      || tid.endsWith('-follow') || tid.endsWith('-unfollow');
  };
  const labelsOf = (b) => [
    norm(b.innerText), norm(b.getAttribute('aria-label')), norm(b.getAttribute('title')),
  ];
  const isDone = (labels) => labels.some((l) =>
    l === 'following' || l === 'mengikuti' || l === 'berhenti mengikuti'
    || l === 'unfollow' || l === 'batal mengikuti'
    || l.startsWith('following ') || l.startsWith('mengikuti ')
    || l.startsWith('berhenti mengikuti ') || l.startsWith('unfollow '));
  const isTodo = (labels) => labels.some((l) =>
    l === 'follow' || l === 'ikuti' || l === 'follow user'
    || l.startsWith('ikuti @') || l.startsWith('follow @')
    || l.startsWith('follow ') || l.startsWith('ikuti '));
  const hydrated = (b) => {
    // X renders the profile button server-side; a click before React hydrates
    // the button is silently ignored.  Only mark a hydrated control.
    try {
      return Object.keys(b).some((k) => k.indexOf('__reactProps$') === 0
        || k.indexOf('__reactFiber$') === 0
        || k.indexOf('__reactEvents$') === 0
        || k.indexOf('__reactListeners$') === 0);
    } catch (e) {
      return false;
    }
  };
  const targets = buttons.filter(isTarget);
  for (const b of targets) {
    if (isDone(labelsOf(b))) return {state: 'done'};
  }
  let pending = false;
  for (const b of targets) {
    if (isTodo(labelsOf(b))) {
      if (!hydrated(b)) { pending = true; continue; }
      b.setAttribute('data-prs-ext-mark', '1');
      return {state: 'todo'};
    }
  }
  return {state: pending ? 'loading' : 'none'};
}
"""

_TW_TWEET_READY_JS = r"""
() => {
  const visible = (el) => {
    if (!el || !el.getBoundingClientRect) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    const s = getComputedStyle(el);
    return s && s.display !== 'none' && s.visibility !== 'hidden';
  };
  const m = String(location.pathname || '').match(/\/status\/(\d+)/);
  const sid = m ? m[1] : '';
  const articles = Array.from(document.querySelectorAll('article')).filter(visible);
  if (!sid) return {ready: articles.length > 0, status: ''};
  const rx = new RegExp('/status/' + sid + '(?:$|[/?#])');
  const ready = articles.some((a) => Array.from(a.querySelectorAll('a[href*="/status/"]')).some((x) => {
    const href = String(x.getAttribute('href') || '');
    if (href.indexOf('/analytics') >= 0 || href.indexOf('/quotes') >= 0) return false;
    return rx.test(href);
  }));
  return {ready: ready, status: sid};
}
"""

_TW_TWEET_STATE_JS = r"""
(action) => {
  document.querySelectorAll('[data-prs-ext-mark]').forEach((el) => el.removeAttribute('data-prs-ext-mark'));
  document.querySelectorAll('[data-prs-ext-proof="like"]').forEach((el) => el.removeAttribute('data-prs-ext-proof'));
  const norm = (v) => String(v || '').replace(/\s+/g, ' ').trim().toLowerCase();
  const visible = (el) => {
    if (!el || !el.getBoundingClientRect) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    const s = getComputedStyle(el);
    return s && s.display !== 'none' && s.visibility !== 'hidden';
  };
  const hydrated = (b) => {
    try {
      return Object.keys(b).some((k) => k.indexOf('__reactProps$') === 0
        || k.indexOf('__reactFiber$') === 0
        || k.indexOf('__reactEvents$') === 0
        || k.indexOf('__reactListeners$') === 0);
    } catch (e) {
      return false;
    }
  };
  const m = String(location.pathname || '').match(/\/status\/(\d+)/);
  const sid = m ? m[1] : '';
  const articles = Array.from(document.querySelectorAll('article')).filter(visible);
  let focal = null;
  if (sid) {
    const rx = new RegExp('/status/' + sid + '(?:$|[/?#])');
    focal = articles.find((a) => Array.from(a.querySelectorAll('a[href*="/status/"]')).some((x) => {
      const href = String(x.getAttribute('href') || '');
      if (href.indexOf('/analytics') >= 0 || href.indexOf('/quotes') >= 0) return false;
      return rx.test(href);
    })) || null;
  }
  if (!focal) focal = articles[0] || null;
  if (!focal) return {state: 'none'};
  const buttons = Array.from(focal.querySelectorAll('button, [role="button"]')).filter(visible);
  const labelsOf = (b) => [
    norm(b.innerText), norm(b.getAttribute('aria-label')), norm(b.getAttribute('title')),
  ].filter(Boolean);
  const useHref = (b) => {
    const u = b.querySelector('svg use');
    return u ? String(u.getAttribute('href') || u.getAttribute('xlink:href') || '').toLowerCase() : '';
  };
  const isLikeBtn = (b) => {
    if (useHref(b).indexOf('icon-heart') >= 0) return true;
    return labelsOf(b).some((l) => /(menyukai|disukai|batal menyukai|suka|like|liked|unlike)/.test(l));
  };
  const isDone = (b) => {
    const pressed = b.getAttribute('aria-pressed');
    if (pressed === 'true') return true;
    if (pressed === 'false') return false;
    return labelsOf(b).some((l) => l.indexOf('disukai') >= 0
      || l.indexOf('liked') >= 0 || l.indexOf('unlike') >= 0
      || l.indexOf('batal menyukai') >= 0 || l.indexOf('batalkan suka') >= 0
      || l.indexOf('tidak menyukai') >= 0);
  };
  const isTodo = (b) => {
    const pressed = b.getAttribute('aria-pressed');
    if (pressed === 'false') return true;
    if (pressed === 'true') return false;
    return labelsOf(b).some((l) => l.indexOf('menyukai') >= 0
      || l.indexOf('suka') >= 0 || l.indexOf('like') >= 0);
  };
  const likes = buttons.filter(isLikeBtn);
  for (const b of likes) {
    if (isDone(b)) {
      b.setAttribute('data-prs-ext-proof', 'like');
      return {state: 'done'};
    }
  }
  let pending = false;
  for (const b of likes) {
    if (isTodo(b)) {
      if (!hydrated(b)) { pending = true; continue; }
      b.setAttribute('data-prs-ext-mark', '1');
      return {state: 'todo'};
    }
  }
  return {state: pending ? 'loading' : 'none'};
}
"""

_TW_COMPOSE_STATE_JS = r"""
() => {
  document.querySelectorAll('[data-prs-ext-compose]').forEach((el) => el.removeAttribute('data-prs-ext-compose'));
  document.querySelectorAll('[data-prs-ext-submit]').forEach((el) => el.removeAttribute('data-prs-ext-submit'));
  const norm = (v) => String(v || '').replace(/\s+/g, ' ').trim().toLowerCase();
  const visible = (el) => {
    if (!el || !el.getBoundingClientRect) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    const s = getComputedStyle(el);
    return s && s.display !== 'none' && s.visibility !== 'hidden';
  };
  const hydrated = (el) => {
    try {
      return Object.keys(el).some((k) => k.indexOf('__reactProps$') === 0
        || k.indexOf('__reactFiber$') === 0
        || k.indexOf('__reactEvents$') === 0
        || k.indexOf('__reactListeners$') === 0);
    } catch (e) {
      return false;
    }
  };
  const dlg = Array.from(document.querySelectorAll('[role="dialog"]')).find(visible);
  if (!dlg) return {state: 'none'};
  const tas = Array.from(dlg.querySelectorAll('textarea, [contenteditable="true"]')).filter(visible);
  let target = null;
  for (const ta of tas) {
    const label = norm(ta.getAttribute('aria-label') || ta.getAttribute('placeholder')
      || ta.getAttribute('data-placeholder') || '');
    if (ta.tagName === 'TEXTAREA' || !label || label.indexOf('balas') >= 0
        || label.indexOf('reply') >= 0 || label.indexOf('post') >= 0
        || label.indexOf('tweet') >= 0) { target = ta; break; }
  }
  if (!target) return {state: tas.length ? 'loading' : 'none'};
  if (!hydrated(target)) return {state: 'loading'};
  target.setAttribute('data-prs-ext-compose', '1');
  return {state: 'ready', tag: target.tagName};
}
"""

_TW_COMPOSE_VALUE_JS = r"""
() => {
  const visible = (el) => {
    if (!el || !el.getBoundingClientRect) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    const s = getComputedStyle(el);
    return s && s.display !== 'none' && s.visibility !== 'hidden';
  };
  const dlg = Array.from(document.querySelectorAll('[role="dialog"]')).find(visible);
  if (!dlg) return null;
  const ta = dlg.querySelector('[data-prs-ext-compose="1"]')
    || Array.from(dlg.querySelectorAll('textarea, [contenteditable="true"]')).filter(visible)[0];
  if (!ta) return null;
  return ta.value !== undefined ? ta.value : ta.innerText;
}
"""

_TW_COMPOSE_SUBMIT_JS = r"""
(comment) => {
  document.querySelectorAll('[data-prs-ext-submit]').forEach((el) => el.removeAttribute('data-prs-ext-submit'));
  const norm = (v) => String(v || '').replace(/\s+/g, ' ').trim().toLowerCase();
  const visible = (el) => {
    if (!el || !el.getBoundingClientRect) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    const s = getComputedStyle(el);
    return s && s.display !== 'none' && s.visibility !== 'hidden';
  };
  const hydrated = (el) => {
    try {
      return Object.keys(el).some((k) => k.indexOf('__reactProps$') === 0
        || k.indexOf('__reactFiber$') === 0
        || k.indexOf('__reactEvents$') === 0
        || k.indexOf('__reactListeners$') === 0);
    } catch (e) {
      return false;
    }
  };
  const dlg = Array.from(document.querySelectorAll('[role="dialog"]')).find(visible);
  if (!dlg) return {state: 'none'};
  const ta = dlg.querySelector('[data-prs-ext-compose="1"]')
    || Array.from(dlg.querySelectorAll('textarea, [contenteditable="true"]')).filter(visible)[0];
  const value = ta ? (ta.value !== undefined ? ta.value : ta.innerText) : '';
  if (comment !== null && comment !== undefined && String(value) !== String(comment)) {
    return {state: 'text_mismatch'};
  }
  const buttons = Array.from(dlg.querySelectorAll('button, [role="button"]')).filter(visible);
  const isSubmit = (b) => {
    const tid = norm(b.getAttribute('data-testid'));
    if (tid.indexOf('tweetbutton') >= 0) return true;
    const labels = [norm(b.innerText), norm(b.getAttribute('aria-label')), norm(b.getAttribute('title'))];
    return labels.some((l) => l === 'balas' || l === 'reply' || l === 'post'
      || l === 'posting' || l === 'tweet' || l === 'kirim' || l === 'kirim balasan'
      || l.startsWith('balas ') || l.startsWith('reply '));
  };
  const cands = buttons.filter(isSubmit);
  if (!cands.length) return {state: 'loading'};
  let disabled = false;
  for (const b of cands) {
    if (b.disabled || b.getAttribute('aria-disabled') === 'true' || !hydrated(b)) {
      disabled = true;
      continue;
    }
    b.setAttribute('data-prs-ext-submit', '1');
    return {state: 'ready', label: norm(b.innerText) || norm(b.getAttribute('aria-label'))};
  }
  return {state: disabled ? 'disabled' : 'none'};
}
"""

_TW_COMPOSE_GONE_JS = r"""
() => {
  const visible = (el) => {
    if (!el || !el.getBoundingClientRect) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    const s = getComputedStyle(el);
    return s && s.display !== 'none' && s.visibility !== 'hidden';
  };
  const dlg = Array.from(document.querySelectorAll('[role="dialog"]')).find(visible);
  if (!dlg) return {gone: true, dialog: false, cleared: true};
  const ta = dlg.querySelector('textarea, [contenteditable="true"]');
  const value = ta ? (ta.value !== undefined ? ta.value : ta.innerText) : '';
  const cleared = !String(value || '').trim();
  return {gone: cleared, dialog: true, cleared: cleared};
}
"""

_TW_SORT_STATE_JS = r"""
() => {
  document.querySelectorAll('[data-prs-ext-sort]').forEach((el) => el.removeAttribute('data-prs-ext-sort'));
  const norm = (v) => String(v || '').replace(/\s+/g, ' ').trim().toLowerCase();
  const visible = (el) => {
    if (!el || !el.getBoundingClientRect) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    const s = getComputedStyle(el);
    return s && s.display !== 'none' && s.visibility !== 'hidden';
  };
  const hydrated = (el) => {
    try {
      return Object.keys(el).some((k) => k.indexOf('__reactProps$') === 0
        || k.indexOf('__reactFiber$') === 0
        || k.indexOf('__reactEvents$') === 0
        || k.indexOf('__reactListeners$') === 0);
    } catch (e) {
      return false;
    }
  };
  const buttons = Array.from(document.querySelectorAll('button, [role="button"]')).filter(visible);
  const sortBtn = buttons.find((b) => {
    const aria = norm(b.getAttribute('aria-label'));
    const txt = norm(b.innerText);
    return aria.indexOf('urutkan balasan') >= 0 || aria.indexOf('sort replies') >= 0
      || aria.indexOf('sort by') >= 0 || txt === 'relevan' || txt === 'terkini'
      || txt === 'latest' || txt === 'top' || txt === 'terbaru';
  });
  if (!sortBtn) return {state: 'none'};
  const label = norm(sortBtn.getAttribute('aria-label')) + ' ' + norm(sortBtn.innerText);
  if (label.indexOf('terkini') >= 0 || label.indexOf('terbaru') >= 0
      || label.indexOf('latest') >= 0 || label.indexOf('newest') >= 0
      || label.indexOf('most recent') >= 0) {
    return {state: 'already', label: label};
  }
  if (!hydrated(sortBtn)) return {state: 'loading', label: label};
  sortBtn.setAttribute('data-prs-ext-sort', '1');
  return {state: 'ready', label: label};
}
"""

_TW_SORT_OPTION_JS = r"""
() => {
  document.querySelectorAll('[data-prs-ext-sortopt]').forEach((el) => el.removeAttribute('data-prs-ext-sortopt'));
  const norm = (v) => String(v || '').replace(/\s+/g, ' ').trim().toLowerCase();
  const visible = (el) => {
    if (!el || !el.getBoundingClientRect) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    const s = getComputedStyle(el);
    return s && s.display !== 'none' && s.visibility !== 'hidden';
  };
  const opts = Array.from(document.querySelectorAll('[role="menuitemradio"], [role="menuitem"]')).filter(visible);
  for (const el of opts) {
    const label = norm(el.innerText) + ' ' + norm(el.getAttribute('aria-label'));
    if ((label.indexOf('terkini') >= 0 || label.indexOf('terbaru') >= 0
        || label.indexOf('latest') >= 0 || label.indexOf('newest') >= 0
        || label.indexOf('most recent') >= 0)
        && label.indexOf('relevan') < 0 && label.indexOf('relevant') < 0
        && label.indexOf('paling disukai') < 0 && label.indexOf('most liked') < 0) {
      el.setAttribute('data-prs-ext-sortopt', '1');
      return {state: 'ready', label: label};
    }
  }
  return {state: opts.length ? 'nomatch' : 'loading'};
}
"""

_TW_FIND_REPLY_JS = r"""
(comment) => {
  document.querySelectorAll('[data-prs-ext-proof="reply"]').forEach((el) => el.removeAttribute('data-prs-ext-proof'));
  const norm = (v) => String(v || '').replace(/\s+/g, ' ').trim();
  const visible = (el) => {
    if (!el || !el.getBoundingClientRect) return false;
    const r = el.getBoundingClientRect();
    return r.width >= 2 && r.height >= 2;
  };
  const target = norm(comment);
  if (!target) return {found: false};
  const shortTarget = target.length > 120 ? target.slice(0, 120) : target;
  const m = String(location.pathname || '').match(/\/status\/(\d+)/);
  const sid = m ? m[1] : '';
  const articles = Array.from(document.querySelectorAll('article')).filter(visible);
  const rx = sid ? new RegExp('/status/' + sid + '(?:$|[/?#])') : null;
  for (const a of articles) {
    if (rx) {
      const isFocal = Array.from(a.querySelectorAll('a[href*="/status/"]')).some((x) => {
        const href = String(x.getAttribute('href') || '');
        if (href.indexOf('/analytics') >= 0 || href.indexOf('/quotes') >= 0) return false;
        return rx.test(href);
      });
      if (isFocal) continue;
    }
    const txt = norm(a.innerText);
    if (txt.indexOf(target) >= 0 || (shortTarget !== target && txt.indexOf(shortTarget) >= 0)) {
      a.setAttribute('data-prs-ext-proof', 'reply');
      return {found: true};
    }
  }
  return {found: false};
}
"""

_TW_PROOF_LIKE_JS = r"""
() => {
  const el = document.querySelector('[data-prs-ext-proof="like"]');
  if (!el) return false;
  try { el.scrollIntoView({block: 'center', inline: 'center'}); } catch (e) {}
  return true;
}
"""

_TW_PROOF_REPLY_JS = r"""
() => {
  const el = document.querySelector('[data-prs-ext-proof="reply"]');
  if (el) {
    try { el.scrollIntoView({block: 'center', inline: 'center'}); } catch (e) {}
    return true;
  }
  const a = document.querySelector('article');
  if (a) { try { a.scrollIntoView({block: 'start'}); } catch (e) {} return true; }
  return false;
}
"""

_TW_REASON_JS = r"""
() => {
  const url = String(location.href || '').toLowerCase();
  const path = String(location.pathname || '').toLowerCase();
  if (url.includes('/i/flow/login') || url.includes('/i/flow/signup')
      || url.includes('/account/access') || path.includes('/login')) return 'login_required';
  const txt = ((document.body && document.body.innerText) || '').slice(0, 8000).toLowerCase();
  if (txt.includes("this account doesn't exist") || txt.includes('this account doesn\u2019t exist')
      || txt.includes('akun ini tidak ada') || txt.includes('account suspended')
      || txt.includes('akun ditangguhkan') || txt.includes('account has been suspended')) return 'target_unavailable';
  if (txt.includes('this post was deleted') || txt.includes('this tweet was deleted')
      || txt.includes('postingan ini dihapus') || txt.includes("this page doesn\u2019t exist")
      || txt.includes("this page doesn't exist") || txt.includes('halaman ini tidak ada')
      || txt.includes('something went wrong. try reloading')
      || txt.includes('terjadi kesalahan. coba muat ulang')) return 'target_unavailable';
  if (txt.includes('something went wrong') && !document.querySelector('[data-testid="primaryColumn"]')
      && !document.querySelector('article')) return 'target_unavailable';
  if (txt.includes('sign in to x') && document.querySelector('input[autocomplete="username"]')) return 'login_required';
  return '';
}
"""

_GH_STATE_JS = r"""
(action) => {
  document.querySelectorAll('[data-prs-ext-mark]').forEach((el) => el.removeAttribute('data-prs-ext-mark'));
  const norm = (v) => String(v || '').replace(/\s+/g, ' ').trim().toLowerCase();
  const visible = (el) => {
    if (!el || !el.getBoundingClientRect) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    const s = getComputedStyle(el);
    return s && s.display !== 'none' && s.visibility !== 'hidden';
  };
  const labelsOf = (el) => {
    const out = [];
    const add = (v) => { const t = norm(v); if (t && !out.includes(t)) out.push(t); };
    add(el.innerText);
    add(el.getAttribute && el.getAttribute('aria-label'));
    add(el.getAttribute && el.getAttribute('title'));
    add(el.getAttribute && el.getAttribute('value'));
    return out;
  };
  const scope = document.querySelector('main') || document.body;
  const buttons = Array.from(scope.querySelectorAll(
    'button, input[type="submit"], [role="button"], a.btn, a[href*="/fork"]'
  )).filter(visible);

  if (action === 'fork') {
    // A confirmation dialog ("Create a new fork") may be open: prefer it.
    const dialogs = Array.from(document.querySelectorAll(
      '[role="dialog"], dialog[open], details[open], .Box--overlay, .Overlay'
    )).filter(visible);
    for (const box of dialogs.concat([scope, document])) {
      for (const b of box.querySelectorAll('button, input[type="submit"], [role="button"]')) {
        if (!visible(b)) continue;
        for (const l of labelsOf(b)) {
          if (l === 'create fork' || l === 'create a new fork'
              || l === 'buat fork' || l === 'buat fork baru') {
            b.setAttribute('data-prs-ext-mark', '1');
            return {state: 'todo'};
          }
        }
      }
      if (box === dialogs[0] && dialogs.length) break;
    }
    for (const b of buttons) {
      for (const l of labelsOf(b)) {
        if (l === 'fork' || l === 'fork this repository') {
          b.setAttribute('data-prs-ext-mark', '1');
          return {state: 'todo'};
        }
      }
    }
    return {state: 'none'};
  }

  if (action === 'follow') {
    for (const b of buttons) {
      const labels = labelsOf(b);
      if (labels.some((l) => l === 'unfollow' || l === 'following' || l === 'mengikuti'
          || l.startsWith('unfollow ') || l.startsWith('following ')
          || l.startsWith('mengikuti ') || l.startsWith('berhenti mengikuti'))) return {state: 'done'};
    }
    for (const b of buttons) {
      for (const l of labelsOf(b)) {
        if (l === 'follow' || l === 'ikuti' || l === 'follow user') {
          b.setAttribute('data-prs-ext-mark', '1');
          return {state: 'todo'};
        }
      }
    }
    return {state: 'none'};
  }

  if (action === 'star') {
    for (const b of buttons) {
      const labels = labelsOf(b);
      if (labels.some((l) => l === 'starred' || l === 'unstar' || l === 'bintang'
          || l.startsWith('unstar') || l.startsWith('starred'))) return {state: 'done'};
    }
    for (const b of buttons) {
      for (const l of labelsOf(b)) {
        if (l === 'star' || l === 'bintang' || l.startsWith('star this repository')
            || l.startsWith('star ') || l.startsWith('beri bintang')) {
          b.setAttribute('data-prs-ext-mark', '1');
          return {state: 'todo'};
        }
      }
    }
    return {state: 'none'};
  }
  return {state: 'none'};
}
"""

_GH_REASON_JS = r"""
() => {
  const path = String(location.pathname || '').toLowerCase();
  if (path === '/login' || path.startsWith('/login/') || path.startsWith('/session')
      || path.startsWith('/signup') || path.startsWith('/password_reset')) return 'login_required';
  if (document.querySelector('input[name="login"]') && document.querySelector('input[name="password"]')) {
    const txt = ((document.body && document.body.innerText) || '').toLowerCase();
    if (txt.includes('sign in to github') || txt.includes('masuk ke github')
        || txt.includes('sign in')) return 'login_required';
  }
  const txt = ((document.body && document.body.innerText) || '').slice(0, 4000).toLowerCase();
  if (txt.includes('this is not the web page you are looking for')
      || txt.includes('repository not found') || txt.includes('user not found')
      || txt.includes('halaman ini tidak ditemukan')) return 'target_unavailable';
  return '';
}
"""

_TT_STATE_JS = r"""
(action) => {
  document.querySelectorAll('[data-prs-ext-mark]').forEach((el) => el.removeAttribute('data-prs-ext-mark'));
  const norm = (v) => String(v || '').replace(/\s+/g, ' ').trim().toLowerCase();
  const visible = (el) => {
    if (!el || !el.getBoundingClientRect) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    const s = getComputedStyle(el);
    return s && s.display !== 'none' && s.visibility !== 'hidden';
  };
  if (action === 'follow') {
    const btn = document.querySelector('[data-e2e="follow-button"]');
    if (btn && visible(btn)) {
      const labels = [norm(btn.innerText), norm(btn.getAttribute('aria-label')),
                      norm(btn.getAttribute('title'))];
      const done = labels.some((l) => l === 'following' || l === 'friends' || l === 'mengikuti'
        || l === 'teman' || l.includes('following') || l.includes('friends')
        || l.startsWith('unfollow'));
      if (done) return {state: 'done'};
      const todo = labels.some((l) => l === 'follow' || l === 'ikuti' || l.startsWith('follow')
        || l.startsWith('ikuti'));
      if (todo) { btn.setAttribute('data-prs-ext-mark', '1'); return {state: 'todo'}; }
    }
    const buttons = Array.from(document.querySelectorAll('button, [role="button"]')).filter(visible);
    for (const b of buttons) {
      const l = norm(b.innerText || b.getAttribute('aria-label'));
      if (l === 'following' || l === 'friends' || l === 'mengikuti' || l === 'teman') return {state: 'done'};
    }
    for (const b of buttons) {
      const l = norm(b.innerText || b.getAttribute('aria-label'));
      if (l === 'follow' || l === 'ikuti') { b.setAttribute('data-prs-ext-mark', '1'); return {state: 'todo'}; }
    }
    return {state: 'none'};
  }
  if (action === 'like') {
    let btn = document.querySelector('[data-e2e="like-button"]');
    if (!btn) {
      const icon = document.querySelector('[data-e2e="browse-like-icon"]');
      if (icon) btn = icon.closest('button') || icon;
    }
    if (!btn) {
      const all = Array.from(document.querySelectorAll('button, [role="button"]')).filter(visible);
      for (const b of all) {
        const aria = norm(b.getAttribute('aria-label'));
        if (aria === 'like' || aria === 'unlike' || aria === 'suka' || aria === 'batal suka'
            || aria.startsWith('like ') || aria.startsWith('unlike ')) { btn = b; break; }
      }
    }
    if (!btn || !visible(btn)) return {state: 'none'};
    const cls = norm(btn.getAttribute('class'));
    const aria = norm(btn.getAttribute('aria-label'));
    const pressed = btn.getAttribute('aria-pressed') === 'true';
    const done = pressed || cls.includes('liked') || cls.includes('active')
      || aria === 'unlike' || aria === 'batal suka' || aria.startsWith('unlike');
    if (done) return {state: 'done'};
    const todo = btn.getAttribute('data-e2e') === 'like-button' || aria.startsWith('like')
      || aria.startsWith('suka') || aria === '';
    if (todo) { btn.setAttribute('data-prs-ext-mark', '1'); return {state: 'todo'}; }
    return {state: 'none'};
  }
  return {state: 'none'};
}
"""

_TT_REASON_JS = r"""
() => {
  const url = String(location.href || '').toLowerCase();
  const path = String(location.pathname || '').toLowerCase();
  if (path.startsWith('/login') || url.includes('/login')) return 'login_required';
  const txt = ((document.body && document.body.innerText) || '').slice(0, 6000).toLowerCase();
  if (txt.includes("couldn't find this account") || txt.includes('could not find this account')
      || txt.includes('tidak dapat menemukan akun ini') || txt.includes('akun ini tidak dapat ditemukan')) return 'target_unavailable';
  if (txt.includes('video currently unavailable') || txt.includes('video ini tidak tersedia')) return 'target_unavailable';
  if (txt.includes('verify to continue') || txt.includes('verifikasi untuk melanjutkan')
      || txt.includes('captcha')) return 'challenge_required';
  if ((txt.includes('log in to tiktok') || txt.includes('masuk ke tiktok'))
      && document.querySelector('[data-e2e="login-button"], [data-e2e="login-modal"]')) return 'login_required';
  return '';
}
"""


class PlatformAdapter:
    platform = ""
    actions = ()
    deferred_target_actions = ()

    def build_url(self, task):
        return ""

    def normalize_url(self, raw, task=None):
        text = str(raw or "").strip()
        if not text:
            return ""
        try:
            parsed = urllib.parse.urlsplit(text)
        except ValueError:
            return ""
        if parsed.scheme not in ("http", "https"):
            return ""
        if not allowed_host(self.platform, parsed.hostname or ""):
            return ""
        return text

    def page_reason(self, page):
        return ""

    def detect_state(self, page, action):
        return "none"

    def click_marked(self, page):
        # Modern X (base-ui) ignores untrusted DOM el.click(); use a trusted
        # Playwright pointer click first, with JS click as compatibility
        # fallback for test doubles/simple pages.
        try:
            locator = page.locator('[data-prs-ext-mark="1"]')
            if locator is not None:
                first = locator.first if hasattr(locator, "first") else locator
                try:
                    first.scroll_into_view_if_needed(timeout=1500)
                except Exception:  # noqa: BLE001
                    pass
                first.click(timeout=3500)
                return True
        except Exception:  # noqa: BLE001
            pass
        try:
            return bool(page.evaluate(_CLICK_MARKED_JS))
        except Exception:  # noqa: BLE001
            return False

    def confirm_persisted(self, page, task, action, timeout=25.0):
        """Extra check after a click before telling PR.Social api-check."""
        return True

    def prepare_proof(self, page, task):
        """Best-effort scroll so the verified state is visible in a screenshot."""
        return False

    def perform(self, page, task, target_url=None, timeout=25.0):
        action = str((task or {}).get("action") or "").strip().lower()
        raw = target_url if str(target_url or "").strip() else self.build_url(task)
        url = self.normalize_url(raw, task)
        if not url or action not in self.actions:
            return {"ok": False, "reason": "bad_target"}
        try:
            resp = page.goto(url, wait_until="domcontentloaded",
                             timeout=max(5000, int(float(timeout) * 1000)))
            status = int(getattr(resp, "status", 0) or 0) if resp is not None else 0
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "reason": "navigation_failed",
                    "detail": _safe_msg(exc, 130)}
        if status in (404, 410):
            return {"ok": False, "reason": "target_unavailable"}
        # X hydrates tweet/profile action controls late (often 10-20s), so do
        # not cap this at 22s; honor the configurable per-action timeout.
        deadline = time.monotonic() + max(5.0, min(float(timeout), 90.0))
        state = "none"
        while time.monotonic() < deadline:
            reason = self.page_reason(page)
            if reason:
                return {"ok": False, "reason": reason}
            state = self.detect_state(page, action)
            if state == "done":
                return {"ok": True, "already": True, "reason": "already_done"}
            if state == "todo":
                break
            try:
                page.wait_for_timeout(350)
            except Exception:  # noqa: BLE001
                break
        if state != "todo":
            return {"ok": False, "reason": "control_not_found"}
        clicked = False
        for _attempt in range(3):
            if self.click_marked(page):
                clicked = True
                break
            try:
                page.wait_for_timeout(250)
            except Exception:  # noqa: BLE001
                break
            state = self.detect_state(page, action)
            if state == "done":
                if not self.confirm_persisted(page, task, action, timeout=timeout):
                    return {"ok": False, "reason": "not_persisted", "clicked": True}
                return {"ok": True, "already": False, "reason": "verified"}
            if state != "todo":
                break
        if not clicked:
            return {"ok": False, "reason": "click_failed"}
        confirm_deadline = time.monotonic() + max(8.0, min(float(timeout), 25.0))
        last_click = time.monotonic()
        clicks = 1
        clicked_any = True
        while time.monotonic() < confirm_deadline:
            reason = self.page_reason(page)
            if reason:
                return {"ok": False, "reason": reason}
            state = self.detect_state(page, action)
            if state == "done":
                if not self.confirm_persisted(page, task, action, timeout=timeout):
                    return {"ok": False, "reason": "not_persisted", "clicked": True}
                return {"ok": True, "already": False, "reason": "verified"}
            if state == "todo" and clicks < 3 and (time.monotonic() - last_click) >= 1.8:
                # The page ignored a click (e.g. UI still hydrating): retry.
                if self.click_marked(page):
                    clicks += 1
                    last_click = time.monotonic()
            try:
                page.wait_for_timeout(300)
            except Exception:  # noqa: BLE001
                break
        return {"ok": False, "reason": "not_verified", "clicked": clicked_any}


def _tw_status_id(url):
    """Return the numeric status/tweet id from an allowed X/Twitter URL."""
    try:
        parts = urllib.parse.urlsplit(str(url or ""))
    except ValueError:
        return ""
    if not allowed_host("twitter", parts.hostname or ""):
        return ""
    segs = [s for s in (parts.path or "").split("/") if s]
    for idx, seg in enumerate(segs):
        if seg.lower() == "status" and idx + 1 < len(segs) and segs[idx + 1].isdigit():
            return segs[idx + 1]
    return ""


def _tw_comment_action(action):
    return str(action or "").lower() in ("comment", "comment_custom")


class TwitterAdapter(PlatformAdapter):
    platform = "twitter"
    actions = ("follow", "like", "comment", "comment_custom")
    deferred_target_actions = ("like", "comment", "comment_custom")

    def build_url(self, task):
        action = str((task or {}).get("action") or "").lower()
        target = str((task or {}).get("target") or "").strip().lstrip("@")
        if action != "follow":
            # Like/comment target URLs (tweet links) arrive in the PR.Social
            # start response, not in the catalog row.
            return ""
        if not re.match(r"^[A-Za-z0-9_]{1,15}$", target):
            return ""
        return "https://x.com/%s" % target

    def normalize_url(self, raw, task=None):
        url = super().normalize_url(raw, task)
        if not url:
            return ""
        parts = urllib.parse.urlsplit(url)
        path = parts.path or ""
        if path.startswith("/@"):
            path = "/" + path[2:]
            url = urllib.parse.urlunsplit((parts.scheme, parts.netloc, path,
                                           parts.query, parts.fragment))
        action = str((task or {}).get("action") or "").lower()
        if action == "like" or _tw_comment_action(action):
            if not _tw_status_id(url):
                return ""
        return url

    def page_reason(self, page):
        try:
            return str(page.evaluate(_TW_REASON_JS) or "")
        except Exception:  # noqa: BLE001
            return ""

    def detect_state(self, page, action):
        if action not in self.actions:
            return "none"
        try:
            if action == "follow":
                out = page.evaluate(_TW_STATE_JS) or {}
            elif action == "like":
                out = page.evaluate(_TW_TWEET_STATE_JS, "like") or {}
            else:
                return "none"
            return str(out.get("state") or "none")
        except Exception:  # noqa: BLE001
            return "none"

    def confirm_persisted(self, page, task, action, timeout=25.0):
        """Reload and make sure the follow/like really stuck.

        X updates its buttons optimistically; a failed/ignored request can
        revert shortly after. Only a state that survives a fresh page load is
        safe to hand to PR.Social's api-check.  Like buttons on tweet pages
        can hydrate late after the reload too, so allow the action timeout.
        """
        act = str(action or "").lower()
        if act not in ("follow", "like"):
            return True
        try:
            page.wait_for_timeout(900)
        except Exception:  # noqa: BLE001
            pass
        try:
            page.reload(wait_until="domcontentloaded", timeout=15000)
        except Exception:  # noqa: BLE001
            return self.detect_state(page, action) == "done"
        if act == "like":
            deadline = time.monotonic() + max(12.0, min(float(timeout), 60.0))
        else:
            deadline = time.monotonic() + max(8.0, min(float(timeout), 25.0))
        while time.monotonic() < deadline:
            if self.page_reason(page):
                return False
            if self.detect_state(page, action) == "done":
                return True
            try:
                page.wait_for_timeout(300)
            except Exception:  # noqa: BLE001
                break
        return False

    def prepare_proof(self, page, task):
        action = str((task or {}).get("action") or "").lower()
        try:
            if action == "like":
                page.evaluate(_TW_PROOF_LIKE_JS)
                return True
            if _tw_comment_action(action):
                page.evaluate(_TW_PROOF_REPLY_JS)
                return True
        except Exception:  # noqa: BLE001
            pass
        return False

    def _click_selector(self, page, selector):
        try:
            locator = page.locator(selector)
            if locator is not None:
                first = locator.first if hasattr(locator, "first") else locator
                try:
                    first.scroll_into_view_if_needed(timeout=1500)
                except Exception:  # noqa: BLE001
                    pass
                first.click(timeout=5000)
                return True
        except Exception:  # noqa: BLE001
            pass
        try:
            js = ("(sel) => { const el = document.querySelector(sel); if (!el) return false;"
                  " try { el.scrollIntoView({block: 'center', inline: 'center'}); } catch (e) {}"
                  " try { el.click(); return true; } catch (e) { return false; } }")
            return bool(page.evaluate(js, selector))
        except Exception:  # noqa: BLE001
            return False

    def perform(self, page, task, target_url=None, timeout=25.0):
        action = str((task or {}).get("action") or "").strip().lower()
        if _tw_comment_action(action):
            return self._perform_comment(page, task, target_url=target_url, timeout=timeout)
        return super().perform(page, task, target_url=target_url, timeout=timeout)

    def _wait_tweet_ready(self, page, timeout=12.0):
        deadline = time.monotonic() + max(3.0, min(float(timeout), 20.0))
        while time.monotonic() < deadline:
            reason = self.page_reason(page)
            if reason:
                return reason
            try:
                out = page.evaluate(_TW_TWEET_READY_JS) or {}
                if out.get("ready"):
                    return ""
            except Exception:  # noqa: BLE001
                pass
            try:
                page.wait_for_timeout(300)
            except Exception:  # noqa: BLE001
                break
        return "tweet_not_loaded"

    def _reply_visible(self, page, comment):
        try:
            out = page.evaluate(_TW_FIND_REPLY_JS, str(comment or "")) or {}
            return bool(out.get("found"))
        except Exception:  # noqa: BLE001
            return False

    def _select_latest_replies(self, page, timeout=8.0):
        deadline = time.monotonic() + max(3.0, min(float(timeout), 10.0))
        state = "none"
        while time.monotonic() < deadline:
            try:
                out = page.evaluate(_TW_SORT_STATE_JS) or {}
                state = str(out.get("state") or "none")
            except Exception:  # noqa: BLE001
                state = "none"
            if state in ("already", "ready"):
                break
            if state == "none":
                # The reply timeline may still be loading; keep trying briefly.
                pass
            try:
                page.wait_for_timeout(300)
            except Exception:  # noqa: BLE001
                break
        if state == "already":
            return True
        if state != "ready":
            return False
        if not self._click_selector(page, '[data-prs-ext-sort="1"]'):
            return False
        opt_deadline = time.monotonic() + 5.0
        opt_state = "loading"
        while time.monotonic() < opt_deadline:
            try:
                out = page.evaluate(_TW_SORT_OPTION_JS) or {}
                opt_state = str(out.get("state") or "loading")
            except Exception:  # noqa: BLE001
                opt_state = "loading"
            if opt_state in ("ready", "nomatch"):
                break
            try:
                page.wait_for_timeout(200)
            except Exception:  # noqa: BLE001
                break
        if opt_state != "ready":
            return False
        if not self._click_selector(page, '[data-prs-ext-sortopt="1"]'):
            return False
        try:
            page.wait_for_timeout(900)
        except Exception:  # noqa: BLE001
            pass
        return True

    def _verify_comment(self, page, url, comment, timeout):
        try:
            page.wait_for_timeout(800)
        except Exception:  # noqa: BLE001
            pass
        deadline = time.monotonic() + max(12.0, min(float(timeout), 75.0))
        while time.monotonic() < deadline:
            try:
                resp = page.goto(url, wait_until="domcontentloaded",
                                 timeout=int(max(5000, min(float(timeout), 30.0) * 1000)))
                if resp is not None and int(getattr(resp, "status", 0) or 0) in (404, 410):
                    return False
            except Exception:  # noqa: BLE001
                pass
            ready_deadline = time.monotonic() + min(10.0, max(3.0, deadline - time.monotonic()))
            while time.monotonic() < ready_deadline:
                reason = self.page_reason(page)
                if reason == "login_required":
                    return False
                if reason == "target_unavailable":
                    break
                try:
                    out = page.evaluate(_TW_TWEET_READY_JS) or {}
                    if out.get("ready"):
                        break
                except Exception:  # noqa: BLE001
                    pass
                try:
                    page.wait_for_timeout(300)
                except Exception:  # noqa: BLE001
                    break
            if self._reply_visible(page, comment):
                return True
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            self._select_latest_replies(page, timeout=min(8.0, max(3.0, remaining)))
            find_deadline = time.monotonic() + min(12.0, max(3.0, deadline - time.monotonic()))
            while time.monotonic() < find_deadline:
                if self.page_reason(page) == "login_required":
                    return False
                if self._reply_visible(page, comment):
                    return True
                try:
                    page.wait_for_timeout(350)
                except Exception:  # noqa: BLE001
                    break
            if time.monotonic() >= deadline:
                break
        return False

    def _perform_comment(self, page, task, target_url=None, timeout=25.0):
        comment = str((task or {}).get("comment") or (task or {}).get("assigned_comment") or "").strip()
        if not comment:
            return {"ok": False, "reason": "missing_comment"}
        raw = target_url if str(target_url or "").strip() else self.build_url(task)
        url = self.normalize_url(raw, task)
        status_id = _tw_status_id(url) if url else ""
        if not url or not status_id:
            return {"ok": False, "reason": "bad_target"}
        try:
            resp = page.goto(url, wait_until="domcontentloaded",
                             timeout=max(5000, int(float(timeout) * 1000)))
            status = int(getattr(resp, "status", 0) or 0) if resp is not None else 0
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "reason": "navigation_failed",
                    "detail": _safe_msg(exc, 130)}
        if status in (404, 410):
            return {"ok": False, "reason": "target_unavailable"}
        ready_reason = self._wait_tweet_ready(page, timeout=min(max(float(timeout), 5.0), 20.0))
        if ready_reason:
            return {"ok": False, "reason": ready_reason}
        # Already posted in a previous interrupted attempt: avoid double posting.
        if self._reply_visible(page, comment):
            return {"ok": True, "already": True, "reason": "already_done"}
        compose_url = "https://x.com/compose/post?in_reply_to=%s" % status_id
        try:
            resp = page.goto(compose_url, wait_until="domcontentloaded",
                             timeout=max(5000, int(float(timeout) * 1000)))
            status = int(getattr(resp, "status", 0) or 0) if resp is not None else 0
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "reason": "navigation_failed",
                    "detail": _safe_msg(exc, 130)}
        if status in (404, 410):
            return {"ok": False, "reason": "target_unavailable"}
        deadline = time.monotonic() + max(6.0, min(float(timeout), 75.0))
        state = "none"
        while time.monotonic() < deadline:
            reason = self.page_reason(page)
            if reason in ("login_required", "challenge_required"):
                return {"ok": False, "reason": reason}
            try:
                out = page.evaluate(_TW_COMPOSE_STATE_JS) or {}
                state = str(out.get("state") or "none")
            except Exception:  # noqa: BLE001
                state = "none"
            if state == "ready":
                break
            try:
                page.wait_for_timeout(250)
            except Exception:  # noqa: BLE001
                break
        if state != "ready":
            return {"ok": False, "reason": "compose_not_found"}
        # Verify the composer submit control starts disabled/empty before typing.
        before_state = ""
        try:
            out = page.evaluate(_TW_COMPOSE_SUBMIT_JS, None) or {}
            before_state = str(out.get("state") or "")
        except Exception:  # noqa: BLE001
            before_state = ""
        filled = False
        compose_sel = '[role="dialog"] textarea, [role="dialog"] [contenteditable="true"]'
        try:
            loc = page.locator(compose_sel)
            first = loc.first if hasattr(loc, "first") else loc
            first.click(timeout=5000)
            first.fill(comment, timeout=5000)
            filled = True
        except Exception:  # noqa: BLE001
            try:
                loc = page.locator(compose_sel)
                first = loc.first if hasattr(loc, "first") else loc
                first.click(timeout=5000)
                page.keyboard.press("Control+a")
                page.keyboard.press("Delete")
                page.keyboard.insert_text(comment)
                filled = True
            except Exception:  # noqa: BLE001
                filled = False
        if not filled:
            self._close_composer(page)
            return {"ok": False, "reason": "comment_not_typed"}
        try:
            value = page.evaluate(_TW_COMPOSE_VALUE_JS)
        except Exception:  # noqa: BLE001
            value = None
        if value != comment:
            self._close_composer(page)
            return {"ok": False, "reason": "comment_not_typed"}
        submit_state = ""
        submit_deadline = time.monotonic() + 8.0
        while time.monotonic() < submit_deadline:
            try:
                out = page.evaluate(_TW_COMPOSE_SUBMIT_JS, comment) or {}
                submit_state = str(out.get("state") or "")
            except Exception:  # noqa: BLE001
                submit_state = ""
            if submit_state == "ready":
                break
            try:
                page.wait_for_timeout(200)
            except Exception:  # noqa: BLE001
                break
        if submit_state != "ready":
            # If the button was disabled before typing and never became
            # enabled, typing did not register in React; do not submit.
            self._close_composer(page)
            return {"ok": False, "reason": "submit_not_enabled"}
        clicked = self._click_selector(page, '[data-prs-ext-submit="1"]')
        if not clicked:
            # A successful click may close the dialog before Playwright's
            # locator call returns; only treat it as failure when the composer
            # is still open with the typed text intact.
            still_open = False
            try:
                out = page.evaluate(_TW_COMPOSE_GONE_JS) or {}
                still_open = not bool(out.get("gone"))
            except Exception:  # noqa: BLE001
                still_open = False
            if still_open:
                # Re-mark once in case React re-rendered the submit button.
                try:
                    out = page.evaluate(_TW_COMPOSE_SUBMIT_JS, comment) or {}
                    if out.get("state") == "ready":
                        clicked = self._click_selector(page, '[data-prs-ext-submit="1"]')
                except Exception:  # noqa: BLE001
                    clicked = False
            else:
                clicked = True
        if not clicked:
            self._close_composer(page)
            return {"ok": False, "reason": "click_failed"}
        gone_deadline = time.monotonic() + max(8.0, min(float(timeout), 30.0))
        while time.monotonic() < gone_deadline:
            try:
                out = page.evaluate(_TW_COMPOSE_GONE_JS) or {}
                if out.get("gone"):
                    break
            except Exception:  # noqa: BLE001
                break
            try:
                page.wait_for_timeout(300)
            except Exception:  # noqa: BLE001
                break
        if not self._verify_comment(page, url, comment, timeout):
            return {"ok": False, "reason": "not_verified", "clicked": True}
        return {"ok": True, "already": False, "reason": "verified"}

    def _close_composer(self, page):
        try:
            loc = page.locator('[role="dialog"] textarea, [role="dialog"] [contenteditable="true"]')
            first = loc.first if hasattr(loc, "first") else loc
            first.fill("", timeout=2500)
        except Exception:  # noqa: BLE001
            pass
        try:
            page.keyboard.press("Escape")
        except Exception:  # noqa: BLE001
            pass
        try:
            page.wait_for_timeout(400)
        except Exception:  # noqa: BLE001
            pass
        for text in ("Buang", "Discard"):
            try:
                loc = page.locator('[role="dialog"] button:has-text("%s")' % text)
                if loc is not None and getattr(loc, "count", lambda: 0)():
                    (loc.first if hasattr(loc, "first") else loc).click(timeout=1500)
                    break
            except Exception:  # noqa: BLE001
                continue


class GithubAdapter(PlatformAdapter):
    platform = "github"
    actions = ("follow", "star", "fork")

    def build_url(self, task):
        action = str((task or {}).get("action") or "").lower()
        target = str((task or {}).get("target") or "").strip().strip("/")
        if action == "follow":
            if not re.match(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$", target):
                return ""
            return "https://github.com/%s" % target
        if action in ("star", "fork"):
            if not re.match(r"^[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}$", target):
                return ""
            return "https://github.com/%s" % target
        return ""

    def page_reason(self, page):
        try:
            return str(page.evaluate(_GH_REASON_JS) or "")
        except Exception:  # noqa: BLE001
            return ""

    def detect_state(self, page, action):
        if action not in self.actions:
            return "none"
        try:
            out = page.evaluate(_GH_STATE_JS, action) or {}
            return str(out.get("state") or "none")
        except Exception:  # noqa: BLE001
            return "none"

    def perform(self, page, task, target_url=None, timeout=25.0):
        action = str((task or {}).get("action") or "").strip().lower()
        if action != "fork":
            return super().perform(page, task, target_url=target_url, timeout=timeout)
        raw = target_url if str(target_url or "").strip() else self.build_url(task)
        url = self.normalize_url(raw, task)
        if not url:
            return {"ok": False, "reason": "bad_target"}
        try:
            resp = page.goto(url, wait_until="domcontentloaded",
                             timeout=max(5000, int(float(timeout) * 1000)))
            status = int(getattr(resp, "status", 0) or 0) if resp is not None else 0
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "reason": "navigation_failed", "detail": _safe_msg(exc, 130)}
        if status in (404, 410):
            return {"ok": False, "reason": "target_unavailable"}
        try:
            initial_path = str(page.evaluate("() => location.pathname") or "").rstrip("/")
        except Exception:  # noqa: BLE001
            initial_path = ""
        parts = [p for p in initial_path.split("/") if p]
        initial_owner = parts[0].lower() if parts else ""
        deadline = time.monotonic() + min(max(float(timeout), 5.0), 16.0)
        state = "none"
        clicked_trigger = False
        while time.monotonic() < deadline:
            reason = self.page_reason(page)
            if reason:
                return {"ok": False, "reason": reason}
            try:
                txt = str(page.evaluate(
                    "() => ((document.body && document.body.innerText) || '').slice(0, 4000).toLowerCase()"
                ) or "")
            except Exception:  # noqa: BLE001
                txt = ""
            if "you already have a fork" in txt or "already have a fork" in txt \
                    or "sudah memiliki fork" in txt:
                return {"ok": True, "already": True, "reason": "already_forked"}
            state = self.detect_state(page, "fork")
            if state == "todo":
                if self.click_marked(page):
                    clicked_trigger = True
                    try:
                        page.wait_for_timeout(450)
                    except Exception:  # noqa: BLE001
                        pass
                    continue
            try:
                path = str(page.evaluate("() => location.pathname") or "").rstrip("/")
            except Exception:  # noqa: BLE001
                path = ""
            segs = [p for p in path.split("/") if p]
            if len(segs) == 2 and path != initial_path and segs[0].lower() != initial_owner \
                    and segs[1].lower() == (parts[1].lower() if len(parts) > 1 else ""):
                return {"ok": True, "already": False, "reason": "verified"}
            try:
                page.wait_for_timeout(300)
            except Exception:  # noqa: BLE001
                break
        if clicked_trigger:
            return {"ok": False, "reason": "not_verified", "clicked": True}
        return {"ok": False, "reason": "control_not_found"}


class TiktokAdapter(PlatformAdapter):
    platform = "tiktok"
    actions = ("follow", "like")
    deferred_target_actions = ("like",)

    def build_url(self, task):
        action = str((task or {}).get("action") or "").lower()
        target = str((task or {}).get("target") or "").strip()
        if action == "follow":
            handle = target.lstrip("@")
            if not re.match(r"^[A-Za-z0-9_.]{1,24}$", handle):
                return ""
            return "https://www.tiktok.com/@%s" % handle
        if action == "like":
            return self.normalize_url(target, task) if target.startswith("http") else ""
        return ""

    def normalize_url(self, raw, task=None):
        url = super().normalize_url(raw, task)
        if not url:
            return ""
        action = str((task or {}).get("action") or "").lower()
        if action == "like" and "/video/" not in urllib.parse.urlsplit(url).path:
            return ""
        return url

    def page_reason(self, page):
        try:
            return str(page.evaluate(_TT_REASON_JS) or "")
        except Exception:  # noqa: BLE001
            return ""

    def detect_state(self, page, action):
        if action not in self.actions:
            return "none"
        try:
            out = page.evaluate(_TT_STATE_JS, action) or {}
            return str(out.get("state") or "none")
        except Exception:  # noqa: BLE001
            return "none"


_TG_USERNAME_RE = re.compile(r"^[A-Za-z0-9_]{5,32}$")
# Reserved t.me path prefixes / service usernames that are not public handles.
_TG_RESERVED = frozenset((
    "addemoji", "addlist", "addstickers", "bg", "boost", "c", "confirmphone",
    "contact", "giftcode", "invoice", "iv", "joinchat", "login", "oauth",
    "proxy", "setlanguage", "share", "socks", "web",
))


def _tg_safe_username(value):
    candidate = str(value or "").strip()
    if not _TG_USERNAME_RE.match(candidate):
        return ""
    if candidate.lower() in _TG_RESERVED or candidate.lower().startswith("+"):
        return ""
    return candidate


_TG_REASON_JS = r"""
() => {
  const norm = (v) => String(v || '').replace(/\s+/g, ' ').trim().toLowerCase();
  const visible = (el) => {
    if (!el || !el.getBoundingClientRect) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    const s = getComputedStyle(el);
    return s && s.display !== 'none' && s.visibility !== 'hidden';
  };
  const txt = norm((document.body && document.body.innerText) || '').slice(0, 12000);
  if (txt.includes('channel not found') || txt.includes('channel tidak ditemukan')
      || txt.includes('username not found') || txt.includes('username tidak ditemukan')
      || txt.includes('no telegram account') || txt.includes('channel is private')
      || txt.includes('channel ini bersifat pribadi')) return 'target_unavailable';
  if (txt.includes('flood wait') || txt.includes('too many attempts')
      || txt.includes('captcha') || txt.includes('verify you are human')) return 'challenge_required';
  const chat = Array.from(document.querySelectorAll('.chat.active, .chat')).some(visible);
  if (!chat) {
    const loginEl = Array.from(document.querySelectorAll(
      '.login_page, .login_page_wrap, .page-auth, .auth-import, #auth-phone-number-form, .tme_web_auth, input[type="tel"], .qr-code, .qr-code-container'
    )).some(visible);
    const hasList = Array.from(document.querySelectorAll('.chat-list, .chatlist, .chat-item, .dialogs')).some(visible);
    if (loginEl || (!hasList && (txt.includes('log in to telegram')
        || txt.includes('please enter your phone number')
        || txt.includes('masuk ke telegram') || txt.includes('nomor telepon anda')))) {
      return 'login_required';
    }
  }
  return '';
}
"""

_TG_STATE_JS = r"""
() => {
  const norm = (v) => String(v || '').replace(/\s+/g, ' ').trim().toLowerCase();
  const visible = (el) => {
    if (!el || !el.getBoundingClientRect) return false;
    const r = el.getBoundingClientRect();
    if (r.width < 2 || r.height < 2) return false;
    const s = getComputedStyle(el);
    return s && s.display !== 'none' && s.visibility !== 'hidden' && s.opacity !== '0';
  };
  document.querySelectorAll('[data-prs-ext-mark]').forEach((el) => el.removeAttribute('data-prs-ext-mark'));
  const bodyText = norm((document.body && document.body.innerText) || '').slice(0, 16000);
  const chats = Array.from(document.querySelectorAll('.chat.active, .chat')).filter(visible);
  const chat = chats[0] || null;
  const loginEls = Array.from(document.querySelectorAll(
    '.login_page, .login_page_wrap, .page-auth, .auth-import, #auth-phone-number-form, .tme_web_auth, input[type="tel"], input[name="phone_number"], .qr-code, .qr-code-container'
  )).some(visible);
  const hasChatList = Array.from(document.querySelectorAll(
    '.chat-list, .chatlist, .chat-item, .dialogs, .chatlist-container'
  )).some(visible);
  const loginWords = bodyText.includes('log in to telegram')
    || bodyText.includes('please enter your phone number')
    || bodyText.includes('enter your phone number')
    || bodyText.includes('log in by qr code')
    || bodyText.includes('login by qr code')
    || bodyText.includes('masuk ke telegram')
    || bodyText.includes('nomor telepon anda')
    || bodyText.includes('введите номер телефона')
    || bodyText.includes('вход в telegram');
  if ((loginEls && !chat) || (loginWords && !chat && !hasChatList)) {
    return {state: 'login_required'};
  }
  if (!chat) return {state: 'loading'};
  if (Array.from(chat.querySelectorAll('.preloader, .preloader-container, .loader')).some(visible)) {
    return {state: 'loading'};
  }
  const roots = [chat];
  Array.from(document.querySelectorAll(
    '.popup, .popup-container, .modal, .dialog, [role="dialog"]'
  )).filter(visible).forEach((el) => roots.push(el));
  const rawButtons = [];
  const seen = new Set();
  roots.forEach((root) => {
    Array.from(root.querySelectorAll('button, a.btn, .btn, [role="button"]')).forEach((b) => {
      if (seen.has(b) || !visible(b)) return;
      if (b.closest && b.closest('.bubble')) return;
      seen.add(b);
      rawButtons.push(b);
    });
  });
  const labelOf = (b) => norm([
    b.innerText, b.textContent, b.getAttribute('aria-label'), b.getAttribute('title'),
  ].filter(Boolean).join(' '));
  const joinRx = /(^|\s)(join(\s+(channel|group|chat))?|gabung(\s+(channel|grup|grup chat))?|berlangganan|subscribe|вступить(\s+в\s+(канал|группу))?|присоединиться|подписаться)(\s|$)/i;
  const badRx = /(leave|keluar|mute|unmute|bisu|nyalakan|report|laporkan|share|bagikan|copy|salin|search|cari|open|buka|preview|info|more|lainnya|close|tutup|back|kembali|cancel|batal)/i;
  const joinButtons = rawButtons.filter((b) => {
    const label = labelOf(b);
    if (!label || badRx.test(label)) return false;
    return joinRx.test(label);
  });
  if (joinButtons.length) {
    joinButtons[0].setAttribute('data-prs-ext-mark', '1');
    return {state: 'todo'};
  }
  if (bodyText.includes('select a chat to start messaging')
      || bodyText.includes('pilih chat untuk mulai')) {
    return {state: 'loading'};
  }
  const hasPeerTitle = !!chat.querySelector('.peer-title, .chat-info, .chat-info-container, .topbar .chat-info');
  const hasBubbles = Array.from(chat.querySelectorAll('.bubbles .bubble, .bubble')).some(visible);
  const hasComposer = Array.from(chat.querySelectorAll(
    '.chat-input [contenteditable="true"], .chat-input textarea, .chat-input input, [contenteditable="true"], textarea'
  )).some(visible);
  const channelAction = rawButtons.some((b) => {
    const label = labelOf(b);
    return /^(mute|unmute|bisu|nyalakan|discuss|diskusi|broadcast|siaran|kirim pesan|send message|pesan|message)$/.test(label);
  });
  if (hasPeerTitle && (hasComposer || hasBubbles || channelAction)) {
    return {state: 'done'};
  }
  return {state: 'loading'};
}
"""


def _tg_extract_username(value):
    """Return a safe public Telegram username from a handle/URL, else ''."""
    text = str(value or "").strip()
    if not text:
        return ""
    if text.startswith("@"):
        text = text[1:]
    if _tg_safe_username(text):
        return text
    try:
        parsed = urllib.parse.urlsplit(text)
    except ValueError:
        return ""
    host = (parsed.hostname or "").lower()
    allowed = ("t.me", "telegram.me", "telegram.org", "web.telegram.org", "webk.telegram.org")
    if parsed.scheme in ("tg", "https", "http") and host == "resolve":
        domain = urllib.parse.parse_qs(parsed.query or "").get("domain", [""])[0]
        return _tg_safe_username(domain)
    if parsed.scheme not in ("http", "https") or host not in allowed:
        return ""
    if host in ("t.me", "telegram.me") or host.endswith(".t.me"):
        segs = [seg for seg in (parsed.path or "").split("/") if seg]
        if segs and not segs[0].startswith("+"):
            return _tg_safe_username(segs[0])
        return ""
    frag = urllib.parse.unquote(parsed.fragment or "")
    if frag.startswith("@"):
        candidate = frag[1:]
        if _tg_safe_username(candidate):
            return candidate
    if "?" in frag:
        q = urllib.parse.parse_qs(frag.split("?", 1)[1])
        candidate = (q.get("domain") or [""])[0]
        if _tg_safe_username(candidate):
            return candidate
    q = urllib.parse.parse_qs(parsed.query or "")
    candidate = (q.get("domain") or [""])[0]
    if _tg_safe_username(candidate):
        return candidate
    tgaddr = (q.get("tgaddr") or [""])[0]
    if tgaddr:
        try:
            inner = urllib.parse.urlsplit(tgaddr)
            candidate = urllib.parse.parse_qs(inner.query or "").get("domain", [""])[0]
            if _tg_safe_username(candidate):
                return candidate
        except ValueError:
            pass
    return ""


class TelegramAdapter(PlatformAdapter):
    platform = "telegram"
    actions = ("join",)

    def build_url(self, task):
        if str((task or {}).get("action") or "").strip().lower() != "join":
            return ""
        username = _tg_extract_username((task or {}).get("target"))
        if not username:
            return ""
        return "https://web.telegram.org/k/#@" + username

    def normalize_url(self, raw, task=None):
        action = str((task or {}).get("action") or "").strip().lower()
        if action and action != "join":
            return ""
        username = _tg_extract_username(raw)
        if not username:
            return ""
        return "https://web.telegram.org/k/#@" + username

    def page_reason(self, page):
        try:
            return str(page.evaluate(_TG_REASON_JS) or "")
        except Exception:  # noqa: BLE001
            return ""

    def detect_state(self, page, action):
        if str(action or "").lower() not in self.actions:
            return "none"
        try:
            out = page.evaluate(_TG_STATE_JS) or {}
            return str(out.get("state") or "none")
        except Exception:  # noqa: BLE001
            return "none"

    def confirm_persisted(self, page, task, action, timeout=25.0):
        if str(action or "").lower() != "join":
            return True
        try:
            page.wait_for_timeout(700)
        except Exception:  # noqa: BLE001
            pass
        url = self.build_url(task)
        if not url:
            return self.detect_state(page, action) == "done"
        try:
            current = str(page.url or "")
        except Exception:  # noqa: BLE001
            current = ""
        try:
            # A hash-only goto would not reload the SPA; force a full document
            # boot so we check the server-side join state, not optimistic DOM.
            if current.startswith("https://web.telegram.org/k/"):
                page.reload(wait_until="domcontentloaded", timeout=15000)
            else:
                page.goto(url, wait_until="domcontentloaded", timeout=15000)
        except Exception:  # noqa: BLE001
            try:
                page.goto("about:blank", timeout=5000)
                page.goto(url, wait_until="domcontentloaded", timeout=15000)
            except Exception:  # noqa: BLE001
                return self.detect_state(page, action) == "done"
        deadline = time.monotonic() + max(8.0, min(float(timeout), 35.0))
        while time.monotonic() < deadline:
            if self.page_reason(page):
                return False
            state = self.detect_state(page, action)
            if state == "done":
                return True
            if state == "login_required":
                return False
            try:
                page.wait_for_timeout(350)
            except Exception:  # noqa: BLE001
                break
        return False

    def perform(self, page, task, target_url=None, timeout=25.0):
        action = str((task or {}).get("action") or "").strip().lower()
        if action not in self.actions:
            return {"ok": False, "reason": "bad_target"}
        raw = target_url if str(target_url or "").strip() else self.build_url(task)
        url = self.normalize_url(raw, task)
        if not url:
            return {"ok": False, "reason": "bad_target"}
        try:
            resp = page.goto(url, wait_until="domcontentloaded",
                             timeout=max(5000, int(float(timeout) * 1000)))
            status = int(getattr(resp, "status", 0) or 0) if resp is not None else 0
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "reason": "navigation_failed",
                    "detail": _safe_msg(exc, 130)}
        if status in (404, 410):
            return {"ok": False, "reason": "target_unavailable"}
        deadline = time.monotonic() + max(8.0, min(float(timeout), 90.0))
        state = "loading"
        done_since = 0.0
        while time.monotonic() < deadline:
            reason = self.page_reason(page)
            if reason:
                return {"ok": False, "reason": reason}
            state = self.detect_state(page, action)
            if state == "login_required":
                return {"ok": False, "reason": "login_required"}
            if state == "todo":
                clicked = False
                for _attempt in range(3):
                    if self.click_marked(page):
                        clicked = True
                        break
                    if self.detect_state(page, action) == "done":
                        clicked = True
                        break
                    try:
                        page.wait_for_timeout(300)
                    except Exception:  # noqa: BLE001
                        break
                if not clicked:
                    return {"ok": False, "reason": "click_failed"}
                confirm_deadline = min(
                    deadline, time.monotonic() + max(8.0, min(float(timeout), 30.0)))
                clicks = 1
                last_click = time.monotonic()
                while time.monotonic() < confirm_deadline:
                    reason = self.page_reason(page)
                    if reason:
                        return {"ok": False, "reason": reason}
                    state = self.detect_state(page, action)
                    if state == "login_required":
                        return {"ok": False, "reason": "login_required"}
                    if state == "done":
                        if not self.confirm_persisted(page, task, action, timeout=timeout):
                            return {"ok": False, "reason": "not_persisted", "clicked": True}
                        return {"ok": True, "already": False, "reason": "verified"}
                    if state == "todo" and clicks < 3 \
                            and (time.monotonic() - last_click) >= 2.0:
                        if self.click_marked(page):
                            clicks += 1
                            last_click = time.monotonic()
                    try:
                        page.wait_for_timeout(350)
                    except Exception:  # noqa: BLE001
                        break
                return {"ok": False, "reason": "not_verified", "clicked": True}
            if state == "done":
                if not done_since:
                    done_since = time.monotonic()
                elif (time.monotonic() - done_since) >= 1.2:
                    if self.confirm_persisted(page, task, action, timeout=timeout):
                        return {"ok": True, "already": True, "reason": "already_done"}
                    if self.detect_state(page, action) == "todo":
                        done_since = 0.0
                        continue
                    return {"ok": False, "reason": "not_persisted", "clicked": False}
            else:
                done_since = 0.0
            try:
                page.wait_for_timeout(350)
            except Exception:  # noqa: BLE001
                break
        return {"ok": False,
                "reason": "not_verified" if state == "todo" else "control_not_found"}


ADAPTERS = {
    "twitter": TwitterAdapter(),
    "github": GithubAdapter(),
    "tiktok": TiktokAdapter(),
    "telegram": TelegramAdapter(),
}


def get_adapter(platform):
    return ADAPTERS.get(str(platform or "").strip().lower())


def supported_actions():
    return {p: list(a.actions) for p, a in ADAPTERS.items()}
