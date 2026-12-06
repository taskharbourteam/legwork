/**
 * Create an element with given attributes and children.
 * @param {string} tag
 * @param {object} attrs
 * @param {...(string|Node|Array)} children
 * @returns {HTMLElement}
 */
export function h(tag, attrs = {}, ...children) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false && !['disabled', 'checked', 'hidden'].includes(k)) continue;
    if (k === 'class') el.className = v;
    else if (k === 'text') el.textContent = v;
    else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2).toLowerCase(), v);
    else if (k === 'dataset') Object.assign(el.dataset, v);
    else if (k.startsWith('data-')) el.setAttribute(k, v);
    else if (k === 'disabled' || k === 'checked' || k === 'hidden') el[k] = !!v;
    else if (k === 'value') el.value = v;
    else el.setAttribute(k, v);
  }
  children.flat(Infinity).forEach(child => {
    if (child === null || child === undefined || child === false || child === '') return;
    if (typeof child === 'string' || typeof child === 'number') el.appendChild(document.createTextNode(String(child)));
    else el.appendChild(child);
  });
  return el;
}

/**
 * Return an inline SVG icon element.
 * @param {string} name
 * @param {number} size
 * @returns {SVGSVGElement}
 */
export function icon(name, size = 20) {
  // Simple 24px line icons (stroke-based, round caps). Each entry is a list of SVG child elements.
  const P = (d) => ['path', {d}];
  const C = (cx, cy, r) => ['circle', {cx, cy, r}];
  const R = (x, y, w, hh, rx) => ['rect', {x, y, width: w, height: hh, rx}];
  const L = (x1, y1, x2, y2) => ['line', {x1, y1, x2, y2}];
  const shapes = {
    home: [P('M3 10.5 12 3l9 7.5'), P('M5 9.5V20a1 1 0 0 0 1 1h4v-6h4v6h4a1 1 0 0 0 1-1V9.5')],
    file: [P('M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z'), P('M14 3v5h5'), L(9, 13, 15, 13), L(9, 17, 13, 17)],
    plus: [L(12, 5, 12, 19), L(5, 12, 19, 12)],
    list: [L(9, 6, 20, 6), L(9, 12, 20, 12), L(9, 18, 20, 18), C(4.5, 6, 1), C(4.5, 12, 1), C(4.5, 18, 1)],
    settings: [L(4, 7, 20, 7), L(4, 17, 20, 17), C(9, 7, 2.5), C(15, 17, 2.5)],
    check: [P('M5 12.5l4.5 4.5L19 7.5')],
    x: [L(6, 6, 18, 18), L(18, 6, 6, 18)],
    dash: [L(6, 12, 18, 12)],
    lock: [R(5, 11, 14, 10, 2), P('M8 11V8a4 4 0 0 1 8 0v3')],
    sun: [C(12, 12, 4), L(12, 2.5, 12, 4.5), L(12, 19.5, 12, 21.5), L(2.5, 12, 4.5, 12), L(19.5, 12, 21.5, 12),
          L(5.3, 5.3, 6.7, 6.7), L(17.3, 17.3, 18.7, 18.7), L(5.3, 18.7, 6.7, 17.3), L(17.3, 6.7, 18.7, 5.3)],
    upload: [P('M12 15V4'), P('M7.5 8.5 12 4l4.5 4.5'), P('M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3')],
    download: [P('M12 4v11'), P('M7.5 10.5 12 15l4.5-4.5'), P('M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3')],
    edit: [P('M4 20h4L19 9a2.1 2.1 0 0 0-3-3L5 17z'), L(14, 8, 17, 11)],
    trash: [L(4, 7, 20, 7), P('M9 7V4.5h6V7'), P('M6.5 7l1 13h9l1-13'), L(10, 11, 10, 16), L(14, 11, 14, 16)],
    'arrow-left': [L(19, 12, 5, 12), P('M11 6l-6 6 6 6')],
    'chevron-right': [P('M9 6l6 6-6 6')],
    sparkle: [P('M12 3l1.8 5.2L19 10l-5.2 1.8L12 17l-1.8-5.2L5 10l5.2-1.8z'), P('M19 16l.7 1.8 1.8.7-1.8.7L19 21l-.7-1.8-1.8-.7 1.8-.7z')],
    alert: [P('M10.3 4.2 2.6 18a2 2 0 0 0 1.7 3h15.4a2 2 0 0 0 1.7-3L13.7 4.2a2 2 0 0 0-3.4 0z'), L(12, 9.5, 12, 13.5), C(12, 17, 0.6)],
    mail: [R(3, 5, 18, 14, 2), P('M3.5 6.5 12 13l8.5-6.5')],
    refresh: [P('M20 11a8 8 0 0 0-14.7-4.4L4 8'), P('M4 4v4h4'), P('M4 13a8 8 0 0 0 14.7 4.4L20 16'), P('M20 20v-4h-4')],
    external: [P('M14 4h6v6'), L(20, 4, 11, 13), P('M18 14v4a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V8a2 2 0 0 1 2-2h4')],
  };
  const NS = 'http://www.w3.org/2000/svg';
  const s = document.createElementNS(NS, 'svg');
  const attrs = {width: size, height: size, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor',
    'stroke-width': '1.75', 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true', class: 'icon'};
  for (const [k, v] of Object.entries(attrs)) s.setAttribute(k, v);
  for (const [tag, a] of shapes[name] || []) {
    const el = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(a)) el.setAttribute(k, v);
    s.appendChild(el);
  }
  return s;
}

/**
 * Show a toast notification.
 * @param {string} message
 * @param {"ok"|"info"|"warn"|"bad"} kind
 */
export function toast(message, kind = "ok") {
  const wrap = document.querySelector('.toast-wrap');
  if (!wrap) return;
  const t = h('div', {class: `toast ${kind}`, role: kind === 'bad' ? 'alert' : 'status'}, message);
  wrap.appendChild(t);
  setTimeout(() => t.classList.add('out'), 3600);
  setTimeout(() => t.remove(), 3900);
}

/**
 * Make a button busy while a promise runs.
 * @param {HTMLElement} button
 * @param {function(): Promise<any>} promiseFn
 * @returns {Promise<any>}
 */
export async function busy(button, promiseFn) {
  button.classList.add('busy');
  button.disabled = true;
  try {
    return await promiseFn();
  } finally {
    button.classList.remove('busy');
    button.disabled = false;
  }
}

/**
 * Create a grade pill.
 * @param {string} grade - "strong"|"stretch"|"long-shot"|"knockout"
 * @param {string} label
 * @param {boolean} large
 * @returns {HTMLElement}
 */
export function gradePill(grade, label, large = false) {
  const cls = {
    strong: 'strong',
    stretch: 'stretch',
    'long-shot': 'long-shot',
    knockout: 'knockout'
  }[grade] || '';
  return h('span', {class: `pill ${cls}${large ? ' lg' : ''}`}, label);
}

/**
 * Create a status pill.
 * @param {string} status - one of TRACK_STATUSES
 * @returns {HTMLElement}
 */
export function statusPill(status) {
  const mapping = {
    drafted: {cls: 'st-drafted', label: 'Drafted'},
    applied: {cls: 'st-applied', label: 'Applied'},
    screen: {cls: 'st-screen', label: 'Screening'},
    interview: {cls: 'st-interview', label: 'Interview'},
    offer: {cls: 'st-offer', label: 'Offer'},
    rejected: {cls: 'st-rejected', label: 'Rejected'},
    'not-pursuing': {cls: 'st-not-pursuing', label: 'Not pursuing'}
  };
  const {cls, label} = mapping[status] || {};
  return h('span', {class: `pill ${cls}`}, label);
}

/**
 * Format an ISO date string.
 * @param {string} iso
 * @returns {string}
 */
export function fmtDate(iso) {
  if (!iso) return '';
  // "YYYY-MM-DD" is a calendar date: read it as local time so it never shifts a day.
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso);
  const d = m ? new Date(+m[1], +m[2] - 1, +m[3]) : new Date(iso);
  if (isNaN(d)) return '';
  const month = d.toLocaleString('en-CA', {month: 'short'});
  const year = d.getFullYear();
  if (year !== new Date().getFullYear()) return `${month} ${d.getDate()}, ${year}`;
  return `${month} ${d.getDate()}`;
}

/**
 * Return greeting based on local time.
 * @returns {string}
 */
export function greeting() {
  const h = new Date().getHours();
  if (h < 12) return 'Good morning';
  if (h < 17) return 'Good afternoon';
  return 'Good evening';
}

/**
 * Create an empty state component.
 * @param {string} title
 * @param {string} text
 * @param {string} actionLabel
 * @param {string} href
 * @returns {HTMLElement}
 */
export function emptyState(title, text, actionLabel, href) {
  const NS = 'http://www.w3.org/2000/svg';
  const art = document.createElementNS(NS, 'svg');
  art.setAttribute('viewBox', '0 0 120 72'); art.setAttribute('class', 'sunrise'); art.setAttribute('aria-hidden', 'true');
  const parts = [
    ['path', {d: 'M38 52a22 22 0 0 1 44 0z', fill: '#FCE3C8'}],
    ['path', {d: 'M46 52a14 14 0 0 1 28 0z', fill: '#F4A259'}],
    ['line', {x1: 8, y1: 52, x2: 112, y2: 52, stroke: '#2F6BD8', 'stroke-width': 2.5, 'stroke-linecap': 'round'}],
    ['line', {x1: 30, y1: 61, x2: 90, y2: 61, stroke: '#A9C3F2', 'stroke-width': 2.5, 'stroke-linecap': 'round'}],
    ['line', {x1: 60, y1: 14, x2: 60, y2: 22, stroke: '#F4A259', 'stroke-width': 2.5, 'stroke-linecap': 'round'}],
    ['line', {x1: 32, y1: 26, x2: 37, y2: 31, stroke: '#F4A259', 'stroke-width': 2.5, 'stroke-linecap': 'round'}],
    ['line', {x1: 88, y1: 26, x2: 83, y2: 31, stroke: '#F4A259', 'stroke-width': 2.5, 'stroke-linecap': 'round'}],
  ];
  for (const [tag, a] of parts) {
    const el = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(a)) el.setAttribute(k, v);
    art.appendChild(el);
  }
  return h('div', {class: 'empty'}, art, h('h3', {}, title), h('p', {}, text),
    actionLabel && href ? h('a', {href, class: 'btn btn-primary'}, actionLabel) : null);
}

/**
 * Create a stepper.
 * @param {number} current - zero based index
 * @returns {HTMLElement}
 */
export function stepper(current) {
  // current is 1-based: 1 = paste, 2 = read your fit, 3 = review drafts
  const steps = ['Paste the posting', 'Read your fit', 'Review your drafts'];
  const ol = h('ol', {class: 'stepper', 'aria-label': 'Progress'});
  steps.forEach((label, idx) => {
    const n = idx + 1;
    const state = n < current ? 'done' : n === current ? 'current' : '';
    const dot = h('span', {class: 'step-dot'}, n < current ? icon('check', 14) : String(n));
    ol.appendChild(h('li', {class: `step ${state}`, 'aria-current': n === current ? 'step' : null},
      dot, h('span', {class: 'label'}, label)));
  });
  return ol;
}

/** Array of tracker statuses in order */
export const TRACK_STATUSES = ['drafted','applied','screen','interview','offer','rejected','not-pursuing'];
