import { api } from '../api.js';
import { h, icon, toast, busy, gradePill } from '../dom.js';

// Jobs Groundwork found on job boards: the "Today's jobs" card on Home, and the "Job boards" card in Settings.

const GRADE_ORDER = {strong: 0, stretch: 1, 'long-shot': 2, knockout: 3};
const DISMISS_REASONS = ['Not interested', 'Wrong location', 'Pay too low', 'Wrong level', 'Applied elsewhere'];

export function ago(iso) {
  if (!iso) return '';
  if (iso.length === 10) {
    const today = new Date().toISOString().slice(0, 10);
    const d = new Date(iso + 'T12:00:00');
    const yest = new Date(Date.now() - 864e5).toISOString().slice(0, 10);
    return iso === today ? 'Today' : iso === yest ? 'Yesterday' : d.toLocaleDateString('en-CA', {month: 'short', day: 'numeric'});
  }
  const mins = Math.round((Date.now() - new Date(iso).getTime()) / 60000);
  if (isNaN(mins)) return '';
  if (mins < 2) return 'Just now';
  if (mins < 60) return `${mins} min ago`;
  const hrs = Math.round(mins / 60);
  if (hrs < 24) return `${hrs} hr ago`;
  const days = Math.round(hrs / 24);
  return `${days} day${days === 1 ? '' : 's'} ago`;
}

function clock(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  const time = d.toLocaleTimeString('en-CA', {hour: 'numeric', minute: '2-digit'});
  return new Date().toDateString() === d.toDateString() ? time : `${d.toLocaleDateString('en-CA', {month: 'short', day: 'numeric'})}, ${time}`;
}

function sub(j) {
  const bits = [j.company, j.location, j.pay].filter(Boolean);
  return bits.join(' · ');
}

function where(j) {
  const on = [j.board_label, ...(j.also_on || [])].join(', ');
  const when = ago(j.posted) || (j.posted_text || '');
  const w = /^(Today|Yesterday)$/.test(when) ? when.toLowerCase() : when;
  return when ? `Posted ${w} · ${on}` : `Found on ${on}`;
}

function openLink(j, label = 'Open posting') {
  if (!j.url) return null;
  return h('a', {class: 'btn btn-ghost btn-sm', href: j.url, target: '_blank', rel: 'noopener'}, icon('external', 14), label);
}

function dismissControl(j, done) {
  const sel = h('select', {class: 'compact', 'aria-label': `Dismiss ${j.title}`},
    h('option', {value: ''}, 'Dismiss…'), DISMISS_REASONS.map(r => h('option', {value: r}, r)));
  sel.addEventListener('change', async () => {
    if (!sel.value) return;
    sel.disabled = true;
    try { await api.post(`/found/${encodeURIComponent(j.id)}/dismiss`, {why: sel.value}); done(); }
    catch (e) { toast(e.message, 'bad'); sel.disabled = false; }
  });
  return sel;
}

function startButton(j) {
  const b = h('button', {class: 'btn btn-primary btn-sm', type: 'button'}, icon('plus', 14), 'Start application');
  b.addEventListener('click', () => busy(b, async () => {
    try {
      const app = await api.post(`/found/${encodeURIComponent(j.id)}/start`, {});
      location.hash = `#/app/${encodeURIComponent(app.id)}`;
    } catch (e) { toast(e.message, 'bad'); }
  }));
  return b;
}

function checkButton(j, done, label = 'Check fit') {
  const b = h('button', {class: 'btn btn-secondary btn-sm', type: 'button'}, label);
  b.addEventListener('click', () => busy(b, async () => {
    try {
      const r = await api.post(`/found/${encodeURIComponent(j.id)}/check`, {});
      toast(r.state === 'reading' ? 'Groundwork will open the posting in Chrome, then check it' : 'Added to the front of the line');
      done();
    } catch (e) { toast(e.message, 'bad'); }
  }));
  return b;
}

function reasonLine(j) {
  if (j.knockouts && j.knockouts.length) return `Asks for: ${j.knockouts[0]}`;
  if (j.basic_total) {
    const r = `Meets ${j.basic_met} of ${j.basic_total} must-haves`;
    const lane = j.lane ? ` · ${j.lane} lane` : '';
    return r + lane;
  }
  return (j.reasons || [])[0] || '';
}

function jobRow(j, done) {
  let pill, actions, note = '';
  if (j.state === 'ready') {
    pill = gradePill(j.grade, j.label || j.grade);
    note = reasonLine(j);
    actions = [startButton(j), openLink(j), dismissControl(j, done)];
  } else if (j.state === 'checking') {
    pill = h('span', {class: 'pill st-screen'}, 'Checking fit…');
    actions = [openLink(j)];
  } else if (j.state === 'queued' || j.state === 'reading') {
    pill = h('span', {class: 'pill st-drafted'}, j.state === 'reading' ? 'Opening in Chrome' : 'In line for a fit check');
    actions = [openLink(j), dismissControl(j, done)];
  } else if (j.state === 'error') {
    pill = h('span', {class: 'pill st-rejected'}, 'Check didn’t finish');
    note = j.error;
    actions = [checkButton(j, done, 'Try again'), openLink(j), dismissControl(j, done)];
  } else if (j.state === 'started') {
    pill = h('span', {class: 'pill st-applied'}, 'In your tracker');
    actions = [j.app_id ? h('a', {class: 'btn btn-ghost btn-sm', href: `#/app/${encodeURIComponent(j.app_id)}`}, 'Open application') : null, openLink(j)];
  } else {
    pill = h('span', {class: 'pill st-not-pursuing'}, j.state === 'duplicate' ? 'Duplicate of another listing' : j.state === 'dismissed' ? (j.dismissed_why || 'Dismissed') : 'Set aside');
    note = j.skip;
    actions = (j.state === 'dismissed' || j.state === 'duplicate') ? [openLink(j)] : [checkButton(j, done, 'Check fit anyway'), openLink(j)];
  }
  return h('div', {class: 'mail-row job-row'},
    h('div', {class: 'mail-main'},
      h('div', {class: 'mail-top'}, h('span', {class: 'job-title'}, j.title), pill),
      sub(j) ? h('div', {class: 'mail-subject'}, sub(j)) : null,
      note ? h('div', {class: 'mail-snippet'}, note) : null,
      h('div', {class: 'mail-date'}, where(j))),
    h('div', {class: 'mail-actions'}, actions.filter(Boolean)));
}

function sortJobs(list) {
  const t = j => new Date(j.posted && j.posted.length === 10 ? j.posted + 'T12:00:00' : (j.posted || j.seen)).getTime() || 0;
  return list.slice().sort((a, b) => {
    // "Not enough detail" (nothing to check against) goes after the real grades.
    const rank = j => (j.label === 'Not enough detail' ? 4.5 : j.grade in GRADE_ORDER ? GRADE_ORDER[j.grade] : 5);
    const ga = rank(a), gb = rank(b);
    return ga - gb || t(b) - t(a) || (b.score || 0) - (a.score || 0);
  });
}

function group(title, rows, open = false) {
  if (!rows.length) return null;
  const d = h('details', {class: 'job-group'}, h('summary', {}, `${title} (${rows.length})`), h('div', {class: 'mail-list'}, rows));
  if (open) d.open = true;
  return d;
}

/** The Home card. Returns null when job boards haven't been set up and there's nothing to show. */
export function todayCard(found, refresh, evStats = null) {
  const st = found.state;
  const jobs = found.jobs || [];
  if (!st.searches.length) {
    return h('div', {class: 'card soft'}, h('div', {class: 'row spread'},
      h('div', {}, h('h2', {class: 'card-title'}, 'Find fresh jobs every day'),
        h('p', {class: 'card-sub'}, 'Save your Job Bank, CareerBeacon, CareerHound or LinkedIn searches. Groundwork looks through them in your own Chrome a few times a day and fit-checks the new ones on this computer.')),
      h('a', {class: 'btn btn-secondary', href: '#/settings/boards'}, 'Set up job boards')));
  }
  const ready = sortJobs(jobs.filter(j => j.state === 'ready' && j.grade !== 'knockout'));
  const knock = sortJobs(jobs.filter(j => j.state === 'ready' && j.grade === 'knockout'));
  const working = sortJobs(jobs.filter(j => ['queued', 'checking', 'reading', 'error'].includes(j.state)));
  const aside = sortJobs(jobs.filter(j => ['skipped', 'unchecked'].includes(j.state)));
  const done = sortJobs(jobs.filter(j => ['dismissed', 'started'].includes(j.state)));

  const look = h('button', {class: 'btn btn-ghost btn-sm', type: 'button'}, icon('refresh', 14), 'Look now');
  look.addEventListener('click', () => busy(look, async () => {
    try {
      await api.post('/discovery/run', {});
      toast(st.extension.connected ? 'Groundwork will start looking within a minute' : 'Queued. Groundwork looks once Chrome and its job finder are running');
      refresh();
    } catch (e) { toast(e.message, 'bad'); }
  }));

  const status = st.running
    ? `Looking now: ${(st.last_summary && st.last_summary.status) || 'starting'}`
    : st.last_run ? `Last looked ${clock(st.last_run)}` : 'Hasn’t looked yet';
  const checking = working.filter(j => j.state === 'queued' || j.state === 'checking').length;
  const subline = ready.length
    ? `${ready.length} worth a look from the last two days${checking ? `, ${checking} more being checked` : ''}.`
    : checking ? `${checking} new job${checking === 1 ? '' : 's'} being fit-checked on this computer.` : 'No new jobs that fit yet. Groundwork keeps looking.';

  const warn = !st.extension.connected
    ? h('div', {class: 'callout warn'}, icon('alert'), h('div', {},
        h('strong', {}, 'Chrome’s job finder isn’t connected. '),
        'Groundwork browses your searches through a small Chrome extension. ',
        h('a', {href: '#/settings/boards'}, 'Set it up in Settings')))
    : null;
  const conf = evStats ? (evStats.confirmed || 0) : null;
  const total = evStats ? (evStats.total || 0) : 0;
  const unconfirmed = conf !== null && total && conf / total < 0.5
    ? h('div', {class: 'callout'}, icon('alert'), h('div', {},
        h('strong', {}, 'Grades only count evidence you’ve confirmed. '),
        `You’ve confirmed ${conf} of ${total} items, so most jobs will show as long shots until you check the rest. `,
        h('a', {href: '#/evidence'}, 'Confirm your evidence')))
    : null;
  const lanes = !st.lanes.length
    ? h('p', {class: 'hint'}, 'Tip: add your target lanes under Evidence → Preferences, so Groundwork opens and checks the likeliest jobs first.')
    : null;
  const errs = (st.last_summary && st.last_summary.errors) || [];

  const list = h('div', {class: 'mail-list'}, ready.slice(0, 8).map(j => jobRow(j, refresh)));
  const rest = ready.slice(8);
  let more = null;
  if (rest.length) {
    more = h('button', {class: 'btn btn-ghost btn-sm mail-more', type: 'button'}, `Show ${rest.length} more`);
    more.addEventListener('click', () => { rest.forEach(j => list.appendChild(jobRow(j, refresh))); more.remove(); });
  }
  return h('div', {class: 'card', id: 'today'},
    h('div', {class: 'row spread'},
      h('div', {}, h('h2', {class: 'card-title'}, 'Today’s jobs'), h('p', {class: 'card-sub'}, subline)),
      h('div', {class: 'row'}, h('span', {class: 'hint'}, status), look)),
    warn,
    unconfirmed,
    errs.length ? h('div', {class: 'callout warn'}, icon('alert'), h('div', {}, h('strong', {}, 'Last look hit a snag. '), errs[0])) : null,
    ready.length ? list : null, more,
    group('Being checked', working.map(j => jobRow(j, refresh)), !ready.length),
    group('Probably not a fit', knock.map(j => jobRow(j, refresh))),
    group('Set aside by your rules', aside.map(j => jobRow(j, refresh))),
    group('Done', done.map(j => jobRow(j, refresh))),
    lanes);
}

// ---- Settings ----------------------------------------------------------------------------------------------

const BOARD_LINKS = [
  ['Job Bank', 'https://www.jobbank.gc.ca/jobsearch/jobsearch'],
  ['CareerBeacon', 'https://www.careerbeacon.com/en/search/jobs'],
  ['CareerHound', 'https://www.careerhound.io/search'],
  ['LinkedIn Jobs', 'https://www.linkedin.com/jobs/search-results/'],
];

export function drawBoards(card, st) {
  const redraw = next => drawBoards(card, next);
  const pill = h('div', {class: 'status-pill ' + (st.extension.connected ? 'ok' : 'bad')}, h('span', {class: 'dot'}),
    st.extension.connected ? 'Chrome job finder connected' : 'Chrome job finder not connected');
  const head = h('div', {class: 'row spread'}, h('h2', {class: 'card-title'}, 'Job boards'), pill);
  const intro = h('p', {class: 'card-sub'},
    'Groundwork looks through your saved searches in your own Chrome, signed in as you, a few seconds per page. It opens only jobs posted in the last day that it hasn’t seen, and fit-checks them with the AI on this computer. It never applies for you.');

  // Saved searches
  const rows = st.searches.map(s => {
    const on = h('input', {type: 'checkbox', checked: s.enabled ? 'checked' : null, 'aria-label': `Use ${s.name}`});
    on.addEventListener('change', async () => {
      try { redraw(await api.patch(`/discovery/searches/${s.id}`, {enabled: on.checked})); } catch (e) { toast(e.message, 'bad'); }
    });
    const del = h('button', {class: 'btn btn-ghost btn-sm', type: 'button', 'aria-label': `Remove ${s.name}`}, icon('trash', 14));
    let armed = false;
    del.addEventListener('click', async () => {
      if (!armed) { armed = true; del.replaceChildren('Remove?'); setTimeout(() => { armed = false; del.replaceChildren(icon('trash', 14)); }, 3000); return; }
      try { redraw(await api.del(`/discovery/searches/${s.id}`)); } catch (e) { toast(e.message, 'bad'); }
    });
    const off = s.board === 'linkedin' && !st.linkedin;
    return h('div', {class: 'search-row' + (off ? ' muted' : '')},
      h('label', {class: 'toggle-row'}, on, h('span', {}, s.name)),
      h('span', {class: 'pill st-drafted'}, st.boards[s.board] || s.board),
      off ? h('span', {class: 'hint'}, 'LinkedIn is off') : null,
      h('a', {class: 'btn btn-ghost btn-sm', href: s.url, target: '_blank', rel: 'noopener'}, icon('external', 14), 'View'),
      del);
  });
  const url = h('input', {type: 'url', placeholder: 'Paste a search results address', spellcheck: 'false'});
  const name = h('input', {type: 'text', placeholder: 'Name (optional)'});
  const add = h('button', {class: 'btn btn-secondary', type: 'button'}, icon('plus', 16), 'Add search');
  add.addEventListener('click', () => busy(add, async () => {
    try { redraw(await api.post('/discovery/searches', {url: url.value, name: name.value})); toast('Search saved with its “last day” filter on'); }
    catch (e) { toast(e.message, 'bad'); }
  }));
  const searches = h('div', {class: 'stack'},
    h('h3', {}, 'Saved searches'),
    rows.length ? h('div', {class: 'search-list'}, rows) : h('p', {class: 'hint'}, 'None yet.'),
    h('div', {class: 'grid-2'}, h('label', {class: 'field'}, h('span', {}, 'Search address'), url),
      h('label', {class: 'field'}, h('span', {}, 'Name'), name)),
    h('div', {class: 'row'}, add,
      h('span', {class: 'hint'}, 'Search on ', ...BOARD_LINKS.flatMap(([t, u], i) =>
        [i ? (i === BOARD_LINKS.length - 1 ? ' or ' : ', ') : '', h('a', {href: u, target: '_blank', rel: 'noopener'}, t)]),
        ', then copy the address of the results page. Groundwork switches on “newest first” and “last day” for you.')),
    h('p', {class: 'hint'}, 'You can also watch an employer’s own careers page. Paste it if it’s on Greenhouse, Lever, Ashby, SmartRecruiters or Workday (the address contains greenhouse.io, lever.co, ashbyhq.com, smartrecruiters.com or myworkdayjobs.com). Groundwork reads their job list directly, without opening tabs.'));

  // LinkedIn
  const li = h('input', {type: 'checkbox', checked: st.linkedin ? 'checked' : null});
  li.addEventListener('change', async () => {
    try { redraw(await api.patch('/discovery', {linkedin: li.checked})); } catch (e) { toast(e.message, 'bad'); }
  });
  const linkedin = h('div', {class: 'callout warn'}, icon('alert'), h('div', {},
    h('strong', {}, 'About LinkedIn. '),
    'LinkedIn’s ', h('a', {href: 'https://www.linkedin.com/legal/user-agreement', target: '_blank', rel: 'noopener'}, 'User Agreement'),
    ' forbids bots and browser add-ons that copy its pages. Groundwork reads only your saved LinkedIn searches, slowly and signed in as you, but that doesn’t make it allowed, and LinkedIn can restrict accounts it suspects. It’s your call.',
    h('label', {class: 'toggle-row', style: 'margin-top:8px'}, li, h('span', {}, 'Include my LinkedIn searches'))));

  // Schedule and rules
  const enabled = h('input', {type: 'checkbox', checked: st.enabled ? 'checked' : null});
  const times = h('input', {type: 'text', value: st.times.join(', '), placeholder: '07:00, 12:00, 17:00'});
  const places = h('input', {type: 'text', value: st.places.join(', '), placeholder: st.places_used.join(', ')});
  const remote = h('input', {type: 'checkbox', checked: st.remote_canada ? 'checked' : null});
  const maxAge = h('input', {type: 'number', min: 6, max: 168, value: st.max_age_hours});
  const daily = h('input', {type: 'number', min: 0, max: 200, value: st.daily_checks});
  const autoN = h('input', {type: 'number', min: 0, max: 10, value: st.auto_drafts ?? 3});
  const autoStretch = h('input', {type: 'checkbox', checked: (st.auto_grades || []).includes('stretch') ? 'checked' : null});
  const save = h('button', {class: 'btn btn-primary', type: 'button'}, 'Save');
  save.addEventListener('click', () => busy(save, async () => {
    const list = v => v.split(',').map(x => x.trim()).filter(Boolean);
    try {
      redraw(await api.patch('/discovery', {enabled: enabled.checked, times: list(times.value), places: list(places.value),
        remote_canada: remote.checked, max_age_hours: Number(maxAge.value) || 30, daily_checks: Number(daily.value),
        auto_drafts: Number(autoN.value) || 0, auto_grades: autoStretch.checked ? ['strong', 'stretch'] : ['strong']}));
      toast('Saved');
    } catch (e) { toast(e.message, 'bad'); }
  }));
  const rules = h('div', {class: 'stack'},
    h('h3', {}, 'When and what'),
    h('label', {class: 'toggle-row'}, enabled, h('span', {}, 'Look for new jobs on a schedule')),
    h('div', {class: 'grid-2'},
      h('label', {class: 'field'}, h('span', {}, 'Times to look (24-hour, while Chrome is open)'), times),
      h('label', {class: 'field'}, h('span', {}, 'Places you’d work in person'), places)),
    h('label', {class: 'toggle-row'}, remote, h('span', {}, 'Include remote jobs anywhere in Canada')),
    h('div', {class: 'grid-2'},
      h('label', {class: 'field'}, h('span', {}, 'Skip jobs posted more than this many hours ago'), maxAge),
      h('label', {class: 'field'}, h('span', {}, 'Fit checks per day (about 50 seconds each)'), daily)),
    h('h3', {}, 'Drafts while you’re away'),
    h('p', {class: 'hint'}, 'Groundwork can write the resume and letter for the best new matches on its own, from confirmed evidence only, so they’re waiting when you sit down. It never submits or sends anything.'),
    h('div', {class: 'grid-2'},
      h('label', {class: 'field'}, h('span', {}, 'Drafts per day (0 turns this off)'), autoN),
      h('label', {class: 'toggle-row'}, autoStretch, h('span', {}, 'Include stretch fits, not just strong ones'))),
    st.drafted_today ? h('p', {class: 'hint'}, `${st.drafted_today} drafted today.`) : null,
    h('p', {class: 'hint'}, `Salary floor, lanes and dealbreakers come from Evidence → Preferences`,
      st.salary_floor ? ` (floor: ${st.salary_floor})` : '', st.lanes.length ? `; lanes: ${st.lanes.join(', ')}.` : '; no lanes set yet.'),
    h('div', {}, save));

  // Extension
  const steps = h('ol', {class: 'setup-steps'},
    h('li', {}, h('div', {}, h('h3', {}, 'Open Chrome’s extensions page'),
      h('p', {}, 'In Chrome, type ', h('code', {}, 'chrome://extensions'), ' in the address bar and press Return. Turn on ', h('strong', {}, 'Developer mode'), ' (top right).'))),
    h('li', {}, h('div', {}, h('h3', {}, 'Load the job finder'),
      h('p', {}, 'Click ', h('strong', {}, 'Load unpacked'), ' and choose the ', h('code', {}, 'extension'), ' folder inside Groundwork’s app folder:'),
      h('code', {class: 'path'}, st.extension_dir || 'Groundwork/app/extension'))),
    h('li', {}, h('div', {}, h('h3', {}, 'Pin it (optional)'),
      h('p', {}, 'Pin “Groundwork job finder” from the puzzle-piece menu to see when it’s looking, or to start a look yourself.'))));
  const ext = st.extension.connected
    ? h('dl', {class: 'kv'}, h('dt', {}, 'Job finder'), h('dd', {}, `Connected${st.extension.version ? ` (version ${st.extension.version})` : ''}`),
        h('dt', {}, 'Last look'), h('dd', {}, st.last_run ? `${clock(st.last_run)}: ${(st.last_summary && st.last_summary.status) || ''}` : 'Not yet'),
        h('dt', {}, 'Fit checks today'), h('dd', {}, `${st.checks_today} of ${st.daily_checks}`))
    : h('div', {class: 'stack'}, h('h3', {}, 'Connect Chrome'), steps);

  card.replaceChildren(head, intro, ext, searches, linkedin, rules);
}
