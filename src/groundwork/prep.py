"""After applying: interview prep built only from confirmed evidence, and follow-up reminders.

Groundwork never sends anything. Follow-ups come with wording the person copies and sends themselves."""

from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from typing import Any

from pydantic import BaseModel, Field

from groundwork import analysis
from groundwork.llm import LLM
from groundwork.models import Application, EvidenceFile, PrepItem
from groundwork.store import Store
from groundwork.verify import numbers_in

logger = logging.getLogger(__name__)

QUESTIONS = {
    "experience": "Walk me through your experience with this: {t}",
    "skill": "Tell me about a time you showed this: {t}",
    "tool": "How have you used this in your work: {t}",
    "education": "Tell us about your background here: {t}",
    "credential": "Tell us about your background here: {t}",
    "language": "How would you handle this requirement: {t}",
    "other": "How does your background cover this: {t}",
}


class PrepPoint(BaseModel):
    id: str
    text: str


class PrepDraft(BaseModel):
    points: list[PrepPoint] = Field(default_factory=list)


def story_map(app: Application, ev: EvidenceFile) -> list[PrepItem]:
    """Each requirement (must-haves first), a likely question, and the confirmed evidence that answers it."""
    if not app.posting:
        return []
    catalog = dict(analysis.evidence_catalog(ev))
    matches = {m.requirement_id: m for m in app.matches}
    items: list[PrepItem] = []
    for kind in ("basic", "preferred"):
        for req in app.posting.requirements:
            if req.kind != kind:
                continue
            m = matches.get(req.id)
            evidence = [catalog[i] for i in (m.evidence_ids if m else []) if i in catalog][:3]
            t = (req.text[:1].lower() + req.text[1:]).strip().rstrip(".")
            items.append(PrepItem(requirement=req.text, kind=kind, evidence=evidence,
                                  question=QUESTIONS.get(req.category, QUESTIONS["other"]).format(t=t)))
    return items


def talking_points(app: Application, ev: EvidenceFile, llm: LLM) -> list[PrepItem]:
    """The story map plus a talking point for every item that has evidence. Invented numbers are dropped."""
    items = story_map(app, ev)
    numbered = {f"P{n}": item for n, item in enumerate((i for i in items if i.evidence), start=1)}
    if not numbered or not app.posting:
        return items
    listing = "\n".join(f"{pid} | {item.requirement} | " + " / ".join(item.evidence) for pid, item in numbered.items())
    draft = llm.chat_json("prep", {"title": app.posting.title, "company": app.posting.company, "items": listing},
                          PrepDraft)
    for point in draft.points:
        item = numbered.get(point.id.strip())
        if not item:
            continue
        text = point.text.strip()
        if len(text) > 700:
            logger.info("prep: talking point %s too long, left out", point.id)
            continue
        if not numbers_in(text) <= numbers_in(" ".join(item.evidence)):
            logger.info("prep: talking point %s used numbers not in the evidence, left out", point.id)
            continue
        item.talking_point = text
    return items


TEMPLATES = {
    "follow-up": ("Hello,\n\nI applied for the {title} role last week and wanted to say I'm still very interested. "
                  "If it would help to have anything else from me, like references or work examples, I'm glad to "
                  "send it.\n\nThank you for your time,\n{name}"),
    "feedback": ("Hello,\n\nThank you for considering me for the {title} role at {company}. If you have a moment, "
                 "I'd be grateful to hear one or two things that would have made my application stronger. "
                 "Either way, I wish you and the team all the best.\n\nThank you,\n{name}"),
    "thank-you": ("Hello,\n\nThank you for taking the time to talk with me about the {title} role. I enjoyed "
                  "learning more about the team and how you work, and I left even more interested in the "
                  "position.\n\nThank you again,\n{name}"),
    "review": ("Groundwork drafted this application on its own. Postings fill quickly, so review and submit it, "
               "or mark it Not pursuing."),
}
LABELS = {"follow-up": "Follow up on your application", "feedback": "Ask for feedback",
          "thank-you": "Send a thank-you note", "review": "Review the application Groundwork drafted"}


def _day(iso: str) -> date | None:
    try:
        return datetime.fromisoformat(iso[:10]).date()
    except (ValueError, TypeError):
        return None


def _last_change(app: Application) -> str:
    return app.history[-1].at if app.history else app.created


def followups(store: Store, today: date | None = None) -> list[dict[str, Any]]:
    """Follow-ups that are due, soonest first."""
    today = today or date.today()
    name = store.load_evidence().contact.name or ""
    out: list[dict[str, Any]] = []
    for app in store.list_applications():
        title = app.posting.title if app.posting and app.posting.title else "the role"
        company = app.posting.company if app.posting and app.posting.company else "your team"
        last = _day(_last_change(app))
        created = _day(app.created)
        due: date | None = None
        key = ""
        if app.status == "applied":
            applied = _day(app.applied_on) or created
            if applied and 7 <= (today - applied).days <= 30:
                key, due = "follow-up", applied + timedelta(days=7)
        elif app.status == "rejected" and last and (today - last).days <= 14:
            key, due = "feedback", last
        elif app.status == "interview" and last and (today - last).days <= 2:
            key, due = "thank-you", last
        elif (app.status == "drafted" and app.auto and app.pipeline == "ready" and created
              and (today - created).days >= 2):
            key, due = "review", created + timedelta(days=2)
        if not key or due is None or key in app.followups_done:
            continue
        out.append({"app_id": app.id, "key": key, "kind": key, "title": title, "company": company,
                    "due": due.isoformat(), "label": LABELS[key],
                    "text": TEMPLATES[key].format(title=title, company=company, name=name)})
    return sorted(out, key=lambda x: x["due"])


def mark_done(store: Store, app_id: str, key: str) -> Application | None:
    """Remember that the person handled this follow-up."""
    app = store.get_application(app_id)
    if not app:
        return None
    if key not in app.followups_done:
        app.followups_done.append(key)
        store.save_application(app)
    return app
