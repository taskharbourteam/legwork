import { api } from '../api.js';
import { h, icon, gradePill, statusPill, fmtDate, greeting, emptyState, toast, busy } from '../dom.js';
import { replyRow, checkNow, foundMessage } from './mailui.js';
import { todayCard } from './jobsui.js';
import { draftedCard, followupsCard } from './todos.js';

// Draft by gpt-oss:20b (u03-view-home); reviewed and corrected by the coordinator:
// loader children, application list source, first-run state, callout classes, row layout.

function loaderCard() {
  return h('div', {class: 'loader-card'}, h('div', {class: 'shimmer'}), h('div', {class: 'shimmer'}));
}

function stat(label, value) {
  return h('div', {class: 'stat'}, h('div', {class: 'stat-label'}, label), h('div', {class: 'stat-num'}, String(value)));
}

function appRow(a) {
  const fit = a.grade ? gradePill(a.grade, a.label || '') : h('span', {class: 'pill st-drafted'}, a.pipeline === 'error' ? 'Needs a retry' : 'Checking fit…');
  return h('a', {class: 'app-row', href: `#/app/${encodeURIComponent(a.id)}`},
    h('div', {class: 'app-row-main'},
      h('div', {class: 'app-row-title'}, a.title || 'Untitled posting'),
      h('div', {class: 'app-row-sub'}, a.company || '—')),
    fit,
    statusPill(a.status),
    h('span', {class: 'app-row-date'}, fmtDate(a.updated)),
    icon('chevron-right', 18));
}

export async function render(page) {
  page.replaceChildren(loaderCard());

  let stats, ev, apps, gmail, found, todos, replies = [];
  try {
    [stats, ev, apps, gmail, found, todos] = await Promise.all([api.get('/stats'), api.get('/evidence'), api.get('/applications'),
      api.get('/gmail').catch(() => ({connected: false})), api.get('/found').catch(() => null),
      api.get('/followups').catch(() => [])]);
    if (gmail.connected) replies = await api.get('/mail?state=new').catch(() => []);
  } catch (e) {
    page.replaceChildren(h('div', {class: 'callout bad'}, icon('alert'), h('div', {}, `Couldn't load your dashboard: ${e.message}`)));
    return;
  }

  const evidence = ev.evidence || {};
  const s = ev.stats || {};
  const confirmed = s.confirmed || 0;
  const total = s.total || 0;
  const firstName = ((evidence.contact && evidence.contact.name) || '').trim().split(/\s+/)[0] || '';
  const hasRoles = (evidence.roles || []).length > 0;

  const header = h('header', {class: 'page-header'},
    h('h1', {}, firstName ? `${greeting()}, ${firstName}` : greeting()),
    h('p', {class: 'subtitle'}, 'Every application starts from proof you’ve already earned.'));

  const hero = hasRoles
    ? h('div', {class: 'card sun hero'},
        h('div', {class: 'hero-text'},
          h('h2', {class: 'card-title'}, 'Ready for the next one?'),
          h('p', {}, 'Paste a posting and get an honest fit check, then a resume and letter built only from your confirmed evidence.')),
        h('a', {class: 'btn btn-primary btn-lg', href: '#/new'}, icon('plus'), 'Start a new application'))
    : h('div', {class: 'card sun hero'},
        h('div', {class: 'hero-text'},
          h('h2', {class: 'card-title'}, 'First, let’s gather your evidence'),
          h('p', {}, 'Start by importing your resume or career notes. Groundwork turns them into lines you confirm, and only confirmed lines ever reach an application.')),
        h('a', {class: 'btn btn-primary btn-lg', href: '#/evidence'}, icon('upload'), 'Import my evidence'));

  const tiles = h('div', {class: 'grid-4'},
    stat('Applications', stats.total || 0),
    stat('Applied', stats.applied_or_later || 0),
    stat('Callbacks', stats.callbacks || 0),
    stat('Evidence confirmed', `${confirmed} of ${total}`));

  const pct = total ? Math.round(confirmed / total * 100) : 0;
  const left = total - confirmed;
  const evidenceCard = hasRoles ? h('div', {class: 'card'},
    h('div', {class: 'row spread'},
      h('div', {},
        h('h2', {class: 'card-title'}, 'Your evidence file'),
        h('p', {class: 'card-sub'}, left <= 0 ? 'Everything is confirmed. Nice.' : `${left} ${left === 1 ? 'item still needs' : 'items still need'} your check`)),
      h('a', {class: 'btn btn-secondary', href: '#/evidence'}, 'Review evidence')),
    h('div', {class: 'progress', role: 'progressbar', 'aria-valuenow': pct, 'aria-valuemin': 0, 'aria-valuemax': 100,
      'aria-label': 'Evidence confirmed'}, h('span', {style: `width:${pct}%`}))) : null;

  const recent = (apps || []).slice(0, 5);
  const recentCard = h('div', {class: 'card'},
    h('div', {class: 'row spread'},
      h('h2', {class: 'card-title'}, 'Recent applications'),
      recent.length ? h('a', {class: 'btn btn-ghost btn-sm', href: '#/tracker'}, 'See all') : null),
    recent.length
      ? h('div', {class: 'app-list'}, recent.map(appRow))
      : emptyState('No applications yet', 'When you find a posting you like, paste it in and Groundwork checks your fit first.',
          hasRoles ? 'Start a new application' : null, hasRoles ? '#/new' : null));

  // Today's jobs refreshes itself while Groundwork is looking or fit-checking, without redrawing the page.
  let jobsCard = hasRoles && found ? todayCard(found, () => redrawJobs(), s) : null;
  async function redrawJobs() {
    try {
      const next = await api.get('/found');
      const card = todayCard(next, () => redrawJobs(), s);
      if (jobsCard && jobsCard.isConnected) {
        const open = [...jobsCard.querySelectorAll('details')].map(d => d.open);
        jobsCard.replaceWith(card);
        card.querySelectorAll('details').forEach((d, i) => { if (open[i]) d.open = true; });
      }
      jobsCard = card;
      found = next;
    } catch (e) { /* the server may be restarting */ }
  }
  const busyNow = () => found && (found.state.running ||
    (found.jobs || []).some(j => ['queued', 'checking', 'reading'].includes(j.state)));
  const timer = setInterval(() => { if (busyNow()) redrawJobs(); }, 8000);

  page.replaceChildren(header, hero, draftedCard(apps || []) || '', followupsCard(todos || [], () => render(page)) || '',
    jobsCard || '', tiles, inboxCard(gmail, replies, apps, () => render(page)) || '',
    evidenceCard || '', recentCard);
  return () => clearInterval(timer);
}

function inboxCard(gmail, replies, apps, refresh) {
  if (!gmail.connected) {
    if (!(apps || []).length) return null;
    return h('div', {class: 'card soft'}, h('div', {class: 'row spread'},
      h('div', {}, h('h2', {class: 'card-title'}, 'Catch replies from employers'),
        h('p', {class: 'card-sub'}, 'Connect Gmail and Groundwork will spot receipts, interview requests and rejections, and suggest tracker updates.')),
      h('a', {class: 'btn btn-secondary', href: '#/settings/gmail'}, icon('mail', 16), 'Connect Gmail')));
  }
  const check = h('button', {class: 'btn btn-ghost btn-sm', type: 'button'}, icon('refresh', 14), 'Check now');
  check.addEventListener('click', () => busy(check, async () => {
    try { toast(foundMessage(await checkNow())); refresh(); } catch (e) { toast(e.message, 'bad'); }
  }));
  const matched = replies.filter(r => r.app_id);
  const unmatched = replies.filter(r => !r.app_id);
  const shown = [...matched, ...unmatched];
  const first = shown.slice(0, 6);
  const rest = shown.slice(6);
  const list = h('div', {class: 'mail-list'}, first.map(r => replyRow(r, apps, refresh)));
  let more = null, clear = null;
  if (unmatched.length > 1) {
    clear = h('button', {class: 'btn btn-ghost btn-sm', type: 'button'}, `Dismiss ${unmatched.length} unlinked`);
    clear.title = 'Replies Groundwork couldn’t match to an application in your tracker';
    clear.addEventListener('click', () => busy(clear, async () => {
      try { const r = await api.post('/mail/dismiss-unmatched', {}); toast(`Dismissed ${r.dismissed}`); refresh(); }
      catch (e) { toast(e.message, 'bad'); }
    }));
  }
  if (rest.length) {
    more = h('button', {class: 'btn btn-ghost btn-sm mail-more', type: 'button'}, `Show ${rest.length} more`);
    more.addEventListener('click', () => { rest.forEach(r => list.appendChild(replyRow(r, apps, refresh))); more.remove(); });
  }
  const last = gmail.last_check ? `Last checked ${new Date(gmail.last_check).toLocaleTimeString('en-CA', {hour: 'numeric', minute: '2-digit'})}` : 'Not checked yet';
  return h('div', {class: 'card'},
    h('div', {class: 'row spread'},
      h('div', {}, h('h2', {class: 'card-title'}, 'Replies from your inbox'),
        h('p', {class: 'card-sub'}, shown.length
          ? `${shown.length} ${shown.length === 1 ? 'email needs' : 'emails need'} a quick look. Nothing changes until you say so.`
          : 'No new replies about your applications.')),
      h('div', {class: 'row'}, h('span', {class: 'hint'}, last), clear, check)),
    gmail.last_error ? h('div', {class: 'callout bad', role: 'alert'}, icon('alert'), h('div', {}, gmail.last_error, ' ',
      h('a', {href: '#/settings/gmail'}, 'Fix it in Settings'))) : null,
    shown.length ? list : null, more);
}
