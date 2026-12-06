import { api } from '../api.js';
import { h, icon, toast, busy, fmtDate, statusPill } from '../dom.js';

// Shared pieces for Gmail replies: shown on Home (what needs you) and on each application (its emails).

export const KIND_LABEL = {
  received: 'Application received', viewed: 'Application viewed', assessment: 'Assessment',
  interview: 'Interview request', rejected: 'Not moving forward', offer: 'Offer'
};
const KIND_CLASS = {received: 'st-applied', viewed: 'st-drafted', assessment: 'st-screen', interview: 'st-interview',
  rejected: 'st-rejected', offer: 'st-offer'};
export const STATUS_WORD = {drafted: 'Drafted', applied: 'Applied', screen: 'Screening', interview: 'Interview',
  offer: 'Offer', rejected: 'Rejected', 'not-pursuing': 'Not pursuing'};

export function kindPill(kind, screen) {
  const label = kind === 'interview' && screen ? 'Screening call' : (KIND_LABEL[kind] || kind);
  return h('span', {class: `pill ${KIND_CLASS[kind] || ''}`}, label);
}

function gmailLink(item) {
  // Opens Gmail's own search for this message in a new tab, so the person can read the whole thing.
  const q = `from:${item.from_addr} subject:"${(item.subject || '').replace(/"/g, '')}"`;
  return h('a', {class: 'btn btn-ghost btn-sm', href: `https://mail.google.com/mail/u/0/#search/${encodeURIComponent(q)}`,
    target: '_blank', rel: 'noopener'}, icon('external', 14), 'Open in Gmail');
}

/** One reply that needs a decision. `apps` is the application list (summaries); `onDone` re-renders. */
export function replyRow(item, apps, onDone) {
  const when = fmtDate((item.received || '').slice(0, 10));
  const who = item.from_name || item.from_addr;
  const about = item.app
    ? h('a', {class: 'mail-about', href: `#/app/${encodeURIComponent(item.app.id)}`},
        `${item.app.title}${item.app.company ? ' · ' + item.app.company : ''}`, ' ', statusPill(item.app.status))
    : null;

  const dismiss = h('button', {class: 'btn btn-ghost btn-sm', type: 'button'}, 'Dismiss');
  dismiss.addEventListener('click', () => busy(dismiss, async () => {
    try { await api.post(`/mail/${encodeURIComponent(item.id)}/dismiss`, {}); onDone(); }
    catch (e) { toast(e.message, 'bad'); }
  }));

  let actions;
  if (item.app_id && item.suggested) {
    const yes = h('button', {class: 'btn btn-primary btn-sm', type: 'button'}, icon('check', 14),
      `Move to ${STATUS_WORD[item.suggested] || item.suggested}`);
    yes.addEventListener('click', () => busy(yes, async () => {
      try {
        await api.post(`/mail/${encodeURIComponent(item.id)}/accept`, {});
        toast(`Moved to ${STATUS_WORD[item.suggested] || item.suggested}`);
        onDone();
      } catch (e) { toast(e.message, 'bad'); }
    }));
    actions = [yes, dismiss];
  } else {
    const options = (apps || []).filter(a => a.title || a.company);
    const sel = h('select', {class: 'compact', 'aria-label': 'Which application is this about?'},
      h('option', {value: ''}, options.length ? 'Which application?' : 'No applications yet'),
      options.map(a => h('option', {value: a.id}, `${a.title || 'Untitled'}${a.company ? ' · ' + a.company : ''}`)));
    const link = h('button', {class: 'btn btn-secondary btn-sm', type: 'button', disabled: 'disabled'}, 'Link');
    sel.addEventListener('change', () => { link.disabled = !sel.value; });
    link.addEventListener('click', () => busy(link, async () => {
      try { await api.post(`/mail/${encodeURIComponent(item.id)}/link`, {app_id: sel.value}); onDone(); }
      catch (e) { toast(e.message, 'bad'); }
    }));
    actions = [sel, link, dismiss];
  }

  return h('div', {class: 'mail-row'},
    h('div', {class: 'mail-main'},
      h('div', {class: 'mail-top'}, kindPill(item.kind, item.screen), h('span', {class: 'mail-from'}, who),
        h('span', {class: 'mail-date'}, when)),
      h('div', {class: 'mail-subject'}, item.subject || '(no subject)'),
      item.snippet ? h('div', {class: 'mail-snippet'}, item.snippet) : null,
      about ? h('div', {class: 'mail-about-line'}, h('span', {class: 'muted small'}, 'About '), about)
            : h('div', {class: 'mail-about-line muted small'}, 'Groundwork couldn’t tell which application this is about.')),
    h('div', {class: 'mail-actions'}, ...actions, gmailLink(item)));
}

/** A compact, read-only line for the application page. */
export function historyRow(item) {
  return h('div', {class: 'mail-row compact'},
    h('div', {class: 'mail-main'},
      h('div', {class: 'mail-top'}, kindPill(item.kind, item.screen), h('span', {class: 'mail-from'}, item.from_name || item.from_addr),
        h('span', {class: 'mail-date'}, fmtDate((item.received || '').slice(0, 10)))),
      h('div', {class: 'mail-subject'}, item.subject || '(no subject)'),
      item.snippet ? h('div', {class: 'mail-snippet'}, item.snippet) : null),
    h('div', {class: 'mail-actions'}, gmailLink(item)));
}

/** Runs a Gmail check and waits for it. Resolves to the job result; throws with a readable message. */
export async function checkNow() {
  const {job} = await api.post('/gmail/check', {});
  for (let i = 0; i < 180; i++) {
    await new Promise(r => setTimeout(r, 1000));
    const j = await api.get(`/jobs/${job}`);
    if (j.state === 'done') return j.result || {};
    if (j.state === 'error') throw new Error(j.error || 'The Gmail check failed.');
  }
  throw new Error('The Gmail check is taking a long time. It will keep going in the background.');
}

export function foundMessage(r) {
  if (!r.new) return 'Checked Gmail. Nothing new about your applications.';
  return `Found ${r.new} new ${r.new === 1 ? 'reply' : 'replies'}` + (r.needs_you ? `, ${r.needs_you} for you to look at.` : '.');
}
