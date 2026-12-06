import re
from typing import List, Tuple, Set, Optional

from groundwork.models import EvidenceFile, TailorPlan, RolePlan, BulletChoice

BANNED_PHRASES: list[str] = [
    "spearheaded", "spearheading", "leveraged", "leveraging", "orchestrated", "passionate",
    "dynamic", "synergy", "synergies", "results-driven", "go-getter", "proven track record", "proven record", "proven ability",
    "team player", "hit the ground running", "fast-paced environment", "excited to apply",
    "thrilled", "aligns perfectly", "perfect fit", "i am writing to", "delve", "tapestry",
    "seamless", "seamlessly", "cutting-edge", "best-in-class", "world-class", "game-changer",
    "utilize", "utilized", "think outside the box", "detail-oriented", "self-starter",
    "wealth of experience", "testament to", "in today's", "ever-evolving", "unwavering",
]
NUM_RE = re.compile(r"\$?\d[\d,]*(?:\.\d+)?\s*%?\+?")
LIGATURES = "ﬀﬁﬂﬃﬄﬅﬆ"


def normalize_number(token: str) -> str:
    """Strip spaces, commas, a trailing '+', a leading '$'; keep a trailing '%'; strip trailing '.0'."""
    token = token.strip()
    if token.startswith("$"):
        token = token[1:]
    token = token.replace(",", "").replace(" ", "")
    if token.endswith("+"):
        token = token[:-1]
    # strip trailing .0 if present and not part of a percent
    if token.endswith(".0") and not token.endswith(".0%"):
        token = token[:-2]
    return token


def numbers_in(text: str) -> Set[str]:
    """Normalized numbers found by NUM_RE. Ignore 4-digit years 1950-2099 when not followed by '%'.
    Ignore single-digit numbers 0-9 when not followed by '%'.
    """
    nums: Set[str] = set()
    for m in NUM_RE.finditer(text):
        raw = m.group()
        norm = normalize_number(raw)
        # ignore years
        if len(norm) == 4 and norm.isdigit():
            year = int(norm)
            if 1950 <= year <= 2099 and not norm.endswith("%"):
                continue
        # ignore single digits
        if len(norm) == 1 and norm.isdigit() and not norm.endswith("%"):
            continue
        nums.add(norm)
    return nums


def has_term(text: str, term: str) -> bool:
    """Case-insensitive whole-word/phrase match."""
    if not term:
        return False
    pattern = r"(?<![\w])" + re.escape(term.lower()) + r"(?![\w])"
    return re.search(pattern, text.lower()) is not None


_STOP = {"a", "an", "and", "the", "of", "in", "on", "for", "to", "with", "or", "my", "any"}


def _stem(w: str) -> str:
    return w[:-1] if len(w) > 3 and w.endswith("s") else w


def mentions(text: str, term: str) -> bool:
    """Looser than has_term, for knockouts and dealbreakers: the exact phrase, or every content word of the term
    somewhere in the text ("Salesforce Administrator certification" matches "Salesforce Certified Administrator
    certification"; "night shifts" matches "night shift work")."""
    if has_term(text, term):
        return True
    words = [_stem(w) for w in re.findall(r"[a-z0-9+#]+", (term or "").lower()) if w not in _STOP]
    if len(words) < 2:
        return False
    have = {_stem(w) for w in re.findall(r"[a-z0-9+#]+", text.lower())}
    return all(w in have for w in words)


def find_banned(text: str, extra: Optional[List[str]] = None) -> List[str]:
    """Return banned phrases found in text, in order, no duplicates."""
    phrases = BANNED_PHRASES + (extra or [])
    found: List[str] = []
    for p in phrases:
        if has_term(text, p) and p not in found:
            found.append(p)
    return found


def count_words(text: str) -> int:
    """Count words matching the given regex."""
    return len(re.findall(r"[A-Za-z0-9][\w'’\-]*", text))


def split_sentences(text: str) -> List[str]:
    """Split on sentence boundaries."""
    parts = re.split(r"(?<=[.!?])\s+", text)
    return [p for p in parts if p]


def verify_plan(plan: TailorPlan, ev: EvidenceFile, allowed_numbers: Optional[Set[str]] = None) -> Tuple[TailorPlan, List[str]]:
    notes: List[str] = []
    new_plan = plan.model_copy(deep=True)

    confirmed_role_ids = {r.id for r in ev.confirmed_roles()}
    kept_role_ids: Set[str] = set()

    # Filter roles
    filtered_roles: List[RolePlan] = []
    for rp in new_plan.roles:
        if rp.role_id not in confirmed_role_ids:
            notes.append(f"Dropped unknown role {rp.role_id}")
            continue
        role = ev.find(rp.role_id)
        if not role:
            notes.append(f"Dropped unknown role {rp.role_id}")
            continue
        kept_role_ids.add(rp.role_id)

        # Filter bullets
        seen_bullet_ids: Set[str] = set()
        filtered_bullets: List[BulletChoice] = []
        for bc in rp.bullets:
            if bc.bullet_id in seen_bullet_ids:
                notes.append(f"Dropped duplicate bullet {bc.bullet_id}")
                continue
            seen_bullet_ids.add(bc.bullet_id)

            bullet = ev.find(bc.bullet_id)
            if not bullet or bullet.status != "confirmed":
                notes.append(f"Dropped unknown bullet {bc.bullet_id}")
                continue
            if bullet not in role.bullets:
                notes.append(f"Dropped bullet {bc.bullet_id} not in role {rp.role_id}")
                continue

            original_text = bullet.text
            new_text = bc.text

            # Conditions for reverting
            revert = False
            # number change
            if numbers_in(new_text) - numbers_in(original_text):
                revert = True
                notes.append(f"Kept original wording for {bc.bullet_id}: a number changed")
            # never_claim term
            for term in ev.never_claim:
                if has_term(new_text, term) and not has_term(original_text, term):
                    revert = True
                    notes.append(f"Kept original wording for {bc.bullet_id}: never-claim term '{term}'")
                    break
            # banned phrases
            banned_new = find_banned(new_text, ev.voice.banned_words)
            banned_orig = find_banned(original_text, ev.voice.banned_words)
            if any(b for b in banned_new if b not in banned_orig):
                revert = True
                notes.append(f"Kept original wording for {bc.bullet_id}: banned phrase")
            # length
            if not new_text or count_words(new_text) > 45:
                revert = True
                notes.append(f"Kept original wording for {bc.bullet_id}: length issue")

            if revert:
                bc.text = original_text

            filtered_bullets.append(bc)

        rp.bullets = filtered_bullets
        filtered_roles.append(rp)

    new_plan.roles = filtered_roles

    # Headline and summary
    corpus_nums = numbers_in(ev.corpus()) | set(allowed_numbers or ())   # plus whole-career facts ("12 years")
    # Summary
    summary_sentences = split_sentences(new_plan.summary)
    kept_sentences: List[str] = []
    for sent in summary_sentences:
        sent_nums = numbers_in(sent)
        if sent_nums - corpus_nums:
            notes.append(f"Left out a summary sentence with a number your evidence doesn't show: '{sent}'")
            continue
        if any(has_term(sent, t) for t in ev.never_claim):
            notes.append(f"Removed summary sentence with never-claim term: '{sent}'")
            continue
        if find_banned(sent, ev.voice.banned_words):
            notes.append(f"Removed summary sentence with banned phrase: '{sent}'")
            continue
        kept_sentences.append(sent)
    new_plan.summary = " ".join(kept_sentences)

    # Headline
    headline_sentences = split_sentences(new_plan.headline)
    if headline_sentences:
        sent = headline_sentences[0]
        sent_nums = numbers_in(sent)
        if sent_nums - corpus_nums or any(has_term(sent, t) for t in ev.never_claim) or find_banned(sent, ev.voice.banned_words):
            notes.append("Headline replaced with evidence headline")
            new_plan.headline = ev.headline
    else:
        new_plan.headline = ev.headline

    # Skills
    skill_set: Set[str] = set()
    kept_skills: List[str] = []
    for skill in new_plan.skills:
        s_lower = skill.lower()
        # never-claim
        if any(has_term(s_lower, t.lower()) or has_term(t.lower(), s_lower) for t in ev.never_claim):
            notes.append(f"Removed skill '{skill}' due to never-claim term")
            continue
        # corpus presence; a reworded skill ("Epic EMR Documentation") maps back to the confirmed one
        # ("Clinical Documentation (Epic EMR)") instead of being dropped.
        if s_lower not in ev.corpus().lower():
            want = {_stem(w) for w in re.findall(r"[a-z0-9+#]+", s_lower) if w not in _STOP}
            same = [k.name for k in ev.skills if k.status == "confirmed" and want and
                    want <= {_stem(w) for w in re.findall(r"[a-z0-9+#]+", k.name.lower())}]
            if not same:
                notes.append(f"Left out skill '{skill}': not in your evidence")
                continue
            skill, s_lower = same[0], same[0].lower()
        if s_lower in skill_set:
            notes.append(f"Removed duplicate skill '{skill}'")
            continue
        skill_set.add(s_lower)
        kept_skills.append(skill)
        if len(kept_skills) >= 12:
            break
    new_plan.skills = kept_skills

    # lead_bullet_id
    all_kept_bullet_ids = {bc.bullet_id for rp in new_plan.roles for bc in rp.bullets}
    if new_plan.lead_bullet_id not in all_kept_bullet_ids:
        new_plan.lead_bullet_id = ""

    return new_plan, notes


# Setbacks and gaps belong in conversation, never in a document (an evidence line may still carry one).
SETBACK_RE = re.compile(
    r"\b(?:before |then |later )?(?:dropp(?:ed|ing) to|fell to|falling to|declin(?:ed|ing) to|slipp(?:ed|ing) to|"
    r"missed (?:the |our |its )?target|failed to|laid off|let go|was terminated|employment gap|career gap|"
    r"between jobs|out of work|unemployed|restructuring|not completed?|did not (?:finish|complete)|incomplete)\b",
    re.I)


def find_setbacks(text: str) -> List[str]:
    return sorted({m.group(0).strip() for m in SETBACK_RE.finditer(text or "")})


def verify_letter(text: str, ev: EvidenceFile, allowed_numbers: Optional[Set[str]] = None) -> List[str]:
    issues: List[str] = []

    # Numbers (numbers from the posting itself, such as a team size, are about the job, not claims about you)
    text_nums = numbers_in(text)
    corpus_nums = numbers_in(ev.corpus()) | (allowed_numbers or set())
    for num in text_nums - corpus_nums:
        issues.append(f"Number '{num}' not in your evidence")

    # Never-claim terms
    for term in ev.never_claim:
        if has_term(text, term):
            issues.append(f"Never-claim term '{term}' present")

    for phrase in find_setbacks(text):
        issues.append(f"Mentions a setback ('{phrase}'): leave it out and keep only the positive part")

    # Banned phrases
    banned = find_banned(text, ev.voice.banned_words)
    for b in banned:
        issues.append(f"Banned phrase '{b}' present")

    # Word count
    if count_words(text) > 250:
        issues.append("Letter exceeds 250 words")

    # Ligatures
    if any(ch in LIGATURES for ch in text):
        issues.append("Ligature character present")

    return issues
