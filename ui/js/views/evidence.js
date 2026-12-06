import { h, icon, toast, busy } from '../dom.js';
import { api } from '../api.js';

// Evidence editor (#/evidence).
// gpt-oss:20b wrote two drafts (u03-view-evidence and v05-fix-evidence, kept in the build notes). Both were rejected
// in review: the import sent JSON instead of the file, edits never re-rendered, and both had a syntax error.
// The coordinator wrote this version against spec 13 and the class contract.

const STATUS_LABEL = {confirmed: 'Confirmed', 'needs-check': 'Needs a check', retired: 'Retired'};
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const CRED_STATE = {completed: 'Completed', 'in-progress': 'In progress', coursework: 'Coursework, not completed'};
const SECTIONS = [['profile', 'Profile'], ['experience', 'Experience'], ['education', 'Education & awards'],
  ['skills', 'Skills'], ['never', 'Never claim'], ['preferences', 'Preferences']];

function evPill(status) {
  return h('span', {class: `pill ${status}`}, status === 'confirmed' ? icon('check', 14) : null, STATUS_LABEL[status] || status);
}
function ym(v) {
  const m = /^(\d{4})(?:-(\d{1,2}))?/.exec(v || '');
  if (!m) return v || '';
  return m[2] ? `${MONTHS[+m[2] - 1] || ''} ${m[1]}`.trim() : m[1];
}
function dateRange(start, end) {
  const s = ym(start);
  if (!s) return end ? ym(end) : '';
  return `${s} – ${end ? ym(end) : 'Present'}`;
}
function sortKey(v) {
  const m = /^(\d{4})(?:-(\d{1,2}))?/.exec(v || '');
  return m ? (+m[1]) * 100 + (+(m[2] || 12)) : 0;
}
function slug(s) {
  return (s || '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '').slice(0, 40) || 'item';
}
function field(label, control, hint) {
  return h('label', {class: 'field'}, h('span', {}, label), control, hint ? h('div', {class: 'hint'}, hint) : null);
}
// An input bound to obj[key]. Typing only updates the object; nothing is saved until a Save button is pressed.
function bind(obj, key, o = {}) {
  const el = o.multiline
    ? h('textarea', {rows: o.rows || 3, placeholder: o.placeholder || null, value: obj[key] ?? ''})
    : h('input', {type: o.type || 'text', placeholder: o.placeholder || null, value: obj[key] ?? '', min: o.min ?? null});
  el.addEventListener('input', () => {
    obj[key] = o.type === 'number' ? (el.value ? parseInt(el.value, 10) : null) : el.value;
  });
  return el;
}
function loader() {
  return h('div', {class: 'loader-card'}, h('div', {class: 'shimmer'}), h('div', {class: 'shimmer'}));
}

export async function render(page) {
  let evidence = null, stats = {};
  let alive = true;
  let editing = null;          // 'r:<id>' | 'b:<id>' | 'c:<id>' | 'a:<id>'
  let draft = {};              // working copy of the item being edited
  let onlyNeeds = false;       // Experience filter
  const imp = {open: false, phase: 'form', progress: '', error: '', file: null, text: '', mode: 'merge', timer: null, misses: 0};

  page.replaceChildren(loader());
  try {
    apply(await api.get('/evidence'));
  } catch (e) {
    page.replaceChildren(h('div', {class: 'callout bad'}, icon('alert'), h('div', {}, `Couldn't load your evidence: ${e.message}`)));
    return;
  }
  imp.open = evidence.roles.length === 0;
  draw();
  return () => { alive = false; if (imp.timer) clearInterval(imp.timer); };

  // ---------- state helpers ----------
  function apply(res) { evidence = res.evidence; stats = res.stats || {}; }

  function draw() {
    if (!alive) return;
    const y = window.scrollY;
    page.replaceChildren(header(), progressCard(), imp.open ? importCard() : '', tabs(),
      profileSection(), experienceSection(), educationSection(), skillsSection(), neverSection(), preferencesSection());
    window.scrollTo(0, y);
  }

  // Every change edits the local evidence object, then saves the whole file (PUT) and redraws from the reply.
  async function save(b, msg = 'Saved') {
    const work = async () => {
      try {
        const body = {...evidence, voice: {...evidence.voice, samples: evidence.voice.samples.filter(s => s.trim())}};
        apply(await api.put('/evidence', body));
        if (msg) toast(msg);
      } catch (e) {
        toast(`Couldn't save: ${e.message}`, 'bad');
      }
      draw();
    };
    return b ? busy(b, work) : work();
  }
  function mutate(fn, b, msg) { fn(); return save(b, msg); }

  function startEdit(key, copy) { editing = key; draft = copy; draw(); }
  function cancelEdit(cleanup) { editing = null; draft = {}; if (cleanup) cleanup(); draw(); }

  function allIds() {
    const ids = new Set();
    for (const r of evidence.roles) { ids.add(r.id); r.bullets.forEach(b => ids.add(b.id)); }
    [...evidence.credentials, ...evidence.awards, ...evidence.skills].forEach(x => ids.add(x.id));
    return ids;
  }
  function uniqueId(base) {
    const used = allIds();
    let id = base, n = 2;
    while (used.has(id)) id = `${base}-${n++}`;
    return id;
  }
  function btn(label, cls, onClick, ic) {
    const b = h('button', {class: `btn ${cls}`, type: 'button'}, ic ? icon(ic, 16) : null, label);
    b.addEventListener('click', () => onClick(b));
    return b;
  }

  // ---------- header, progress, tabs ----------
  function header() {
    return h('header', {class: 'page-header'},
      h('div', {class: 'row spread'},
        h('div', {},
          h('h1', {}, 'Your evidence'),
          h('p', {class: 'subtitle'}, 'Groundwork only writes what you confirm here. Confirm a line when you could back it up in an interview.')),
        h('div', {class: 'row header-actions'},
          btn('Import a file', 'btn-secondary', () => {
            imp.open = true; draw();
            document.getElementById('import-card')?.scrollIntoView({behavior: 'smooth', block: 'center'});
          }, 'upload'),
          h('a', {class: 'btn btn-ghost', href: '/api/evidence/export?format=groundwork', download: 'evidence.json'}, icon('download', 16), 'Export'))));
  }

  function progressCard() {
    const total = stats.total || 0, done = stats.confirmed || 0, left = stats['needs-check'] || 0;
    const pct = total ? Math.round(done / total * 100) : 0;
    const sub = !total ? 'Import a resume or your career notes to get started.'
      : left ? `${left} ${left === 1 ? 'item needs' : 'items need'} a check. Only confirmed items ever reach a resume or letter.`
      : 'Everything is checked. Your applications can draw on all of it.';
    if (!total) return '';
    return h('div', {class: 'card'},
      h('div', {class: 'row spread'},
        h('div', {}, h('h2', {class: 'card-title'}, total ? `${done} of ${total} confirmed` : 'Nothing here yet'), h('p', {class: 'card-sub'}, sub)),
        total ? h('div', {class: 'row'},
          h('span', {class: 'pill confirmed'}, `${done} confirmed`),
          h('span', {class: 'pill needs-check'}, `${left} need a check`),
          h('span', {class: 'pill retired'}, `${stats.retired || 0} retired`)) : null),
      h('div', {class: 'progress', role: 'progressbar', 'aria-label': 'Evidence confirmed', 'aria-valuemin': 0, 'aria-valuemax': 100, 'aria-valuenow': pct},
        h('span', {style: `width:${pct}%`})));
  }

  function tabs() {
    return h('nav', {class: 'section-tabs', 'aria-label': 'Evidence sections'}, SECTIONS.map(([id, label]) =>
      h('a', {class: 'tab', href: '#', onclick: e => {
        e.preventDefault();
        page.querySelectorAll('.section-tabs .tab').forEach(t => t.classList.toggle('active', t === e.currentTarget));
        document.getElementById('sec-' + id)?.scrollIntoView({behavior: 'smooth', block: 'start'});
      }}, label)));
  }

  function section(id, title, sub, ...content) {
    return h('section', {id: 'sec-' + id, class: 'ev-section'},
      h('div', {class: 'section-head'}, h('h2', {class: 'section-title'}, title), sub ? h('p', {class: 'hint'}, sub) : null),
      ...content);
  }

  // ---------- import ----------
  function importCard() {
    if (imp.phase === 'running') {
      return h('div', {class: 'loader-card', id: 'import-card'}, h('div', {class: 'shimmer'}), h('div', {class: 'shimmer'}),
        h('div', {class: 'stage'}, imp.progress || 'Starting'),
        h('p', {class: 'hint'}, 'Reading your file with the AI on this Mac. A long career history can take a few minutes. You can keep working on another screen.'));
    }
    const hasRoles = evidence.roles.length > 0;
    const fileInput = h('input', {type: 'file', accept: '.md,.txt,.docx,.pdf,.json', class: 'visually-hidden', tabindex: '-1'});
    const chosen = h('div', {class: 'chosen'}, imp.file ? [icon('file', 16), imp.file.name] : '');
    const zone = h('div', {class: 'drop-zone' + (imp.file ? ' has-file' : '')},
      icon('upload'),
      h('div', {class: 'drop-title'}, 'Drop your resume, LinkedIn PDF or career notes here'),
      h('div', {class: 'hint'}, 'Word, PDF, Markdown or plain text'),
      btn('or choose a file', 'btn-secondary btn-sm', () => fileInput.click()),
      chosen, fileInput);
    const pick = f => {
      imp.file = f || null;
      chosen.replaceChildren(...(imp.file ? [icon('file', 16), imp.file.name] : []));
      zone.classList.toggle('has-file', !!imp.file);
    };
    fileInput.addEventListener('change', () => pick(fileInput.files[0]));
    zone.addEventListener('dragover', e => { e.preventDefault(); zone.classList.add('drag'); });
    zone.addEventListener('dragleave', () => zone.classList.remove('drag'));
    zone.addEventListener('drop', e => { e.preventDefault(); zone.classList.remove('drag'); pick(e.dataTransfer.files[0]); });

    const text = h('textarea', {rows: 4, placeholder: 'Paste a resume, your LinkedIn profile, or rough notes about your jobs.', value: imp.text});
    text.addEventListener('input', () => { imp.text = text.value; });
    const mode = h('select', {}, h('option', {value: 'merge'}, 'Add to my evidence (keeps what you confirmed)'),
      h('option', {value: 'replace'}, 'Start over (replaces everything on this page)'));
    mode.value = imp.mode;
    mode.addEventListener('change', () => { imp.mode = mode.value; });

    return h('div', {class: 'card', id: 'import-card'},
      h('h2', {class: 'card-title'}, hasRoles ? 'Add more evidence' : 'Start with what you already have'),
      h('p', {class: 'card-sub'}, 'Groundwork reads it with the AI on this Mac and turns it into lines for you to check. Nothing is uploaded anywhere.'),
      h('div', {class: 'stack'},
        imp.error ? h('div', {class: 'callout bad'}, icon('alert'), h('div', {}, imp.error)) : null,
        zone,
        field('Or paste text', text),
        hasRoles ? field('What should happen to your current evidence?', mode) : null,
        h('div', {class: 'row'},
          btn('Build my evidence file', 'btn-primary', startImport, 'sparkle'),
          hasRoles ? btn('Cancel', 'btn-ghost', () => { imp.open = false; imp.error = ''; draw(); }) : null)));
  }

  async function startImport(b) {
    if (!imp.file && !imp.text.trim()) { toast('Choose a file or paste some text first.', 'warn'); return; }
    const data = new FormData();
    if (imp.file) data.append('file', imp.file);
    data.append('text', imp.text);
    data.append('mode', evidence.roles.length ? imp.mode : 'merge');
    await busy(b, async () => {
      let res;
      try { res = await api.upload('/evidence/import', data); }
      catch (e) { imp.error = `Couldn't start the import: ${e.message}`; draw(); return; }
      imp.error = '';
      if (!res.job) { apply(res); finishImport(); return; }
      imp.phase = 'running'; imp.progress = 'Starting'; imp.misses = 0; draw();
      document.getElementById('import-card')?.scrollIntoView({behavior: 'smooth', block: 'center'});
      imp.timer = setInterval(() => poll(res.job), 1500);
    });
  }

  async function poll(id) {
    let job;
    try { job = await api.get(`/jobs/${id}`); imp.misses = 0; }
    catch (e) {
      if (++imp.misses < 6) return;
      job = {state: 'error', error: 'Lost touch with the import. Check that Groundwork is still running, then try again.'};
    }
    if (job.state === 'running') {
      if (job.progress && job.progress !== imp.progress) {
        imp.progress = job.progress;
        const st = page.querySelector('#import-card .stage');
        if (st) st.textContent = imp.progress;
      }
      return;
    }
    clearInterval(imp.timer); imp.timer = null;
    if (job.state === 'error') { imp.phase = 'form'; imp.error = `The import didn't finish: ${job.error}`; draw(); return; }
    try { apply(await api.get('/evidence')); } catch (e) { toast(e.message, 'bad'); }
    finishImport();
  }

  function finishImport() {
    Object.assign(imp, {phase: 'form', open: false, file: null, text: '', error: ''});
    onlyNeeds = true;
    draw();
    toast('Imported. Now check each line.');
    document.getElementById('sec-experience')?.scrollIntoView({behavior: 'smooth', block: 'start'});
  }

  // ---------- profile ----------
  function profileSection() {
    const c = evidence.contact;
    return section('profile', 'Profile', 'How you appear at the top of every resume and letter.',
      h('div', {class: 'card'}, h('div', {class: 'stack'},
        h('div', {class: 'grid-2'},
          field('Full name', bind(c, 'name')),
          field('Location', bind(c, 'location', {placeholder: 'City, Province'})),
          field('Phone', bind(c, 'phone', {type: 'tel'})),
          field('Email', bind(c, 'email', {type: 'email'}))),
        field('LinkedIn', bind(c, 'linkedin', {placeholder: 'linkedin.com/in/your-name'})),
        field('Headline', bind(evidence, 'headline', {placeholder: 'e.g. Contact centre leader who turns data into better service'})),
        field('Summary', bind(evidence, 'summary', {multiline: true, rows: 4}), 'A few sentences about you. Groundwork tailors it for each job.'),
        h('div', {}, btn('Save profile', 'btn-primary', b => save(b, 'Profile saved'))))));
  }

  // ---------- experience ----------
  function sortedRoles() {
    const endKey = r => (r.end ? sortKey(r.end) : 999999);
    return [...evidence.roles].sort((a, b) => endKey(b) - endKey(a) || sortKey(b.start) - sortKey(a.start));
  }

  function experienceSection() {
    const addRole = btn('Add a role', 'btn-ghost', () => {
      const role = {id: uniqueId('role-new-' + Date.now().toString(36)), employer: '', title: '', location: '', start: '', end: '',
        summary: '', bullets: [], status: 'needs-check', collapse: false};
      evidence.roles.unshift(role);
      onlyNeeds = false;
      startEdit('r:' + role.id, {...role});
    }, 'plus');
    if (!evidence.roles.length) {
      return section('experience', 'Experience', null,
        h('div', {class: 'card soft'}, h('p', {class: 'muted'}, 'Import a resume or your career notes above, or add a role yourself.'), h('div', {style: 'margin-top:12px'}, addRole)));
    }
    const needN = evidence.roles.reduce((n, r) => n + (r.status === 'needs-check' ? 1 : 0) + r.bullets.filter(b => b.status === 'needs-check').length, 0);
    const filter = h('div', {class: 'segmented', role: 'group', 'aria-label': 'Show'},
      h('button', {type: 'button', class: onlyNeeds ? '' : 'active', 'aria-pressed': String(!onlyNeeds), onclick: () => { onlyNeeds = false; draw(); }}, 'All lines'),
      h('button', {type: 'button', class: onlyNeeds ? 'active' : '', 'aria-pressed': String(onlyNeeds), onclick: () => { onlyNeeds = true; draw(); }}, `Needs a check (${needN})`));
    let roles = sortedRoles();
    if (onlyNeeds) roles = roles.filter(r => r.status === 'needs-check' || r.bullets.some(b => b.status === 'needs-check') || editing === 'r:' + r.id);
    return h('section', {id: 'sec-experience', class: 'ev-section'},
      h('div', {class: 'section-head row spread'},
        h('div', {}, h('h2', {class: 'section-title'}, 'Experience'), h('p', {class: 'hint'}, 'Most recent first. Confirm each line you could talk about in an interview.')),
        filter),
      ...(roles.length ? roles.map(roleCard) : [h('div', {class: 'card soft'}, h('p', {class: 'muted'}, 'Every role and line has been checked. Nice work.'))]),
      h('div', {}, addRole));
  }

  function roleCard(role) {
    const live = role.bullets.filter(b => b.status !== 'retired');
    const allDone = role.status === 'confirmed' && live.every(b => b.status === 'confirmed');
    const head = editing === 'r:' + role.id ? roleEditor(role) : h('div', {class: 'role-head'},
      h('div', {class: 'role-id'},
        h('h3', {class: 'role-title'}, role.title || 'Untitled role'),
        h('p', {class: 'role-meta'}, [role.employer, role.location, dateRange(role.start, role.end)].filter(Boolean).join(' · '))),
      h('div', {class: 'row role-actions'},
        evPill(role.status),
        allDone ? null : btn('Confirm all', 'btn-secondary btn-sm', b => mutate(() => {
          role.status = 'confirmed';
          live.forEach(x => { x.status = 'confirmed'; });
        }, b, 'Role and lines confirmed'), 'check'),
        btn('Edit role', 'btn-ghost btn-sm', () => startEdit('r:' + role.id, {...role}), 'edit')));
    const collapse = h('input', {type: 'checkbox', checked: !!role.collapse});
    collapse.addEventListener('change', () => mutate(() => { role.collapse = collapse.checked; }, null,
      collapse.checked ? 'This role will show as one line' : 'This role will show in full'));
    let bullets = role.bullets;
    if (onlyNeeds) bullets = bullets.filter(b => b.status === 'needs-check' || editing === 'b:' + b.id);
    return h('div', {class: 'card role-card'},
      head,
      h('label', {class: 'check'}, collapse, 'Show as one line on resumes (older role)'),
      h('div', {class: 'bullets'}, bullets.length ? bullets.map(b => bulletRow(role, b))
        : h('p', {class: 'muted small'}, role.bullets.length ? 'All lines in this role are checked.' : 'No lines yet.')),
      btn('Add a line', 'btn-ghost btn-sm', () => {
        const b = {id: uniqueId(`b-${role.id.replace(/^role-/, '')}-n${Date.now().toString(36)}`), text: '', metrics: [], tags: [],
          story: '', status: 'needs-check', source: '', flags: []};
        role.bullets.push(b);
        startEdit('b:' + b.id, {text: ''});
      }, 'plus'));
  }

  function roleEditor(role) {
    return h('div', {class: 'stack editor'},
      h('div', {class: 'grid-2'},
        field('Job title', bind(draft, 'title')),
        field('Employer', bind(draft, 'employer')),
        field('Location', bind(draft, 'location', {placeholder: 'City, Province'})),
        h('div', {class: 'grid-2 tight'},
          field('Start', bind(draft, 'start', {placeholder: 'YYYY-MM'})),
          field('End', bind(draft, 'end', {placeholder: 'Blank if current'})))),
      h('div', {class: 'row'},
        btn('Save role', 'btn-primary btn-sm', b => {
          if (!(draft.title || '').trim() || !(draft.employer || '').trim()) { toast('Add a job title and an employer.', 'warn'); return; }
          const keys = ['title', 'employer', 'location', 'start', 'end'];
          const changed = keys.some(k => (role[k] || '') !== (draft[k] || '').trim());
          keys.forEach(k => { role[k] = (draft[k] || '').trim(); });
          if (changed && role.status === 'confirmed') role.status = 'needs-check';
          editing = null;
          save(b, 'Role saved');
        }),
        btn('Cancel', 'btn-ghost btn-sm', () => cancelEdit(() => {
          if (!role.title && !role.employer) evidence.roles = evidence.roles.filter(r => r !== role);
        }))));
  }

  function bulletRow(role, b) {
    if (editing === 'b:' + b.id) {
      const ta = bind(draft, 'text', {multiline: true, rows: 3, placeholder: 'What did you do, and what changed because of it? Numbers help.'});
      ta.setAttribute('aria-label', 'Edit this line');
      setTimeout(() => ta.focus(), 0);
      return h('div', {class: 'bullet-row editing'},
        evPill(b.status),
        h('div', {class: 'stack'}, ta, h('div', {class: 'row'},
          btn('Save', 'btn-primary btn-sm', s => {
            const t = (draft.text || '').trim();
            if (!t) { toast('Write the line first, or press Cancel.', 'warn'); return; }
            if (t !== b.text) { b.text = t; b.status = 'needs-check'; }
            editing = null;
            save(s, 'Line saved');
          }),
          btn('Cancel', 'btn-ghost btn-sm', () => cancelEdit(() => {
            if (!b.text) role.bullets = role.bullets.filter(x => x !== b);
          })))),
        h('div'));
    }
    const acts = [];
    if (b.status === 'needs-check') {
      acts.push(btn('I can back this up', 'btn-secondary btn-sm', s => mutate(() => {
        b.status = 'confirmed';
        if (role.status === 'needs-check') role.status = 'confirmed';
      }, s, 'Confirmed'), 'check'));
    }
    if (b.status !== 'retired') {
      acts.push(btn('Edit', 'btn-ghost btn-sm', () => startEdit('b:' + b.id, {text: b.text}), 'edit'));
      acts.push(btn('Retire', 'btn-danger btn-sm', s => mutate(() => { b.status = 'retired'; }, s, 'Retired. It won’t be used.')));
    } else {
      acts.push(btn('Restore', 'btn-ghost btn-sm', s => mutate(() => { b.status = 'needs-check'; }, s, 'Restored')));
    }
    return h('div', {class: `bullet-row ${b.status}`},
      evPill(b.status),
      h('div', {},
        h('div', {class: 'bullet-text'}, b.text || h('span', {class: 'muted'}, '(empty line)')),
        b.tags && b.tags.length ? h('div', {class: 'row tags'}, b.tags.map(t => h('span', {class: 'tag'}, t))) : null,
        (b.flags || []).map(f => h('div', {class: 'flags'}, icon('alert', 14), h('span', {}, f)))),
      h('div', {class: 'bullet-actions'}, acts));
  }

  // ---------- education & awards ----------
  function credText(c) { return c.wording || [c.name, c.institution, c.year].filter(Boolean).join(', '); }
  function awardText(a) { return [a.title, a.issuer, a.year].filter(Boolean).join(', '); }

  function itemRow(kind, item, text, extra) {
    const key = `${kind}:${item.id}`;
    if (editing === key) return itemEditor(kind, item);
    const acts = [];
    if (item.status === 'needs-check') acts.push(btn('I can back this up', 'btn-secondary btn-sm', s => mutate(() => { item.status = 'confirmed'; }, s, 'Confirmed'), 'check'));
    if (item.status !== 'retired') {
      acts.push(btn('Edit', 'btn-ghost btn-sm', () => startEdit(key, {...item}), 'edit'));
      acts.push(btn('Retire', 'btn-danger btn-sm', s => mutate(() => { item.status = 'retired'; }, s, 'Retired. It won’t be used.')));
    } else {
      acts.push(btn('Restore', 'btn-ghost btn-sm', s => mutate(() => { item.status = 'needs-check'; }, s, 'Restored')));
    }
    return h('div', {class: `bullet-row ${item.status}`}, evPill(item.status),
      h('div', {}, h('div', {class: 'bullet-text'}, text || h('span', {class: 'muted'}, '(empty)')), extra || null),
      h('div', {class: 'bullet-actions'}, acts));
  }

  function itemEditor(kind, item) {
    const isCred = kind === 'c';
    const state = h('select', {}, Object.entries(CRED_STATE).map(([v, l]) => h('option', {value: v}, l)));
    if (isCred) { state.value = draft.state || 'completed'; state.addEventListener('change', () => { draft.state = state.value; }); }
    const fields = isCred
      ? [h('div', {class: 'grid-2'},
          field('Program or credential', bind(draft, 'name', {placeholder: 'e.g. BSc Biology'})),
          field('School or issuer', bind(draft, 'institution')),
          field('Year(s)', bind(draft, 'year', {placeholder: 'e.g. 2010–2015'})),
          field('Status', state)),
        field('How it reads on a resume', bind(draft, 'wording', {placeholder: 'e.g. Biology coursework (three years), Lakeshore University'}),
          'Leave blank to use the program, school and years.')]
      : [h('div', {class: 'grid-2'},
          field('Award', bind(draft, 'title')),
          field('From', bind(draft, 'issuer')),
          field('Year', bind(draft, 'year')))];
    return h('div', {class: 'stack editor item-editor'}, ...fields,
      h('div', {class: 'row'},
        btn('Save', 'btn-primary btn-sm', s => {
          const main = isCred ? draft.name : draft.title;
          if (!(main || '').trim()) { toast(isCred ? 'Add the program or credential name.' : 'Add the award name.', 'warn'); return; }
          const keys = isCred ? ['name', 'institution', 'year', 'state', 'wording'] : ['title', 'issuer', 'year'];
          const changed = keys.some(k => (item[k] || '') !== (draft[k] || '').trim());
          keys.forEach(k => { item[k] = (draft[k] || '').trim(); });
          if (changed && item.status === 'confirmed') item.status = 'needs-check';
          editing = null;
          save(s, 'Saved');
        }),
        btn('Cancel', 'btn-ghost btn-sm', () => cancelEdit(() => {
          const list = isCred ? 'credentials' : 'awards';
          if (!(isCred ? item.name : item.title)) evidence[list] = evidence[list].filter(x => x !== item);
        }))));
  }

  function educationSection() {
    const rows = [
      ...evidence.credentials.map(c => itemRow('c', c, credText(c),
        c.state && c.state !== 'completed' ? h('div', {class: 'row tags'}, h('span', {class: 'tag'}, CRED_STATE[c.state])) : null)),
      ...evidence.awards.map(a => itemRow('a', a, awardText(a), h('div', {class: 'row tags'}, h('span', {class: 'tag'}, 'Award')))),
    ];
    const addCred = btn('Add education', 'btn-ghost btn-sm', () => {
      const c = {id: uniqueId('cred-' + Date.now().toString(36)), name: '', institution: '', year: '', state: 'completed', wording: '', status: 'needs-check'};
      evidence.credentials.push(c); startEdit('c:' + c.id, {...c});
    }, 'plus');
    const addAward = btn('Add an award', 'btn-ghost btn-sm', () => {
      const a = {id: uniqueId('award-' + Date.now().toString(36)), title: '', issuer: '', year: '', status: 'needs-check'};
      evidence.awards.push(a); startEdit('a:' + a.id, {...a});
    }, 'plus');
    return section('education', 'Education & awards', 'Written exactly as it should read on a resume.',
      h('div', {class: 'card'},
        rows.length ? h('div', {class: 'bullets'}, rows) : h('p', {class: 'muted'}, 'Nothing here yet.'),
        h('div', {class: 'row', style: 'margin-top:8px'}, addCred, addAward)));
  }

  // ---------- skills ----------
  function addRow(placeholder, onAdd) {
    const input = h('input', {type: 'text', placeholder, 'aria-label': placeholder});
    const go = () => { const v = input.value.trim(); if (v) onAdd(v); };
    input.addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); go(); } });
    return h('div', {class: 'row add-row'}, input, btn('Add', 'btn-secondary btn-sm', go));
  }

  function skillsSection() {
    const chips = evidence.skills.map(s => h('span', {class: 'chip ' + s.status},
      h('button', {type: 'button', class: 'chip-toggle', 'aria-pressed': String(s.status === 'confirmed'),
        title: s.status === 'confirmed' ? 'Confirmed. Click to un-confirm.' : 'Click to confirm',
        onclick: () => mutate(() => { s.status = s.status === 'confirmed' ? 'needs-check' : 'confirmed'; }, null,
          s.status === 'confirmed' ? `${s.name} needs a check` : `${s.name} confirmed`)},
        s.status === 'confirmed' ? icon('check', 14) : h('span', {class: 'dot'}), s.name),
      h('button', {type: 'button', class: 'x', 'aria-label': `Remove ${s.name}`,
        onclick: () => mutate(() => { evidence.skills = evidence.skills.filter(x => x !== s); }, null, `Removed ${s.name}`)}, icon('x', 12))));
    const n = evidence.skills.filter(s => s.status === 'confirmed').length;
    return section('skills', 'Skills', 'Click a skill to confirm it. Only confirmed skills are used.',
      h('div', {class: 'card'},
        evidence.skills.length ? h('p', {class: 'card-sub'}, `${n} of ${evidence.skills.length} confirmed`) : null,
        evidence.skills.length ? h('div', {class: 'chips'}, chips) : h('p', {class: 'muted'}, 'No skills yet.'),
        addRow('Add a skill', name => {
          if (evidence.skills.some(s => s.name.toLowerCase() === name.toLowerCase())) { toast('That skill is already here.', 'warn'); return; }
          mutate(() => evidence.skills.push({id: uniqueId('s-' + slug(name)), name, status: 'confirmed'}), null, `Added ${name}`);
        })));
  }

  // ---------- never claim ----------
  function neverSection() {
    const chips = evidence.never_claim.map(nc => h('span', {class: 'chip'}, nc,
      h('button', {type: 'button', class: 'x', 'aria-label': `Remove ${nc}`,
        onclick: () => mutate(() => { evidence.never_claim = evidence.never_claim.filter(x => x !== nc); }, null, 'Removed')}, icon('x', 12))));
    return section('never', 'Never claim', null,
      h('div', {class: 'card'},
        h('p', {class: 'card-sub'}, 'Groundwork will never put these on a document, even when a posting asks for them. A posting that requires one is flagged as a knockout.'),
        chips.length ? h('div', {class: 'chips'}, chips) : h('p', {class: 'muted'}, 'Nothing listed.'),
        addRow('e.g. French, Salesforce administration', v => {
          if (evidence.never_claim.some(x => x.toLowerCase() === v.toLowerCase())) { toast('Already on the list.', 'warn'); return; }
          mutate(() => evidence.never_claim.push(v), null, 'Added');
        })));
  }

  // ---------- preferences ----------
  function preferencesSection() {
    const p = evidence.preferences;
    const v = evidence.voice;
    if (v.samples.length < 4 && v.samples.every(s => s.trim())) v.samples.push('');

    p.off_field_titles = p.off_field_titles || [];
    p.level_ceiling = p.level_ceiling || [];
    if (p.part_time_ok === undefined) p.part_time_ok = true;
    p.specialty_fields = p.specialty_fields || {};
    // One line per field: "construction: civil, subcontractors, permits"
    const specText = Object.entries(p.specialty_fields).map(([f, terms]) => `${f}: ${terms.join(', ')}`).join('\n');
    const specialty = h('textarea', {rows: 6, value: specText, 'aria-label': 'Specialized fields',
      placeholder: 'construction: civil, subcontractors, permits\noil and gas: rig, drilling, offshore'});
    specialty.addEventListener('input', () => {
      const out = {};
      specialty.value.split('\n').forEach(line => {
        const i = line.indexOf(':');
        if (i < 1) return;
        const terms = line.slice(i + 1).split(',').map(x => x.trim()).filter(Boolean);
        if (terms.length) out[line.slice(0, i).trim()] = terms;
      });
      p.specialty_fields = out;
    });

    const lanes = p.lanes.map((lane, i) => {
      const kw = h('input', {type: 'text', value: (lane.keywords || []).join(', '), placeholder: 'Keywords, comma separated', 'aria-label': 'Lane keywords'});
      kw.addEventListener('input', () => { lane.keywords = kw.value.split(',').map(x => x.trim()).filter(Boolean); });
      const name = bind(lane, 'name', {placeholder: 'Lane, e.g. Contact centre leadership'});
      name.setAttribute('aria-label', 'Lane name');
      return h('div', {class: 'lane-row'}, name, kw,
        h('button', {type: 'button', class: 'btn btn-ghost btn-sm icon-only', 'aria-label': 'Remove this lane',
          onclick: () => { p.lanes.splice(i, 1); draw(); }}, icon('x', 16)));
    });
    const deal = p.dealbreakers.map(d => h('span', {class: 'chip'}, d,
      h('button', {type: 'button', class: 'x', 'aria-label': `Remove ${d}`, onclick: () => { p.dealbreakers = p.dealbreakers.filter(x => x !== d); draw(); }}, icon('x', 12))));
    const partTime = h('input', {type: 'checkbox', checked: p.part_time_ok ? 'checked' : null});
    partTime.addEventListener('change', () => { p.part_time_ok = partTime.checked; });
    const offField = p.off_field_titles.map(t => h('span', {class: 'chip'}, t,
      h('button', {type: 'button', class: 'x', 'aria-label': `Remove ${t}`, onclick: () => { p.off_field_titles = p.off_field_titles.filter(x => x.toLowerCase() !== t.toLowerCase()); draw(); }}, icon('x', 12))));
    const levelCeiling = p.level_ceiling.map(t => h('span', {class: 'chip'}, t,
      h('button', {type: 'button', class: 'x', 'aria-label': `Remove ${t}`, onclick: () => { p.level_ceiling = p.level_ceiling.filter(x => x.toLowerCase() !== t.toLowerCase()); draw(); }}, icon('x', 12))));

    const region = h('select', {}, h('option', {value: 'CA'}, 'Canada'), h('option', {value: 'US'}, 'United States'));
    region.value = p.region; region.addEventListener('change', () => { p.region = region.value; });
    const pages = h('select', {}, h('option', {value: '1'}, '1 page'), h('option', {value: '2'}, '2 pages'));
    pages.value = String(p.max_pages || 2); pages.addEventListener('change', () => { p.max_pages = parseInt(pages.value, 10); });

    const samples = v.samples.map((s, i) => {
      const ta = h('textarea', {rows: 3, value: s, placeholder: 'Paste something you wrote yourself: an email, a post, your best cover letter.', 'aria-label': `Writing sample ${i + 1}`});
      ta.addEventListener('input', () => { v.samples[i] = ta.value; });
      return ta;
    });

    return section('preferences', 'Preferences', 'What you are looking for, and how your letters should sound.',
      h('div', {class: 'card'}, h('div', {class: 'stack pref-stack'},
        h('div', {class: 'stack'},
          h('h3', {}, 'Target lanes'),
          h('p', {class: 'hint'}, 'The kinds of jobs you want. Postings outside your lanes are marked, never hidden.'),
          ...lanes,
          h('div', {}, btn('Add a lane', 'btn-ghost btn-sm', () => { p.lanes.push({name: '', keywords: []}); draw(); }, 'plus'))),
        h('div', {class: 'stack'},
          h('h3', {}, 'Dealbreakers'),
          h('p', {class: 'hint'}, 'Things you won’t accept, like night shifts or relocation. A posting that requires one is flagged.'),
          deal.length ? h('div', {class: 'chips'}, deal) : null,
          addRow('e.g. Night shifts', d => { if (!p.dealbreakers.includes(d)) p.dealbreakers.push(d); draw(); })),
        h('div', {class: 'stack'},
          h('h3', {}, 'Not my field'),
          h('p', {class: 'hint'}, 'Jobs whose title has one of these words are set aside before any fit check, e.g. engineer, nurse, accountant.'),
          offField.length ? h('div', {class: 'chips'}, offField) : null,
          addRow('e.g. engineer', t => { const trimmed = t.trim(); if (trimmed && !p.off_field_titles.some(x => x.toLowerCase() === trimmed.toLowerCase())) { p.off_field_titles.push(trimmed); draw(); } })),
        h('div', {class: 'stack'},
          h('h3', {}, 'Above my level'),
          h('p', {class: 'hint'}, 'Titles with these words are set aside as too senior for now, e.g. vice president, chief, principal.'),
          levelCeiling.length ? h('div', {class: 'chips'}, levelCeiling) : null,
          addRow('e.g. vice president', t => { const trimmed = t.trim(); if (trimmed && !p.level_ceiling.some(x => x.toLowerCase() === trimmed.toLowerCase())) { p.level_ceiling.push(trimmed); draw(); } })),
        h('div', {class: 'stack'},
          h('h3', {}, 'Specialized fields'),
          h('p', {class: 'hint'}, 'Industries that need know-how you don’t have. A posting that uses two or more of one field’s words, like a project coordinator job full of “subcontractors” and “permits”, is set aside. One field per line: name, a colon, then words separated by commas.'),
          specialty),
        h('label', {class: 'toggle-row'}, partTime, h('span', {}, 'Include part-time and casual jobs')),
        h('div', {class: 'grid-2'},
          field('Region', region, 'Sets spelling and document conventions.'),
          field('Resume length', pages)),
        h('div', {class: 'grid-2'},
          field('Leave off roles that ended before', bind(p, 'earliest_year', {type: 'number', placeholder: 'e.g. 2006', min: 1950})),
          field('Lowest salary you’d consider (optional)', bind(p, 'salary_floor', {placeholder: 'e.g. $65,000'}))),
        h('div', {class: 'stack'},
          h('h3', {}, 'Your writing voice'),
          h('p', {class: 'hint'}, 'Up to four samples. Cover letters borrow your rhythm and word choices from them.'),
          ...samples),
        h('div', {}, btn('Save preferences', 'btn-primary', b => {
          p.lanes = p.lanes.filter(l => (l.name || '').trim() || (l.keywords || []).length);
          p.dealbreakers = p.dealbreakers.filter(d => d.trim());
          p.off_field_titles = p.off_field_titles.filter(t => t.trim());
          p.level_ceiling = p.level_ceiling.filter(t => t.trim());
          v.samples = v.samples.filter(s => s.trim());
          save(b, 'Preferences saved');
        })))));
  }
}
