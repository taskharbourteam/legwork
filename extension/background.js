// Groundwork job finder: looks through the person's saved job searches in their own Chrome, at a person's pace,
// and hands new postings to Groundwork running on this computer. Groundwork decides what to open; this only browses.

importScripts('readers.js', 'employers.js');

const SERVER = 'http://127.0.0.1:8787';
const VERSION = chrome.runtime.getManifest().version;
const LOAD_TIMEOUT = 60000;    // longest wait for a page to start showing (Job Bank can take 20 seconds or more)
const READ_WITHIN = 30000;     // how long to keep checking a page for jobs before taking what's there
const SEARCH_BUDGET = 12 * 60000;  // most time to spend on one saved search
const RELOAD_GAP = 3 * 60000;

let running = false;

// ---- talking to Groundwork -------------------------------------------------------------------------------

async function call(method, path, body) {
  const res = await fetch(SERVER + path, {
    method,
    headers: body ? {'Content-Type': 'application/json'} : {},
    body: body ? JSON.stringify(body) : undefined,
    signal: AbortSignal.timeout(20000),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || `Groundwork answered ${res.status}`);
  return data;
}

// A short activity log sent to Groundwork, so a problem can be traced without opening Chrome's tools.
const logQueue = [];
let logSending = false;
function log(msg) {
  logQueue.push(`${VERSION} ${msg}`);
  sendLog();
}
async function sendLog() {
  if (logSending || !logQueue.length) return;
  logSending = true;
  try {
    await call('POST', '/api/ext/log', {lines: logQueue.splice(0, 50)});
  } catch (e) { /* Groundwork isn't running; the lines are dropped */ }
  logSending = false;
  if (logQueue.length) setTimeout(sendLog, 1000);
}

async function say(status, extra = {}) {
  await chrome.storage.local.set({status, statusAt: Date.now(), ...extra});
}

async function progress(status) {
  await say(status);
  try { await call('POST', '/api/ext/run', {event: 'progress', status}); } catch (e) { /* not essential */ }
}

// ---- pacing --------------------------------------------------------------------------------------------

const sleep = ms => new Promise(r => setTimeout(r, ms));
const between = ([lo, hi]) => sleep(lo + Math.random() * (hi - lo));

function withTimeout(promise, ms, message) {
  let timer;
  const late = new Promise((_, reject) => { timer = setTimeout(() => reject(new Error(message)), ms); });
  return Promise.race([promise, late]).finally(() => clearTimeout(timer));
}

// Chrome stops an idle extension after 30 seconds; a run takes longer, so keep it awake while it lasts.
let keepAlive = null;
function stayAwake(on) {
  if (on && !keepAlive) keepAlive = setInterval(() => chrome.runtime.getPlatformInfo(() => {}), 20000);
  if (!on && keepAlive) { clearInterval(keepAlive); keepAlive = null; }
}

// ---- tabs ----------------------------------------------------------------------------------------------

async function closeLeftovers() {
  // Work tabs left behind when Chrome stopped an earlier look part-way (the extension reloaded, say).
  try {
    for (const g of await chrome.tabGroups.query({title: 'Groundwork'})) {
      const ids = (await chrome.tabs.query({groupId: g.id})).map(t => t.id);
      if (ids.length) await chrome.tabs.remove(ids);
    }
  } catch (e) { /* nothing to tidy */ }
}

async function workTabs() {
  // Two background tabs, grouped under "Groundwork", so it is clear what they are.
  await closeLeftovers();
  const win = await chrome.windows.getLastFocused({windowTypes: ['normal']}).catch(() => null);
  const opts = {active: false, url: 'about:blank'};
  if (win) opts.windowId = win.id;
  const list = await chrome.tabs.create(opts);
  const post = await chrome.tabs.create(opts);
  for (const t of [list, post]) {
    try { await chrome.tabs.update(t.id, {autoDiscardable: false}); } catch (e) { /* older Chrome */ }
  }
  try {
    const group = await chrome.tabs.group({tabIds: [list.id, post.id], createProperties: win ? {windowId: win.id} : {}});
    // Left open: Chrome freezes tabs in a collapsed group, and a frozen page can't be read.
    await chrome.tabGroups.update(group, {title: 'Groundwork', color: 'orange', collapsed: false});
  } catch (e) { /* grouping is a nicety */ }
  return {list: list.id, post: post.id};
}

async function freshTab(tabs, key) {
  // Swaps a work tab that stopped responding for a new one in the same group.
  const old = await chrome.tabs.get(tabs[key]).catch(() => null);
  const opts = {active: false, url: 'about:blank'};
  if (old) opts.windowId = old.windowId;
  const t = await chrome.tabs.create(opts);
  try { await chrome.tabs.update(t.id, {autoDiscardable: false}); } catch (e) { /* older Chrome */ }
  if (old && old.groupId > -1) {
    try { await chrome.tabs.group({tabIds: [t.id], groupId: old.groupId}); } catch (e) { /* grouping is a nicety */ }
  }
  try { await chrome.tabs.remove(tabs[key]); } catch (e) { /* already closed */ }
  tabs[key] = t.id;
}

async function closeTabs(tabs) {
  for (const id of Object.values(tabs || {})) {
    try { await chrome.tabs.remove(id); } catch (e) { /* already closed */ }
  }
}

async function waitShown(tabId, before, reloading = false) {
  // Waits until the tab has started showing the new page. Readers start while it is still loading: Chrome can
  // freeze a background tab soon after its page finishes, and some boards (Job Bank) take minutes to finish.
  const t0 = Date.now();
  let sawLoading = false;
  await sleep(300);
  while (Date.now() - t0 < LOAD_TIMEOUT) {
    const tab = await chrome.tabs.get(tabId);
    if (tab.status === 'loading') sawLoading = true;
    if (!tab.pendingUrl && tab.url && tab.url !== 'about:blank' && (sawLoading || (!reloading && tab.url !== before))) return;
    await sleep(250);
  }
  const tab = await chrome.tabs.get(tabId);
  if (tab.pendingUrl || tab.status !== 'complete' || tab.url === 'about:blank') throw new Error('The page didn’t load');
}

async function go(tabId, url) {
  const before = (await chrome.tabs.get(tabId)).url;
  await chrome.tabs.update(tabId, {url});
  await waitShown(tabId, before);
  await sleep(300 + Math.random() * 500);
}

async function refresh(tabId) {
  // A frozen page only wakes up when it loads again.
  const before = (await chrome.tabs.get(tabId)).url;
  await chrome.tabs.reload(tabId);
  await waitShown(tabId, before, true);
  await sleep(300);
}

async function inject(tabId, func, args, immediately, ms) {
  const job = chrome.scripting.executeScript({target: {tabId}, func, args, injectImmediately: immediately});
  try {
    const [res] = await withTimeout(job, ms, 'STUCK');
    return res;
  } catch (e) {
    if (e.message !== 'STUCK') throw e;
    let how = '';
    try {
      const t = await chrome.tabs.get(tabId);
      how = ` (${t.status}${t.frozen ? ', frozen' : ''}${t.discarded ? ', discarded' : ''}, ${new URL(t.url || 'about:blank').hostname})`;
    } catch (e2) { /* tab gone */ }
    const err = new Error(`The page stopped responding${how}`);
    err.stuck = true;
    err.frozen = how.includes('frozen');
    throw err;
  }
}

async function run(tabId, func, args = []) {
  // While a page is still loading, read it straight away (injectImmediately). Once it has loaded, Chrome only
  // answers without that setting. A page Chrome has frozen is loaded again, then read while it loads.
  let tab = await chrome.tabs.get(tabId);
  if (tab.frozen) {
    log(`waking a frozen page (${new URL(tab.url || 'about:blank').hostname})`);
    await refresh(tabId);
    tab = await chrome.tabs.get(tabId);
  }
  let immediately = tab.status === 'loading';
  for (let attempt = 0; ; attempt++) {
    try {
      const res = await inject(tabId, func, args, immediately, immediately ? 15000 : 8000);
      if (res && res.error) throw new Error(res.error.message || String(res.error));
      return res ? res.result : undefined;
    } catch (e) {
      if (!e.stuck || attempt >= 2) throw e;
      log(`retrying a read: ${e.message}`);
      if (e.frozen || attempt === 1) {
        await refresh(tabId);
        immediately = true;
      } else {
        immediately = !immediately;
      }
    }
  }
}

async function poll(tabId, func, args = [], within = READ_WITHIN) {
  // Asks a reader again every half second until it's ready, then once more with final = true.
  const t0 = Date.now();
  for (;;) {
    const final = Date.now() - t0 > within;
    const res = await run(tabId, func, [...args, final]);
    if (!res || !res.wait) return res;
    if (final) return null;
    await sleep(500);
  }
}

// ---- one look through the saved searches ---------------------------------------------------------------

async function readPosting(tabs, reader, job) {
  // Reads one job's posting: on LinkedIn by clicking its card in the list, elsewhere by opening its page.
  if (reader.clickToOpen) {
    const id = job.id.split(':')[1];
    let res = await poll(tabs.list, linkedInClick, [id, 'scroll'], 15000);
    if (res && !res.error && !res.already) {
      await sleep(400 + Math.random() * 600);
      res = await poll(tabs.list, linkedInClick, [id, 'click'], 15000);
    }
    if (!res || res.error) return res || {error: 'The job didn’t open'};
    const data = await poll(tabs.list, linkedInRead, [id, res.mark, !!res.already], 15000);
    if (!data || data.error) return data || {error: 'The job didn’t open'};
    await sleep(700);                       // let the rest of the description arrive, then read it again
    const again = await run(tabs.list, linkedInRead, [id, '', true, true]);
    return again && !again.error && (again.text || '').length >= (data.text || '').length ? again : data;
  }
  if (!job.url) return {error: 'No link to the posting'};
  let allowed = false;
  try { allowed = await chrome.permissions.contains({origins: [new URL(job.url).origin + '/*']}); } catch (e) { /* bad link */ }
  if (!allowed) return {error: 'The posting is on the employer’s own site, which Groundwork doesn’t open; it used the summary instead'};
  await go(tabs.post, job.url);
  if (reader.idInUrl) {
    const tab = await chrome.tabs.get(tabs.post);
    if (!String(tab.url || '').includes(job.id.split(':')[1])) {
      return {error: 'The board showed a different page (the posting may have been taken down)'};
    }
  }
  return (await poll(tabs.post, reader.posting, [], reader.postWithin || 20000)) || {error: 'The posting didn’t show'};
}

async function lookThroughSearch(tabs, search, cfg, summary) {
  if (EMPLOYER_BOARDS.includes(search.board)) return lookThroughEmployer(search, cfg, summary);
  const reader = READERS[search.board];
  if (!reader) return;
  const label = search.name;
  const deadline = Date.now() + SEARCH_BUDGET;
  let opened = 0, listed = 0, fresh = 0, failedInARow = 0;
  await progress(`Looking at ${label}`);
  await go(tabs.list, search.url);
  for (let page = 1; page <= cfg.max_pages; page++) {
    const res = await poll(tabs.list, reader.list, [], reader.listWithin || READ_WITHIN);
    if (!res) throw new Error('the page didn’t answer');
    if (res.stop || (res.error && !res.cards.length)) throw new Error(res.error);
    listed += res.cards.length;
    log(`${label} page ${page}: ${res.cards.length} jobs${res.next ? ', more after' : ''}`);
    const r = await call('POST', '/api/ext/cards', {
      board: search.board, search: label, cards: res.cards, max_open: Math.max(0, cfg.max_open - opened),
    });
    fresh += r.new || 0;
    for (const job of r.open) {
      if (Date.now() > deadline) break;
      await between(cfg.pace_ms);
      await progress(`Reading ${label} (${opened + 1})`);
      let data;
      try {
        data = await readPosting(tabs, reader, job);
      } catch (e) {
        data = {error: e.message};
        if (e.stuck && !reader.clickToOpen) await freshTab(tabs, 'post');
      }
      if (data && data.error) log(`${job.id}: ${data.error}`);
      await call('POST', '/api/ext/posting', {id: job.id, ...(data || {})});
      opened++;
      if (data && data.stop) throw new Error(data.error);
      failedInARow = data && data.error ? failedInARow + 1 : 0;
      if (failedInARow >= 4) throw new Error('four postings in a row wouldn’t open, so Groundwork stopped here for now');
    }
    if (Date.now() > deadline) {
      summary.errors.push(`${label}: the site was slow, so Groundwork stopped after ${opened} job${opened === 1 ? '' : 's'}`);
      break;
    }
    if (!res.next || page === cfg.max_pages || opened >= cfg.max_open) break;
    await between(cfg.page_pause_ms);
    if (reader.paging === 'url' && typeof res.next === 'string') {
      await go(tabs.list, res.next);
    } else if (reader.paging === 'click') {
      const clicked = await run(tabs.list, reader.more);
      if (!clicked) break;
      const moved = await poll(tabs.list, reader.moved, [clicked.mark], reader.movedWithin || 20000);
      if (!moved || !moved.ok) break;
      await sleep(800);
    } else {
      break;
    }
  }
  summary.searches.push({name: label, listed, new: fresh, read: opened});
  summary.new += fresh;
  summary.read += opened;
}

async function lookThroughEmployer(search, cfg, summary) {
  const label = search.name;
  await progress(`Looking at ${label}`);
  const { jobs } = await employerJobs(search);
  log(`${label}: ${jobs.length} jobs on the careers site`);
  let opened = 0, fresh = 0, listed = jobs.length;
  for (let i = 0; i < jobs.length; i += 50) {
    const batch = jobs.slice(i, i + 50).map(j => ({
      job_id: j.job_id,
      url: j.url,
      title: j.title,
      company: j.company,
      location: j.location,
      posted: j.posted,
      posted_text: j.posted_text || '',
      card: j.card,
      pay: j.pay
    }));
    const r = await call('POST', '/api/ext/cards', {
      board: search.board,
      search: label,
      cards: batch,
      max_open: Math.max(0, cfg.max_open - opened)
    });
    fresh += r.new || 0;
    for (const o of r.open || []) {
      const jobId = o.id;
      const job = jobs.find(j => `${search.board}:${j.job_id}` === jobId);
      if (!job) continue;
      await between([1500, 3500]);
      await progress(`Reading ${label} (${opened + 1})`);
      let data;
      try {
        data = job.text ? { text: job.text } : await employerPosting(search, job);
      } catch (e) {
        data = { error: e.message };
      }
      if (data.error) log(`${jobId}: ${data.error}`);
      await call('POST', '/api/ext/posting', {
        id: jobId,
        text: data.text || '',
        title: job.title,
        company: job.company,
        location: job.location,
        url: job.url,
        posted: data.posted || job.posted,
        pay: job.pay,
        ...(data.error ? { error: data.error } : {})
      });
      opened++;
    }
  }
  summary.searches.push({ name: label, listed, new: fresh, read: opened });
  summary.new += fresh;
  summary.read += opened;
}

async function readRequested(tabs, items) {
  // Jobs the person asked Groundwork to check, whose postings haven't been read yet.
  for (const item of items) {
    const reader = READERS[item.board];
    if (!reader || !item.url) continue;
    let data;
    try {
      await go(tabs.post, item.url);
      data = reader.clickToOpen
        ? await poll(tabs.post, linkedInRead, [item.id.split(':')[1], '', true], 20000)
        : await poll(tabs.post, reader.posting, [], reader.postWithin || 20000);
      data = data || {error: 'The posting didn’t show'};
    } catch (e) {
      data = {error: e.message};
    }
    await call('POST', '/api/ext/posting', {id: item.id, ...(data || {})});
    await between([2000, 4000]);
  }
}

async function look(cfg, {scheduled}) {
  if (running) return;
  running = true;
  stayAwake(true);
  const summary = {searches: [], new: 0, read: 0, errors: []};
  let tabs = null;
  try {
    log(`look starting (${scheduled ? 'searches' : 'requested jobs only'})`);
    if (scheduled) await call('POST', '/api/ext/run', {event: 'start', version: VERSION, status: 'Starting'});
    tabs = await workTabs();
    if (cfg.fetch && cfg.fetch.length) await readRequested(tabs, cfg.fetch);
    if (scheduled) {
      for (const search of cfg.searches) {
        try {
          await lookThroughSearch(tabs, search, cfg, summary);
        } catch (e) {
          summary.errors.push(`${search.name}: ${e.message}`);
          log(`${search.name}: stopped: ${e.message}`);
        }
        await between(cfg.page_pause_ms);
      }
    }
  } catch (e) {
    summary.errors.push(e.message);
    log(`look failed: ${e.message}`);
  } finally {
    await closeTabs(tabs);
    const status = summary.errors.length && !summary.read
      ? `Couldn’t finish: ${summary.errors[0]}`
      : `Found ${summary.new} new job${summary.new === 1 ? '' : 's'}, read ${summary.read}`;
    if (scheduled) {
      try { await call('POST', '/api/ext/run', {event: 'finish', status, summary, version: VERSION}); } catch (e) { /* offline */ }
    }
    log(`look finished: ${status}`);
    await say(status, {lastRun: Date.now()});
    stayAwake(false);
    running = false;
  }
}

async function maybeReload(cfg) {
  // When Groundwork has a newer copy of this extension on disk, reload to pick it up (between runs only).
  if (!cfg.latest || cfg.latest === VERSION || running) return false;
  const {reloadedAt = 0} = await chrome.storage.local.get('reloadedAt');
  if (Date.now() - reloadedAt < RELOAD_GAP) return false;
  await chrome.storage.local.set({reloadedAt: Date.now()});
  log(`reloading to pick up version ${cfg.latest}`);
  await sleep(1500);
  chrome.runtime.reload();
  return true;
}

async function tick() {
  if (running) return;
  let cfg;
  try {
    cfg = await call('GET', `/api/ext/config?v=${VERSION}&busy=0`);
  } catch (e) {
    await chrome.action.setBadgeText({text: 'off'});
    await chrome.action.setBadgeBackgroundColor({color: '#9aa0a6'});
    await say('Groundwork isn’t running on this computer', {connected: false});
    return;
  }
  await chrome.action.setBadgeText({text: ''});
  await chrome.storage.local.set({connected: true});
  if (await maybeReload(cfg)) return;
  if (!cfg.enabled) return;
  if (cfg.due && cfg.searches.length) {
    log('a look is due');
    await chrome.action.setBadgeText({text: '…'});
    await chrome.action.setBadgeBackgroundColor({color: '#F4A259'});
    await look(cfg, {scheduled: true});
    await chrome.action.setBadgeText({text: ''});
  } else if (cfg.fetch && cfg.fetch.length) {
    await look(cfg, {scheduled: false});
  }
}

// ---- wiring --------------------------------------------------------------------------------------------

function schedule() {
  chrome.alarms.create('tick', {periodInMinutes: 1, delayInMinutes: 0.2});
}

log('extension woke up');
chrome.runtime.onInstalled.addListener(d => { log(`installed (${d.reason})`); schedule(); });
chrome.runtime.onStartup.addListener(() => log('Chrome started'));
chrome.runtime.onSuspend.addListener(() => log(`Chrome is pausing the extension${running ? ' in the middle of a look' : ''}`));
self.addEventListener('unhandledrejection', e => log(`unexpected: ${(e.reason && e.reason.message) || e.reason}`));
self.addEventListener('error', e => log(`unexpected: ${e.message}`));
chrome.alarms.get('tick', a => { if (!a) schedule(); });
chrome.runtime.onStartup.addListener(schedule);
chrome.alarms.onAlarm.addListener(a => { if (a.name === 'tick') tick(); });

chrome.runtime.onMessage.addListener((msg, sender, reply) => {
  if (msg && msg.type === 'look-now') {
    (async () => {
      try {
        const cfg = await call('GET', `/api/ext/config?v=${VERSION}`);
        if (running) { reply({ok: true}); return; }
        if (!cfg.searches.length) { reply({ok: false, error: 'Add a job board search in Groundwork first.'}); return; }
        reply({ok: true});
        await look(cfg, {scheduled: true});
      } catch (e) {
        reply({ok: false, error: 'Groundwork isn’t running on this computer.'});
      }
    })();
    return true;
  }
  return false;
});
