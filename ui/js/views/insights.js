import { api } from '../api.js';
import { h, icon, toast, busy, emptyState } from '../dom.js';

// First draft by devstral (v1-insights); rewritten by the coordinator: element attributes, table columns,
// rating rows that leave the list, and a report that refreshes after each rating.

const pct = x => (x === null || x === undefined) ? '—' : `${Math.round(x * 100)}%`;

function loaderCard() {
  return h('div', {class: 'loader-card'}, h('div', {class: 'shimmer'}), h('div', {class: 'shimmer'}));
}

function failed(title, e) {
  return h('div', {class: 'card'}, h('h2', {class: 'card-title'}, title),
    h('div', {class: 'callout bad'}, icon('alert'), h('div', {}, `Couldn’t load this: ${e.message}`)));
}

function stat(label, value) {
  return h('div', {class: 'stat'}, h('div', {class: 'stat-label'}, label), h('div', {class: 'stat-num'}, String(value)));
}

// ---- 1. What employers keep asking for ----------------------------------------------------------------

function todo(f) {
  if (f.status === 'missing') {
    return h('div', {}, 'If you have this, add it on the Evidence screen. If not, it may be worth learning. ',
      h('a', {class: 'btn btn-ghost btn-sm', href: '#/evidence'}, 'Add evidence'));
  }
  if (f.status === 'unconfirmed') {
    return h('div', {}, 'You have this but haven’t confirmed it: ', h('em', {}, f.evidence.join('; ')), ' ',
      h('a', {class: 'btn btn-ghost btn-sm', href: '#/evidence'}, 'Confirm it'));
  }
  if (f.status === 'confirmed') return h('div', {}, 'Already in your evidence. Groundwork will match it better as wording improves.');
  return h('div', {class: 'hint'}, 'You’ve said you don’t have this. Groundwork never claims it.');
}

function gapsCard(g) {
  const head = [h('h2', {class: 'card-title'}, 'What employers keep asking for'),
    h('p', {class: 'card-sub'}, `From the ${g.jobs_looked_at} jobs Groundwork has checked. This is for you only: applications never mention what you don’t have.`)];
  if (!g.families.length) {
    return h('div', {class: 'card'}, ...head,
      emptyState('Nothing stands out yet', 'Once Groundwork has fit-checked more jobs, requirements that keep coming up show here.'));
  }
  const rows = g.families.map(f => h('tr', {},
    h('td', {}, h('strong', {}, f.name),
      f.jobs.length ? h('details', {}, h('summary', {}, 'Seen in'), h('ul', {}, f.jobs.map(j => h('li', {}, j)))) : null,
      f.examples.length ? h('details', {}, h('summary', {}, 'Example wording'), h('ul', {}, f.examples.map(x => h('li', {}, x)))) : null),
    h('td', {class: 'num'}, f.count),
    h('td', {class: 'num'}, f.must),
    h('td', {}, todo(f))));
  return h('div', {class: 'card'}, ...head,
    h('table', {class: 'table'},
      h('thead', {}, h('tr', {}, h('th', {}, 'Requirement'), h('th', {class: 'num'}, 'Jobs asking'),
        h('th', {class: 'num'}, 'As a must-have'), h('th', {}, 'What to do'))),
      h('tbody', {}, rows)),
    g.unconfirmed_skills.length ? h('div', {class: 'callout warn'}, icon('alert'), h('div', {},
      'Skills waiting for your check: ', g.unconfirmed_skills.join(', '), '. ',
      h('a', {href: '#/evidence'}, 'Review them'))) : null);
}

// ---- 2. What's working --------------------------------------------------------------------------------

function outcomeTable(title, table) {
  const entries = Object.entries(table || {});
  if (!entries.length) return null;
  return h('div', {class: 'stack'}, h('h3', {}, title),
    h('table', {class: 'table'},
      h('thead', {}, h('tr', {}, h('th', {}, ''), ...['Applied', 'Callbacks', 'Rejected', 'No reply', 'Waiting', 'Callback rate']
        .map(t => h('th', {class: 'num'}, t)))),
      h('tbody', {}, entries.map(([name, r]) => h('tr', {}, h('td', {}, name),
        ...[r.applied, r.positive, r.rejected, r.silent, r.waiting, pct(r.rate)].map(v => h('td', {class: 'num'}, v)))))));
}

function outcomesCard(o) {
  const head = [h('h2', {class: 'card-title'}, 'What’s working'),
    h('p', {class: 'card-sub'}, 'Callbacks by fit grade, lane and where you found the job, from the statuses in your Tracker.')];
  const tables = [outcomeTable('By fit grade', o.by_grade), outcomeTable('By lane', o.by_lane),
    outcomeTable('By where you found it', o.by_source)].filter(Boolean);
  if (!tables.length) {
    return h('div', {class: 'card'}, ...head, emptyState('Nothing to learn from yet',
      'Mark applications as Applied, Interview or Rejected in the Tracker and patterns show up here. You can add past applications too.',
      'Open the Tracker', '#/tracker'));
  }
  return h('div', {class: 'card'}, ...head,
    o.notes.map((n, i) => h('div', {class: `callout ${i === 0 && !o.enough_data ? 'warn' : 'ok'}`}, icon(o.enough_data ? 'sparkle' : 'alert'), h('div', {}, n))),
    ...tables,
    o.surprises.length ? h('div', {class: 'stack'}, h('h3', {}, 'Surprises'), h('ul', {}, o.surprises.map(s => h('li', {},
      `${s.title} at ${s.company}: `, s.outcome === 'positive' ? `callback despite a ${s.grade} grade` : `rejected despite a ${s.grade} grade`)))) : null);
}

// ---- 3. Is the job filter right? ----------------------------------------------------------------------

function reportView(r) {
  const parts = [h('p', {}, r.summary)];
  if (r.rated >= 5) {
    parts.push(h('div', {class: 'grid-2'}, stat('Jobs you want that it kept', pct(r.recall)),
      stat('Of what it kept, worth applying to', pct(r.precision))));
  }
  if (r.missed.length) {
    parts.push(h('div', {class: 'stack'}, h('h3', {}, 'Set aside, but you wanted them'),
      h('ul', {}, r.missed.map(m => h('li', {}, `${m.title}${m.company ? ` at ${m.company}` : ''}: `, h('span', {class: 'hint'}, m.reason)))),
      h('p', {class: 'hint'}, 'If one rule keeps catching jobs you want, loosen it on the Evidence screen, under Preferences.')));
  }
  if (r.noise.length) {
    parts.push(h('div', {class: 'stack'}, h('h3', {}, 'Let through, but not for you'),
      h('ul', {}, r.noise.map(n => h('li', {}, `${n.title}${n.company ? ` at ${n.company}` : ''}`, n.grade ? h('span', {class: 'hint'}, ` (${n.grade})`) : null)))));
  }
  return h('div', {class: 'stack'}, parts);
}

function filterCard(sample, report) {
  const reportBox = h('div', {}, reportView(report));
  const list = h('div', {});
  const refreshReport = async () => {
    try { reportBox.replaceChildren(reportView(await api.get('/filter/report'))); } catch (e) { /* keep the old numbers */ }
  };
  const row = item => {
    const el = h('div', {class: 'rate-row'});
    const rate = (btn, rating) => busy(btn, async () => {
      try {
        await api.post(`/found/${encodeURIComponent(item.id)}/rate`, {rating});
        toast('Thanks');
        el.remove();
        if (!list.children.length) list.replaceChildren(h('p', {class: 'hint'}, 'All rated. Come back after the next look for more.'));
        refreshReport();
      } catch (e) { toast(e.message, 'bad'); }
    });
    const yes = h('button', {class: 'btn btn-secondary btn-sm', type: 'button'}, icon('check', 14), 'I’d apply');
    const no = h('button', {class: 'btn btn-ghost btn-sm', type: 'button'}, icon('x', 14), 'Not for me');
    yes.addEventListener('click', () => rate(yes, 'yes'));
    no.addEventListener('click', () => rate(no, 'no'));
    el.append(
      h('div', {},
        item.url ? h('a', {href: item.url, target: '_blank', rel: 'noopener'}, h('strong', {}, item.title)) : h('strong', {}, item.title),
        h('div', {class: 'meta'},
          h('span', {class: 'hint'}, [item.company, item.location].filter(Boolean).join(' · ')),
          h('span', {class: `pill ${item.kept ? 'st-applied' : 'st-not-pursuing'}`}, item.kept ? 'Kept' : 'Set aside'),
          item.reason ? h('span', {class: 'hint'}, item.reason) : null,
          item.grade ? h('span', {class: 'hint'}, item.grade) : null),
        item.snippet ? h('details', {}, h('summary', {class: 'hint'}, 'What the posting says'), h('p', {class: 'hint'}, item.snippet)) : null),
      h('div', {class: 'actions'}, yes, no));
    return el;
  };
  list.replaceChildren(...(sample.length ? sample.map(row)
    : [h('p', {class: 'hint'}, 'No unrated jobs from the last two weeks. Come back after the next look.')]));
  return h('div', {class: 'card'},
    h('h2', {class: 'card-title'}, 'Is the job filter right?'),
    h('p', {class: 'card-sub'}, 'Say whether you’d apply to each of these. Groundwork compares your answers with what the filter decided, so you can see what it misses and what slips through.'),
    reportBox, list);
}

// ---- 4. Words in jobs you pass on ---------------------------------------------------------------------

function wordsCard(suggestions, reasons) {
  const rows = suggestions.map(s => {
    const add = h('button', {class: 'btn btn-secondary btn-sm', type: 'button'}, 'Add to Not my field');
    add.addEventListener('click', async () => {
      let done = false;
      await busy(add, async () => {
        try {
          await api.post('/preferences/off-field', {term: s.word});
          toast('Groundwork will set these aside from now on.');
          done = true;
        } catch (e) { toast(e.message, 'bad'); }
      });
      if (done) { add.replaceChildren(icon('check', 14), 'Added'); add.disabled = true; }   // busy() re-enables it
    });
    return h('div', {class: 'rate-row'},
      h('div', {}, h('strong', {}, s.word), h('span', {class: 'hint'}, ` in ${s.count} jobs`),
        h('div', {class: 'hint'}, s.examples.join(' · '))),
      h('div', {class: 'actions'}, add));
  });
  return h('div', {class: 'card'},
    h('h2', {class: 'card-title'}, 'Words in jobs you pass on'),
    h('p', {class: 'card-sub'}, 'These words keep showing up in titles you dismiss or mark “Not for me”.'),
    rows.length ? h('div', {}, rows) : h('p', {class: 'hint'}, 'Dismiss a few jobs you don’t want and suggestions show up here.'),
    reasons.length ? h('div', {class: 'stack'}, h('h3', {}, 'Why you dismissed jobs'),
      h('ul', {}, reasons.map(r => h('li', {}, `${r.why} (${r.count})`)))) : null);
}

export async function render(page) {
  page.replaceChildren(loaderCard());
  const get = path => api.get(path).then(v => ({ok: true, v}), e => ({ok: false, e}));
  const [g, ins, sample, report] = await Promise.all([get('/gaps'), get('/insights'), get('/filter/sample'), get('/filter/report')]);
  page.replaceChildren(
    h('header', {class: 'page-header'}, h('h1', {}, 'Insights'),
      h('p', {class: 'subtitle'}, 'What employers ask for, what’s getting callbacks, and whether the filter is choosing well.')),
    g.ok ? gapsCard(g.v) : failed('What employers keep asking for', g.e),
    ins.ok ? outcomesCard(ins.v.outcomes) : failed('What’s working', ins.e),
    sample.ok && report.ok ? filterCard(sample.v, report.v) : failed('Is the job filter right?', sample.e || report.e),
    ins.ok ? wordsCard(ins.v.suggestions, ins.v.reasons) : null);
}
