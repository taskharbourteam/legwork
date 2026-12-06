"""What employers keep asking for that the person's confirmed evidence doesn't show.

A to-do list for the person, never for documents: applications only ever use confirmed evidence."""

from __future__ import annotations

import logging
import re
from typing import Any, Dict, List, Optional, Tuple

from groundwork.models import EvidenceFile
from groundwork.store import Store

logger = logging.getLogger(__name__)

FAMILIES: Dict[str, List[str]] = {
    "Excel": [r"\bexcel\b", r"spreadsheet"],
    "French / bilingual": [r"\bfrench\b", r"bilingu"],
    "Driver's licence": [r"driver'?s?\W*licen[cs]e", r"valid licen[cs]e", r"\bdriving\b"],
    "Cash handling": [r"cash[- ]handling", r"\bcash\b"],
    "Degree": [r"\bdegree\b", r"bachelor", r"post-?secondary", r"university"],
    "SQL": [r"\bsql\b"],
    "Salesforce": [r"salesforce"],
    "Zendesk": [r"zendesk"],
    "CRM": [r"\bcrm\b", r"hubspot"],
    "Project management certification": [r"\bpmp\b", r"\bcapm\b", r"prince2"],
    "Power BI / Tableau": [r"power ?bi", r"tableau", r"looker"],
    "B2B SaaS": [r"\bsaas\b", r"\bb2b\b"],
    "Sales experience": [r"\bsales\b", r"quota"],
    "Retail experience": [r"\bretail\b"],
    "Evening and weekend availability": [r"weekend", r"evening", r"availability", r"flexible (hours|schedule)"],
    "ITIL / ServiceNow": [r"\bitil\b", r"servicenow"],
    "Lean / Six Sigma": [r"six sigma", r"\blean\b"],
    "Workforce management tools": [r"\bwfm\b", r"workforce management", r"nice\b", r"verint", r"genesys"],
    "Coaching and training": [r"coach", r"train(ing|er)?\b"],
    "Budgets and P&L": [r"\bbudget", r"p&l", r"profit and loss"],
}


def family_of(text: str) -> Optional[str]:
    """Return the first family whose any pattern matches the text (case-insensitive)."""
    for name, patterns in FAMILIES.items():
        for pattern in patterns:
            if re.search(pattern, text, re.IGNORECASE):
                return name
    return None

def _hits(patterns: List[str], text: str) -> bool:
    return any(re.search(p, text, re.IGNORECASE) for p in patterns)


def _evidence_status(name: str, patterns: List[str], ev: EvidenceFile) -> Tuple[str, List[str]]:
    """never-claim | unconfirmed | confirmed | missing, with examples for the middle two."""
    for term in ev.never_claim:
        if _hits(patterns, term) or term.lower() in name.lower():
            return "never-claim", []
    lines = [(s.name, s.status) for s in ev.skills]
    lines += [(b.text, b.status) for r in ev.roles for b in r.bullets]
    waiting = [t for t, st in lines if st != "confirmed" and _hits(patterns, t)]
    if waiting:
        return "unconfirmed", waiting[:3]
    have = [t for t, st in lines if st == "confirmed" and _hits(patterns, t)]
    if have:
        return "confirmed", have[:1]
    return "missing", []


def evidence_gaps(store: Store, top: int = 15) -> Dict[str, Any]:
    """Count unmet requirements across every fit check, grouped into families, worst first."""
    ev = store.load_evidence()
    checked: List[Tuple[str, str, List[str]]] = []
    for fj in store.list_found(since="", limit=3000):
        if fj.verdict:
            p = fj.posting
            checked.append(((p.title if p and p.title else fj.title), (p.company if p and p.company else fj.company),
                            fj.verdict.gaps))
    for app in store.list_applications():
        if app.verdict:
            p = app.posting
            checked.append(((p.title if p else ""), (p.company if p else ""), app.verdict.gaps))
    seen_jobs: Dict[Tuple[str, str], List[str]] = {}
    for title, company, gap_list in checked:     # one job found and started counts once
        seen_jobs[(title.strip().lower(), company.strip().lower())] = gap_list
    labels = {(t.strip().lower(), c.strip().lower()): f"{t} at {c}" if c else t for t, c, _ in checked}

    fam: Dict[str, Dict[str, Any]] = {}
    loose: Dict[str, set] = {}
    for key, gap_list in seen_jobs.items():
        for gap in gap_list:
            preferred = gap.startswith("(preferred) ")
            text = gap[len("(preferred) "):] if preferred else gap
            name = family_of(text)
            if not name:
                loose.setdefault(text.strip()[:80].lower(), set()).add(key)
                continue
            row = fam.setdefault(name, {"keys": set(), "must": set(), "jobs": [], "examples": []})
            if key not in row["keys"]:
                row["keys"].add(key)
                if len(row["jobs"]) < 5:
                    row["jobs"].append(labels.get(key, ""))
            if not preferred:
                row["must"].add(key)
            if text not in row["examples"] and len(row["examples"]) < 3:
                row["examples"].append(text)

    families: List[Dict[str, Any]] = []
    for name, row in fam.items():
        status, evidence = _evidence_status(name, FAMILIES[name], ev)
        families.append({"name": name, "count": len(row["keys"]), "must": len(row["must"]), "jobs": row["jobs"],
                         "examples": row["examples"], "status": status, "evidence": evidence})
    for text, keys in loose.items():
        if len(keys) >= 2:
            families.append({"name": text[:1].upper() + text[1:], "count": len(keys), "must": len(keys),
                             "jobs": [labels.get(k, "") for k in list(keys)[:5]], "examples": [], "status": "missing",
                             "evidence": []})
    families.sort(key=lambda x: (-x["must"], -x["count"], x["name"]))
    other = sum(1 for keys in loose.values() if len(keys) < 2)
    return {
        "jobs_looked_at": len(labels),
        "families": families[:top],
        "other_count": other,
        "unconfirmed_skills": [s.name for s in ev.skills if s.status != "confirmed"],
    }
