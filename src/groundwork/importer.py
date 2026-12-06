import io
import json
import logging
import re
from datetime import date
from pathlib import Path
from typing import Callable, Literal, Optional

from pydantic import BaseModel, Field

from groundwork.llm import LLM, LLMError
from groundwork.models import (
    Award,
    Bullet,
    Contact,
    Credential,
    EvidenceFile,
    Role,
    Skill,
    slugify,
)
from groundwork.verify import numbers_in

logger = logging.getLogger(__name__)

# Local models like typographic hyphens and no-break spaces; documents and PDF fonts want plain ones.
_PLAIN = str.maketrans({"\u2010": "-", "\u2011": "-", "\u2012": "-", "\u00a0": " ", "\u202f": " "})


def _tidy(s: str) -> str:
    return " ".join((s or "").translate(_PLAIN).split())

# Model draft schemas
class RoleDraft(BaseModel):
    employer: str = ""
    title: str = ""
    location: str = ""
    start: str = ""
    end: str = ""

class CredDraft(BaseModel):
    name: str = ""
    institution: str = ""
    year: str = ""
    state: Literal["completed", "in-progress", "coursework"] = "completed"
    wording: str = ""

class AwardDraft(BaseModel):
    title: str = ""
    issuer: str = ""
    year: str = ""

class SkeletonDraft(BaseModel):
    contact: Contact = Field(default_factory=Contact)
    headline: str = ""
    summary: str = ""
    roles: list[RoleDraft] = Field(default_factory=list)
    credentials: list[CredDraft] = Field(default_factory=list)
    awards: list[AwardDraft] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)
    never_claim: list[str] = Field(default_factory=list)

class BulletDraft(BaseModel):
    text: str = ""
    section: str = ""
    tags: list[str] = Field(default_factory=list)
    story: str = ""

class BulletsDraft(BaseModel):
    bullets: list[BulletDraft] = Field(default_factory=list)

def extract_text(filename: str, data: bytes) -> str:
    ext = Path(filename).suffix.lower()
    if ext in (".md", ".txt", ".markdown"):
        try:
            return data.decode("utf-8", errors="replace")
        except Exception:
            logger.warning("Failed to decode %s as UTF-8", filename)
            return ""
    elif ext == ".docx":
        try:
            from docx import Document
            doc = Document(io.BytesIO(data))
            lines = []
            for p in doc.paragraphs:
                if p.text.strip():
                    lines.append(p.text)
            for t in doc.tables:
                for row in t.rows:
                    cells = [c.text for c in row.cells]
                    lines.append(" | ".join(cells))
            return "\n".join(lines)
        except Exception:
            logger.warning("Failed to parse %s as DOCX", filename)
            return ""
    elif ext == ".pdf":
        try:
            from pypdf import PdfReader
            reader = PdfReader(io.BytesIO(data))
            return "\n\n".join(p.extract_text() or "" for p in reader.pages)
        except Exception:
            logger.warning("Failed to parse %s as PDF", filename)
            return ""
    else:
        try:
            return data.decode("utf-8", errors="replace")
        except Exception:
            logger.warning("Failed to decode %s as UTF-8", filename)
            return ""

class _Ids:
    """Hands out unique ids with a prefix: 'role-' + slug, then '-2', '-3' ... when taken."""

    def __init__(self, taken: set[str] | None = None):
        self.taken = set(taken or ())

    def new(self, prefix: str, text: str, max_len: int = 32) -> str:
        base = f"{prefix}{slugify(text, max_len) or 'item'}"
        out, n = base, 2
        while out in self.taken:
            out, n = f"{base}-{n}", n + 1
        self.taken.add(out)
        return out


def _clean_list(items: list[str]) -> list[str]:
    """Strip, drop empties and case-insensitive duplicates, keep order."""
    out: list[str] = []
    seen: set[str] = set()
    for x in items:
        x = (x or "").strip()
        if x and x.lower() not in seen:
            seen.add(x.lower())
            out.append(x)
    return out


def _bullet_id(role_id: str, n: int) -> str:
    return f"b-{role_id[5:]}-b{n:02d}"


def _year(ym: str) -> int | None:
    ym = (ym or "").strip()
    return int(ym[:4]) if len(ym) >= 4 and ym[:4].isdigit() else None


def from_json(data: str) -> Optional[EvidenceFile]:
    """Read a Groundwork evidence file or a JSON Resume. Returns None for anything else."""
    try:
        obj = json.loads(data)
    except (json.JSONDecodeError, TypeError, ValueError):
        return None
    if not isinstance(obj, dict):
        return None
    try:
        if "schema_version" in obj:
            return EvidenceFile.model_validate(obj)
        if "basics" not in obj:
            return None
        basics = obj.get("basics") or {}
        loc = basics.get("location") or {}
        location = ", ".join(x for x in [loc.get("city", ""), loc.get("region", "")] if x) if isinstance(loc, dict) else str(loc)
        profiles = basics.get("profiles") or []
        linkedin = basics.get("url", "") or next((p.get("url", "") for p in profiles if "linkedin" in str(p).lower()), "")
        ids = _Ids()
        ev = EvidenceFile(
            contact=Contact(name=basics.get("name", ""), location=location, phone=basics.get("phone", ""),
                            email=basics.get("email", ""), linkedin=linkedin),
            headline=basics.get("label", ""),
            summary=basics.get("summary", ""),
        )
        for w in obj.get("work") or []:
            employer, title = w.get("name", "") or w.get("company", ""), w.get("position", "")
            rid = ids.new("role-", f"{employer} {title}")
            highlights = [h if isinstance(h, str) else str(h.get("text", "")) for h in w.get("highlights") or []]
            bullets = [Bullet(id=_bullet_id(rid, i + 1), text=t.strip(), metrics=sorted(numbers_in(t)), source="imported")
                       for i, t in enumerate(_clean_list(highlights))]
            ev.roles.append(Role(id=rid, employer=employer, title=title, location=w.get("location", ""),
                                 start=(w.get("startDate") or "")[:7], end=(w.get("endDate") or "")[:7],
                                 summary=w.get("summary", ""), bullets=bullets))
        for e in obj.get("education") or []:
            name = f"{e.get('studyType', '')} {e.get('area', '')}".strip() or e.get("institution", "")
            ev.credentials.append(Credential(id=ids.new("cred-", name), name=name, institution=e.get("institution", ""),
                                             year=(e.get("endDate") or "")[:4]))
        for a in obj.get("awards") or []:
            ev.awards.append(Award(id=ids.new("award-", a.get("title", "")), title=a.get("title", ""),
                                   issuer=a.get("awarder", ""), year=(a.get("date") or "")[:4]))
        for sk in _clean_list([(x.get("name", "") if isinstance(x, dict) else str(x)) for x in obj.get("skills") or []]):
            ev.skills.append(Skill(id=ids.new("skill-", sk), name=sk))
        return ev
    except Exception as e:  # malformed file: treat as "not JSON we understand"
        logger.warning("Could not read JSON evidence: %s", e)
        return None


_UNFINISHED = ("did not", "didn't", "not complete", "incomplete", "unfinished", "withdrew", "not finished", "no degree")
_IN_PROGRESS = ("expected", "anticipated", "in progress", "in-progress", "pursuing", "currently enrolled", "candidate for", "ongoing")
_MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}


def _credential(c: CredDraft, ids: "_Ids") -> Credential:
    """Store a credential so it can never overstate (an unfinished degree as completed) and never reads as a gap
    on a resume ("did not complete the degree")."""
    name, wording, state = _tidy(c.name), _tidy(c.wording), c.state
    blob = f"{name} {wording}".lower()
    if state == "completed" and ("coursework" in blob or "toward" in blob or any(k in blob for k in _UNFINISHED)):
        state = "coursework"
    if state == "completed" and any(k in blob for k in _IN_PROGRESS):
        state = "in-progress"
    if state == "in-progress":
        # "Expected April 2026" goes stale once the date passes, so only a future expected date is kept.
        yrs = [int(y) for y in re.findall(r"\b(?:19|20)\d\d\b", wording)]
        if not wording or "progress" not in wording.lower() and (not yrs or min(yrs) <= date.today().year):
            program = re.sub(r"\s*[,;(]?\s*(expected|anticipated)\b.*$", "", name, flags=re.I).strip(" ,;-") or name
            wording = f"{program} (in progress)"
    if state == "coursework":
        program = re.sub(r"\s*\([^)]*\)", "", name).strip(" ,;-") or name
        if not wording or any(k in wording.lower() for k in _UNFINISHED):
            years = re.search(r"\b(\w+)\s+years?\b", blob)
            wording = f"Coursework toward {program}" + (f" ({years.group(1)} years completed)" if years else "")
        name = program
    return Credential(id=ids.new("cred-", name or c.institution), name=name, institution=_tidy(c.institution),
                      year=_tidy(c.year), state=state, wording=wording)


def _ym(month: str, year: str) -> str:
    m = _MONTHS.get(month[:3].lower()) if month else None
    return f"{year}-{m:02d}" if m else year


def _end_from_source(text: str, title: str, start: str) -> str:
    """Safety net for a model that marks a finished job as current: if a line naming this title shows a date range
    with a concrete end (\"Mar 2026 - Jul 2026\", \"(Mar-Jul 2026)\"), use that end. Returns "" when the source
    says Present, or shows nothing clear."""
    if not title or len(title) < 4:
        return ""
    mon = r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?"
    full = re.compile(rf"(?:{mon}\s+)?((?:19|20)\d\d)\s*[-\u2013\u2014to]+\s*(?:(Present|Current|Now)|(?:{mon}\s+)?((?:19|20)\d\d))", re.I)
    short = re.compile(rf"{mon}\s*[-\u2013\u2014]\s*{mon}\s+((?:19|20)\d\d)", re.I)
    ends = set()
    for line in text.translate(_PLAIN).splitlines():
        if title.lower() not in line.lower():
            continue
        for m in full.finditer(line):
            s_ym = _ym(m.group(1) or "", m.group(2))
            if start and not (s_ym.startswith(start) or start.startswith(s_ym)):
                continue
            if m.group(3):
                return ""
            ends.add(_ym(m.group(4) or "", m.group(5)))
        for m in short.finditer(line):
            s_ym = _ym(m.group(1), m.group(3))
            if start and not (s_ym.startswith(start) or start.startswith(s_ym)):
                continue
            ends.add(_ym(m.group(2), m.group(3)))
    return ends.pop() if len(ends) == 1 else ""


def _norm(s: str) -> str:
    return " " + re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip() + " "


def _section_owner(section: str, drafts: list) -> Optional[int]:
    """Which role a source heading belongs to, or None if it names no role (a projects or metrics section) or is
    ambiguous. Used to stop a model from filing one job's results under another job with overlapping dates."""
    sec = _norm(section)
    if not sec.strip():
        return None
    hits = [(len(_norm(d.title)), i) for i, d in enumerate(drafts) if _norm(d.title).strip() and _norm(d.title) in sec]
    if not hits:
        return None
    longest = max(n for n, _ in hits)
    best = [i for n, i in hits if n == longest]
    if len(best) > 1:
        def named(i):
            d = drafts[i]
            emps = [e for e in (_norm(x) for x in d.employer.split(",")) if e.strip()]
            return any(e in sec for e in emps) or bool(_year(d.start) and f" {_year(d.start)} " in sec)
        best = [i for i in best if named(i)] or best
    return best[0] if len(best) == 1 else None


def _tokens(s: str) -> set[str]:
    return set(re.findall(r"[a-z][a-z'\-]{3,}|\d[\d,.]*", s.translate(_PLAIN).lower()))


def _line_owners(text: str, drafts: list) -> tuple[list[str], list[Optional[int]]]:
    """For each source line, the role whose section it sits in (None in sections that belong to no single role,
    such as projects or metrics). A role section starts at a heading-like line that names the role."""
    lines: list[str] = []
    owners: list[Optional[int]] = []
    owner: Optional[int] = None
    for raw in text.translate(_PLAIN).splitlines():
        line = raw.strip()
        md_heading = line.startswith("#")
        headingish = bool(line) and not line.startswith(("|", "-", "*", "\u2022", ">")) and len(line) < 120
        if md_heading or headingish:
            o = _section_owner(line, drafts)
            if o is not None:
                owner = o
            elif md_heading:
                owner = None
        lines.append(line)
        owners.append(owner)
    return lines, owners


def _source_owner(bullet: str, lines: list[str], owners: list[Optional[int]]) -> Optional[int]:
    """The role whose section holds the source line this bullet was most likely taken from (None if unclear)."""
    bt = _tokens(bullet)
    if len(bt) < 3:
        return None
    best, score = None, 0.0
    for i, line in enumerate(lines):
        if not line or line.startswith("|"):
            continue
        r = len(bt & _tokens(line)) / len(bt)
        if r > score:
            best, score = i, r
    return owners[best] if best is not None and score >= 0.6 else None


def import_evidence(
    text: str,
    llm: LLM,
    existing: Optional[EvidenceFile] = None,
    progress: Optional[Callable[[str], None]] = None,
    today: Optional[date] = None,
) -> EvidenceFile:
    """Two passes over the source: the skeleton (roles, dates, credentials...), then results per role.
    Everything comes back as 'needs-check' so the person confirms it before it is ever used."""
    today = today or date.today()
    text = text[:60000]
    say = progress or (lambda _msg: None)
    source_numbers = numbers_in(text)

    say("Reading your roles and dates")
    skel = llm.chat_json("import_skeleton", {"source": text}, SkeletonDraft)
    drafts = [rd for rd in skel.roles if rd.employer.strip() or rd.title.strip()]

    ids = _Ids()
    roles: list[Role] = []
    src_lines, src_owners = _line_owners(text, drafts)
    for i, rd in enumerate(drafts):
        title, employer = _tidy(rd.title), _tidy(rd.employer)
        say(f"Finding results for {title}{' at ' + employer if employer else ''} ({i + 1} of {len(drafts)})")
        summary = ""
        try:
            bdraft = llm.chat_json("import_bullets",
                                   {"source": text, "role": f"{title}{' at ' + employer if employer else ''} ({rd.start or '?'} to {rd.end or 'present'})"},
                                   BulletsDraft)
        except LLMError as e:
            logger.warning("Could not read results for %s at %s: %s", title, employer, e)
            bdraft = BulletsDraft()
            summary = "Results for this role could not be read automatically - add them by hand."
        rid = ids.new("role-", f"{employer} {title}")
        bullets: list[Bullet] = []
        seen: set[str] = set()
        # Keep only lines that come from this role's own section (or from a section that belongs to no role).
        # Models file results under the wrong job when dates overlap, and say so with confidence.
        kept, borrowed, own = [], 0, 0
        for b in bdraft.bullets:
            traced = _source_owner(b.text, src_lines, src_owners)
            owner = traced if traced is not None else _section_owner(b.section, drafts)
            if owner is not None and owner != i:
                borrowed += 1
                logger.info("Dropped a line filed under %s that belongs to %s", title, drafts[owner].title)
                continue
            own += traced == i    # only the source counts as proof; the model's own label does not
            kept.append(b)
        if borrowed and not own:
            kept = []   # no section of its own in the source: the rest is borrowed too
        for b in kept:
            t = _tidy(b.text)
            if not t or t.lower() in seen:
                continue
            seen.add(t.lower())
            metrics = sorted(numbers_in(t))
            flags = [f"Number {m} not found in your source - check it" for m in metrics if m not in source_numbers]
            bullets.append(Bullet(id=_bullet_id(rid, len(bullets) + 1), text=t, metrics=metrics,
                                  tags=_clean_list([_tidy(x).lower() for x in b.tags]), story=_tidy(b.story),
                                  status="needs-check", source="imported", flags=flags))
        end = _tidy(rd.end) or _end_from_source(text, title, _tidy(rd.start))
        last_year = _year(end) or _year(rd.start)
        roles.append(Role(id=rid, employer=employer, title=title, location=_tidy(rd.location),
                          start=_tidy(rd.start), end=end, summary=summary, bullets=bullets,
                          status="needs-check", collapse=bool(last_year and today.year - last_year > 15)))

    never_claim = _clean_list(skel.never_claim)
    never_lower = [n.lower() for n in never_claim]
    skills = [Skill(id=ids.new("skill-", s), name=s) for s in _clean_list(skel.skills)
              if not any(n == s.lower() or n in s.lower() or s.lower() in n for n in never_lower)]
    credentials = [_credential(c, ids) for c in skel.credentials if (c.name or c.institution).strip()]
    awards = [Award(id=ids.new("award-", a.title), title=_tidy(a.title), issuer=_tidy(a.issuer), year=_tidy(a.year))
              for a in skel.awards if a.title.strip()]

    if not (existing and existing.roles):
        say("Done")
        return EvidenceFile(contact=skel.contact, headline=_tidy(skel.headline), summary=_tidy(skel.summary), roles=roles,
                            credentials=credentials, awards=awards, skills=skills, never_claim=never_claim)

    # Merge: keep everything the person already has (including what they confirmed).
    ev = existing.model_copy(deep=True)
    taken = {r.id for r in ev.roles} | {b.id for r in ev.roles for b in r.bullets}
    taken |= {c.id for c in ev.credentials} | {a.id for a in ev.awards} | {s.id for s in ev.skills}
    ids = _Ids(taken)
    by_pair = {(r.employer.lower(), r.title.lower()): r for r in ev.roles}
    for r in roles:
        match = by_pair.get((r.employer.lower(), r.title.lower()))
        if match is None:
            new_id = ids.new("role-", f"{r.employer} {r.title}")
            for n, b in enumerate(r.bullets, 1):
                b.id = _bullet_id(new_id, n)
            r.id = new_id
            ev.roles.append(r)
            by_pair[(r.employer.lower(), r.title.lower())] = r
            continue
        have = {b.text.lower() for b in match.bullets}
        n = len(match.bullets)
        for b in r.bullets:
            if b.text.lower() in have:
                continue
            have.add(b.text.lower())
            n += 1
            b.id = _bullet_id(match.id, n)
            while b.id in taken:
                n += 1
                b.id = _bullet_id(match.id, n)
            taken.add(b.id)
            match.bullets.append(b)

    def union(current: list, new: list, key) -> None:
        names = {key(x).lower() for x in current}
        for x in new:
            if key(x).lower() not in names:
                names.add(key(x).lower())
                current.append(x)

    for item in skills + credentials + awards:
        prefix = item.id.split("-")[0] + "-"
        item.id = ids.new(prefix, getattr(item, "name", "") or getattr(item, "title", ""))
    union(ev.skills, skills, lambda s: s.name)
    union(ev.credentials, credentials, lambda c: c.name)
    union(ev.awards, awards, lambda a: a.title)
    ev.never_claim = _clean_list(ev.never_claim + never_claim)
    never_lower = [n.lower() for n in ev.never_claim]
    ev.skills = [s for s in ev.skills if s.status == "confirmed" or not any(n == s.name.lower() for n in never_lower)]
    for field in ("name", "location", "phone", "email", "linkedin"):
        if not getattr(ev.contact, field):
            setattr(ev.contact, field, getattr(skel.contact, field))
    ev.headline = ev.headline or skel.headline
    ev.summary = ev.summary or skel.summary
    say("Done")
    return ev
