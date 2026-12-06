"""What the person's own results say: which fits get callbacks, and which jobs they keep passing on."""

from __future__ import annotations

import logging
import re
from collections import defaultdict
from datetime import date, datetime
from typing import Any, Dict, List, Optional, Set

from groundwork.models import Application, EvidenceFile
from groundwork.store import Store

logger = logging.getLogger(__name__)

POSITIVE = {"screen", "interview", "offer"}
SILENT_AFTER_DAYS = 21
ENOUGH = 10
STOP = {
    "and", "the", "of", "for", "with", "senior", "junior", "lead", "manager",
    "specialist", "associate", "remote", "canada", "full", "time", "part",
    "contract", "term", "temporary", "position", "role", "team", "level",
    "hybrid", "site", "ii", "iii",
}


def outcome_of(app: Application, today: date) -> str:
    """Return the outcome of an application as of today."""
    if app.status in POSITIVE:
        return "positive"
    for h in app.history:
        if h.status in POSITIVE:
            return "positive"
    if app.status == "rejected":
        return "rejected"
    if app.status != "applied":
        return "not-applied"
    try:
        applied_date = datetime.fromisoformat((app.applied_on or app.created)[:10]).date()
    except ValueError:
        return "waiting"
    if (today - applied_date).days >= SILENT_AFTER_DAYS:
        return "silent"
    return "waiting"


def _row() -> Dict[str, int]:
    return {"applied": 0, "positive": 0, "rejected": 0, "silent": 0, "waiting": 0}


def _finish(row: Dict[str, int]) -> None:
    decided = row["positive"] + row["rejected"] + row["silent"]
    row["rate"] = round(row["positive"] / decided, 2) if decided else None
    row["decided"] = decided


def outcomes(store: Store, today: Optional[date] = None) -> Dict[str, object]:
    """Aggregate application outcomes by grade, lane, and source."""
    today = today or date.today()
    by_grade: Dict[str, Dict[str, int]] = defaultdict(_row)
    by_lane: Dict[str, Dict[str, int]] = defaultdict(_row)
    by_source: Dict[str, Dict[str, int]] = defaultdict(_row)
    surprises: List[Dict[str, str]] = []
    decided_total = 0

    apps = store.list_applications()
    for app in apps:
        out = outcome_of(app, today)
        if out == "not-applied":
            continue
        if out != "waiting":
            decided_total += 1
        grade = app.verdict.grade if app.verdict else "ungraded"
        lane = (app.verdict.lane if app.verdict else None) or "No lane"
        source = app.found_on or "Pasted in"

        by_grade[grade]["applied"] += 1
        by_lane[lane]["applied"] += 1
        by_source[source]["applied"] += 1

        if out == "positive":
            by_grade[grade]["positive"] += 1
            by_lane[lane]["positive"] += 1
            by_source[source]["positive"] += 1
            if grade in ("long-shot", "knockout"):
                surprises.append({
                    "title": app.posting.title if app.posting else "",
                    "company": app.posting.company if app.posting else "",
                    "grade": grade,
                    "outcome": "positive",
                })
        elif out == "rejected":
            by_grade[grade]["rejected"] += 1
            by_lane[lane]["rejected"] += 1
            by_source[source]["rejected"] += 1
            if grade == "strong":
                surprises.append({
                    "title": app.posting.title if app.posting else "",
                    "company": app.posting.company if app.posting else "",
                    "grade": grade,
                    "outcome": "rejected",
                })
        else:   # "silent" or "waiting"
            for table, key in ((by_grade, grade), (by_lane, lane), (by_source, source)):
                table[key][out] += 1

    # Finish rows
    for r in by_grade.values():
        _finish(r)
    for r in by_lane.values():
        _finish(r)
    for r in by_source.values():
        _finish(r)

    notes: List[str] = []
    if decided_total < ENOUGH:
        notes.append(
            f"{decided_total} applications have an answer so far. "
            f"Patterns become meaningful at about {ENOUGH}; until then, "
            "read these as anecdotes."
        )
    else:
        strong_rate = by_grade["strong"]["rate"] if "strong" in by_grade else None
        long_shot_rate = by_grade["long-shot"]["rate"] if "long-shot" in by_grade else None
        stretch_rate = by_grade["stretch"]["rate"] if "stretch" in by_grade else None
        if long_shot_rate is not None and stretch_rate is not None and long_shot_rate >= stretch_rate:
            notes.append(
                "Long shots are getting callbacks as often as stretches, "
                "so the grader may be too strict for you. Consider applying "
                "to more of them."
            )
        if strong_rate is not None and strong_rate < 0.15:
            notes.append(
                "Even strong fits rarely get callbacks. The resume or the "
                "applications themselves may be the bottleneck rather than "
                "the targeting."
            )
        for lane, r in by_lane.items():
            if r["decided"] >= 4 and r["rate"] == 0:
                notes.append(
                    f"No callbacks yet from {lane} after {r['decided']} applications."
                )

    return {
        "by_grade": dict(by_grade),
        "by_lane": dict(by_lane),
        "by_source": dict(by_source),
        "surprises": surprises,
        "decided_total": decided_total,
        "enough_data": decided_total >= ENOUGH,
        "notes": notes,
    }


def title_words(title: str) -> Set[str]:
    """Extract meaningful words from a job title."""
    words = set()
    for m in re.finditer(r"[a-z][a-z&-]+", title.lower()):
        w = m.group()
        if len(w) >= 4 and w not in STOP:
            words.add(w)
    return words


def dismissal_suggestions(store: Store, ev: EvidenceFile, min_count: int = 3) -> List[Dict[str, object]]:
    """Suggest words to avoid based on dismissed jobs."""
    no_titles: Set[str] = set()
    yes_titles: Set[str] = set()

    found = store.list_found(since="", limit=5000)
    no_titles = {j.title for j in found if j.title and (j.state == "dismissed" or j.rating == "no")}
    yes_titles = {j.title for j in found if j.title and (j.state == "started" or j.rating == "yes")}
    yes_titles |= {a.posting.title for a in store.list_applications() if a.posting and a.posting.title}

    protected: Set[str] = set()
    for lane in ev.preferences.lanes:
        for kw in lane.keywords:
            protected.update(w.lower() for w in kw.split())
    for title in ev.preferences.off_field_titles:
        protected.update(w.lower() for w in title.split())

    word_count: Dict[str, Set[str]] = defaultdict(set)
    for title in no_titles:
        for w in title_words(title):
            if w not in protected:
                word_count[w].add(title)

    # Drop words appearing in 2+ yes titles
    yes_counts: Dict[str, int] = defaultdict(int)
    for title in yes_titles:
        for w in title_words(title):
            yes_counts[w] += 1
    for w in list(word_count.keys()):
        if yes_counts[w] >= 2:
            del word_count[w]

    suggestions = []
    for w, titles in sorted(word_count.items(), key=lambda x: (-len(x[1]), x[0])):
        if len(titles) >= min_count:
            suggestions.append({
                "word": w,
                "count": len(titles),
                "examples": list(titles)[:3],
            })
            if len(suggestions) >= 8:
                break

    return suggestions


def dismissed_reasons(store: Store) -> List[Dict[str, Any]]:
    """Why the person dismissed jobs, most common first (grouped regardless of capitals)."""
    counts: Dict[str, int] = defaultdict(int)
    spelling: Dict[str, str] = {}
    for j in store.list_found(states=["dismissed"], since="", limit=5000):
        why = (j.dismissed_why or "").strip()
        if why:
            spelling.setdefault(why.lower(), why)
            counts[why.lower()] += 1
    rows = [{"why": spelling[k], "count": v} for k, v in counts.items()]
    return sorted(rows, key=lambda x: (-x["count"], x["why"]))[:10]
