import { prepCard } from './prepui.js';
import { h, icon, toast, busy, gradePill, statusPill, stepper, TRACK_STATUSES } from '../dom.js';
import { api } from '../api.js';
import { historyRow, replyRow } from './mailui.js';

// New application (#/new) and Application (#/app/<id>).
// Structure from gpt-oss:20b (u03-view-apply, then fix round v06-fix-apply). Coordinator corrections: posting form
// labels and live counter, retry logic, letter word count (crashed on input), resume bullet editing, calmer polling
// that keeps open rows and scroll position, verdict wording, status card.

const GRADE_LINE = {
  strong: 'You meet every must-have. Go for it.',
  stretch: 'A normal stretch: worth applying. Your documents won’t mention the gaps.',
  'long-shot': 'A long shot. Apply if you like, ideally with a referral first.',
  knockout: 'Heads up: this posting asks for something on your never-claim or dealbreaker list.',
};
const STATUS_LABEL = {drafted: 'Drafted', applied: 'Applied', screen: 'Screening', interview: 'Interview',
  offer: 'Offer', rejected: 'Rejected', 'not-pursuing': 'Not pursuing'};

function loaderCard(stage, hint) {
  return h('div', {class: 'loader-card'}, h('div', {class: 'shimmer'}), h('div', {class: 'shimmer'}),
    stage ? h('div', {class: 'stage', 'aria-live': 'polite'}, stage) : null,
    hint ? h('p', {class: 'hint'}, hint) : null);
}
function words(text) { return (text || '').split(/\s+/).filter(Boolean).length; }

function lineFor(evidence, id) {
  if (!evidence) return id;
  for (const r of evidence.roles) {
    if (r.id === id) return `${r.title}, ${r.employer}`;
    const b = r.bullets.find(x => x.id === id);
    if (b) return b.text;
  }
  const c = evidence.credentials.find(x => x.id === id);
  if (c) return c.wording || [c.name, c.institution].filter(Boolean).join(', ');
  const a = evidence.awards.find(x => x.id === id);
  if (a) return a.title;
  const s = evidence.skills.find(x => x.id === id);
  if (s) return `Skill: ${s.name}`;
  return id;
}

/* ---------- New application ---------- */
export async function renderNew(page) {
  page.replaceChildren(loaderCard());
  let stats = {};
  try { stats = (await api.get('/evidence')).stats || {}; } catch (e) { /* the form still works */ }

  const textarea = h('textarea', {rows: 14, class: 'posting-input', placeholder: 'Paste the full job posting here, including the requirements...'});
  const count = h('div', {class: 'hint'}, 'Paste at least 200 characters (0 so far)');
  const source = h('select', {},
    h('option', {value: 'cold'}, 'Job board'), h('option', {value: 'referral'}, 'Referral'),
    h('option', {value: 'recruiter'}, 'Recruiter'), h('option', {value: 'alert'}, 'Job alert'));
  const go = h('button', {class: 'btn btn-primary btn-lg', type: 'button', disabled: true}, icon('sparkle', 18), 'Check my fit');
  textarea.addEventListener('input', () => {
    const n = textarea.value.trim().length;
    count.textContent = n < 200 ? `Paste at least 200 characters (${n} so far)` : `${n.toLocaleString()} characters`;
    go.disabled = n < 200;
  });
  go.addEventListener('click', () => busy(go, async () => {
    try {
      const res = await api.post('/applications', {posting_text: textarea.value.trim(), source: source.value});
      location.hash = `#/app/${encodeURIComponent(res.id)}`;
    } catch (e) { toast(e.message, 'bad'); }
  }));

  page.replaceChildren(
    stepper(1),
    h('header', {class: 'page-header'}, h('h1', {}, 'New application'),
      h('p', {class: 'subtitle'}, 'Paste the whole posting. You’ll get an honest fit check first, then drafts.')),
    stats.confirmed ? '' : h('div', {class: 'callout warn'}, icon('alert'),
      h('div', {}, 'You haven’t confirmed any evidence yet, so every requirement will look unmet.',
        h('div', {}, h('a', {class: 'btn btn-secondary btn-sm', href: '#/evidence'}, 'Open evidence')))),
    h('div', {class: 'card'}, h('div', {class: 'stack'},
      h('label', {class: 'field'}, h('span', {}, 'Job posting'), textarea, count),
      h('label', {class: 'field narrow'}, h('span', {}, 'How did you find it?'), source),
      h('div', {class: 'row'}, go, h('span', {class: 'hint'}, 'Runs on your Mac with your local AI. Usually under a minute.')))));
  textarea.focus();
}

/* ---------- Application ---------- */
export async function renderApp(page, params) {
  const id = params.id;
  let app = null, evidence = null, timer = null, alive = true, emails = [], gmailOn = false;
  let lastKey = '';
  let editingBullets = false;
  const openReqs = new Set();

  page.replaceChildren(loaderCard());
  try {
    [app, evidence] = await Promise.all([api.get(`/applications/${encodeURIComponent(id)}`), api.get('/evidence').then(r => r.evidence)]);
    [emails, gmailOn] = await Promise.all([api.get(`/mail?app_id=${encodeURIComponent(id)}`).catch(() => []),
      api.get('/gmail').then(g => g.connected).catch(() => false)]);
  } catch (e) {
    page.replaceChildren(h('div', {class: 'callout bad'}, icon('alert'),
      h('div', {}, 'Couldn’t load this application. ', h('a', {href: '#/tracker'}, 'Back to all applications'))));
    return;
  }
  draw();
  syncPolling();
  return () => { alive = false; stopPolling(); };

  function busyPipeline() { return app.pipeline === 'analyzing' || app.pipeline === 'drafting' || app.pipeline === 'idle'; }
  function syncPolling() { if (busyPipeline()) startPolling(); else stopPolling(); }
  function startPolling() { if (!timer) timer = setInterval(refresh, 1500); }
  function stopPolling() { if (timer) { clearInterval(timer); timer = null; } }

  async function refresh() {
    try { app = await api.get(`/applications/${encodeURIComponent(id)}`); } catch (e) { return; }
    const key = `${app.pipeline}|${app.stage}|${app.updated}|${app.prep_state}`;
    if (key !== lastKey) draw();
    syncPolling();
  }

  function show(updated) { app = updated; draw(); syncPolling(); }

  function draw() {
    if (!alive) return;
    lastKey = `${app.pipeline}|${app.stage}|${app.updated}|${app.prep_state}`;
    const y = window.scrollY;
    const p = app.pipeline;
    const parts = [header()];
    if (p === 'idle' || p === 'analyzing') {
      parts.push(stepper(2), loaderCard(app.stage || 'Reading the posting', 'This runs on your Mac with your local AI. Usually under a minute.'));
    } else if (p === 'error') {
      parts.push(stepper(2));
      if (app.verdict) parts.push(verdictCard(), requirementsCard());
      parts.push(errorCard());
    } else {
      parts.push(stepper(p === 'ready' ? 3 : 2), verdictCard(), requirementsCard());
      if (p === 'analyzed') parts.push(draftCard());
      if (p === 'drafting') parts.push(loaderCard(app.stage || 'Writing your drafts', 'Groundwork is choosing your strongest evidence and writing in your words. This takes a few minutes.'));
      if (p === 'ready') {
        const hp = app.plan && app.plan.hiring_problem;
        if (hp) parts.push(h('div', {class: 'callout'}, icon('sun'), h('div', {}, h('strong', {}, 'What this manager likely needs: '), hp)));
        parts.push(h('div', {class: 'grid-2 docs'}, resumeCard(), letterCard()), checksCard(), filesCard(), statusCard());
        const prepped = prepCard(app, refresh);
        if (prepped) parts.push(prepped);
      }
      if (p === 'ready' || p === 'analyzed') parts.push(emailsCard());
    }
    page.replaceChildren(...parts);
    window.scrollTo(0, y);
  }

  function header() {
    const po = app.posting || {};
    const del = h('button', {class: 'btn btn-danger btn-sm', type: 'button'}, icon('trash', 16), 'Delete');
    del.addEventListener('click', () => {
      if (!confirm('Delete this application and its files?')) return;
      busy(del, async () => {
        try { await api.del(`/applications/${encodeURIComponent(id)}`); location.hash = '#/tracker'; }
        catch (e) { toast(e.message, 'bad'); }
      });
    });
    return h('header', {class: 'page-header'},
      h('a', {class: 'btn btn-ghost btn-sm back-link', href: '#/tracker'}, icon('arrow-left', 16), 'All applications'),
      h('div', {class: 'row spread'},
        h('div', {},
          h('h1', {}, po.title || 'Checking your fit…'),
          h('p', {class: 'subtitle'}, [po.company, po.location, po.remote, po.pay_range].filter(Boolean).join(' · ') || ' '),
          app.posting_url ? h('a', {class: 'btn btn-ghost btn-sm', href: app.posting_url, target: '_blank', rel: 'noopener'},
            icon('external', 14), app.found_on ? `View job posting on ${app.found_on}` : 'View job posting') : null),
        del));
  }

  function errorCard() {
    const retry = h('button', {class: 'btn btn-primary btn-sm', type: 'button'}, 'Try again');
    retry.addEventListener('click', () => busy(retry, async () => {
      try {
        if (!app.verdict) {
          const res = await api.post('/applications', {posting_text: app.posting_text, source: app.source});
          location.hash = `#/app/${encodeURIComponent(res.id)}`;
        } else {
          show(await api.post(`/applications/${encodeURIComponent(id)}/draft`, {why_note: app.why_note || ''}));
        }
      } catch (e) { toast(e.message, 'bad'); }
    }));
    return h('div', {class: 'callout bad'}, icon('alert'),
      h('div', {}, h('strong', {}, app.verdict ? 'The drafts didn’t finish. ' : 'Groundwork couldn’t read this posting. '),
        app.error || 'Something went wrong.', h('div', {}, retry)));
  }

  function verdictCard() {
    const v = app.verdict;
    const lane = v.in_lane && v.lane ? h('span', {class: 'pill stretch'}, `In your lane: ${v.lane}`)
      : h('span', {class: 'pill st-drafted'}, 'Outside your target lanes');
    return h('div', {class: 'card verdict ' + v.grade},
      h('div', {class: 'row'}, gradePill(v.grade, v.label, true), lane),
      h('h2', {class: 'verdict-line'}, GRADE_LINE[v.grade] || v.label),
      v.reasons && v.reasons.length ? h('ul', {class: 'reasons'}, v.reasons.map(r => h('li', {}, r))) : null,
      v.knockouts && v.knockouts.length ? h('div', {class: 'callout bad'}, icon('alert'),
        h('div', {}, h('strong', {}, 'This posting asks for: '), v.knockouts.join(', '))) : null,
      app.posting && app.posting.ai_screening_disclosed ? h('div', {class: 'callout info'}, icon('sparkle'),
        h('div', {}, 'This posting says AI helps screen applicants. Your resume states each must-have in plain words.')) : null);
  }

  function requirementsCard() {
    const v = app.verdict;
    const reqs = [...((app.posting && app.posting.requirements) || [])].sort((a, b) => (a.kind === b.kind ? 0 : a.kind === 'basic' ? -1 : 1));
    const rows = reqs.map(req => {
      const m = (app.matches || []).find(x => x.requirement_id === req.id) || {};
      const met = !!m.met;
      const ev = (m.evidence_ids || []).map(eid => lineFor(evidence, eid));
      const row = h('div', {class: 'req' + (openReqs.has(req.id) ? ' open' : ''), tabindex: '0', role: 'button', 'aria-expanded': String(openReqs.has(req.id))},
        h('div', {class: 'req-icon ' + (met ? 'met' : 'unmet'), title: met ? 'Met' : 'Not shown yet'}, icon(met ? 'check' : 'dash')),
        h('div', {},
          h('div', {class: 'req-text'}, req.text),
          m.note ? h('div', {class: 'req-note'}, m.note) : null,
          h('div', {class: 'req-evidence'}, ev.length ? ev.map(t => h('div', {class: 'evidence-item'}, t))
            : h('div', {class: 'req-note'}, 'No matching evidence yet.'))),
        h('span', {class: 'tag'}, req.kind === 'basic' ? 'Must-have' : 'Nice-to-have'));
      const toggle = () => {
        if (openReqs.has(req.id)) openReqs.delete(req.id); else openReqs.add(req.id);
        row.classList.toggle('open'); row.setAttribute('aria-expanded', String(row.classList.contains('open')));
      };
      row.addEventListener('click', toggle);
      row.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle(); } });
      return row;
    });
    return h('div', {class: 'card'},
      h('h2', {class: 'card-title'}, 'How your evidence lines up'),
      h('p', {class: 'card-sub with-icon'}, icon('lock', 16), 'Only you see this. Gaps never appear in your documents.'),
      h('p', {class: 'req-summary'}, `You meet ${v.basic_met} of ${v.basic_total} must-haves and ${v.preferred_met} of ${v.preferred_total} nice-to-haves. Click a row to see the evidence.`),
      h('div', {class: 'req-list'}, rows));
  }

  function draftCard() {
    const why = h('textarea', {rows: 3, value: app.why_note || '', placeholder: 'Two or three rough sentences. Groundwork keeps your reasons and your wording.'});
    const go = h('button', {class: 'btn btn-primary btn-lg', type: 'button'}, icon('sparkle', 18), 'Write my resume and cover letter');
    go.addEventListener('click', () => busy(go, async () => {
      try { show(await api.post(`/applications/${encodeURIComponent(id)}/draft`, {why_note: why.value.trim()})); }
      catch (e) { toast(e.message, 'bad'); }
    }));
    return h('div', {class: 'card sun'},
      h('h2', {class: 'card-title'}, 'Write your drafts'),
      h('p', {class: 'card-sub'}, 'Built only from your confirmed evidence. Nothing is sent anywhere.'),
      h('div', {class: 'stack'},
        h('label', {class: 'field'}, h('span', {}, 'In your own words, why this job? (optional)'), why),
        h('div', {}, go)));
  }

  function paper(resume, editable) {
    if (!resume) return h('p', {class: 'muted'}, 'No resume yet.');
    const els = [h('div', {class: 'name'}, resume.name), h('div', {class: 'muted'}, resume.contact_line)];
    if (resume.headline) els.push(h('div', {class: 'headline'}, resume.headline));
    if (resume.summary) els.push(h('h4', {}, 'Summary'), h('p', {}, resume.summary));
    if (resume.skills && resume.skills.length) els.push(h('h4', {}, 'Skills'), h('p', {}, resume.skills.join(' • ')));
    if (resume.roles && resume.roles.length) {
      els.push(h('h4', {}, 'Experience'));
      resume.roles.forEach(r => {
        els.push(h('div', {class: 'role-line'}, h('span', {}, h('strong', {}, r.title), r.employer ? `, ${r.employer}` : ''), h('span', {class: 'muted'}, r.dates)));
        if (r.location) els.push(h('div', {class: 'muted'}, r.location));
        els.push(editable
          ? h('div', {class: 'stack bullet-edit'}, r.bullets.map((b, i) => {
              const ta = h('textarea', {rows: 2, value: b, 'aria-label': 'Resume bullet'});
              ta.addEventListener('input', () => { r.bullets[i] = ta.value; });
              return ta;
            }))
          : h('ul', {}, r.bullets.map(b => h('li', {}, b))));
      });
    }
    if (resume.earlier) els.push(h('p', {class: 'earlier'}, resume.earlier));
    if (resume.education && resume.education.length) els.push(h('h4', {}, 'Education'), h('ul', {}, resume.education.map(e => h('li', {}, e))));
    if (resume.awards && resume.awards.length) els.push(h('h4', {}, 'Awards'), h('ul', {}, resume.awards.map(a => h('li', {}, a))));
    return els;
  }

  function resumeCard() {
    if (editingBullets) {
      const copy = JSON.parse(JSON.stringify(app.resume));
      const saveB = h('button', {class: 'btn btn-primary btn-sm', type: 'button'}, 'Save changes');
      saveB.addEventListener('click', () => busy(saveB, async () => {
        copy.roles.forEach(r => { r.bullets = r.bullets.map(b => b.trim()).filter(Boolean); });
        try {
          const updated = await api.put(`/applications/${encodeURIComponent(id)}/documents`, {resume: copy});
          editingBullets = false; show(updated); toast('Resume updated');
        } catch (e) { toast(e.message, 'bad'); }
      }));
      return h('div', {class: 'card'},
        h('div', {class: 'row spread'}, h('h2', {class: 'card-title'}, 'Resume'),
          h('div', {class: 'row'}, saveB, h('button', {class: 'btn btn-ghost btn-sm', type: 'button', onclick: () => { editingBullets = false; draw(); }}, 'Cancel'))),
        h('div', {class: 'paper'}, paper(copy, true)));
    }
    return h('div', {class: 'card'},
      h('div', {class: 'row spread'}, h('h2', {class: 'card-title'}, 'Resume'),
        h('button', {class: 'btn btn-ghost btn-sm', type: 'button', onclick: () => { editingBullets = true; draw(); }}, icon('edit', 16), 'Edit bullets')),
      h('div', {class: 'paper'}, paper(app.resume, false)));
  }

  function letterCard() {
    const ta = h('textarea', {class: 'letter', rows: 18, value: app.letter || '', 'aria-label': 'Cover letter'});
    const count = h('span', {class: 'word-count'});
    const update = () => {
      const n = words(ta.value);
      count.textContent = `${n} words`;
      count.classList.toggle('over', n > 250);
      ta.style.height = 'auto';
      ta.style.height = Math.max(ta.scrollHeight + 2, 380) + 'px';
    };
    ta.addEventListener('input', update);
    requestAnimationFrame(update);
    update();
    const saveB = h('button', {class: 'btn btn-primary btn-sm', type: 'button'}, 'Save letter');
    saveB.addEventListener('click', () => busy(saveB, async () => {
      try { show(await api.put(`/applications/${encodeURIComponent(id)}/documents`, {letter: ta.value})); toast('Letter saved. Files and checks updated.'); }
      catch (e) { toast(e.message, 'bad'); }
    }));
    return h('div', {class: 'card'},
      h('div', {class: 'row spread'}, h('h2', {class: 'card-title'}, 'Cover letter'), count),
      ta,
      h('div', {class: 'row spread', style: 'margin-top:12px'}, h('span', {class: 'hint'}, 'Aim for 250 words or fewer.'), saveB));
  }

  function checksCard() {
    const checks = app.checks || [];
    const bad = checks.filter(c => !c.ok).length;
    return h('div', {class: 'card'},
      h('div', {class: 'row spread'}, h('h2', {class: 'card-title'}, 'Pre-send checks'),
        h('span', {class: 'pill ' + (bad ? 'long-shot' : 'confirmed')}, bad ? `${bad} to look at` : 'All clear')),
      checks.map(c => h('div', {class: 'check-row'},
        h('span', {class: 'icon ' + (c.ok ? 'ok' : 'bad')}, icon(c.ok ? 'check' : 'x', 18)),
        h('div', {}, h('div', {class: 'text'}, c.name), c.detail ? h('div', {class: 'detail'}, c.detail) : null))),
      app.issues && app.issues.length ? h('div', {class: 'callout warn', style: 'margin-top:12px'}, icon('alert'),
        h('div', {}, h('strong', {}, 'Worth a look before you send'), h('ul', {}, app.issues.map(i => h('li', {}, i))))) : null);
  }

  function filesCard() {
    const files = [['resume_pdf', 'Resume (PDF)'], ['resume_docx', 'Resume (Word)'], ['letter_pdf', 'Cover letter (PDF)'], ['letter_docx', 'Cover letter (Word)']];
    // Fresh drafts replace hand edits, so the button asks twice instead of opening a browser dialog.
    const redo = h('button', {class: 'btn btn-ghost btn-sm', type: 'button'}, icon('sparkle', 16), 'Write fresh drafts');
    let armed = false;
    redo.addEventListener('click', () => {
      if (!armed) {
        armed = true;
        redo.replaceChildren(icon('alert', 16), 'Replace both drafts and your edits? Click again');
        setTimeout(() => { if (armed) { armed = false; redo.replaceChildren(icon('sparkle', 16), 'Write fresh drafts'); } }, 5000);
        return;
      }
      armed = false;
      busy(redo, async () => {
        try { show(await api.post(`/applications/${encodeURIComponent(id)}/draft`, {why_note: app.why_note || ''})); window.scrollTo(0, 0); }
        catch (e) { toast(e.message, 'bad'); }
      });
    });
    return h('div', {class: 'card'},
      h('h2', {class: 'card-title'}, 'Files'),
      h('p', {class: 'card-sub'}, 'Plain, single-column files that applicant tracking systems read cleanly.'),
      h('div', {class: 'row'}, files.map(([k, label]) =>
        h('a', {class: 'btn btn-secondary', href: `/api/applications/${encodeURIComponent(id)}/files/${k}`, download: ''}, icon('download', 16), label))),
      h('div', {class: 'row', style: 'margin-top:12px'}, redo,
        h('span', {class: 'hint'}, 'After you confirm new evidence, fresh drafts can use it.')));
  }

  function emailsCard() {
    const reload = async () => {
      try {
        [app, emails] = await Promise.all([api.get(`/applications/${encodeURIComponent(id)}`),
          api.get(`/mail?app_id=${encodeURIComponent(id)}`)]);
      } catch { /* keep what is shown */ }
      draw();
    };
    const visible = emails.filter(m => m.state !== 'dismissed');
    let body;
    if (!gmailOn) {
      body = h('p', {class: 'card-sub'}, 'Connect Gmail and replies about this application will show up here. ',
        h('a', {href: '#/settings/gmail'}, 'Connect Gmail'));
    } else if (!visible.length) {
      body = h('p', {class: 'card-sub'}, app.status === 'drafted'
        ? 'Nothing yet. Once you apply, the employer’s confirmation email should show up here within the hour.'
        : 'No emails about this application yet.');
    } else {
      body = h('div', {class: 'mail-list'}, visible.map(m => m.state === 'new' ? replyRow(m, [], reload) : historyRow(m)));
    }
    return h('div', {class: 'card'}, h('h2', {class: 'card-title'}, 'Emails'), body);
  }

  function statusCard() {
    const sel = h('select', {class: 'compact', 'aria-label': 'Status'},
      TRACK_STATUSES.map(s => h('option', {value: s, selected: s === app.status ? 'selected' : null}, STATUS_LABEL[s] || s)));
    sel.addEventListener('change', async () => {
      sel.disabled = true;
      try { show(await api.patch(`/applications/${encodeURIComponent(id)}`, {status: sel.value})); toast(`Moved to ${STATUS_LABEL[sel.value]}`); }
      catch (e) { toast(e.message, 'bad'); sel.disabled = false; }
    });
    const applied = h('button', {class: 'btn btn-primary', type: 'button'}, icon('check', 16), 'I’ve applied');
    applied.addEventListener('click', () => busy(applied, async () => {
      try { show(await api.patch(`/applications/${encodeURIComponent(id)}`, {status: 'applied'})); toast('Marked as applied. Good luck!'); }
      catch (e) { toast(e.message, 'bad'); }
    }));
    return h('div', {class: 'card'},
      h('h2', {class: 'card-title'}, 'Track it'),
      h('div', {class: 'row'}, h('span', {class: 'muted small'}, 'Status'), sel, statusPill(app.status), app.status === 'drafted' ? applied : null),
      h('p', {class: 'hint', style: 'margin-top:12px'}, 'Groundwork never submits for you. Review, then press Submit on the employer’s site yourself.'));
  }
}
