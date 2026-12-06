import { h, icon, toast, gradePill, fmtDate, emptyState, TRACK_STATUSES } from '../dom.js';
import { api } from '../api.js';

// Draft by gpt-oss:20b (u03-view-tracker); reviewed and corrected by the coordinator:
// summary field names, funnel markup, filter chips, status select not opening the row, keyboard access.

const LABELS = {drafted: 'Drafted', applied: 'Applied', screen: 'Screening', interview: 'Interview',
  offer: 'Offer', rejected: 'Rejected', 'not-pursuing': 'Not pursuing'};
const FUNNEL = ['drafted', 'applied', 'screen', 'interview', 'offer'];

export async function render(page) {
  const header = h('header', {class: 'page-header'},
    h('div', {class: 'row spread'},
      h('div', {}, h('h1', {}, 'Tracker'), h('p', {class: 'subtitle'}, 'Every application and where it stands.')),
      h('a', {class: 'btn btn-primary', href: '#/new'}, icon('plus'), 'New application')));
  const body = h('div', {class: 'stack-lg'}, h('div', {class: 'loader-card'}, h('div', {class: 'shimmer'}), h('div', {class: 'shimmer'})));
  page.replaceChildren(header, body);

  let stats, apps, filter = 'all';
  async function load() {
    [stats, apps] = await Promise.all([api.get('/stats'), api.get('/applications')]);
  }
  try { await load(); } catch (e) {
    body.replaceChildren(h('div', {class: 'callout bad'}, icon('alert'), h('div', {}, `Couldn't load your applications: ${e.message}`)));
    return;
  }

  function funnel() {
    const items = [];
    FUNNEL.forEach((s, i) => {
      if (i) items.push(h('span', {class: 'funnel-arrow', 'aria-hidden': 'true'}, icon('chevron-right', 18)));
      items.push(h('div', {class: 'funnel-step'}, h('span', {class: 'num'}, String(stats.by_status[s] || 0)), h('span', {class: 'label'}, LABELS[s])));
    });
    const n = stats.applied_or_later || 0;
    const hint = n < 40 ? 'Callback rates settle after about 40 applications. Keep going.'
      : `${stats.callbacks} callbacks from ${n} applications (${Math.round(stats.callbacks / n * 100)}%).`;
    return h('div', {class: 'card'}, h('div', {class: 'funnel'}, items), h('p', {class: 'hint', style: 'margin-top:16px'}, hint));
  }

  function chips() {
    const opts = [['all', 'All'], ...TRACK_STATUSES.map(s => [s, LABELS[s]])];
    return h('div', {class: 'chips filter', role: 'group', 'aria-label': 'Filter by status'}, opts.map(([v, label]) => {
      const count = v === 'all' ? apps.length : apps.filter(a => a.status === v).length;
      return h('button', {type: 'button', class: 'chip' + (filter === v ? ' active' : ''), 'aria-pressed': String(filter === v),
        onclick: () => { filter = v; draw(); }}, label, h('span', {class: 'chip-count'}, String(count)));
    }));
  }

  function statusSelect(a) {
    const sel = h('select', {class: 'compact', 'aria-label': `Status for ${a.title}`},
      TRACK_STATUSES.map(s => h('option', {value: s, selected: s === a.status ? 'selected' : null}, LABELS[s])));
    sel.addEventListener('click', e => e.stopPropagation());
    sel.addEventListener('keydown', e => e.stopPropagation());
    sel.addEventListener('change', async () => {
      sel.disabled = true;
      try {
        await api.patch(`/applications/${encodeURIComponent(a.id)}`, {status: sel.value});
        toast(`Moved to ${LABELS[sel.value]}`);
        await load(); draw();
      } catch (e) { toast(e.message, 'bad'); sel.disabled = false; }
    });
    return sel;
  }

  function table() {
    const rows = apps.filter(a => filter === 'all' || a.status === filter);
    if (!rows.length) {
      return h('div', {class: 'card'}, apps.length
        ? h('p', {class: 'muted'}, `No applications with the status “${LABELS[filter]}”.`)
        : emptyState('No applications yet', 'Your first one is a paste away.', 'Start a new application', '#/new'));
    }
    const go = a => { location.hash = `#/app/${encodeURIComponent(a.id)}`; };
    return h('div', {class: 'card flush'}, h('table', {class: 'table'},
      h('thead', {}, h('tr', {}, ['Role', 'Fit', 'Lane', 'Status', 'Applied', 'Updated'].map(t => h('th', {}, t)))),
      h('tbody', {}, rows.map(a => h('tr', {class: 'clickable', tabindex: '0', onclick: () => go(a),
          onkeydown: e => { if (e.key === 'Enter') go(a); }},
        h('td', {}, h('div', {class: 'cell-title'}, a.title || 'Untitled posting'), h('div', {class: 'muted small'}, a.company || ''),
          a.posting_url ? h('a', {class: 'small', href: a.posting_url, target: '_blank', rel: 'noopener', onclick: e => e.stopPropagation()}, 'View job posting') : null),
        h('td', {}, a.grade ? gradePill(a.grade, a.label || '') : h('span', {class: 'pill st-drafted'}, a.pipeline === 'error' ? 'Needs a retry' : 'Checking…')),
        h('td', {}, a.lane ? h('span', {class: 'tag'}, a.lane) : h('span', {class: 'muted'}, '—')),
        h('td', {}, statusSelect(a)),
        h('td', {class: 'muted small nowrap'}, a.applied_on ? fmtDate(a.applied_on) : '—'),
        h('td', {class: 'muted small nowrap'}, fmtDate(a.updated)))))));
  }

  function draw() {
    body.replaceChildren(...(apps.length ? [funnel(), chips(), table()] : [table()]));
  }
  draw();
}
