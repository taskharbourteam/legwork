import re
from datetime import date
from typing import Callable, List, Literal, Optional, Tuple

from pydantic import BaseModel, Field

from groundwork.models import (
    Posting,
    Requirement,
    RequirementMatch,
    TailorPlan,
    RolePlan,
    BulletChoice,
    Verdict,
    EvidenceFile,
    Role,
    format_range,
)
from groundwork.render import _plain_words
from groundwork.verify import BANNED_PHRASES, numbers_in, split_sentences, verify_plan, verify_letter
from groundwork.verdict import grade, years_for_roles
from groundwork.llm import LLM
from groundwork.trim import trim_unsupported
from groundwork.ground import drop_ungrounded

# Draft schemas (what the model fills in; code turns them into real models)
class RequirementDraft(BaseModel):
    text: str
    kind: Literal["basic", "preferred"] = "basic"
    category: Literal["experience", "skill", "tool", "education", "credential", "language", "location",
                      "authorization", "other"] = "other"
    years: Optional[int] = None


class PostingDraft(BaseModel):
    title: str = ""
    company: str = ""
    location: str = ""
    remote: str = ""
    pay_range: str = ""
    level: str = ""
    ai_screening_disclosed: bool = False
    requirements: List[RequirementDraft] = []
    key_terms: List[str] = []
    summary: str = ""


class MatchItem(BaseModel):
    requirement_id: str
    evidence_ids: List[str]
    note: str = ""

class MatchDraft(BaseModel):
    matches: List[MatchItem] = []

class LetterDraft(BaseModel):
    paragraphs: List[str] = []

AI_SCREEN_RE = re.compile(
    r"\b(AI|artificial intelligence|automated)\b[^.]{0,80}\b(screen|assess|evaluat|select|review)",
    re.I,
)

def parse_posting(text: str, llm: LLM) -> Posting:
    draft = llm.chat_json("parse_posting", {"posting": text[:30000]}, PostingDraft)
    seen = set()
    reqs: List[Requirement] = []
    for r in draft.requirements:
        r.text = r.text.strip()
        if not r.text or r.text in seen:
            continue
        seen.add(r.text)
        reqs.append(
            Requirement(
                id=f"r{len(reqs) + 1}",
                text=r.text,
                kind=r.kind,
                category=r.category,
                years=r.years,
            )
        )
    key_terms = []
    seen_terms = set()
    for term in draft.key_terms:
        if term not in seen_terms:
            seen_terms.add(term)
            key_terms.append(term)
            if len(key_terms) >= 12:
                break
    return Posting(
        title=draft.title,
        company=draft.company,
        location=draft.location,
        remote=draft.remote,
        pay_range=draft.pay_range,
        level=draft.level,
        ai_screening_disclosed=draft.ai_screening_disclosed or bool(AI_SCREEN_RE.search(text)),
        requirements=reqs,
        key_terms=key_terms,
        summary=draft.summary,
    )

def evidence_catalog(ev: EvidenceFile) -> List[Tuple[str, str]]:
    catalog: List[Tuple[str, str]] = []
    for role in ev.confirmed_roles():
        catalog.append(
            (
                role.id,
                f"{role.title} at {role.employer} ({format_range(role.start, role.end)})",
            )
        )
        for bullet in role.bullets:
            if bullet.status == "confirmed":
                catalog.append((bullet.id, bullet.text))
    for cred in ev.credentials:
        if cred.status == "confirmed":
            state = {"in-progress": " (in progress, not completed)", "coursework": " (coursework only, not completed)"}.get(cred.state, "")
            text = cred.wording or cred.name
            if cred.institution and cred.institution.lower() not in text.lower():
                text += f", {cred.institution}"   # "State of Michigan" is what makes an RN licence a Michigan licence
            catalog.append((cred.id, text + state))
    for skill in ev.skills:
        if skill.status == "confirmed":
            catalog.append((skill.id, f"Skill: {skill.name}"))
    for award in ev.awards:
        if award.status == "confirmed":
            catalog.append((award.id, f"Award: {award.title}"))
    return catalog

# Above a typical evidence file (~55 items), so normally everything is sent. Word-overlap selection dropped strong
# lines worded differently from postings and lowered a grade in testing, so it is only a guard for very large files.
MATCH_EVIDENCE_LIMIT = 60


def select_evidence(catalog: List[Tuple[str, str]], posting: Posting,
                    limit: int = MATCH_EVIDENCE_LIMIT) -> List[Tuple[str, str]]:
    """Select a focused subset of evidence items for matching against a posting."""
    if len(catalog) <= limit:
        return catalog

    want = _content(" ".join([posting.title, *(r.text for r in posting.requirements), *posting.key_terms]))
    anchors = {i for i, (cid, _) in enumerate(catalog) if cid.startswith(("role-", "cred-", "award-"))}
    scored = []
    for i, (cid, text) in enumerate(catalog):
        if i not in anchors:
            score = len(_content(text) & want)
            if text.startswith("Skill: "):
                skill = text.split("Skill: ", 1)[1].strip()
                if any(skill.lower() in r.text.lower() for r in posting.requirements):
                    score += 1
            scored.append((i, score))

    keep_count = max(limit - len(anchors), 10)
    scored.sort(key=lambda x: (-x[1], x[0]))  # stable sort on -score, then original index
    keep_indices = set(anchors) | {i for i, _ in scored[:keep_count]}

    return [item for i, item in enumerate(catalog) if i in keep_indices]


def match_requirements(
    posting: Posting, ev: EvidenceFile, llm: LLM
) -> List[RequirementMatch]:
    if not posting.requirements:
        return []
    catalog = select_evidence(evidence_catalog(ev), posting)
    catalog_ids = {cid for cid, _ in catalog}
    vars = {
        "title": posting.title,
        "company": posting.company,
        "requirements": "\n".join(
            f"{r.id} | {r.kind} | {r.text}" for r in posting.requirements
        ),
        # Short ids (E1, E2...) instead of long slugs: small models copy them reliably.
        "evidence": "\n".join(f"E{n} | {line}" for n, (_cid, line) in enumerate(catalog, 1)),
    }
    alias = {f"E{n}": cid for n, (cid, _line) in enumerate(catalog, 1)}

    def resolve(eid: str) -> Optional[str]:
        e = (eid or "").strip().upper()
        return alias.get(e) or (eid if eid in catalog_ids else None)

    draft = llm.chat_json("match", vars, MatchDraft)
    skills = [(sk.id, sk.name) for sk in ev.skills if sk.status == "confirmed" and len(sk.name) >= 2]
    matches: List[RequirementMatch] = []
    for r in posting.requirements:
        item = next((m for m in draft.matches if m.requirement_id == r.id), None)
        evidence_ids = list(dict.fromkeys(x for x in (resolve(e) for e in item.evidence_ids) if x))[:4] if item else []
        note = item.note if item else ""
        # A confirmed skill the requirement names outright is direct evidence; small models often miss it.
        named = [(sid, name) for sid, name in skills
                 if sid not in evidence_ids and re.search(rf"(?<![\w]){re.escape(name)}(?![\w])", r.text, re.I)]
        if named:
            if not evidence_ids:
                note = "Skill: " + ", ".join(n for _, n in named[:3])
            evidence_ids = (evidence_ids + [sid for sid, _ in named])[:4]
        matches.append(RequirementMatch(requirement_id=r.id, evidence_ids=evidence_ids, note=note, met=False))
    return matches

def analyze(
    posting_text: str,
    ev: EvidenceFile,
    llm: LLM,
    progress: Optional[Callable[[str], None]] = None,
) -> Tuple[Posting, List[RequirementMatch], "Verdict"]:
    if progress:
        progress("Reading the posting")
    posting = parse_posting(posting_text, llm)
    if progress:
        progress("Checking your evidence against each requirement")
    matches = match_requirements(posting, ev, llm)
    if progress:
        progress("Grading the fit")
    verdict, cleaned_matches = grade(posting, matches, ev)
    return posting, cleaned_matches, verdict

def _career_facts(ev: EvidenceFile) -> str:
    """Whole-career numbers worked out from confirmed roles, so the summary never guesses ("8+ years")."""
    roles = ev.confirmed_roles()
    years = [int(m.group(0)) for r in roles for m in [re.match(r"\d{4}", r.start or "")] if m]
    if not years:
        return "none"
    first = min(years)
    span = date.today().year - first
    lead = [r for r in roles if re.search(r"manager|lead|supervisor|director|head", r.title, re.I)]
    lead_first = min((int(r.start[:4]) for r in lead if (r.start or "")[:4].isdigit()), default=None)
    out = f"working since {first} ({span} years in total)"
    if lead_first:
        out += f"; leading teams since {lead_first}"
    per = [f"{r.title} at {r.employer}: {int(years_for_roles(ev, {r.id}))} years" for r in roles
           if int(years_for_roles(ev, {r.id})) >= 1]
    if per:
        out += "; years in each role (use these for experience in one field): " + "; ".join(per)
    return out


_YEARS_IN = re.compile(r"(\d+)\+?\s+years?(?:\s+of\s+(?:\w+\s+)?experience)?\s+(?:in|of|as|on|with)\s+([^.;]+)", re.I)


def _field_years_overstated(sent: str, ev: EvidenceFile) -> bool:
    """ "12 years of experience in adult medical-surgical care" when only 9 of those years were in med-surg.
    Counts the years of the roles whose title and lines mention the field; unknown fields are left to the checker."""
    for m in _YEARS_IN.finditer(sent):
        claimed, field = int(m.group(1)), _content(m.group(2))
        if not field:
            continue
        ids = set()
        for r in ev.confirmed_roles():
            text = _content(r.title + " " + " ".join(b.text for b in r.bullets if b.status == "confirmed"))
            if len(field & text) / len(field) >= 0.5:
                ids.add(r.id)
        if ids and claimed > years_for_roles(ev, ids) + 0.5:
            return True
    return False


def tailor(
    posting: Posting,
    verdict: "Verdict",
    matches: List[RequirementMatch],
    ev: EvidenceFile,
    llm: LLM,
    feedback: str = "",
) -> Tuple[TailorPlan, List[str]]:
    earliest = ev.preferences.earliest_year
    roles: List[Role] = []
    for role in ev.confirmed_roles():
        if role.collapse:
            continue
        year_str = role.end or role.start
        if not year_str:
            continue
        year = int(re.match(r"(\d{4})", year_str).group(1))
        if earliest and year < earliest:
            continue
        roles.append(role)
    evidence_lines: List[str] = []
    alias: dict = {}   # short id (R1, R1.2) -> real id; small models copy short ids reliably
    for i, role in enumerate(roles, 1):
        alias[f"R{i}"] = role.id
        evidence_lines.append(
            f"ROLE R{i}: {role.title} at {role.employer}, {format_range(role.start, role.end)}"
        )
        j = 0
        for bullet in role.bullets:
            if bullet.status == "confirmed":
                j += 1
                alias[f"R{i}.{j}"] = bullet.id
                evidence_lines.append(f"  R{i}.{j} | {bullet.text}")
    req_lines = [
        f"- (must) {r.text}" if r.kind == "basic" else f"- (nice) {r.text}"
        for r in posting.requirements
    ]
    voice = ""
    if ev.voice.samples:
        voice = "HOW THE PERSON WRITES:\n" + "\n".join(
            s[:600] for s in ev.voice.samples[:2]
        )
    max_first = 6 if ev.preferences.max_pages >= 2 else 4
    max_other = 4 if ev.preferences.max_pages >= 2 else 3
    vars = {
        "title": posting.title,
        "company": posting.company,
        "requirements": "\n".join(req_lines),
        "key_terms": ",".join(posting.key_terms),
        "evidence": "\n".join(evidence_lines),
        "skills": ",".join(
            s.name for s in ev.skills if s.status == "confirmed"
        ),
        "voice": voice,
        "facts": _career_facts(ev),
        "banned": ",".join(BANNED_PHRASES),
        "max_first": str(max_first),
        "max_other": str(max_other),
        "lessons": _lessons(),
        "feedback": ("\nA REVIEWER READ YOUR LAST DRAFT. Fix this, using only the evidence above: " + feedback) if feedback else "",
    }
    plan = llm.chat_json("tailor", vars, TailorPlan, temperature=0.3)
    real = lambda x: alias.get((x or "").strip().upper(), x)
    plan.lead_bullet_id = real(plan.lead_bullet_id)
    for rp in plan.roles:
        rp.role_id = real(rp.role_id)
        for bc in rp.bullets:
            bc.bullet_id = real(bc.bullet_id)
    # Ensure all roles present
    role_map = {r.role_id: r for r in plan.roles}
    new_roles: List[RolePlan] = []
    for role in roles:
        rplan = role_map.get(role.id)
        if not rplan or not rplan.bullets:
            confirmed = [b for b in role.bullets if b.status == "confirmed"][:3]
            bullets = [BulletChoice(bullet_id=b.id, text=b.text) for b in confirmed]
            rplan = RolePlan(role_id=role.id, bullets=bullets)
        # cap bullets
        cap = max_first if role == roles[0] else max_other
        rplan.bullets = rplan.bullets[:cap]
        new_roles.append(rplan)
    plan.roles = new_roles
    plan.headline = _focus_headline(_truthful_headline(plan.headline, ev), posting, ev)
    plan, notes = verify_plan(plan, ev, numbers_in(_career_facts(ev)))
    notes = judge_left_out_skills(plan, notes, ev, llm)
    orig_words = len(plan.summary.split())
    plan.summary, more = _check_summary(plan.summary, ev, llm)
    gutted = len(split_sentences(plan.summary)) < 2 or len(plan.summary.split()) < 25
    if orig_words >= 25 and gutted and "SUMMARY RETRY" not in feedback:
        # The fact-checker removed most of the summary. Ask once more, with the reason.
        return tailor(posting, verdict, matches, ev, llm,
                      feedback=(feedback + " SUMMARY RETRY: your last summary made claims the evidence does not support "
                                "(years of experience, a field the person has not worked in, invented numbers). Write 2 sentences "
                                "using only the evidence lines and CAREER FACTS, with no years of experience.").strip())
    if len(split_sentences(plan.summary)) < 2:
        plan.summary = _with_lead_sentence(plan, ev)
    return plan, notes + more


def _check_summary(summary: str, ev: EvidenceFile, llm: LLM) -> Tuple[str, List[str]]:
    """The summary is the one place the model writes freely, so the fact-checker reads it too. It caught
    "12 years of experience in medical-surgical care" for a nurse with 12 years in total but 9 in med-surg."""
    if not summary.strip():
        return summary, []
    lines: List[str] = []
    for r in ev.confirmed_roles():
        span = f"{(r.start or '')[:4]}-{(r.end or '')[:4] or 'Present'}"
        lines.append(f"ROLE: {r.title} at {r.employer} ({span})")
        lines += [f"- {b.text}" for b in r.bullets if b.status == "confirmed"]
    creds = [c.wording or c.name for c in ev.credentials if c.status == "confirmed"]
    if creds:
        lines.append("CREDENTIALS: " + "; ".join(creds))
    skills = [k.name for k in ev.skills if k.status == "confirmed"]
    if skills:
        lines.append("SKILLS: " + ", ".join(skills))
    lines.append("CAREER: " + _career_facts(ev) + ", across all the roles above, not in any one field")
    try:
        chk = llm.chat_json("letter_check", {"evidence": "\n".join(lines), "why": "", "letter": summary}, ClaimCheck)
    except Exception:   # a safety net; never blocks the drafts
        chk = ClaimCheck()
    bad = [q.strip().lower() for q in chk.unsupported if q.strip() and q.strip().lower() in summary.lower()]
    _f = _career_facts(ev)
    allowed = set(re.findall(r"\((\d+) years in total", _f))
    _m = re.search(r"leading teams since (\d{4})", _f)
    if _m:
        allowed.add(str(date.today().year - int(_m.group(1))))
    def _bad_years(sent: str) -> bool:
        return any(m.group(1) not in allowed for m in re.finditer(r"(\d+)\+?\s*(?:years|yrs)", sent, re.I))
    all_bullets = ([b.text for r in ev.confirmed_roles() for b in r.bullets if b.status == "confirmed"]
                   + [k.name for k in ev.skills if k.status == "confirmed"]
                   + [(c.wording or c.name) for c in ev.credentials if c.status == "confirmed"]
                   + [a.title for a in ev.awards if a.status == "confirmed"])
    role_ctx = " ".join(f"{r.title} {r.employer}" for r in ev.confirmed_roles()) + " " + _career_facts(ev)
    summary, ungrounded = drop_ungrounded(summary, all_bullets, role_ctx, min_ratio=0.7)
    gnotes = [f"Left out a summary sentence your evidence doesn't support: '{x}'" for x in ungrounded]
    if not summary.strip():
        return summary, gnotes
    if not bad and not any(_field_years_overstated(x, ev) or _bad_years(x) for x in split_sentences(summary)):
        return summary, gnotes
    kept, notes = [], []
    for sent in split_sentences(summary):
        if any(q in sent.lower() for q in bad) or _field_years_overstated(sent, ev) or _bad_years(sent):
            notes.append(f"Left out a summary sentence your evidence doesn't support: '{sent}'")
        else:
            kept.append(sent)
    return " ".join(kept), gnotes + notes


_HEADLINE_FREE = {"and", "&", "of", "in", "the", "with", "for", "a", "an", "experienced", "professional"}


def _words(s: str) -> List[str]:
    return [w for w in re.findall(r"[a-z0-9+#]+", (s or "").lower())]


def _truthful_headline(headline: str, ev: EvidenceFile) -> str:
    """A headline is a title the person has held, optionally followed by the posting's words for the work. Every word must
    come from a confirmed role title, the person's own headline, a confirmed credential or skill, or the text of a
    confirmed bullet, and it must contain the core word of a held title (e.g. "manager"); otherwise use the most recent
    paid role's title."""
    held = set(_words(ev.headline))
    cores = set()
    vocab = set()
    for r in ev.confirmed_roles():
        held |= set(_words(r.title))
        ws = _words(r.title)
        if ws:
            cores.add(ws[-1])
        for b in r.bullets:
            if b.status == "confirmed":
                vocab |= set(_words(b.text))
    for c in ev.credentials:
        if c.status == "confirmed":
            held |= set(_words(c.name))
    for k in ev.skills:
        if k.status == "confirmed":
            held |= set(_words(k.name))
    words = [w for w in _words(headline) if w not in _HEADLINE_FREE]
    ok = lambda w: w in held or w.rstrip("s") in held or w in vocab or w.rstrip("s") in vocab
    if words and all(ok(w) for w in words) and any(w in cores or w.rstrip("s") in cores for w in words):
        return headline
    paid = [r for r in ev.confirmed_roles() if "volunteer" not in f"{r.title} {r.employer}".lower()
            and not getattr(r, "collapse", False) and any(b.status == "confirmed" for b in r.bullets)]
    paid.sort(key=lambda r: years_for_roles(ev, {r.id}), reverse=True)   # the title held longest, not the latest short stint
    return paid[0].title if paid else (ev.headline or "")


def _lessons() -> str:
    """Rules learned from reviewing many drafts (prompts/lessons.md); empty when the file is absent."""
    from groundwork.llm import PROMPTS_DIR
    try:
        t = (PROMPTS_DIR / "lessons.md").read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    return "\nLESSONS FROM REVIEWING PAST DRAFTS (follow them):\n" + t if t else ""


def _focus_headline(headline: str, posting: Posting, ev: EvidenceFile) -> str:
    """Give a bare title the posting's own words for the work ("Team Manager | Customer Support"), but only a phrase
    every word of which the person's confirmed evidence supports."""
    if "|" in headline or len(headline.split()) > 5:
        return headline
    vocab = set()
    for r in ev.confirmed_roles():
        for b in r.bullets:
            if b.status == "confirmed":
                vocab |= set(_words(b.text))
        vocab |= set(_words(r.title))
    for k in ev.skills:
        if k.status == "confirmed":
            vocab |= set(_words(k.name))
    have = set(_words(headline))
    for term in posting.key_terms:
        ws = _words(term)
        if 2 <= len(ws) <= 3 and not set(ws) <= have and all(w in vocab or w.rstrip("s") in vocab for w in ws) \
                and not (set(ws) & {"manager", "director", "lead", "supervisor"}):
            return f"{headline} | {' '.join(w.capitalize() for w in ws)}"
    return headline


def _with_lead_sentence(plan: TailorPlan, ev: EvidenceFile) -> str:
    """When the fact gate leaves a summary thin, add the lead bullet's own result (already confirmed wording)."""
    text = ""
    for rp in plan.roles:
        for bc in rp.bullets:
            if bc.bullet_id == plan.lead_bullet_id:
                text = bc.text
    if not text:
        return plan.summary
    words = text.split()
    lead = " ".join(words[:28]).rstrip(",;")
    if lead.lower() in plan.summary.lower() or (plan.summary and lead[:40].lower() in plan.summary.lower()):
        return plan.summary
    lead = lead if lead.endswith(".") else lead + "."
    return (plan.summary + " " + lead).strip()


class SkillSupport(BaseModel):
    verdict: str = "none"
    bullet_id: str = ""
    quote: str = ""


def judge_left_out_skills(plan: TailorPlan, notes: List[str], ev: EvidenceFile, llm: LLM) -> List[str]:
    """Skills the posting asks for that are not in the confirmed list get one strict look at the evidence. A line that
    directly shows the work lets the skill stay (with the proof named); a close-but-not-quite line becomes a suggestion
    for the person to confirm on the Evidence screen. Anything else stays off the resume."""
    names = [m.group(1) for n in notes for m in [re.match(r"Left out skill '(.+?)'", n)] if m][:6]
    if not names:
        return notes
    lines, text_of = [], {}
    for r in ev.confirmed_roles():
        for b in r.bullets:
            if b.status == "confirmed":
                lines.append(f"{b.id} | {b.text}")
                text_of[b.id] = b.text
    out = [n for n in notes]
    for name in names:
        try:
            sup = llm.chat_json("skill_support", {"skill": name, "evidence": "\n".join(lines)}, SkillSupport, temperature=0.1)
        except Exception:
            continue
        src = text_of.get(sup.bullet_id.strip(), "")
        quote_ok = bool(sup.quote.strip()) and sup.quote.strip().lower() in src.lower()
        if sup.verdict == "direct" and src and quote_ok:
            if name.lower() not in [x.lower() for x in plan.skills]:
                plan.skills.append(name)
            out = [n for n in out if not n.startswith(f"Left out skill '{name}'")]
            out.append(f"Kept '{name}' because your evidence shows it: \u201c{sup.quote.strip()}\u201d")
        elif sup.verdict == "partial" and src and quote_ok:
            out = [n for n in out if not n.startswith(f"Left out skill '{name}'")]
            out.append(f"Possible skill to confirm: '{name}'. Closest evidence: \u201c{sup.quote.strip()}\u201d. "
                       "If that counts as this skill, confirm it on the Evidence screen and write fresh drafts.")
    return out


class ReviewDraft(BaseModel):
    skim_ok: bool = True
    interview_reason: str = ""
    pass_reason: str = ""
    weak_bullets: List[str] = Field(default_factory=list)
    fix_notes: str = ""


def review_plan(posting: Posting, plan: TailorPlan, ev: EvidenceFile, llm: LLM) -> ReviewDraft:
    """Recruiter-then-hiring-manager read of the draft. Advisory: a failed review never blocks drafting."""
    lines = [plan.headline, plan.summary, "Skills: " + ", ".join(plan.skills)]
    for rp in plan.roles:
        role = ev.find(rp.role_id)
        if role is not None:
            lines.append(f"{role.title}, {role.employer}")
            lines += [f"- {b.text}" for b in rp.bullets]
    reqs = "\n".join(f"- {r.text}" for r in posting.requirements)
    try:
        return llm.chat_json("review", {"title": posting.title, "company": posting.company,
                                        "requirements": reqs, "resume": "\n".join(lines)}, ReviewDraft, temperature=0.2)
    except Exception:
        return ReviewDraft()


_LETTER_STOP = {"with", "that", "this", "from", "into", "their", "both", "while", "including", "across", "using", "used"}


def _content(s: str) -> set:
    return {w for w in _words(s) if len(w) >= 4 and w not in _LETTER_STOP}


def _employer_names(employer: str) -> List[str]:
    names = {employer.strip()}
    head = re.split(r"\s+[\u2013\u2014-]\s+|,", employer)[0].strip()
    names.add(head)
    first = head.split()[0] if head.split() else ""
    if len(first) >= 4:
        names.add(first)
    return [n for n in names if n]


def _name_employers_once(letter: str, employers: set) -> str:
    """"At Corewell Health, I ... At Corewell Health, I ..." -> the second becomes "I also ...": the model repeats the
    employer at the start of every sentence despite being told not to."""
    out = []
    for para in letter.split("\n\n"):
        last, sents = "", []
        for sent in re.split(r"(?<=[.!?])\s+", para):
            m = re.match(r"At ([^,]{2,80}), (I|we) ", sent)
            name = m.group(1).strip() if m else ""
            if m and name == last:
                sent = "I also " + sent[m.end():] if not sents or not sents[-1].startswith("I also ") else "I " + sent[m.end():]
            elif m:
                last = name
            sents.append(sent)
        out.append(" ".join(sents))
    return "\n\n".join(out)


def wrong_employers(letter: str, evidence: List[Tuple[str, str]]) -> List[str]:
    """Evidence lines put under the wrong employer, or two jobs merged into one sentence. `evidence` is
    [(line text, employer)]. A sentence belongs to the employer it names, or to the last one named in its paragraph."""
    employers = sorted({e for _, e in evidence if e}, key=len, reverse=True)
    out: List[str] = []
    for para in letter.split("\n\n"):
        current = ""
        for sent in re.split(r"(?<=[.!?])\s+", para):
            low = sent.lower()
            named = [e for e in employers if any(re.search(r"\b" + re.escape(n.lower()) + r"\b", low) for n in _employer_names(e))]
            if len(named) == 1:
                current = named[0]
            elif len(named) > 1:
                current = ""
                continue
            if not current:
                continue
            have = _content(sent)
            for text, employer in evidence:
                need = _content(text)
                if employer and employer != current and len(need) >= 3 and len(need & have) / len(need) >= 0.7:
                    words = " ".join(text.split()[:7])
                    out.append(f"Wrong employer: \u201c{words} ...\u201d happened at {employer}, not {current}. "
                               "Keep each line with its own employer and never join lines from two jobs in one sentence.")
    return out

class ClaimCheck(BaseModel):
    unsupported: List[str] = []


def write_letter(
    posting: Posting,
    plan: TailorPlan,
    ev: EvidenceFile,
    llm: LLM,
    why_note: str = "",
) -> Tuple[str, List[str]]:
    # Original confirmed wording only, tagged with the role it came from.
    sources: List[Tuple[str, str]] = []

    def line_for(bullet_id: str) -> str | None:
        for role in ev.confirmed_roles():
            for b in role.bullets:
                if b.id == bullet_id and b.status == "confirmed":
                    sources.append((b.text, role.employer))
                    return f"- {b.text} [{role.title} at {role.employer}]"
        return None

    ordered: List[str] = []
    if plan.lead_bullet_id:
        ordered.append(plan.lead_bullet_id)
    ordered += [rp.bullets[0].bullet_id for rp in plan.roles if rp.bullets]
    ordered += [bc.bullet_id for rp in plan.roles for bc in rp.bullets[1:]]
    evidence: List[str] = []
    seen_ids: set[str] = set()
    for bid in ordered:
        line = line_for(bid)
        if bid in seen_ids or not line:
            continue
        seen_ids.add(bid)
        evidence.append(line)
    evidence = evidence[:6]   # a letter proves three or four things well; more turns it into a list of bullets
    voice = ""
    if ev.voice.samples:
        voice = "\n".join(s[:600] for s in ev.voice.samples[:2])
    vars = {
        "title": posting.title,
        "company": posting.company,
        "hiring_problem": plan.hiring_problem,
        "evidence": "\n".join(evidence),
        "why": why_note,
        "voice": voice,
        "banned": ",".join(BANNED_PHRASES),
        "lessons": _lessons(),
        "feedback": "",
    }
    def compose(d: "LetterDraft") -> str:
        t = "\n\n".join(p.strip() for p in d.paragraphs if p.strip())
        t = re.sub(r"(\d)\s+%", r"\1%", t)   # "95 %+" -> "95%+", as the evidence writes it
        t = _plain_words(_name_employers_once(t, {e for _, e in sources}))
        # The model sometimes stops after the evidence. A letter needs a closing line of interest.
        paras = t.split("\n\n")
        cues = ("role", "position", "this job", "i want", "i would", "i'd", "look forward", "welcome", "interest", "drawn",
                (posting.company or "").lower())
        closing = f"I would welcome the chance to bring this experience to {posting.company or 'your team'}."
        is_closing = any(c and c in paras[-1].lower() for c in cues)
        if len(paras) > 2 and not why_note.strip() and re.search(r"eager|excited|look forward|welcome|keen", paras[-2], re.I):
            paras.pop(-2)   # the model wrote its own closing before ours
        if not why_note.strip() and is_closing and len(paras) > 1:
            # With no reasons from the person, the model invents some ("my experience in managing patient flow").
            paras[-1] = closing
        elif not is_closing:
            paras.append(closing)
        return "\n\n".join(paras)

    flagged: List[str] = []

    def problems(t: str) -> List[str]:
        flagged.clear()
        found = wrong_employers(t, sources) + verify_letter(t, ev, numbers_in(" ".join([posting.title, posting.company, posting.pay_range or ""]
                                                          + [posting.summary] + [r.text for r in posting.requirements])))
        # A second read by the model: anything about the past that no evidence line says.
        try:
            chk = llm.chat_json("letter_check", {"evidence": vars["evidence"], "why": why_note, "letter": t}, ClaimCheck)
            low = t.lower()
            bad_q = [q.strip() for q in chk.unsupported
                     if q.strip() and q.strip().lower() in low and q.strip().lower() not in (why_note or "").lower()]
            flagged.extend(bad_q)
            found += [f"Not in your evidence: \u201c{q}\u201d" for q in bad_q]
        except Exception:   # the check is a safety net; a failed check must not block the letter
            pass
        return found

    draft = llm.chat_json("letter", vars, LetterDraft, temperature=0.4)
    text = compose(draft)
    issues = problems(text)
    if issues:
        vars["feedback"] = ("\nYOUR LAST DRAFT HAD THESE PROBLEMS. Write it again without them; remove or reword any phrase the "
                            "evidence does not support:\n- " + "\n- ".join(issues))
        draft = llm.chat_json("letter", vars, LetterDraft, temperature=0.4)
        text = compose(draft)
        issues = problems(text)
    # Whatever the model still added: cut the flagged clauses (and stock benefit tails) instead of shipping them.
    cleaned = trim_unsupported(text, list(flagged))
    if cleaned.strip() and cleaned != text:
        text = cleaned
        issues = [i for i in issues if not i.startswith("Not in your evidence")]
    # Last gate, no model involved: every sentence must trace to an evidence line (numbers, comparisons, vocabulary).
    ev_lines = [re.sub(r"\s*\[[^\]]*\]\s*$", "", ln.lstrip("- ")) for ln in evidence]
    ctx = " ".join([posting.title, posting.company, posting.summary or "", plan.hiring_problem or "", why_note, " ".join(e for _, e in sources)]
                   + [r.text for r in posting.requirements])
    grounded, removed = drop_ungrounded(text, ev_lines, ctx, first_person_only=True)
    if removed and len(grounded.split()) >= 90:
        text = grounded
        issues += [f"Removed from the letter (not in your evidence): \u201c{x[:90]}\u201d" for x in removed]
    elif removed:
        issues += [f"Check this letter sentence against your evidence: \u201c{x[:90]}\u201d" for x in removed]
    return text, issues
