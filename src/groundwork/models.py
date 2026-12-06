from datetime import date
from typing import Literal, Optional, Union, List, Dict, Tuple
from pydantic import BaseModel, Field
from typing import Any

Status = Literal["confirmed", "needs-check", "retired"]
Grade = Literal["strong", "stretch", "long-shot", "knockout"]
TrackStatus = Literal["drafted", "applied", "screen", "interview", "offer", "rejected", "not-pursuing"]
Pipeline = Literal["idle", "analyzing", "analyzed", "drafting", "ready", "error"]

class Contact(BaseModel):
    name: str = ""
    location: str = ""
    phone: str = ""
    email: str = ""
    linkedin: str = ""

class Bullet(BaseModel):
    id: str
    text: str
    metrics: List[str] = Field(default_factory=list)
    tags: List[str] = Field(default_factory=list)
    story: str = ""
    status: Status = "needs-check"
    source: str = ""
    flags: List[str] = Field(default_factory=list)

class Role(BaseModel):
    id: str
    employer: str
    title: str
    location: str = ""
    start: str = ""
    end: str = ""
    summary: str = ""
    bullets: List[Bullet] = Field(default_factory=list)
    status: Status = "needs-check"
    collapse: bool = False

class Credential(BaseModel):
    id: str
    name: str
    institution: str = ""
    year: str = ""
    state: Literal["completed", "in-progress", "coursework"] = "completed"
    wording: str = ""
    status: Status = "needs-check"

class Award(BaseModel):
    id: str
    title: str
    issuer: str = ""
    year: str = ""
    status: Status = "needs-check"

class Skill(BaseModel):
    id: str
    name: str
    status: Status = "needs-check"

class Lane(BaseModel):
    name: str
    keywords: List[str] = Field(default_factory=list)

class Preferences(BaseModel):
    lanes: List[Lane] = Field(default_factory=list)
    dealbreakers: List[str] = Field(default_factory=list)
    off_field_titles: List[str] = Field(default_factory=list)  # title words for jobs outside the person's field
    level_ceiling: List[str] = Field(default_factory=list)  # title words for jobs above the level they're aiming for
    part_time_ok: bool = True
    specialty_fields: Dict[str, List[str]] = Field(default_factory=dict)  # field -> terms; 2+ in a posting sets it aside
    region: Literal["CA", "US"] = "CA"
    max_pages: int = 2
    salary_floor: str = ""
    earliest_year: Optional[int] = None

class Voice(BaseModel):
    samples: List[str] = Field(default_factory=list)
    banned_words: List[str] = Field(default_factory=list)
    opening_line: str = ""

class ScreenerAnswer(BaseModel):
    question: str
    answer: str

class EvidenceFile(BaseModel):
    schema_version: str = "groundwork/1"
    contact: Contact = Field(default_factory=Contact)
    headline: str = ""
    summary: str = ""
    roles: List[Role] = Field(default_factory=list)
    credentials: List[Credential] = Field(default_factory=list)
    awards: List[Award] = Field(default_factory=list)
    skills: List[Skill] = Field(default_factory=list)
    never_claim: List[str] = Field(default_factory=list)
    preferences: Preferences = Field(default_factory=Preferences)
    voice: Voice = Field(default_factory=Voice)
    screener_bank: List[ScreenerAnswer] = Field(default_factory=list)

    def find(self, item_id: str) -> Optional[Union[Role, Bullet, Credential, Award, Skill]]:
        # Search roles
        for role in self.roles:
            if role.id == item_id:
                return role
            for bullet in role.bullets:
                if bullet.id == item_id:
                    return bullet

        # Search credentials
        for cred in self.credentials:
            if cred.id == item_id:
                return cred

        # Search awards
        for award in self.awards:
            if award.id == item_id:
                return award

        # Search skills
        for skill in self.skills:
            if skill.id == item_id:
                return skill

        return None

    def set_status(self, item_id: str, status: Status) -> bool:
        item = self.find(item_id)
        if item is None:
            return False

        if isinstance(item, Bullet):
            item.status = status
            # If bullet is confirmed and parent role is needs-check, confirm the role
            for role in self.roles:
                if role.id == item_id:
                    role.status = status
                    return True
                for bullet in role.bullets:
                    if bullet.id == item_id:
                        if status == "confirmed" and role.status == "needs-check":
                            role.status = "confirmed"
                        return True
        else:
            item.status = status

        return True

    def confirmed_roles(self) -> List[Role]:
        confirmed = [r for r in self.roles if r.status == "confirmed"]
        # Sort by end date descending, then start date descending
        return sorted(confirmed, key=lambda r: (r.end or "9999", r.start), reverse=True)

    def confirmed_bullets(self) -> List[Tuple[Role, Bullet]]:
        result = []
        for role in self.confirmed_roles():
            for bullet in role.bullets:
                if bullet.status == "confirmed":
                    result.append((role, bullet))
        return result

    def corpus(self) -> str:
        parts = []
        parts.append(self.headline.lower())
        parts.append(self.summary.lower())

        for role in self.confirmed_roles():
            parts.append(role.title.lower())
            parts.append(role.employer.lower())
            for bullet in role.bullets:
                if bullet.status == "confirmed":
                    parts.append(bullet.text.lower())
                    parts.extend([tag.lower() for tag in bullet.tags])

        for cred in self.credentials:
            if cred.status == "confirmed":
                parts.append(cred.name.lower())
                parts.append(cred.wording.lower())

        for award in self.awards:
            if award.status == "confirmed":
                parts.append(award.title.lower())

        for skill in self.skills:
            if skill.status == "confirmed":
                parts.append(skill.name.lower())

        return " ".join(parts)

    def stats(self) -> Dict[str, int]:
        stats = {"confirmed": 0, "needs-check": 0, "retired": 0, "total": 0}

        for role in self.roles:
            stats[role.status] += 1
            stats["total"] += 1
            for bullet in role.bullets:
                stats[bullet.status] += 1
                stats["total"] += 1

        for cred in self.credentials:
            stats[cred.status] += 1
            stats["total"] += 1

        for award in self.awards:
            stats[award.status] += 1
            stats["total"] += 1

        for skill in self.skills:
            stats[skill.status] += 1
            stats["total"] += 1

        return stats

    def to_json_resume(self) -> Dict[str, Any]:
        basics = {
            "name": self.contact.name,
            "email": self.contact.email,
            "phone": self.contact.phone,
            "url": self.contact.linkedin,
            "label": self.headline,
            "summary": self.summary,
            "location": {"city": self.contact.location}
        }

        work = []
        for role in self.confirmed_roles():
            highlights = [b.text for b in role.bullets if b.status == "confirmed"]
            work.append({
                "name": role.employer,
                "position": role.title,
                "startDate": role.start,
                "endDate": role.end,
                "highlights": highlights
            })

        education = []
        for cred in self.credentials:
            if cred.status == "confirmed":
                education.append({
                    "institution": cred.institution,
                    "area": cred.name,
                    "endDate": cred.year
                })

        awards = []
        for award in self.awards:
            if award.status == "confirmed":
                awards.append({
                    "title": award.title,
                    "awarder": award.issuer,
                    "date": award.year
                })

        skills = [{"name": s.name} for s in self.skills if s.status == "confirmed"]

        return {
            "basics": basics,
            "work": work,
            "education": education,
            "awards": awards,
            "skills": skills
        }

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

def parse_ym(s: str) -> Optional[Tuple[int, Optional[int]]]:
    if not s:
        return None
    parts = s.split("-")
    if len(parts) == 1:
        try:
            year = int(parts[0])
            return (year, None)
        except ValueError:
            return None
    elif len(parts) == 2:
        try:
            year = int(parts[0])
            month = int(parts[1])
            if 1 <= month <= 12:
                return (year, month)
        except ValueError:
            pass
    return None

def format_ym(s: str) -> str:
    parsed = parse_ym(s)
    if parsed is None:
        return "Present"
    year, month = parsed
    if month is None:
        return str(year)
    return f"{MONTHS[month - 1]} {year}"

def format_range(start: str, end: str) -> str:
    start_str = format_ym(start)
    end_str = format_ym(end)
    return f"{start_str} – {end_str}"

def months_between(start: str, end: str, today: Optional[date] = None) -> int:
    """Inclusive month count. Empty end = today. Year-only start counts from January,
    year-only end counts to December. Unparseable start returns 0."""
    start_parsed = parse_ym(start)
    if start_parsed is None:
        return 0
    start_year, start_month = start_parsed[0], start_parsed[1] or 1
    if not (end or "").strip():
        today = today or date.today()
        end_year, end_month = today.year, today.month
    else:
        end_parsed = parse_ym(end)
        if end_parsed is None:
            return 0
        end_year, end_month = end_parsed[0], end_parsed[1] or 12
    return max(0, (end_year - start_year) * 12 + (end_month - start_month) + 1)


def slugify(text: str, max_len: int = 40) -> str:
    import re
    # Convert to lowercase
    slug = text.lower()
    # Replace non-alphanumeric characters with hyphens
    slug = re.sub(r'[^a-z0-9]+', '-', slug)
    # Collapse multiple hyphens
    slug = re.sub(r'-+', '-', slug)
    # Trim to max_len
    slug = slug[:max_len]
    # Remove leading and trailing hyphen
    slug = slug.strip('-')
    return slug

class Requirement(BaseModel):
    id: str
    text: str
    kind: Literal["basic", "preferred"]
    category: Literal["experience", "skill", "tool", "education", "credential", "language", "location", "authorization", "other"] = "other"
    years: Optional[int] = None

class Posting(BaseModel):
    title: str = ""
    company: str = ""
    location: str = ""
    remote: str = ""
    pay_range: str = ""
    level: str = ""
    ai_screening_disclosed: bool = False
    requirements: List[Requirement] = Field(default_factory=list)
    key_terms: List[str] = Field(default_factory=list)
    summary: str = ""

class RequirementMatch(BaseModel):
    requirement_id: str
    evidence_ids: List[str] = Field(default_factory=list)
    note: str = ""
    met: bool = False

class Verdict(BaseModel):
    grade: Grade
    label: str
    basic_met: int = 0
    basic_total: int = 0
    preferred_met: int = 0
    preferred_total: int = 0
    knockouts: List[str] = Field(default_factory=list)
    gaps: List[str] = Field(default_factory=list)
    in_lane: bool = False
    lane: Optional[str] = None
    reasons: List[str] = Field(default_factory=list)
    years_total: float = 0.0

class BulletChoice(BaseModel):
    bullet_id: str
    text: str

class RolePlan(BaseModel):
    role_id: str
    bullets: List[BulletChoice] = Field(default_factory=list)

class TailorPlan(BaseModel):
    headline: str = ""
    summary: str = ""
    skills: List[str] = Field(default_factory=list)
    hiring_problem: str = ""
    lead_bullet_id: str = ""
    roles: List[RolePlan] = Field(default_factory=list)

class ResumeRole(BaseModel):
    title: str
    employer: str
    location: str = ""
    dates: str
    bullets: List[str] = Field(default_factory=list)
    sort_end: str = Field("", exclude=True)     # for ordering only; never shown
    sort_start: str = Field("", exclude=True)

class ResumeDoc(BaseModel):
    name: str
    contact_line: str
    headline: str = ""
    summary: str = ""
    skills: List[str] = Field(default_factory=list)
    roles: List[ResumeRole] = Field(default_factory=list)
    earlier: str = ""
    education: List[str] = Field(default_factory=list)
    awards: List[str] = Field(default_factory=list)

class CheckResult(BaseModel):
    name: str
    ok: bool
    detail: str = ""

class StatusChange(BaseModel):
    status: TrackStatus
    at: str  # ISO timestamp

class PrepItem(BaseModel):
    """One posting requirement, the evidence that answers it, and a talking point built only from that evidence."""
    requirement: str
    kind: str = "basic"
    evidence: List[str] = Field(default_factory=list)
    question: str = ""
    talking_point: str = ""


class Application(BaseModel):
    id: str
    created: str
    updated: str
    posting_text: str
    posting: Optional[Posting] = None
    matches: List[RequirementMatch] = Field(default_factory=list)
    verdict: Optional[Verdict] = None
    plan: Optional[TailorPlan] = None
    resume: Optional[ResumeDoc] = None
    letter: str = ""
    why_note: str = ""
    checks: List[CheckResult] = Field(default_factory=list)
    issues: List[str] = Field(default_factory=list)
    files: Dict[str, str] = Field(default_factory=dict)
    pipeline: Pipeline = "idle"
    stage: str = ""
    error: str = ""
    status: TrackStatus = "drafted"
    history: List[StatusChange] = Field(default_factory=list)
    notes: str = ""
    source: Literal["cold", "referral", "recruiter", "alert"] = "cold"
    applied_on: str = ""
    posting_url: str = ""
    found_on: str = ""      # the job board Groundwork found it on, if it did
    auto: bool = False      # drafted by Groundwork on its own, from a found job that graded well
    prep: List[PrepItem] = Field(default_factory=list)
    prep_state: Literal["", "working", "ready", "error"] = ""
    followups_done: List[str] = Field(default_factory=list)

class Settings(BaseModel):
    ollama_url: str = "http://127.0.0.1:11434"
    writer_model: str = "gpt-oss:20b"
    parser_model: str = "gpt-oss:20b"


MailKind = Literal["received", "viewed", "assessment", "interview", "rejected", "offer"]


class GmailConnection(BaseModel):
    """The Gmail connection a person set up in Settings. The app password itself lives in the Vault, not here."""
    address: str = ""
    auto_check: bool = True
    every_minutes: int = 60
    first_days: int = 30
    last_check: str = ""
    last_error: str = ""
    last_found: int = 0


class MailItem(BaseModel):
    """An email from Gmail that looks like a reply to an application. Only these fields are kept."""
    id: str
    account: str
    received: str = ""
    from_name: str = ""
    from_addr: str = ""
    subject: str = ""
    snippet: str = ""
    kind: MailKind = "received"
    screen: bool = False
    app_id: str | None = None
    company: str = ""
    suggested: TrackStatus | None = None
    state: Literal["new", "done", "dismissed"] = "new"
    found: str = ""
    resolved: str = ""


# ---- job discovery ---------------------------------------------------------------------------------------

Board = Literal["jobbank", "careerbeacon", "careerhound", "linkedin",
                "greenhouse", "lever", "ashby", "smartrecruiters", "workday"]   # the last five: employer careers sites
FoundState = Literal["reading", "queued", "checking", "ready", "unchecked", "skipped", "duplicate", "dismissed",
                     "started", "error"]


class SavedSearch(BaseModel):
    """A search results page on a job board, saved with its "newest, last day" filters switched on."""
    id: str
    board: Board
    name: str
    url: str
    enabled: bool = True


class DiscoverySettings(BaseModel):
    enabled: bool = True
    linkedin: bool = False            # off until the person turns it on: LinkedIn's terms forbid automated browsing
    times: List[str] = Field(default_factory=lambda: ["07:00", "12:00", "17:00"])
    searches: List[SavedSearch] = Field(default_factory=list)
    places: List[str] = Field(default_factory=list)   # empty: worked out from the evidence file's location
    remote_canada: bool = True
    max_age_hours: int = 30
    daily_checks: int = 20
    auto_drafts: int = 3              # applications drafted on their own per day from well-graded found jobs; 0 = off
    auto_grades: List[str] = Field(default_factory=lambda: ["strong", "stretch"])
    last_run: str = ""
    last_summary: Dict[str, Any] = Field(default_factory=dict)
    running_since: str = ""
    run_requested: str = ""
    ext_seen: str = ""
    ext_version: str = ""


class FoundJob(BaseModel):
    """A job Groundwork saw on a board. Kept so it is never opened twice, and so the list can explain itself."""
    id: str                       # "<board>:<the board's own job id>"
    board: Board
    url: str = ""
    title: str = ""
    company: str = ""
    location: str = ""
    pay: str = ""
    posted: str = ""              # best estimate, ISO
    posted_text: str = ""         # as the board showed it ("Posted 3 hours ago")
    seen: str = ""
    search: str = ""
    card: str = ""                # the text of the job's card in the results list
    text: str = ""                # the posting itself, once read
    key: str = ""                 # normalised title + company, for spotting one job on two boards
    also_on: List[str] = Field(default_factory=list)
    dup_of: str = ""
    state: FoundState = "reading"
    score: int = 0
    lane: str = ""
    skip: str = ""                # why it was set aside, in plain words
    priority: bool = False        # the person asked for this fit check
    posting: Optional[Posting] = None
    matches: List[RequirementMatch] = Field(default_factory=list)
    verdict: Optional[Verdict] = None
    checked: str = ""
    error: str = ""
    dismissed_why: str = ""
    app_id: Optional[str] = None
    rating: Literal["", "yes", "no"] = ""   # the person's own call: would they apply? Used to measure the filter
    rated: str = ""
    tries: int = 0                # times Groundwork asked the extension to open it
    opened: str = ""              # when it last did
