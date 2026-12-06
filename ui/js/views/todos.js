// Home page cards: applications Groundwork drafted on its own, and follow-ups that are due.
// draftedCard by devstral (v2-todos); followupsCard rewritten by the coordinator (event handlers, dates, review items).
import { h, icon, toast, busy, gradePill } from '../dom.js';
import { api } from '../api.js';

export function draftedCard(apps) {
  const drafted = apps.filter(app => app.auto && app.status === 'drafted');
  if (drafted.length === 0) return null;

  return h('div', { class: 'card' },
    h('h2', { class: 'card-title' }, 'Drafted for you'),
    h('p', { class: 'card-sub' },
      'Groundwork wrote these while you were away, from your confirmed evidence only. Nothing has been sent: review each one and submit it yourself.'),
    ...drafted.map(app =>
      h('a', { class: 'app-row', href: `#/app/${encodeURIComponent(app.id)}` },
        h('div', { class: 'app-row-main' },
          h('div', { class: 'app-row-title' }, app.title),
          h('div', { class: 'app-row-sub' }, app.company)),
        app.grade ? gradePill(app.grade, app.label) : null,
        h('div', { class: 'hint' },
          app.pipeline === 'ready' ? 'Ready to review' :
          app.pipeline === 'drafting' ? 'Writing…' :
          app.pipeline === 'error' ? 'Needs a retry' : '')
      )
    )
  );
}

function dueText(iso) {
  const today = new Date().toISOString().slice(0, 10);
  if (iso < today) return 'Overdue';
  if (iso === today) return 'Due today';
  const [y, m, d] = iso.split('-').map(Number);
  return `Due ${new Date(y, m - 1, d).toLocaleDateString('en-CA', {month: 'short', day: 'numeric'})}`;
}

async function copy(text) {
  try { await navigator.clipboard.writeText(text); toast('Copied'); } catch (e) { toast(`Couldn’t copy: ${e.message}`, 'bad'); }
}

export function followupsCard(items, refresh) {
  if (!items.length) return null;
  const rows = items.map(item => {
    const done = h('button', {class: 'btn btn-ghost btn-sm', type: 'button'}, icon('check', 14), 'Done');
    done.addEventListener('click', () => busy(done, async () => {
      try {
        await api.post(`/applications/${encodeURIComponent(item.app_id)}/followups/${encodeURIComponent(item.key)}/done`, {});
        toast('Marked done');
        refresh();
      } catch (e) { toast(e.message, 'bad'); }
    }));
    const copyBtn = h('button', {class: 'btn btn-secondary btn-sm', type: 'button'}, 'Copy');
    copyBtn.addEventListener('click', () => copy(item.text));
    const isReview = item.key === 'review';
    return h('div', {class: 'todo-row'},
      h('div', {class: 'row spread'},
        h('div', {}, h('strong', {}, item.label), ` — ${item.title} at ${item.company}`,
          h('div', {class: 'hint'}, dueText(item.due))),
        h('div', {class: 'row'},
          isReview ? null : copyBtn,
          h('a', {class: 'btn btn-ghost btn-sm', href: `#/app/${encodeURIComponent(item.app_id)}`}, 'Open'),
          done)),
      isReview ? h('p', {class: 'hint'}, item.text)
        : h('details', {}, h('summary', {class: 'hint'}, 'Show the message'), h('pre', {style: 'white-space:pre-wrap'}, item.text)));
  });
  return h('div', {class: 'card'},
    h('h2', {class: 'card-title'}, 'To do'),
    h('p', {class: 'card-sub'}, 'Small things that keep applications moving. Groundwork drafts the wording; you send it.'),
    rows);
}
