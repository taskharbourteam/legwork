/* exported EMPLOYER_BOARDS, employerJobs, employerPosting */
// Employers' own careers sites on five applicant-tracking systems. Their public job feeds are read with fetch: no
// tabs, no sign-in, no cookies. A service worker has no DOMParser, so HTML is turned into text with regexes.

const EMPLOYER_BOARDS = ['greenhouse', 'lever', 'ashby', 'smartrecruiters', 'workday'];

function plainText(html) {
  let text = String(html || '').replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, '&');
  text = text.replace(/<br\s*\/?>/gi, '\n').replace(/<\/p>/gi, '\n').replace(/<\/li>/gi, '\n').replace(/<\/div>/gi, '\n').replace(/<\/h[1-6]>/gi, '\n').replace(/<li>/gi, '- ');
  text = text.replace(/<[^>]+>/g, '');
  text = text.replace(/&lt;/g, '<').replace(/&gt;/g, '>').replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/&amp;/g, '&');
  text = text.replace(/[ \t\u00a0]+/g, ' ').replace(/ *\n */g, '\n').replace(/\n{3,}/g, '\n\n').trim();
  return text;
}

async function getJson(url, opts) {
  const controller = new AbortController();
  const timeout = setTimeout(() => controller.abort(), 20000);
  try {
    const res = await fetch(url, { credentials: 'omit', signal: controller.signal, ...opts });
    clearTimeout(timeout);
    if (!res.ok) throw new Error(`${res.status} from ${new URL(url).host}`);
    return await res.json();
  } catch (e) {
    clearTimeout(timeout);
    throw e;
  }
}

async function employerJobs(search) {
  const url = new URL(search.url);
  const board = search.board;
  const slug = url.pathname.split('/')[1];   // as the feed expects it
  const named = board === 'workday' ? url.hostname.split('.')[0] : decodeURIComponent(slug);
  const company = named.replace(/[-_]/g, ' ').replace(/\b\w/g, l => l.toUpperCase());
  let jobs = [];
  try {
    if (board === 'greenhouse') {
      const data = await getJson(`https://boards-api.greenhouse.io/v1/boards/${slug}/jobs?content=true`);
      jobs = data.jobs.map(j => ({
        job_id: String(j.id),
        url: j.absolute_url,
        title: j.title,
        company,
        location: (j.location && j.location.name) || '',
        posted: j.first_published || j.updated_at || '',
        card: `${j.title}\n${company}\n${(j.location && j.location.name) || ''}`,
        text: plainText(j.content || ''),
        pay: ''
      }));
    } else if (board === 'lever') {
      const data = await getJson(`https://api.lever.co/v0/postings/${slug}?mode=json`);
      jobs = data.map(j => ({
        job_id: j.id,
        url: j.hostedUrl,
        title: j.text,
        company,
        location: ((j.categories && j.categories.location) || '') + (j.workplaceType === 'remote' ? ' (remote)' : ''),
        posted: j.createdAt ? new Date(j.createdAt).toISOString() : '',
        card: `${j.text}\n${company}\n${(j.categories && j.categories.location) || ''}${j.workplaceType === 'remote' ? ' (remote)' : ''}`,
        text: [j.descriptionPlain, ...(j.lists || []).map(l => l.text + '\n' + plainText(l.content)), j.additionalPlain].filter(Boolean).join('\n\n'),
        pay: ''
      }));
    } else if (board === 'ashby') {
      const data = await getJson(`https://api.ashbyhq.com/posting-api/job-board/${slug}?includeCompensation=true`);
      jobs = data.jobs.filter(j => j.isListed !== false).map(j => ({
        job_id: j.id,
        url: j.jobUrl,
        title: j.title,
        company,
        location: (j.location || '') + (j.isRemote ? ' (Remote)' : ''),
        posted: j.publishedAt || '',
        card: `${j.title}\n${company}\n${j.location}${j.isRemote ? ' (Remote)' : ''}`,
        text: j.descriptionPlain || plainText(j.descriptionHtml || ''),
        pay: (j.compensation && j.compensation.compensationTierSummary) || ''
      }));
    } else if (board === 'smartrecruiters') {
      const data = await getJson(`https://api.smartrecruiters.com/v1/companies/${slug}/postings?limit=100`);
      jobs = data.content.map(j => ({
        job_id: j.id,
        url: `https://jobs.smartrecruiters.com/${slug}/${j.id}`,
        title: j.name,
        company,
        location: [j.location.city, j.location.region].filter(Boolean).join(', ') + (j.location.remote ? ' (Remote)' : ''),
        posted: j.releasedDate || '',
        card: `${j.name}\n${company}\n${[j.location.city, j.location.region].filter(Boolean).join(', ')}${j.location.remote ? ' (Remote)' : ''}`,
        text: '',
        pay: ''
      }));
    } else if (board === 'workday') {
      const tenant = url.hostname.split('.')[0];
      const site = slug;
      let offset = 0;
      let total = 0;
      let allJobs = [];
      while (offset < total || offset === 0) {
        const data = await getJson(`https://${url.hostname}/wday/cxs/${tenant}/${site}/jobs`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ appliedFacets: {}, limit: 20, offset, searchText: '' })
        });
        total = data.total || 0;
        allJobs = allJobs.concat((data.jobPostings || data.items || []).map(j => ({
          job_id: j.externalPath.split('/').pop(),
          url: `https://${url.hostname}/${site}${j.externalPath}`,
          title: j.title,
          company,
          location: j.locationsText || '',
          posted: '',
          card: `${j.title}\n${company}\n${j.locationsText || ''}\n${j.postedOn || ''}`,
          posted_text: j.postedOn || '',
          text: '',
          pay: '',
          _path: j.externalPath
        })));
        offset += 20;
        if (allJobs.length >= 100 || offset >= total) break;
      }
      jobs = allJobs;
    }
  } catch (e) {
    throw new Error(`couldn’t read the careers site (${e.message})`);
  }
  return { company, jobs: jobs.filter(j => j.job_id && j.url && j.title) };
}

async function employerPosting(search, job) {
  const board = search.board;
  const url = new URL(search.url);
  const slug = url.pathname.split('/')[1];
  try {
    if (board === 'smartrecruiters') {
      const data = await getJson(`https://api.smartrecruiters.com/v1/companies/${slug}/postings/${job.job_id}`);
      const sections = ['companyDescription', 'jobDescription', 'qualifications', 'additionalInformation'];
      const s = (data.jobAd && data.jobAd.sections) || {};
      const texts = sections.map(k => plainText(s[k] && s[k].text)).filter(Boolean);
      return { text: texts.join('\n\n') };
    } else if (board === 'workday') {
      const tenant = url.hostname.split('.')[0];
      const data = await getJson(`https://${url.hostname}/wday/cxs/${tenant}/${slug}${job._path}`);
      let posted = '';
      if (data.jobPostingInfo && data.jobPostingInfo.startDate) {
        posted = new Date(data.jobPostingInfo.startDate).toISOString();
      }
      return { text: plainText((data.jobPostingInfo && data.jobPostingInfo.jobDescription) || ''), posted };
    } else {
      return { text: job.text };
    }
  } catch (e) {
    return { error: e.message };
  }
}
