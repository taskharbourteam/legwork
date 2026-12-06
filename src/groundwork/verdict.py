import re
from datetime import date
from typing import List, Dict, Set

from groundwork.models import (
    EvidenceFile,
    Posting,
    Preferences,
    RequirementMatch,
    Verdict,
    Role,
    Bullet,
    Skill,
    Credential,
    Award,
)
from groundwork.verify import has_term, mentions
from groundwork.models import parse_ym


def _role_of(ev: EvidenceFile, bullet_id: str) -> Role | None:
    """The role that contains this bullet id, or None."""
    for role in ev.roles:
        if any(b.id == bullet_id for b in role.bullets):
            return role
    return None


def years_for_roles(
    ev: EvidenceFile,
    role_ids: set[str] | None = None,
    today: date | None = None,
) -> float:
    """Total years covered by confirmed roles, overlapping months counted once."""
    months: set[tuple[int, int]] = set()
    for role in ev.roles:
        if role.status != "confirmed":
            continue
        if role_ids is not None and role.id not in role_ids:
            continue
        start = parse_ym(role.start)
        if not start:
            continue
        y, m = start[0], start[1] or 1
        if role.end:
            end = parse_ym(role.end)
            if not end:
                continue
            end_y, end_m = end[0], end[1] or 12
        else:
            t = today or date.today()
            end_y, end_m = t.year, t.month
        while (y, m) <= (end_y, end_m):
            months.add((y, m))
            m += 1
            if m > 12:
                y, m = y + 1, 1
    return round(len(months) / 12, 1)


def check_lane(posting: Posting, prefs: Preferences) -> tuple[bool, str | None]:
    """Check if posting matches any lane."""
    if not prefs.lanes:
        return True, None
    title = posting.title.lower()
    for lane in prefs.lanes:
        for kw in lane.keywords:
            if has_term(title, kw):
                return True, lane.name
    text = posting.summary + " " + " ".join(posting.key_terms)
    for req in posting.requirements:
        text += " " + req.text
    for lane in prefs.lanes:
        matches = sum(1 for kw in lane.keywords if has_term(text, kw))
        if matches >= 2:
            return True, lane.name
    return False, None


def find_knockouts(posting: Posting, ev: EvidenceFile) -> list[str]:
    """Return knockout messages for basic requirements."""
    knocks: List[str] = []
    for req in posting.requirements:
        if req.kind != "basic":
            continue
        for term in ev.never_claim + ev.preferences.dealbreakers:
            if mentions(req.text, term):
                label = f"(on your never-claim list: {term})" if term in ev.never_claim else f"(dealbreaker: {term})"
                knocks.append(f"{req.text} {label}")
                break
    return knocks


def grade(
    posting: Posting,
    matches: list[RequirementMatch],
    ev: EvidenceFile,
    today: date | None = None,
) -> tuple[Verdict, list[RequirementMatch]]:
    # Build match dict
    match_dict: Dict[str, RequirementMatch] = {m.requirement_id: m for m in matches}
    for req in posting.requirements:
        if req.id not in match_dict:
            match_dict[req.id] = RequirementMatch(requirement_id=req.id, evidence_ids=[], note="", met=False)

    # Clean matches
    cleaned: List[RequirementMatch] = []
    for req in posting.requirements:
        m = match_dict[req.id]
        # filter evidence ids
        valid_ids = []
        for eid in m.evidence_ids:
            item = ev.find(eid)
            if not item:
                continue
            if isinstance(item, Role) and item.status != "confirmed":
                continue
            if isinstance(item, Bullet):
                role = _role_of(ev, item.id)
                if item.status != "confirmed" or not role or role.status != "confirmed":
                    continue
            if isinstance(item, Skill) and item.status != "confirmed":
                continue
            if isinstance(item, Credential) and item.status != "confirmed":
                continue
            if isinstance(item, Award) and item.status != "confirmed":
                continue
            valid_ids.append(eid)
        m.evidence_ids = valid_ids
        m.met = bool(valid_ids)
        cleaned.append(m)

    # Years rule
    for req in posting.requirements:
        if req.years and req.category in ("experience", "other"):
            # collect role ids
            role_ids: Set[str] = set()
            for eid in match_dict[req.id].evidence_ids:
                item = ev.find(eid)
                if isinstance(item, Role):
                    role_ids.add(item.id)
                elif isinstance(item, Bullet):
                    role = _role_of(ev, item.id)
                    if role:
                        role_ids.add(role.id)
            if not role_ids:
                continue   # nothing linked: counting every role would show years of the wrong thing
            years = years_for_roles(ev, role_ids, today)
            if years < (req.years or 0):
                match_dict[req.id].met = False
                match_dict[req.id].note = f"{years} years shown in the linked roles; {req.years}+ asked"
            else:
                match_dict[req.id].note = f"{years} years shown; {req.years}+ asked"
    # Count
    basic_met = sum(1 for r in posting.requirements if r.kind == "basic" and match_dict[r.id].met)
    basic_total = sum(1 for r in posting.requirements if r.kind == "basic")
    preferred_met = sum(1 for r in posting.requirements if r.kind == "preferred" and match_dict[r.id].met)
    preferred_total = sum(1 for r in posting.requirements if r.kind == "preferred")

    knocks = find_knockouts(posting, ev)
    gaps: List[str] = []
    for kind, prefix in (("basic", ""), ("preferred", "(preferred) ")):
        for req in posting.requirements:
            if req.kind == kind and not match_dict[req.id].met:
                gaps.append(f"{prefix}{req.text}")

    # Determine grade
    if knocks:
        grade = "knockout"
    else:
        if basic_total and basic_met / basic_total < 0.5:
            grade = "long-shot"
        else:
            # check education/credential unmet without equivalent
            for req in posting.requirements:
                if not match_dict[req.id].met and req.kind == "basic" and req.category in ("education", "credential"):
                    if not re.search(r"equivalent|or experience", req.text, re.I):
                        grade = "long-shot"
                        break
            else:
                if basic_met == basic_total and (preferred_total == 0 or preferred_met * 2 >= preferred_total):
                    grade = "strong"
                else:
                    grade = "stretch"
    label_map = {"strong": "Strong fit", "stretch": "Normal stretch",
                 "long-shot": "Long shot", "knockout": "Knockout"}
    label = label_map[grade]
    vague = not knocks and basic_total == 0 and preferred_total == 0
    if vague:
        # Nothing to check against (a short summary, or a posting with no stated requirements): not a strong fit.
        grade, label = "stretch", "Not enough detail"

    # Reasons
    reasons: List[str] = []
    if vague:
        reasons.append("The posting doesn't list clear requirements")
    else:
        reasons.append(f"Meets {basic_met} of {basic_total} must-haves")
    if preferred_total:
        reasons.append(f"Meets {preferred_met} of {preferred_total} nice-to-haves")
    reasons.append(f"Your confirmed roles cover {years_for_roles(ev, today=today)} years")
    lane_ok, lane_name = check_lane(posting, ev.preferences)
    if not lane_ok:
        reasons.append("Outside your target lanes")
    if posting.ai_screening_disclosed:
        reasons.append("Posting says AI screens applicants")
    reasons = reasons[:5]

    in_lane, lane = lane_ok, lane_name

    verdict = Verdict(
        grade=grade,
        label=label,
        basic_met=basic_met,
        basic_total=basic_total,
        preferred_met=preferred_met,
        preferred_total=preferred_total,
        knockouts=knocks,
        gaps=gaps,
        in_lane=in_lane,
        lane=lane,
        reasons=reasons,
        years_total=years_for_roles(ev, today=today),
    )
    return verdict, cleaned
