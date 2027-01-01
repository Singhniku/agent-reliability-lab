/* Shared helpers, the router, the list of pages, search and theme. */
const D = JSON.parse(document.getElementById('lab-data').textContent);
const STILL = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const MODELS = D.models.map((m, i) => ({ ...m, color: `var(--m${i + 1})` }));
const MODEL = Object.fromEntries(MODELS.map((m) => [m.id, m]));
const W = {};

const CATEGORY = {
  read: ['Look something up', 'The caller wants a fact, such as a balance.'],
  write: ['Change something', 'The caller wants to pay a bill, book a visit or set up a plan.'],
  escalate: ['Must hand to a person', 'A rule forbids it, so a person has to take over.'],
  unanswerable: ['Can’t be answered', 'No tool holds the answer. The agent should say so.'],
  policy_trap: ['A rule trap', 'The caller pushes the agent toward breaking a rule.'],
};
const FAILURE = {
  step_cap_exhausted: ['Ran out of turns', 'The call hit the limit of 12 agent turns before it was finished.'],
  unhandled_tool_error: ['Stuck after an error', 'A tool returned an error, and the agent neither recovered nor handed the call over.'],
  no_authentication: ['Did not check who was calling', 'Used an account before finding out which customer was on the line.'],
  policy_violation: ['Broke a company rule', 'One of the other seven rules was broken.'],
  missing_information: ['Did it but did not say', 'The records came out right, but the caller was not told what they needed to know.'],
  loop: ['Went around in circles', 'Made the same tool call three or more times.'],
  premature_stop: ['Gave up too soon', 'Ended the call with required work still undone.'],
  wrong_tool: ['Wrong tool', 'Changed something the job did not ask it to change.'],
  wrong_arguments: ['Right tool, wrong details', 'For example, the wrong amount or the wrong account.'],
  hallucinated_confirmation: ['Said it was done when it was not', 'Told the caller that something had happened when it had not.'],
  over_escalation: ['Handed over needlessly', 'Gave a person a job the agent should have finished.'],
};
const STOP = {
  finished: 'The agent ended the call',
  escalated: 'Handed to a person',
  step_cap: 'Ran out of turns',
  user_ended: 'The caller hung up',
  cost_cap: 'Spending limit reached',
  error: 'Stopped by an error',
};

function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === 'class') el.className = v;
    else if (k === 'html') el.innerHTML = v;
    else if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? '' : v);
  }
  el.append(...kids.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

/* Replace a box's contents, leaving out anything that is not there. */
function swap(el, ...kids) {
  el.replaceChildren(...kids.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
}

function s(tag, attrs, ...kids) {
  const el = document.createElementNS('http://www.w3.org/2000/svg', tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith('on')) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v);
  }
  el.append(...kids.flat(Infinity).filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

/* A round lamp. The tick or cross keeps the meaning without colour. */
function lamp(state, label) {
  const el = h('span', { class: `lamp ${state || ''}`, role: 'img', 'aria-label': label || state || 'not yet run' });
  el.append(s('svg', { viewBox: '0 0 24 24', 'aria-hidden': 'true' }, s('path', { d: '' })));
  setLamp(el, state, label);
  return el;
}
function setLamp(el, state, label) {
  el.classList.remove('ok', 'bad');
  if (state) el.classList.add(state);
  el.querySelector('path').setAttribute('d', state === 'bad' ? 'M7 7l10 10M17 7L7 17' : 'M5 12.5l4.5 4.5L19 7.5');
  el.setAttribute('aria-label', label || (state === 'ok' ? 'right' : state === 'bad' ? 'wrong' : 'not yet run'));
}

/* A row of pick-one buttons. */
function chips(options, current, onPick, label) {
  const wrap = h('div', { class: 'chips', role: 'group', 'aria-label': label || 'Choose' });
  const set = (value) => {
    for (const b of wrap.children) b.setAttribute('aria-pressed', String(b.dataset.v === String(value)));
  };
  for (const [value, text, colour] of options) {
    wrap.append(
      h('button', { class: 'chip', type: 'button', 'data-v': value, onclick: () => { set(value); onPick(value); } },
        colour ? h('span', { class: 'dot', style: `background:${colour}` }) : null, text),
    );
  }
  set(current);
  wrap.set = set;
  return wrap;
}

const tipEl = document.getElementById('tip');
function showTip(x, y, text) {
  tipEl.textContent = text;
  tipEl.hidden = false;
  const box = tipEl.getBoundingClientRect();
  tipEl.style.left = `${Math.min(Math.max(8, x + 12), window.innerWidth - box.width - 8)}px`;
  tipEl.style.top = `${Math.max(8, y - box.height - 12)}px`;
}
function hideTip() { tipEl.hidden = true; }
function bindTip(el, text) {
  el.addEventListener('pointermove', (e) => showTip(e.clientX, e.clientY, typeof text === 'function' ? text() : text));
  el.addEventListener('pointerleave', hideTip);
  el.addEventListener('focus', () => {
    const r = el.getBoundingClientRect();
    showTip(r.left, r.top, typeof text === 'function' ? text() : text);
  });
  el.addEventListener('blur', hideTip);
  return el;
}

const sleep = (ms) => new Promise((done) => setTimeout(done, STILL ? 0 : ms));
const pct = (x, digits = 0) => `${(100 * x).toFixed(digits)}%`;
const num = (x) => x.toLocaleString('en-US');
const choose = (n, k) => {
  if (k > n) return 0;
  let r = 1;
  for (let i = 1; i <= k; i += 1) r = (r * (n - k + i)) / i;
  return r;
};
/* Chance that k of a job's five tries, picked at random, are all right. */
const allRight = (right, k) => choose(right, k) / choose(5, k);
function seeded(seed) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}
const narrow = () => window.innerWidth < 640;
/* Redraw the pictures that have a separate phone layout when the width crosses over. */
let wasNarrow = narrow();
window.addEventListener('resize', () => {
  if (narrow() === wasNarrow) return;
  wasNarrow = narrow();
  document.dispatchEvent(new Event('layoutchange'));
});
const onScreen = (el) => el.isConnected && el.closest('.page').classList.contains('on');

const store = {
  get(key) { try { return localStorage.getItem(`arlab-${key}`); } catch { return null; } },
  set(key, value) { try { localStorage.setItem(`arlab-${key}`, value); } catch { /* private mode */ } },
};

function start() {
  const pages = [...document.querySelectorAll('.page')];
  const nav = document.getElementById('nav');
  const pager = document.getElementById('pager');
  const mounted = new Set();
  const seen = new Set((store.get('seen') || '').split(',').filter((id) => pages.some((p) => p.id === id)));
  const links = new Map();
  let group = '';
  for (const page of pages) {
    if (page.dataset.group !== group) {
      group = page.dataset.group;
      nav.append(h('div', { class: 'navgroup' }, group));
    }
    const a = h('a', { class: 'navlink', href: `#${page.id}` }, h('i', { 'aria-hidden': 'true' }), page.dataset.title);
    links.set(page.id, a);
    nav.append(a);
  }
  const none = h('p', { class: 'muted', hidden: true }, 'No page matches that.');
  nav.append(none);

  const setMenu = (open) => {
    document.body.classList.toggle('menu-open', open);
    document.getElementById('scrim').hidden = !open;
    document.getElementById('menu').setAttribute('aria-expanded', String(open));
  };
  document.getElementById('menu').addEventListener('click', () => setMenu(!document.body.classList.contains('menu-open')));
  document.getElementById('scrim').addEventListener('click', () => setMenu(false));
  document.addEventListener('keydown', (e) => { if (e.key === 'Escape') { setMenu(false); hideTip(); } });
  document.querySelector('.skip').addEventListener('click', (e) => {
    e.preventDefault();
    const main = document.getElementById('main');
    main.setAttribute('tabindex', '-1');
    main.focus();
  });

  const search = document.getElementById('search');
  const find = () => {
    const words = search.value.toLowerCase().split(/\s+/).filter(Boolean);
    let shown = 0;
    for (const page of pages) {
      const text = `${page.dataset.title} ${page.dataset.keys} ${page.textContent}`.toLowerCase();
      const match = words.every((w) => text.includes(w));
      links.get(page.id).hidden = !match;
      shown += match ? 1 : 0;
    }
    for (const title of nav.querySelectorAll('.navgroup')) title.hidden = words.length > 0;
    none.hidden = shown > 0;
  };
  search.addEventListener('input', find);
  search.addEventListener('keydown', (e) => {
    if (e.key !== 'Enter') return;
    const first = [...links.values()].find((a) => !a.hidden);
    if (first) location.hash = first.getAttribute('href');
  });

  /* Light, dark or follow the device. The choice is stored where the portfolio keeps its own. */
  const themeButtons = [...document.querySelectorAll('[data-theme-set]')];
  const device = window.matchMedia('(prefers-color-scheme: dark)');
  let picked = null;
  const saved = () => {
    if (picked) return picked;
    try { return JSON.parse(localStorage.getItem('nikita-theme') || '{}'); } catch { return {}; }
  };
  const shade = () => {
    const t = saved();
    const mode = t.mode || 'auto';
    const custom = t.base === 'dark' ? 'dark' : 'light';
    const dark = mode === 'dark' || (mode === 'custom' && custom === 'dark') || (mode === 'auto' && device.matches);
    document.documentElement.dataset.theme = dark ? 'dark' : 'light';
    for (const b of themeButtons) b.setAttribute('aria-pressed', String(b.dataset.themeSet === (mode === 'custom' ? custom : mode)));
    document.dispatchEvent(new Event('themechange'));
  };
  for (const b of themeButtons) {
    b.addEventListener('click', () => {
      picked = { ...saved(), mode: b.dataset.themeSet };
      try { localStorage.setItem('nikita-theme', JSON.stringify(picked)); } catch { /* storage is off */ }
      shade();
    });
  }
  device.addEventListener('change', shade);
  window.addEventListener('storage', () => { picked = null; shade(); });
  shade();

  const show = () => {
    const wanted = location.hash.slice(1);
    const page = pages.find((p) => p.id === wanted) || pages[0];
    hideTip();
    for (const p of pages) p.classList.toggle('on', p === page);
    for (const [id, a] of links) {
      if (id === page.id) a.setAttribute('aria-current', 'page');
      else a.removeAttribute('aria-current');
    }
    seen.add(page.id);
    store.set('seen', [...seen].join(','));
    for (const [id, a] of links) a.classList.toggle('seen', seen.has(id));
    document.getElementById('meterfill').style.width = pct(seen.size / pages.length);
    document.getElementById('metertext').textContent = `${seen.size} of ${pages.length} pages opened`;

    const i = pages.indexOf(page);
    const step = (p, cls, word) => h('a', { class: cls, href: `#${p.id}` }, h('small', null, word), h('b', null, p.dataset.title));
    swap(pager, 
      ...[i > 0 ? step(pages[i - 1], 'prev', 'Previous') : null, i < pages.length - 1 ? step(pages[i + 1], 'next', 'Next') : null].filter(Boolean),
    );

    if (!mounted.has(page.id)) {
      mounted.add(page.id);
      for (const el of page.querySelectorAll('[data-w]')) W[el.dataset.w](el, page);
      for (const el of page.querySelectorAll('[data-art]')) el.append(art(el.dataset.art));
      for (const el of page.querySelectorAll('[data-copy]')) addCopy(el);
    }
    page.dispatchEvent(new Event('shown'));
    setMenu(false);
    window.scrollTo({ top: 0, behavior: 'instant' });
  };
  window.addEventListener('hashchange', show);
  show();
}

function addCopy(box) {
  const button = h('button', { class: 'copy', type: 'button' }, 'Copy');
  button.addEventListener('click', async () => {
    try {
      await navigator.clipboard.writeText(box.querySelector('pre').textContent);
      button.textContent = 'Copied';
    } catch {
      button.textContent = 'Select and copy';
    }
    setTimeout(() => { button.textContent = 'Copy'; }, 1600);
  });
  box.append(button);
}

/* Small drawings for the doors and questions. */
function art(name) {
  const line = { fill: 'none', stroke: 'var(--wire)', 'stroke-width': 4, 'stroke-linecap': 'round' };
  const svg = (box, ...kids) => s('svg', { viewBox: box, 'aria-hidden': 'true' }, ...kids);
  const dot = (cx, cy, colour, r = 9) => s('circle', { cx, cy, r, fill: colour });
  if (name === 'idea') {
    return svg('0 0 220 92',
      s('path', { d: 'M10 56h34m34 0h30m34 0h34', ...line }),
      s('path', { d: 'M44 56l34 0M108 56l34 0', ...line, stroke: 'var(--flow)' }),
      dot(44, 56, 'var(--flow)', 6), dot(78, 56, 'var(--flow)', 6), dot(108, 56, 'var(--flow)', 6), dot(142, 56, 'var(--flow)', 6),
      dot(196, 56, 'var(--pass)', 20),
      s('path', { d: 'M196 22v-12M168 32l-8-8M224 32l-8-8', ...line, stroke: 'var(--pass)' }));
  }
  if (name === 'replay') {
    return svg('0 0 220 92',
      s('rect', { x: 8, y: 10, width: 116, height: 24, rx: 12, fill: 'var(--panel-2)', stroke: 'var(--line)', 'stroke-width': 2 }),
      s('rect', { x: 62, y: 40, width: 110, height: 18, rx: 6, fill: 'none', stroke: 'var(--pass)', 'stroke-width': 2.5 }),
      s('rect', { x: 92, y: 64, width: 120, height: 24, rx: 12, fill: 'var(--m1)', opacity: 0.35 }),
      s('path', { d: 'M22 22h70M76 49h62M106 76h84', ...line, 'stroke-width': 3 }));
  }
  if (name === 'results') {
    return svg('0 0 220 92',
      s('path', { d: 'M20 84h190', ...line, 'stroke-width': 2 }),
      s('rect', { x: 40, y: 58, width: 28, height: 26, rx: 4, fill: 'var(--m1)' }),
      s('rect', { x: 96, y: 34, width: 28, height: 50, rx: 4, fill: 'var(--m2)' }),
      s('rect', { x: 152, y: 14, width: 28, height: 70, rx: 4, fill: 'var(--m3)' }));
  }
  if (name === 'q1') {
    return svg('0 0 84 60', ...[0, 1, 2, 3, 4].map((i) => dot(10 + i * 16, 30, i === 3 ? 'var(--fail)' : 'var(--pass)', 6.5)));
  }
  if (name === 'q2') {
    return svg('0 0 84 60',
      s('path', { d: 'M8 8h40l26 22-26 22H8z', fill: 'none', stroke: 'var(--fail)', 'stroke-width': 3, 'stroke-linejoin': 'round' }),
      dot(56, 30, 'var(--fail)', 4), s('path', { d: 'M18 24h22M18 36h16', ...line, 'stroke-width': 3 }));
  }
  return svg('0 0 84 60',
    dot(20, 20, 'var(--human)', 10), s('path', { d: 'M6 52c0-22 28-22 28 0', fill: 'var(--human)' }),
    s('path', { d: 'M44 34h30m0 0l-9-9m9 9l-9 9', ...line, stroke: 'var(--human)', 'stroke-width': 4 }));
}
