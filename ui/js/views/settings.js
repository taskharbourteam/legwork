import { setupCard } from './setupui.js';
import { h, icon, toast, busy, fmtDate } from '../dom.js';
import { api } from '../api.js';
import { checkNow, foundMessage } from './mailui.js';
import { drawBoards } from './jobsui.js';

// Draft by gpt-oss:20b (u03-view-settings); reviewed and corrected by the coordinator:
// health shape ({ok, models}), model pickers filled from Ollama, full Settings body, layout.

function modelSelect(id, current, models) {
  const names = [...new Set([current, ...models].filter(Boolean))];
  return h('select', {id}, names.map(n => h('option', {value: n, selected: n === current ? 'selected' : null}, n)));
}

export async function render(page) {
  page.replaceChildren(h('div', {class: 'loader-card'}, h('div', {class: 'shimmer'}), h('div', {class: 'shimmer'})));

  let health, settings, gmail, boards;
  try {
    [health, settings, gmail, boards] = await Promise.all([api.get('/health'), api.get('/settings'), api.get('/gmail'),
      api.get('/discovery')]);
  } catch (e) {
    page.replaceChildren(h('div', {class: 'callout bad'}, icon('alert'), h('div', {}, `Couldn't load settings: ${e.message}`)));
    return;
  }

  const ok = !!(health.ollama && health.ollama.ok);
  const models = (health.ollama && health.ollama.models) || [];
  const statusLine = h('div', {class: 'status-pill ' + (ok ? 'ok' : 'bad')},
    h('span', {class: 'dot'}), ok ? 'Ollama is running' : 'Ollama isn’t running. Open the Ollama app, then refresh.');

  const urlInput = h('input', {id: 'ollama-url', type: 'text', value: settings.ollama_url || '', placeholder: 'http://127.0.0.1:11434', spellcheck: 'false'});
  const parserSel = modelSelect('parser-model', settings.parser_model, models);
  const writerSel = modelSelect('writer-model', settings.writer_model, models);
  const saveBtn = h('button', {class: 'btn btn-primary', type: 'button'}, 'Save settings');
  saveBtn.addEventListener('click', () => busy(saveBtn, async () => {
    try {
      await api.put('/settings', {...settings, ollama_url: urlInput.value.trim(), parser_model: parserSel.value, writer_model: writerSel.value});
      toast('Settings saved');
    } catch (e) { toast(e.message, 'bad'); }
  }));

  const aiCard = h('div', {class: 'card'},
    h('div', {class: 'row spread'}, h('h2', {class: 'card-title'}, 'Local AI'), statusLine),
    h('p', {class: 'card-sub'}, 'Groundwork uses Ollama on this Mac to read postings and write drafts. Your evidence and drafts are not sent anywhere, as long as the Ollama address below points at this computer.'),
    h('div', {class: 'stack'},
      h('label', {class: 'field'}, h('span', {}, 'Ollama address'), urlInput),
      h('div', {class: 'grid-2'},
        h('label', {class: 'field'}, h('span', {}, 'Model for reading postings'), parserSel),
        h('label', {class: 'field'}, h('span', {}, 'Model for writing'), writerSel)),
      h('p', {class: 'hint'}, models.length ? `Installed models: ${models.join(', ')}.` : 'No models found yet. Open Ollama and pull a model such as gpt-oss:20b.'),
      h('div', {}, saveBtn)));

  const dataCard = h('div', {class: 'card'},
    h('h2', {class: 'card-title'}, 'Your data'),
    h('p', {class: 'card-sub'}, 'Your evidence, applications and generated files live in this folder:'),
    h('code', {class: 'path'}, health.data_dir || ''),
    h('div', {class: 'row', style: 'margin-top:16px'},
      h('a', {class: 'btn btn-secondary', href: '/api/evidence/export?format=groundwork', download: ''}, icon('download'), 'Export evidence (Groundwork)'),
      h('a', {class: 'btn btn-ghost', href: '/api/evidence/export?format=jsonresume', download: ''}, icon('download'), 'Export as JSON Resume')));

  const privacyCard = h('div', {class: 'card soft'},
    h('h2', {class: 'card-title'}, 'Privacy'),
    h('ul', {class: 'ticks'},
      ['The AI runs on this computer with Ollama. Your evidence and drafts stay here.',
       'If you connect Gmail, Groundwork reads replies about your applications from Google, and keeps only the sender, subject, date and a short preview.',
       'If you add job board searches, Groundwork’s Chrome extension reads those search pages and the new postings in your own Chrome, and hands them only to Groundwork on this computer.',
       'Nothing is ever sent or submitted for you.']
        .map(t => h('li', {}, icon('check', 16), h('span', {}, t)))));

  const stopBtn = h('button', {class: 'btn btn-secondary', type: 'button'}, 'Stop Groundwork');
  let armed = false;
  stopBtn.addEventListener('click', async () => {
    if (!armed) { armed = true; stopBtn.textContent = 'Click again to stop'; setTimeout(() => { armed = false; stopBtn.textContent = 'Stop Groundwork'; }, 4000); return; }
    try { await api.post('/shutdown', {}); } catch (e) { /* the server may close before answering */ }
    page.replaceChildren(h('div', {class: 'card sun hero'}, h('div', {class: 'hero-text'},
      h('h2', {class: 'card-title'}, 'Groundwork has stopped'),
      h('p', {}, 'You can close this tab. Open Groundwork again whenever you want to pick up where you left off.'))));
  });
  const stopCard = h('div', {class: 'card'},
    h('div', {class: 'row spread'},
      h('div', {}, h('h2', {class: 'card-title'}, 'Finished for now?'),
        h('p', {class: 'card-sub'}, 'Groundwork keeps running quietly in the background. Stop it when you are done; your work is saved.')),
      stopBtn));

  const gmailCard = h('div', {class: 'card', id: 'gmail'});
  drawGmail(gmailCard, gmail);
  const boardsCard = h('div', {class: 'card', id: 'boards'});
  drawBoards(boardsCard, boards);

  const useModel = async (key, name) => {
    try {
      const current = await api.get('/settings');
      await api.put('/settings', {...current, [key]: name});
      toast(`Groundwork will use ${name}`);
    } catch (e) { toast(e.message, 'bad'); }
  };
  const machineCard = await setupCard(useModel);

  page.replaceChildren(
    h('header', {class: 'page-header'}, h('h1', {}, 'Settings'), h('p', {class: 'subtitle'}, 'Your local AI, job boards, Gmail, and where your data lives.')),
    machineCard, aiCard, boardsCard, gmailCard, dataCard, privacyCard, stopCard);
  if (location.hash.includes('gmail')) gmailCard.scrollIntoView({block: 'start'});
  if (location.hash.includes('boards')) boardsCard.scrollIntoView({block: 'start'});
}

// ---- Gmail ------------------------------------------------------------------------------------------

const GOOGLE_2SV = 'https://myaccount.google.com/signinoptions/twosv';
const GOOGLE_APP_PASSWORDS = 'https://myaccount.google.com/apppasswords';

function extLink(href, text) {
  return h('a', {class: 'btn btn-secondary btn-sm', href, target: '_blank', rel: 'noopener'}, text, icon('external', 14));
}

function when(iso) {
  if (!iso) return 'Not yet';
  const d = new Date(iso);
  if (isNaN(d)) return iso;
  const today = new Date().toDateString() === d.toDateString();
  const time = d.toLocaleTimeString('en-CA', {hour: 'numeric', minute: '2-digit'});
  return today ? `Today at ${time}` : `${fmtDate(iso.slice(0, 10))} at ${time}`;
}

function drawGmail(card, g, replacing = false) {
  const pill = h('div', {class: 'status-pill ' + (g.connected ? 'ok' : 'bad')}, h('span', {class: 'dot'}),
    g.connected ? 'Connected' : 'Not connected');
  const head = h('div', {class: 'row spread'}, h('h2', {class: 'card-title'}, 'Gmail'), pill);
  const sub = h('p', {class: 'card-sub'},
    'Groundwork can watch your Gmail for replies to your applications (receipts, interview requests, rejections, offers) and suggest tracker updates for you to accept. It only reads. It never sends, deletes, moves or marks anything as read.');

  if (g.connected && !replacing) {
    card.replaceChildren(head, sub, connectedView(card, g));
  } else {
    card.replaceChildren(head, sub, setupView(card, g, replacing));
  }
}

function setupView(card, g, replacing) {
  const address = h('input', {type: 'email', value: g.address || '', placeholder: 'name@gmail.com', autocomplete: 'email', spellcheck: 'false'});
  const pw = h('input', {type: 'password', placeholder: '16 letters from Google', autocomplete: 'off', spellcheck: 'false',
    'aria-describedby': 'pw-hint'});
  const err = h('div', {class: 'callout bad', role: 'alert', hidden: 'hidden'});
  const connect = h('button', {class: 'btn btn-primary', type: 'button'}, icon('mail', 16), replacing ? 'Save new app password' : 'Connect Gmail');
  connect.addEventListener('click', () => busy(connect, async () => {
    err.hidden = true;
    try {
      const state = await api.put('/gmail', {address: address.value.trim(), app_password: pw.value, auto_check: true, every_minutes: g.every_minutes || 60});
      pw.value = '';
      toast(`Gmail connected. ${state.inbox_count ?? ''} messages in your inbox.`.replace(' undefined', ''));
      drawGmail(card, state);
      runCheck(card);
    } catch (e) {
      err.replaceChildren(icon('alert'), h('div', {}, e.message));
      err.hidden = false;
    }
  }));
  [address, pw].forEach(el => el.addEventListener('keydown', e => { if (e.key === 'Enter') connect.click(); }));
  const cancel = replacing ? h('button', {class: 'btn btn-ghost', type: 'button'}, 'Cancel') : null;
  if (cancel) cancel.addEventListener('click', () => drawGmail(card, g));

  return h('div', {class: 'stack'},
    h('ol', {class: 'setup-steps'},
      h('li', {}, h('div', {},
        h('h3', {}, 'Turn on 2-Step Verification'),
        h('p', {}, 'Google only offers app passwords when 2-Step Verification is on. If it already is, skip ahead.'),
        extLink(GOOGLE_2SV, 'Open 2-Step Verification'))),
      h('li', {}, h('div', {},
        h('h3', {}, 'Create an app password for Groundwork'),
        h('p', {}, 'Type “Groundwork” as the app name and press Create. Google shows 16 letters in four groups. Copy them. Google shows them only once.'),
        extLink(GOOGLE_APP_PASSWORDS, 'Open App passwords'))),
      h('li', {}, h('div', {class: 'stack'},
        h('h3', {}, 'Paste it here'),
        h('div', {class: 'grid-2'},
          h('label', {class: 'field'}, h('span', {}, 'Gmail address'), address),
          h('label', {class: 'field'}, h('span', {}, 'App password'), pw)),
        h('p', {class: 'hint', id: 'pw-hint'}, `Groundwork checks it with Google, then keeps it in ${g.stored_in || 'a safe place on this computer'}. Spaces don’t matter.`),
        err,
        h('div', {class: 'row'}, connect, cancel)))),
    h('div', {class: 'callout info'}, icon('lock'), h('div', {},
      h('strong', {}, 'Good to know. '),
      'Work and school accounts, and accounts protected only by security keys or Advanced Protection, may not offer app passwords. ',
      'If you change your Google password, Google cancels your app passwords: make a new one and paste it here again. ',
      'You can remove access any time from the same App passwords page.')));
}

function connectedView(card, g) {
  const auto = h('input', {type: 'checkbox', id: 'gmail-auto', checked: g.auto_check ? 'checked' : null});
  const every = h('select', {class: 'compact', 'aria-label': 'How often'},
    [[30, 'every 30 minutes'], [60, 'every hour'], [120, 'every 2 hours'], [240, 'every 4 hours']]
      .map(([v, t]) => h('option', {value: v, selected: v === g.every_minutes ? 'selected' : null}, t)));
  const savePrefs = async () => {
    try { const s = await api.patch('/gmail', {auto_check: auto.checked, every_minutes: Number(every.value)}); toast(s.auto_check ? 'Gmail will be checked automatically' : 'Automatic checks are off'); }
    catch (e) { toast(e.message, 'bad'); }
  };
  auto.addEventListener('change', savePrefs);
  every.addEventListener('change', savePrefs);

  const check = h('button', {class: 'btn btn-primary', type: 'button'}, icon('refresh', 16), 'Check now');
  check.addEventListener('click', () => runCheck(card, check));
  const replace = h('button', {class: 'btn btn-secondary', type: 'button'}, 'Replace app password');
  replace.addEventListener('click', () => drawGmail(card, g, true));
  const disconnect = h('button', {class: 'btn btn-ghost', type: 'button'}, 'Disconnect');
  let armed = false;
  disconnect.addEventListener('click', async () => {
    if (!armed) { armed = true; disconnect.textContent = 'Click again to disconnect'; setTimeout(() => { armed = false; disconnect.textContent = 'Disconnect'; }, 4000); return; }
    try { drawGmail(card, await api.del('/gmail')); toast('Gmail disconnected. The app password was removed from this computer.'); }
    catch (e) { toast(e.message, 'bad'); }
  });

  return h('div', {},
    g.last_error ? h('div', {class: 'callout bad', role: 'alert', style: 'margin-bottom:16px'}, icon('alert'), h('div', {}, g.last_error)) : null,
    h('dl', {class: 'kv'},
      h('dt', {}, 'Account'), h('dd', {}, g.address),
      h('dt', {}, 'Last checked'), h('dd', {}, when(g.last_check) + (g.last_check ? ` · ${g.last_found} new` : '')),
      h('dt', {}, 'Waiting for you'), h('dd', {}, g.waiting ? h('a', {href: '#/home'}, `${g.waiting} ${g.waiting === 1 ? 'reply' : 'replies'} on Home`) : 'Nothing'),
      h('dt', {}, 'App password'), h('dd', {}, `Kept in ${g.stored_in}`)),
    h('div', {class: 'toggle-row'}, h('label', {class: 'toggle-row', for: 'gmail-auto'}, auto, 'Check Gmail automatically'), every,
      h('span', {class: 'hint'}, 'while Groundwork is running.')),
    h('div', {class: 'row', style: 'margin-top:16px'}, check, replace, disconnect));
}

async function runCheck(card, button) {
  const go = async () => {
    try { toast(foundMessage(await checkNow())); }
    catch (e) { toast(e.message, 'bad'); }
    try { drawGmail(card, await api.get('/gmail')); } catch { /* keep what is shown */ }
  };
  if (button) return busy(button, go);
  return go();
}
