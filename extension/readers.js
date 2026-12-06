// Functions that run inside job board pages. Chrome copies each one into the page on its own, so every function
// here must stand alone: no shared helpers, no outside variables. They only read the page, except where noted
// (clicking a job card, "Show more" or "Next", as a person would).
//
// None of them wait inside the page. Chrome slows timers in background tabs to as little as once a minute, and
// some boards (Job Bank) never finish loading, so the extension asks again every half second instead. A reader
// that isn't ready yet answers {wait: true}. Its last argument, `final`, is true on the last try, when it should
// return whatever it has.

/* exported READERS */

// ---- Job Bank (jobbank.gc.ca) ---------------------------------------------------------------------------

function jobBankList(final) {
  const body = (document.body || document.documentElement).innerText || '';
  const arts = document.querySelectorAll('article[id^="article-"]');
  if (!arts.length) {
    if (/no (jobs|results) (were )?found|\b0 results/i.test(body)) return {cards: [], next: false};
    return final ? {cards: [], next: false, error: 'No jobs showed on the Job Bank page'} : {wait: true};
  }
  const more = document.querySelector('#moreresultbutton');
  const total = parseInt(((document.querySelector('.results-summary') || {}).innerText || '').replace(/\D/g, ''), 10);
  const complete = more || document.readyState !== 'loading' || (total && arts.length >= Math.min(total, 25));
  if (!complete && !final) return {wait: true};
  const out = [];
  for (const art of arts) {
    const id = art.id.replace('article-', '');
    const q = s => ((art.querySelector(s) || {}).innerText || '').trim();
    const tele = q('.telework');
    let loc = q('.location').replace(/^Location\s*/i, '').trim();
    if (tele && !/on site/i.test(tele)) loc += ` (${tele})`;
    out.push({
      job_id: id,
      url: `https://www.jobbank.gc.ca/jobsearch/jobposting/${id}`,
      title: q('.noctitle'), company: q('.business'), location: loc,
      pay: q('.salary').replace(/^Salary\s*/i, ''), posted_text: q('.date'),
      card: art.innerText.replace(/[ \t]+/g, ' ').replace(/\n\s*\n+/g, '\n').slice(0, 1500),
    });
  }
  return {cards: out, next: !!(more && more.offsetParent !== null)};
}

function jobBankMore() {
  // Clicks "Show more results", as a person would. Returns how many jobs showed before.
  const more = document.querySelector('#moreresultbutton');
  if (!more || more.offsetParent === null) return false;
  const mark = document.querySelectorAll('article[id^="article-"]').length;
  more.scrollIntoView({block: 'center'});
  more.click();
  return {mark};
}

function jobBankMoved(mark, final) {
  const n = document.querySelectorAll('article[id^="article-"]').length;
  if (n > mark) return {ok: true};
  return final ? {ok: false} : {wait: true};
}

function jobBankPosting(final) {
  const desc = document.querySelector('[property="description"]');
  const title = document.querySelector('[property="title"], main h1');
  const done = document.readyState !== 'loading' || document.querySelector('#wb-info, footer');
  if (!final && (!desc || !title || !done)) return {wait: true};
  const main = document.querySelector('main') || document.body || document.documentElement;
  let text = main.innerText || '';
  const d = desc ? desc.textContent.replace(/[ \t]+/g, ' ').replace(/\n\s*\n+/g, '\n\n').trim() : '';
  const flat = s => s.replace(/\s+/g, ' ');
  if (d.length > 300 && !flat(text).includes(flat(d).slice(0, 80))) text += '\n\n' + d;
  for (const cut of ['Report a problem with this job posting', 'Job market information']) {
    const at = text.indexOf(cut);
    if (at > 500) text = text.slice(0, at);
  }
  // Screen-reader text and buttons that aren't part of the posting.
  text = text.split('\n').filter(l => !/^(You have successfully applied for this job through Job Bank!|Save to favourites|Actions)\s*$/.test(l.trim())).join('\n');
  const prop = p => ((document.querySelector(`[property="${p}"]`) || {}).innerText || '').trim();
  return {text, title: prop('title'), company: prop('hiringOrganization').split('\n')[0],
          posted: prop('datePosted').replace(/^Posted on\s*/i, '').split(/\s+by\s+/)[0]};
}

// ---- CareerBeacon --------------------------------------------------------------------------------------

function careerBeaconList(final) {
  const idOf = a => ((a.getAttribute('href') || '').match(/\/en\/job\/(\d+)/) || [])[1];
  const links = [...document.querySelectorAll('a[href*="/en/job/"]')].filter(idOf);
  if (!links.length) {
    const body = (document.body || document.documentElement).innerText || '';
    if (/no (jobs|results)|0 jobs|didn.t find any/i.test(body)) return {cards: [], next: ''};
    return final ? {cards: [], next: '', error: 'No jobs showed on the CareerBeacon page'} : {wait: true};
  }
  if (!final && document.readyState === 'loading' && !document.querySelector('footer')) return {wait: true};
  const seen = new Set();
  const out = [];
  for (const a of links) {
    const id = idOf(a);
    if (seen.has(id)) continue;
    seen.add(id);
    let card = a;
    while (card.parentElement && card.parentElement !== document.body &&
           new Set([...card.parentElement.querySelectorAll('a[href*="/en/job/"]')].map(idOf)).size === 1) {
      card = card.parentElement;
    }
    const q = s => ((card.querySelector(s) || {}).innerText || '').trim();
    const lines = card.innerText.split('\n').map(s => s.trim()).filter(Boolean);
    const age = lines.find(l => /^(today|yesterday|new)$|\bago\b|^\d+\s*(day|hour|minute)s?\b/i.test(l)) || '';
    const href = new URL(a.getAttribute('href'), location.href);
    out.push({
      job_id: id, url: href.origin + href.pathname,
      title: ((card.querySelector('strong') || a).innerText || '').trim(),
      company: q('.name'), location: q('.location'), posted_text: age,
      card: [...new Set(lines)].join('\n').slice(0, 1500),
    });
  }
  const next = [...document.querySelectorAll('a[href*="page="]')].find(x => /^next\b/i.test(x.innerText.trim()));
  return {cards: out, next: next ? next.href : ''};
}

// A posting page that describes itself in JSON-LD (CareerBeacon, and most company career sites).
function structuredPosting(final) {
  const items = [...document.querySelectorAll('script[type="application/ld+json"]')].flatMap(s => {
    try {
      const j = JSON.parse(s.textContent);
      return Array.isArray(j) ? j : (j['@graph'] || [j]);
    } catch (e) { return []; }
  });
  const jp = items.find(x => x && (x['@type'] === 'JobPosting' || (Array.isArray(x['@type']) && x['@type'].includes('JobPosting'))));
  const body = ((document.querySelector('main') || document.body || document.documentElement).innerText || '').trim();
  if (!jp) {
    if (!final && (body.length < 2500 || (document.readyState === 'loading' && !document.querySelector('footer')))) return {wait: true};
    return {text: body};
  }
  const toText = html => {
    const t = document.createElement('textarea');
    t.innerHTML = String(html || '')
      .replace(/<\s*br\s*\/?>/gi, '\n').replace(/<\s*li[^>]*>/gi, '\n- ')
      .replace(/<\/\s*(p|div|h[1-6]|ul|ol|li|tr)\s*>/gi, '\n').replace(/<[^>]+>/g, ' ');
    return t.value.replace(/[ \t ]+/g, ' ').replace(/\n\s*\n\s*(\n\s*)+/g, '\n\n').trim();
  };
  const name = o => (o && (o.name || o)) || '';
  const locs = (Array.isArray(jp.jobLocation) ? jp.jobLocation : [jp.jobLocation]).filter(Boolean).map(l => {
    const a = l.address || {};
    return [a.addressLocality, a.addressRegion].filter(Boolean).join(', ');
  }).filter(Boolean);
  let loc = locs.join('; ');
  if (/TELECOMMUTE/i.test(String(jp.jobLocationType || ''))) loc = loc ? `${loc} (Remote)` : 'Remote';
  let pay = '';
  const s = jp.baseSalary;
  if (s && s.value) {
    const v = s.value;
    const lo = v.minValue || v.value, hi = v.maxValue;
    const unit = {HOUR: 'an hour', YEAR: 'a year', MONTH: 'a month', WEEK: 'a week', DAY: 'a day'}[String(v.unitText || '').toUpperCase()] || '';
    if (lo) pay = `$${lo}${hi && hi !== lo ? `–$${hi}` : ''} ${unit}`.trim();
  }
  let posted = '';
  if (jp.datePosted) {
    const d = new Date(jp.datePosted);
    if (!isNaN(d)) {
      const p = n => String(n).padStart(2, '0');
      posted = /T\d/.test(jp.datePosted)
        ? `${d.getFullYear()}-${p(d.getMonth() + 1)}-${p(d.getDate())}T${p(d.getHours())}:${p(d.getMinutes())}:00`
        : String(jp.datePosted).slice(0, 10);
    }
  }
  const desc = toText(jp.description);
  const head = [jp.title, name(jp.hiringOrganization), loc, pay].filter(Boolean).join('\n');
  return {text: `${head}\n\n${desc.length > 300 ? desc : body}`, title: String(jp.title || '').trim(),
          company: String(name(jp.hiringOrganization) || ''), location: loc, pay, posted};
}

// ---- CareerHound -----------------------------------------------------------------------------------------

function careerHoundList(final) {
  const arts = document.querySelectorAll('article[data-job-id]');
  if (!arts.length) {
    const body = (document.body || document.documentElement).innerText || '';
    if (/no jobs found|\b0 jobs/i.test(body)) return {cards: [], next: false};
    return final ? {cards: [], next: false, error: 'No jobs showed on the CareerHound page'} : {wait: true};
  }
  const out = [];
  for (const art of arts) {
    // Read by element, not by line: a background tab may not have laid the card out yet.
    const txt = el => (el ? el.textContent : '').replace(/\s+/g, ' ').trim();
    const a = [...art.querySelectorAll('a[href]')].find(x => !/careerhound\.io$/.test(x.hostname));
    const title = txt(art.querySelector('[data-testid="job-card-title"]'));
    const ps = [...art.querySelectorAll('p')].map(txt).filter(t => t && t !== title);
    const company = ps.find(t => t.length < 80) || '';
    const desc = ps.reduce((x, y) => (y.length > x.length ? y : x), '');
    const badges = [...art.querySelectorAll('[data-slot="badge"]')].map(txt).filter(Boolean);
    const pay = badges.find(t => /\$\s?\d/.test(t)) || ps.find(t => /\$\s?\d/.test(t) && t.length < 60) || '';
    const place = (desc.match(/\s[-–]\s([A-Z][\w.' ]+?,\s?[A-Z]{2})\b/) || [])[1] || '';
    const remote = badges.find(t => /^(remote|hybrid)$/i.test(t)) || '';
    out.push({
      job_id: art.getAttribute('data-job-id'), url: a ? a.href : '', title, company,
      location: [place, remote ? `(${remote})` : ''].filter(Boolean).join(' '),
      pay, posted_text: txt(art.querySelector('[data-job-age]')),
      card: [title, company, badges.join(' · '), desc].filter(Boolean).join('\n').slice(0, 1500),
    });
  }
  return {cards: out, next: false};
}

// ---- LinkedIn ------------------------------------------------------------------------------------------

function linkedInList(final) {
  if (/^\/(login|authwall|checkpoint|uas)/.test(location.pathname)) {
    return {cards: [], next: false, stop: true,
            error: 'LinkedIn asked you to sign in or confirm it is you. Open LinkedIn in Chrome, sign in, then look again.'};
  }
  const els = document.querySelectorAll('[componentkey^="job-card-component-ref-"]');
  if (!els.length) {
    const body = (document.body || document.documentElement).innerText || '';
    if (/No matching jobs found|no results/i.test(body)) return {cards: [], next: false};
    return final ? {cards: [], next: false, error: 'No jobs showed on the LinkedIn page'} : {wait: true};
  }
  const seen = new Set();
  const out = [];
  for (const el of els) {
    const id = el.getAttribute('componentkey').slice('job-card-component-ref-'.length);
    if (!/^\d+$/.test(id) || seen.has(id)) continue;
    seen.add(id);
    let lines = el.innerText.split('\n').map(s => s.trim()).filter(s => s && s !== '·')
      .map(l => l.replace(/^Selected,\s*/, '').replace(/\s*\(Verified job\)$/, ''));
    lines = lines.filter((l, i) => i === 0 || l !== lines[i - 1]);
    out.push({
      job_id: id, url: `https://www.linkedin.com/jobs/view/${id}/`,
      title: lines[0] || '', company: lines[1] || '', location: lines[2] || '',
      pay: lines.find(l => /\$\s?\d/.test(l)) || '', posted_text: lines.find(l => /\bago\b/.test(l)) || '',
      card: lines.join('\n').slice(0, 1500),
    });
  }
  const next = [...document.querySelectorAll('button')].find(b =>
    ((b.getAttribute('aria-label') || b.innerText || '').trim() === 'Next') && !b.disabled);
  return {cards: out, next: !!next};
}

function linkedInNext() {
  // Clicks "Next" under the results, as a person would. Returns the first job showing before.
  const first = document.querySelector('[componentkey^="job-card-component-ref-"]');
  const next = [...document.querySelectorAll('button')].find(b =>
    ((b.getAttribute('aria-label') || b.innerText || '').trim() === 'Next') && !b.disabled);
  if (!next) return false;
  next.scrollIntoView({block: 'center'});
  next.click();
  return {mark: first ? first.getAttribute('componentkey') : ''};
}

function linkedInMoved(mark, final) {
  const first = document.querySelector('[componentkey^="job-card-component-ref-"]');
  const now = first ? first.getAttribute('componentkey') : '';
  if (now && now !== mark) return {ok: true};
  return final ? {ok: false} : {wait: true};
}

// Opening a LinkedIn job takes two steps: click its card (as a person would), then read the pane that opens.
// The pane is the closest box around "About the job" with real text in it.
function linkedInClick(jobId, step, final) {
  if (/^\/(login|authwall|checkpoint|uas)/.test(location.pathname)) {
    return {error: 'LinkedIn asked you to sign in or confirm it is you.', stop: true};
  }
  if (!final && !document.querySelector('[componentkey^="job-card-component-ref-"]')) return {wait: true};
  const about = [...document.querySelectorAll('h2')].find(e => e.innerText.trim() === 'About the job');
  let pane = about;
  for (let i = 0; i < 12 && pane; i++) {
    if (pane.innerText.length > 600) break;
    pane = pane.parentElement;
  }
  const mark = pane ? pane.innerText.slice(0, 400) : '';
  const current = new URL(location.href).searchParams.get('currentJobId') || (location.pathname.match(/\/jobs\/view\/(\d+)/) || [])[1];
  const card = document.querySelector(`[componentkey="job-card-component-ref-${jobId}"]`);
  if (!card) return {error: 'The job wasn’t on this page'};
  if (current === jobId) return {mark, already: true};
  if (step === 'scroll') card.scrollIntoView({block: 'center'});
  else (card.closest('[role="button"]') || card.querySelector('[role="button"]') || card).click();
  return {mark, already: false};
}

function linkedInRead(jobId, mark, already, final) {
  const about = [...document.querySelectorAll('h2')].find(e => e.innerText.trim() === 'About the job');
  let pane = about;
  for (let i = 0; i < 12 && pane; i++) {
    if (pane.innerText.length > 600) break;
    pane = pane.parentElement;
  }
  const current = new URL(location.href).searchParams.get('currentJobId') || (location.pathname.match(/\/jobs\/view\/(\d+)/) || [])[1];
  const fresh = pane && (already || pane.innerText.slice(0, 400) !== mark);
  if (!pane || !fresh || current !== jobId) return final ? {error: 'The job didn’t open'} : {wait: true};
  let head = '';
  let el = pane;
  for (let i = 0; i < 10 && el; i++) {
    el = el.parentElement;
    if (!el) break;
    const before = el.innerText.split('About the job')[0] || '';
    if (before.length > 2000) break;
    if (/\bago\b/.test(before)) { head = before; break; }
  }
  const lines = head.split('\n').map(s => s.trim()).filter(Boolean);
  const meta = lines.find(l => /\bago\b/.test(l)) || '';
  return {
    text: `${lines.slice(0, 8).join('\n')}\n\n${pane.innerText}`.trim(),
    posted: (meta.match(/(\d+\s+\w+\s+ago)/) || [])[1] || '',
    location: meta.includes('·') ? meta.split('·')[0].trim() : '',
  };
}

const READERS = {
  // Job Bank's search page can take two minutes to show its jobs on a busy evening.
  jobbank: {list: jobBankList, more: jobBankMore, moved: jobBankMoved, posting: jobBankPosting, paging: 'click',
            idInUrl: true, listWithin: 150000, postWithin: 90000, movedWithin: 60000},
  careerbeacon: {list: careerBeaconList, posting: structuredPosting, paging: 'url', idInUrl: true},
  careerhound: {list: careerHoundList, posting: structuredPosting, paging: 'none'},
  linkedin: {list: linkedInList, more: linkedInNext, moved: linkedInMoved, paging: 'click', clickToOpen: true},
};
