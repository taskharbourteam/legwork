"""Finding new jobs on the boards a person already uses.

The Groundwork Chrome extension does the browsing, in the person's own Chrome and at a person's pace. This module
does the deciding. It keeps the saved searches and the schedule, and remembers every job it has seen, so no posting
is opened twice. It sets aside stale, duplicate, out-of-area and below-floor jobs with plain rules, then fit-checks
the rest on the local model.
"""
from __future__ import annotations

import contextlib
import logging
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
from datetime import date, datetime, timedelta
from typing import Callable, Iterable, Iterator
from urllib.parse import parse_qs, urlencode, urlparse, urlunparse

from groundwork import analysis, employers, titles
from groundwork.models import Application, DiscoverySettings, EvidenceFile, FoundJob, SavedSearch, Settings
from groundwork.store import Store
from groundwork.verify import has_term

logger = logging.getLogger(__name__)

SETTINGS_KEY = "discovery"

# The extension's ID is fixed by the public key in its manifest, so only it can feed jobs in.
EXTENSION_ID = "kgpjgdghbogcimokambajdjoifdhhegf"

BOARD_LABEL = {"jobbank": "Job Bank", "careerbeacon": "CareerBeacon", "careerhound": "CareerHound",
               "linkedin": "LinkedIn"}
BOARD_LABEL.update(employers.LABELS)
BOARD_HOSTS = {"www.jobbank.gc.ca": "jobbank", "jobbank.gc.ca": "jobbank",
               "www.careerbeacon.com": "careerbeacon", "careerbeacon.com": "careerbeacon",
               "www.careerhound.io": "careerhound", "careerhound.io": "careerhound",
               "www.linkedin.com": "linkedin", "linkedin.com": "linkedin", "ca.linkedin.com": "linkedin"}

MAX_TEXT = 15_000
MIN_TEXT = 300            # less than this is a summary, not a posting
RUN_STALE = timedelta(minutes=45)
EXT_CONNECTED = timedelta(minutes=3)

PROVINCES = {"alberta": "AB", "british columbia": "BC", "manitoba": "MB", "new brunswick": "NB",
             "newfoundland and labrador": "NL", "newfoundland": "NL", "nova scotia": "NS", "ontario": "ON",
             "prince edward island": "PE", "quebec": "QC", "québec": "QC", "saskatchewan": "SK",
             "northwest territories": "NT", "nunavut": "NU", "yukon": "YT"}


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _parse(iso: str) -> datetime | None:
    if not iso:
        return None
    try:
        if len(iso) == 10:     # a date with no time: treat it as the end of that day
            return datetime.fromisoformat(iso) + timedelta(days=1) - timedelta(seconds=1)
        return datetime.fromisoformat(iso).replace(tzinfo=None)
    except ValueError:
        return None


# ---- settings ---------------------------------------------------------------------------------------------

def load(store: Store) -> DiscoverySettings:
    return DiscoverySettings(**store.get_json(SETTINGS_KEY, {}))


def save(store: Store, d: DiscoverySettings) -> None:
    store.set_json(SETTINGS_KEY, d.model_dump())


_lock = threading.Lock()


def update(store: Store, fn: Callable[[DiscoverySettings], None]) -> DiscoverySettings:
    """Read, change and write the settings as one step, so the extension and the screen don't overwrite each other."""
    with _lock:
        d = load(store)
        fn(d)
        save(store, d)
        return d


def board_for(url: str) -> str | None:
    try:
        return BOARD_HOSTS.get(urlparse(url.strip()).netloc.lower())
    except ValueError:
        return None


def normalize_search(url: str) -> tuple[str, str]:
    """Check a pasted search URL and switch on each board's "newest first, last day" filters.

    Returns (board, url). Raises ValueError with a plain-language message for anything else."""
    url = url.strip()
    emp = employers.normalize_employer(url)
    if emp:   # an employer's own careers site: read through its public job feed
        return emp[0], emp[1]
    board = board_for(url)
    if not board:
        raise ValueError("Groundwork can read searches on Job Bank, CareerBeacon, CareerHound and LinkedIn, and "
                         "employers' careers pages on Greenhouse, Lever, Ashby, SmartRecruiters and Workday. "
                         "Paste the address of a search results page or careers page from one of those.")
    u = urlparse(url)
    q = {k: v[-1] for k, v in parse_qs(u.query, keep_blank_values=True).items()}
    path = u.path
    if board == "jobbank":
        if "jobsearch" not in path:
            raise ValueError("That's a Job Bank page, but not a search. Search on Job Bank, then copy the address "
                             "of the results page.")
        q.pop("page", None)
        q["sort"] = "D"
        q.setdefault("fage", "2")
    elif board == "careerbeacon":
        if "/search" not in path:
            raise ValueError("That's a CareerBeacon page, but not a search. Search on CareerBeacon, then copy the "
                             "address of the results page.")
        q.pop("page", None)
        q["orderby"] = "date"
        q.setdefault("filter-date", "Past 24 hours")
    elif board == "careerhound":
        if not path.startswith("/search"):
            raise ValueError("That's a CareerHound page, but not a search. Search on CareerHound, then copy the "
                             "address of the results page.")
        q.pop("page", None)
        q.setdefault("date-posted", "1-day-ago")
    elif board == "linkedin":
        if not path.startswith("/jobs/search"):
            raise ValueError("That's a LinkedIn page, but not a job search. Search LinkedIn Jobs, then copy the "
                             "address of the results page.")
        for k in ("currentJobId", "origin", "referralSearchId", "start", "refresh", "trk"):
            q.pop(k, None)
        q.setdefault("f_TPR", "r86400")
        q.setdefault("sortBy", "DD")
    return board, urlunparse(("https", u.netloc.lower(), path, "", urlencode(q), ""))


def default_name(board: str, url: str) -> str:
    if employers.is_watch(board):
        emp = employers.normalize_employer(url)
        return f"{emp[2]} careers" if emp else BOARD_LABEL[board]
    q = {k: v[-1] for k, v in parse_qs(urlparse(url).query).items()}
    label = BOARD_LABEL[board]
    what = ""
    if board == "jobbank":
        what = " ".join(x for x in (q.get("searchstring", ""), q.get("locationstring", "")) if x)
    elif board == "careerbeacon":
        m = re.search(r"jobs-in-([a-z-]+?)(?:_|$)", urlparse(url).path)
        what = m.group(1).replace("-", " ").title() if m else ""
    elif board == "linkedin":
        what = q.get("keywords", "")
        if "f_SAL" in q:
            what += " (with salary filter)"
    elif board == "careerhound":
        what = q.get("q", "") or q.get("keywords", "")
    return f"{label}: {what.strip()}" if what.strip() else label


def add_search(store: Store, url: str, name: str = "") -> SavedSearch:
    board, clean = normalize_search(url)
    s = SavedSearch(id=secrets.token_hex(3), board=board, name=name.strip() or default_name(board, clean), url=clean)

    def put(d: DiscoverySettings):
        if any(x.url == clean for x in d.searches):
            raise ValueError("That search is already saved.")
        d.searches.append(s)
    update(store, put)
    return s


def active_searches(d: DiscoverySettings) -> list[SavedSearch]:
    return [s for s in d.searches if s.enabled and (s.board != "linkedin" or d.linkedin)]


def due(d: DiscoverySettings, now: datetime | None = None) -> bool:
    """Whether the extension should look now: asked to, or a scheduled time has passed since the last look."""
    now = now or datetime.now()
    if not d.enabled or not active_searches(d):
        return False
    running = _parse(d.running_since)
    if running and now - running < RUN_STALE:
        return False
    if d.run_requested:
        return True
    last = _parse(d.last_run)
    if last is None:
        return True
    slots = []
    for t in d.times:
        m = re.fullmatch(r"(\d{1,2}):(\d{2})", t.strip())
        if m and int(m.group(1)) < 24 and int(m.group(2)) < 60:
            slots.append((int(m.group(1)), int(m.group(2))))
    if not slots:
        return False
    today = [datetime.combine(now.date(), datetime.min.time()).replace(hour=h, minute=mi) for h, mi in slots]
    past = [s for s in today if s <= now]
    latest = max(past) if past else max(today) - timedelta(days=1)
    return last < latest


# ---- reading what the boards show ------------------------------------------------------------------------

_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct",
                                         "nov", "dec"], start=1)}


def posted_from_text(text: str, now: datetime | None = None) -> str:
    """Turn "Posted 3 hours ago", "1 day ago", "Posted on December 2, 2026" or "2026-12-02" into ISO."""
    now = now or datetime.now()
    t = (text or "").lower().strip()
    if not t:
        return ""
    if re.search(r"\bjust now\b|\bmoments? ago\b", t):
        return now.isoformat(timespec="seconds")
    m = re.search(r"(\d+)\s*\+?\s*(minute|min|hour|hr|day|week|month|mo)s?\.?\s+ago", t)
    if not m:
        m = re.search(r"\b(\d+)\s*(m|h|d|w)\b(?:\s+ago)?", t) if re.search(r"\bago\b|^\d+\s*[mhdw]$", t) else None
    if m:
        n = int(m.group(1))
        unit = m.group(2)[0] if m.group(2) not in ("month", "mo", "min", "minute") else m.group(2)[:3]
        unit = "mon" if unit == "mo" else unit
        delta = {"m": timedelta(minutes=n), "min": timedelta(minutes=n), "h": timedelta(hours=n),
                 "d": timedelta(days=n), "w": timedelta(weeks=n), "mon": timedelta(days=30 * n)}[unit]
        return (now - delta).isoformat(timespec="seconds")
    if re.search(r"\btoday\b", t):
        return now.date().isoformat()
    if re.search(r"\byesterday\b", t):
        return (now.date() - timedelta(days=1)).isoformat()
    m = re.search(r"(\d{4})-(\d{2})-(\d{2})(?:t(\d{2}):(\d{2}))?", t)
    if m:
        try:
            if m.group(4):
                return datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)), int(m.group(4)),
                                int(m.group(5))).isoformat(timespec="seconds")
            return date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        except ValueError:
            return ""
    m = re.search(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?\s+(\d{1,2})(?:st|nd|rd|th)?,?"
                  r"(?:\s+(\d{4}))?", t)
    if m:
        year = int(m.group(3)) if m.group(3) else now.year
        try:
            d = date(year, _MONTHS[m.group(1)], int(m.group(2)))
        except ValueError:
            return ""
        if d > now.date():
            d = d.replace(year=year - 1)
        return d.isoformat()
    return ""


_LEGAL = re.compile(r"\b(inc|incorporated|ltd|ltée|ltee|limited|corp|corporation|co|company|llc|lp|plc|ulc)\b\.?")


def norm_company(company: str) -> str:
    c = (company or "").lower().replace("&", " and ")
    c = _LEGAL.sub(" ", c)
    return " ".join(re.findall(r"[a-z0-9]+", c))


def norm_key(title: str, company: str) -> str:
    t = re.sub(r"\([^)]*\)", " ", (title or "").lower())
    t = " ".join(re.findall(r"[a-z0-9]+", t))
    return f"{t}|{norm_company(company)}" if t else ""


_MONEY = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)\s*([kK])?")
_PAY_PHRASE = re.compile(
    r"\$\s?\d[\d,]*(?:\.\d+)?\s*[kK]?(?:\s*(?:-|–|to)\s*\$?\s?\d[\d,]*(?:\.\d+)?\s*[kK]?)?"
    r"(?:\s*(?:/|per|an?)\s*(?:hour|hr|year|yr|annum)\b|\s*(?:hourly|annually|yearly|annual salary)\b)", re.I)


def annual_pay(s: str) -> tuple[float, float] | None:
    """The low and high yearly pay in a phrase like "$22.50 hourly" or "$60K/yr - $75K/yr"."""
    vals = []
    for num, k in _MONEY.findall(s or ""):
        try:
            v = float(num.replace(",", ""))
        except ValueError:
            continue
        vals.append(v * 1000 if k else v)
    if not vals:
        return None
    hourly = re.search(r"hour|/\s*hr\b|/\s*h\b|hourly|an hr", s, re.I)
    if hourly or max(vals) < 300:
        vals = [v * 2080 for v in vals]
    vals = [v for v in vals if v >= 10_000]
    return (min(vals), max(vals)) if vals else None


_PAY_RANGE = re.compile(r"\$\s?(?:\d{2,3},\d{3}(?:\.\d+)?|\d{2,3}[kK])\s*(?:-|–|to)\s*\$?\s?"
                        r"(?:\d{2,3},\d{3}(?:\.\d+)?|\d{2,3}[kK])")


def pay_from_text(text: str) -> str:
    head = text[:4000] if text else ""
    m = _PAY_PHRASE.search(head) or _PAY_RANGE.search(head)
    return m.group(0).strip() if m else ""


def _money(v: float) -> str:
    return f"${v:,.0f}"


def places_for(d: DiscoverySettings, ev: EvidenceFile) -> list[str]:
    if d.places:
        return [p for p in d.places if p.strip()]
    parts = [p.strip() for p in (ev.contact.location or "").split(",") if p.strip()]
    out = []
    if parts:
        out.append(parts[0])
    for p in parts[1:]:
        if p.lower() in PROVINCES:
            out += [p, PROVINCES[p.lower()]]
        elif p.upper() in PROVINCES.values():
            out.append(p.upper())
    return out


_REMOTE = re.compile(r"\bremote\b|work from home|\bwfh\b|telework|télétravail|work remotely|virtual position", re.I)
_NOT_CANADA = re.compile(r"united states|\busa\b|\bu\.s\.|, us\b|\(us\)|united kingdom|\buk\b|europe|india", re.I)
_HYBRID_ONSITE = re.compile(r"\bhybrid\b|on-?site|in[- ]office", re.I)


def location_check(job: FoundJob, places: list[str], remote_canada: bool) -> str:
    """'' when the job is in the person's area or remote in Canada, otherwise why not."""
    loc = job.location or ""
    head = " ".join([job.title, loc, (job.card or "")[:600], (job.text or "")[:1500]])
    if not loc and not job.text and not job.card:
        return ""
    if any(has_term(loc or head, p) for p in places):
        return ""
    remote = bool(_REMOTE.search(loc) or _REMOTE.search(job.title) or (not loc and _REMOTE.search(head)))
    if remote and not _HYBRID_ONSITE.search(loc):
        if not remote_canada:
            return "Remote, and you've turned off remote jobs"
        if _NOT_CANADA.search(loc):
            return f"Remote, but outside Canada ({loc})"
        return ""
    if not loc:
        return ""     # nothing to go on; let the fit check decide
    return f"Outside your area ({loc})"


_LANGUAGE_HINTS = {"french": ["bilingual", "bilingue", "francophone", "français", "french-speaking"]}
# A title also written in French ("Manager, Channels / Gestionnaire des canaux") is almost always a bilingual job.
_FRENCH_TITLE = re.compile(
    r"\b(gestionnaire|conseill[eè]re?|directeur|directrice|adjointe?|coordonnat(eur|rice)|repr[ée]sentante?|"
    r"sp[ée]cialiste|analyste|agente? (de|du|des)|commis|superviseure?|technicienne?|infirmi[eè]re?|"
    r"responsable|chef d['’ ]|service (à|a) la client[eè]le|ventes et|des canaux)\b", re.I)


def title_knockout(title: str, ev: EvidenceFile) -> str:
    t = title or ""
    for term in ev.preferences.dealbreakers:
        if term.strip() and has_term(t, term):
            return f"Title mentions {term}, one of your dealbreakers"
    for term in ev.never_claim:
        if term.strip() and has_term(t, term):
            return f"Title asks for {term}, which is on your never-claim list"
        for hint in _LANGUAGE_HINTS.get(term.strip().lower(), []):
            if has_term(t, hint):
                return f"Title asks for {term} ({hint})"
        if term.strip().lower() == "french" and _FRENCH_TITLE.search(t):
            return "Title is also in French, which usually means the job needs French"
    return ""


def lane_score(title: str, text: str, ev: EvidenceFile) -> tuple[int, str]:
    """The title decides the lane; the posting text only raises the rank."""
    best, name = 0, ""
    for lane in ev.preferences.lanes:
        kws = [k for k in lane.keywords if k.strip()]
        title_hits = sum(1 for k in kws if has_term(title, k))
        if title_hits == 0:
            continue
        text_hits = sum(1 for k in kws if has_term(text, k))
        score = 4 * title_hits + min(text_hits, 4)
        if score > best:
            best, name = score, lane.name
    return min(best, 12), name


def tracker_keys(apps: Iterable[Application]) -> dict[str, str]:
    out = {}
    for a in apps:
        if a.posting and a.posting.title:
            out[norm_key(a.posting.title, a.posting.company)] = a.id
    return out


def age_hours(job: FoundJob, now: datetime) -> float | None:
    p = _parse(job.posted)
    return (now - p).total_seconds() / 3600 if p else None


_PART_TIME = re.compile(r"\bpart[- ]?time\b|\bcasual\b", re.I)


def is_part_time(job: FoundJob) -> bool:
    """Whether the title, location, card or posting says part-time or casual."""
    text = " ".join([job.title or "", job.location or "", (job.card or "")[:600], (job.text or "")[:1500]])
    return bool(_PART_TIME.search(text))


def title_screen(title: str, ev: EvidenceFile) -> str:
    """Why a title is outside the person's field or above their level, or ''."""
    for term in ev.preferences.off_field_titles:
        if term.strip() and has_term(title, term):
            return f"Title mentions {term}, outside your field"
    for term in ev.preferences.level_ceiling:
        if term.strip() and has_term(title, term):
            return f"Title says {term}, above the level you're aiming for"
    return ""


_LANG_WORDS = {
    "french": re.compile(r"\b(french|fran[cç]ais|bilingual|bilingue|francophone)\b", re.I)
}
_MUST = re.compile(r"\b(required|requirement|requis|mandatory|essential|must|obligatoire|necessary)\b", re.I)
_SOFT = re.compile(r"\b(asset|preferred|nice to have|bonus|plus|welcome|an advantage|atout|qu[eé]bec)\b", re.I)
_BOTH = re.compile(r"\b(fully bilingual|parfaitement bilingue|bilingualism)\b"
                   r"|\b(french|fran[cç]ais)\b.{0,40}\b(english|anglais)\b"
                   r"|\b(english|anglais)\b.{0,40}\b(french|fran[cç]ais)\b", re.I)


def language_required(text: str, ev: EvidenceFile) -> str:
    """The first never-claim language the posting requires; naming both languages together counts."""
    for term in ev.never_claim:
        key = term.lower().strip()
        if key not in _LANG_WORDS:
            continue
        sentences = re.split(r"(?<=[.!?;])\s+|\n+", text or "")
        for s in sentences:
            if (_LANG_WORDS[key].search(s) and (_MUST.search(s) or _BOTH.search(s)) and not _SOFT.search(s)):
                return f"Posting requires {term}"
    return ""


SPECIALTY_MIN = 2


def specialty_check(text: str, ev: EvidenceFile) -> str:
    """Return a message if the text contains several terms from the same specialty field."""
    if not text:
        return ""
    text = text[:8000]
    for field, terms in ev.preferences.specialty_fields.items():
        hits = {t for t in terms if has_term(text, t) and t.strip()}
        if len(hits) >= SPECIALTY_MIN:
            return f"Specialized field: {field} ({', '.join(sorted(hits)[:3])})"
    return ""


def screen(job: FoundJob, ev: EvidenceFile, d: DiscoverySettings, tracked: dict[str, str],
           now: datetime | None = None) -> str:
    """The plain rules, before any AI. Returns why the job is set aside, or '' to keep it."""
    now = now or datetime.now()
    hours = age_hours(job, now)
    # Careers sites keep postings up for weeks, so they get a longer age limit than job boards.
    limit = employers.WATCH_MAX_AGE_HOURS if employers.is_watch(job.board) else d.max_age_hours
    if hours is not None and hours > limit:
        days = round(hours / 24)
        return f"Posted {days} day{'s' if days != 1 else ''} ago" if days >= 1 else "Posted over a day ago"
    key = job.key or norm_key(job.title, job.company)
    if key and key in tracked:
        return "Already in your tracker"
    why = title_knockout(job.title, ev)
    if why:
        return why
    why = language_required(job.text, ev)
    if why:
        return why
    why = specialty_check(job.text, ev)
    if why:
        return why
    why = title_screen(job.title, ev)
    if why:
        return why
    if not ev.preferences.part_time_ok and is_part_time(job):
        return "Part-time or casual"
    why = location_check(job, places_for(d, ev), d.remote_canada)
    if why:
        return why
    floor = annual_pay(ev.preferences.salary_floor or "")
    pay = annual_pay(job.pay or "")
    if floor and pay and pay[1] < floor[0]:
        return f"Pays up to {_money(pay[1])} a year, below your {_money(floor[0])} floor"
    return ""


def _clean(s: str, limit: int) -> str:
    s = re.sub(r"[ \t ]+", " ", s or "")
    s = re.sub(r"\n\s*\n\s*(\n\s*)+", "\n\n", s)
    return s.strip()[:limit]


# ---- what the extension sends ----------------------------------------------------------------------------

def take_cards(store: Store, board: str, search: str, cards: list[dict], max_open: int = 40) -> dict:
    """The jobs listed on one results page. Returns which ones the extension should open, best first."""
    d = load(store)
    ev = store.load_evidence()
    tracked = tracker_keys(store.list_applications())
    now = datetime.now()
    since = (now - timedelta(days=21)).isoformat(timespec="seconds")
    ids = [f"{board}:{c.get('job_id')}" for c in cards if c.get("job_id")]
    known = store.known_found(ids)
    lanes = bool(ev.preferences.lanes)
    to_open, counts, retried = [], {"known": 0, "set_aside": 0, "duplicates": 0, "new": 0}, set()
    for c in cards:
        jid = str(c.get("job_id") or "").strip()
        if not jid:
            continue
        fid = f"{board}:{jid}"
        if fid in known:
            counts["known"] += 1
            old = store.get_found(fid) if fid not in retried else None
            if old and _retry(old, now):
                old.state, old.skip = "reading", ""
                to_open.append(old)
                retried.add(fid)
            continue
        known.add(fid)
        job = FoundJob(id=fid, board=board, url=str(c.get("url") or "")[:600],
                       title=_clean(c.get("title", ""), 200), company=_clean(c.get("company", ""), 160),
                       location=_clean(c.get("location", ""), 160), pay=_clean(c.get("pay", ""), 120),
                       posted_text=_clean(c.get("posted_text", ""), 80), card=_clean(c.get("card", ""), 2000),
                       seen=now.isoformat(timespec="seconds"), search=search)
        job.posted = posted_from_text(str(c.get("posted") or ""), now) or posted_from_text(job.posted_text, now)
        if not job.pay:
            job.pay = pay_from_text(job.card)
        job.key = norm_key(job.title, job.company)
        first = store.found_by_key(job.key, since)
        if not first:   # same posting under a slightly different title ("Store Manager - Full Time")
            for other in store.list_found(since=since, limit=5000):
                if other.state != "duplicate" and other.id != job.id and titles.same_job(
                        job.title, job.company, other.title, other.company):
                    first = other
                    break
        if first and first.id != job.id:
            job.state, job.dup_of = "duplicate", first.id
            if board not in first.also_on and board != first.board:
                first.also_on.append(board)
                store.save_found(first)
            store.save_found(job)
            counts["duplicates"] += 1
            continue
        job.skip = screen(job, ev, d, tracked, now)
        job.score, job.lane = lane_score(job.title, job.card, ev)
        if job.skip:
            job.state = "skipped"
            counts["set_aside"] += 1
        elif lanes and job.score == 0:
            job.state, job.skip = "unchecked", "Outside your target lanes"
            counts["set_aside"] += 1
        else:
            job.state = "reading"
            to_open.append(job)
        counts["new"] += 1
        store.save_found(job)
    to_open.sort(key=lambda j: (-j.score, -(_parse(j.posted) or now - timedelta(days=9)).timestamp()))
    later = to_open[max_open:]
    for j in later:
        j.state, j.skip = "unchecked", "Over the limit of jobs opened per search"
        store.save_found(j)
    for j in to_open[:max_open]:
        j.tries, j.opened = j.tries + 1, now.isoformat(timespec="seconds")
        store.save_found(j)
    return {"open": [{"id": j.id, "url": j.url} for j in to_open[:max_open]], **counts}


def _retry(job: FoundJob, now: datetime) -> bool:
    """A job seen on an earlier look whose posting never got read (the browser stopped part-way, or the page
    didn't open). Not one handed out minutes ago, which the extension may still be reading."""
    opened = _parse(job.opened)
    if job.tries >= 3 or job.priority or (opened and now - opened < timedelta(minutes=30)):
        return False
    if job.state == "reading":
        return True
    return job.state == "unchecked" and job.skip.startswith("Couldn't open the posting") \
        and "own site" not in job.skip


def take_posting(store: Store, fid: str, data: dict, wake: Callable[[], None] | None = None) -> FoundJob | None:
    """The posting the extension read for one job."""
    job = store.get_found(fid)
    if not job:
        return None
    text = _clean(data.get("text", ""), MAX_TEXT)
    for f in ("title", "company", "location", "url"):
        v = _clean(str(data.get(f) or ""), 600)
        if v and (f == "url" or not getattr(job, f)):
            setattr(job, f, v)
    if data.get("posted"):
        job.posted = posted_from_text(str(data["posted"])) or job.posted
    if data.get("pay") and not job.pay:
        job.pay = _clean(data["pay"], 120)
    if text:
        job.text = text
        if not job.pay:
            job.pay = pay_from_text(text)
    job.key = norm_key(job.title, job.company)
    if job.state in ("dismissed", "started", "duplicate", "ready", "checking"):
        store.save_found(job)
        return job
    ev = store.load_evidence()
    d = load(store)
    job.skip = screen(job, ev, d, tracker_keys(store.list_applications()))
    s, lane = lane_score(job.title, job.text or job.card, ev)
    job.score, job.lane = max(job.score, s), lane or job.lane
    body = job.text or job.card
    if job.skip and not job.priority:
        job.state = "skipped"
    elif len(body) < MIN_TEXT:
        job.state = "unchecked"
        job.skip = ("Couldn't open the posting: " + _clean(data.get("error", ""), 200)) if data.get("error") \
            else "Only a short summary was available"
    else:
        job.state, job.skip, job.error = "queued", "", ""
    store.save_found(job)
    if job.state == "queued" and wake:
        wake()
    return job


def to_fetch(store: Store, limit: int = 10) -> list[dict]:
    """Jobs the person asked to check that still need their posting read."""
    since = (datetime.now() - timedelta(days=14)).isoformat(timespec="seconds")
    out = [j for j in store.list_found(states=["reading"], since=since) if j.priority]
    return [{"id": j.id, "url": j.url, "board": j.board} for j in out[:limit]]


def request_check(store: Store, fid: str, wake: Callable[[], None] | None = None) -> FoundJob | None:
    job = store.get_found(fid)
    if not job:
        return None
    job.priority = True
    job.error = ""
    if len(job.text or "") >= MIN_TEXT:
        job.state, job.skip = "queued", ""
        store.save_found(job)
        if wake:
            wake()
    else:
        job.state = "reading"
        store.save_found(job)
    return job


def recover(store: Store) -> None:
    """After a restart: put interrupted checks back in line, and let a crashed run end."""
    for j in store.list_found(states=["checking"]):
        j.state = "queued"
        store.save_found(j)

    def clear(d: DiscoverySettings):
        d.running_since = ""
    update(store, clear)


def view(job: FoundJob) -> dict:
    v = job.verdict
    return {
        "id": job.id, "board": job.board, "board_label": BOARD_LABEL.get(job.board, job.board), "url": job.url,
        "title": (job.posting.title if job.posting and job.posting.title else job.title) or "Untitled job",
        "company": (job.posting.company if job.posting and job.posting.company else job.company),
        "location": job.location, "pay": (job.posting.pay_range if job.posting and job.posting.pay_range else job.pay),
        "posted": job.posted, "posted_text": job.posted_text, "seen": job.seen, "search": job.search,
        "state": job.state, "score": job.score, "lane": job.lane, "skip": job.skip, "priority": job.priority,
        "also_on": [BOARD_LABEL.get(b, b) for b in job.also_on],
        "grade": v.grade if v else None, "label": v.label if v else None,
        "basic_met": v.basic_met if v else 0, "basic_total": v.basic_total if v else 0,
        "reasons": (v.reasons[:3] if v else []), "knockouts": (v.knockouts[:2] if v else []),
        "app_id": job.app_id, "error": job.error, "dismissed_why": job.dismissed_why, "checked": job.checked,
        "has_text": len(job.text or "") >= MIN_TEXT,
    }


# ---- fit checks on the local model -----------------------------------------------------------------------

@contextlib.contextmanager
def stay_awake() -> Iterator[None]:
    """Prevent macOS idle sleep during a fit check; display may still sleep."""
    proc = None
    if sys.platform == "darwin" and shutil.which("caffeinate"):
        try:
            proc = subprocess.Popen(
                ["caffeinate", "-i", "-w", str(os.getpid())],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except OSError:
            logger.debug("caffeinate not available")
    try:
        yield
    finally:
        if proc:
            proc.terminate()
            try:
                proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                proc.kill()


class FitWorker:
    """Fit-checks found jobs one at a time on the local model, behind anything the person is doing."""

    def __init__(self, store: Store, llm_factory: Callable[[Settings, str], object], busy: Callable[[], bool],
                 tick: float = 10.0):
        self.store = store
        self.llm_factory = llm_factory
        self.busy = busy
        self.tick = tick
        self.event = threading.Event()
        self.stop = threading.Event()
        self.current: str = ""
        self._thread: threading.Thread | None = None
        self._last_prune = 0.0

    def wake(self) -> None:
        self.event.set()

    def start(self) -> None:
        self._thread = threading.Thread(target=self._loop, name="fit-checks", daemon=True)
        self._thread.start()

    def checks_today(self) -> int:
        today = date.today().isoformat()
        since = (datetime.now() - timedelta(days=3)).isoformat(timespec="seconds")
        return sum(1 for j in self.store.list_found(states=["ready", "dismissed", "started", "error"], since=since)
                   if j.checked.startswith(today) and not j.priority)

    def next_job(self) -> FoundJob | None:
        since = (datetime.now() - timedelta(days=7)).isoformat(timespec="seconds")
        queued = self.store.list_found(states=["queued"], since=since)
        if not queued:
            return None
        asked = [j for j in queued if j.priority]
        if asked:
            return asked[-1]
        if self.checks_today() >= load(self.store).daily_checks:
            return None
        far = datetime(2000, 1, 1)
        queued.sort(key=lambda j: (-j.score, -(_parse(j.posted) or far).timestamp()))
        return queued[0]

    def run_once(self) -> bool:
        """Check one job if there is one to check. Returns whether it did."""
        if self.busy():
            return False
        job = self.next_job()
        if not job:
            return False
        settings = self.store.get_settings()
        llm = self.llm_factory(settings, "parser")
        try:
            healthy = llm.health().get("ok", False) if hasattr(llm, "health") else True
        except Exception:
            healthy = False
        if not healthy:
            logger.info("Fit checks waiting: the local AI isn't answering")
            return False
        with stay_awake():
            job.state = "checking"
            self.current = job.id
            self.store.save_found(job)
            try:
                posting, matches, verdict = analysis.analyze(job.text, self.store.load_evidence(), llm)
                job = self.store.get_found(job.id) or job
                job.posting, job.matches, job.verdict = posting, matches, verdict
                if job.state == "checking":
                    job.state = "ready"
                job.error = ""
                if posting.company and not job.company:
                    job.company = posting.company
            except Exception as e:
                logger.exception("Fit check failed for %s", job.id)
                job = self.store.get_found(job.id) or job
                job.state, job.error = "error", f"The fit check didn't finish: {e}"
            finally:
                self.current = ""
            job.checked = now_iso()
            self.store.save_found(job)
            return True

    def prune(self) -> None:
        if time.time() - self._last_prune < 6 * 3600:
            return
        self._last_prune = time.time()
        n = self.store.prune_found((datetime.now() - timedelta(days=45)).isoformat(timespec="seconds"))
        if n:
            logger.info("Forgot %d jobs first seen over 45 days ago", n)

    def _loop(self) -> None:
        time.sleep(5)
        while not self.stop.is_set():
            try:
                self.prune()
                did = self.run_once()
            except Exception:
                logger.exception("Fit-check loop error")
                did = False
            if not did:
                self.event.wait(self.tick)
                self.event.clear()
