"""Measure the job filter against the person's own judgement.

The person marks a sample of found jobs "I'd apply" or "Not for me". Re-running today's rules on those jobs shows how
many wanted jobs the filter sets aside (missed) and how many unwanted ones it lets through (noise)."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import Any

from groundwork import discovery
from groundwork.models import DiscoverySettings, EvidenceFile, FoundJob
from groundwork.store import Store

logger = logging.getLogger(__name__)

KEPT_STATES = {"ready", "queued", "checking", "reading", "started", "error"}
ASIDE_STATES = {"skipped", "unchecked"}


def judge(job: FoundJob, ev: EvidenceFile, d: DiscoverySettings) -> tuple[bool, str]:
    """Re-run today's rules as of when the job was found. Returns (kept, why it was set aside)."""
    when = discovery._parse(job.seen) or datetime.now()
    why = discovery.screen(job, ev, d, {}, when)
    if why:
        return False, why
    if ev.preferences.lanes and discovery.lane_score(job.title, job.text or job.card, ev)[0] == 0:
        return False, "Outside your target lanes"
    return True, ""


def rate(store: Store, fid: str, rating: str) -> FoundJob | None:
    """Record the person's own call on a found job: "yes", "no", or "" to clear it."""
    if rating not in ("yes", "no", ""):
        raise ValueError("Rating must be yes, no or empty.")
    job = store.get_found(fid)
    if not job:
        return None
    job.rating = rating  # type: ignore[assignment]
    job.rated = datetime.now().isoformat(timespec="seconds") if rating else ""
    store.save_found(job)
    return job


def _item(job: FoundJob) -> dict[str, Any]:
    return {
        "id": job.id, "title": job.title, "company": job.company, "location": job.location, "board": job.board,
        "url": job.url, "kept": job.state in KEPT_STATES, "reason": job.skip,
        "grade": job.verdict.label if job.verdict else "",
        "snippet": " ".join((job.text or job.card or "").split())[:400],
    }


def sample(store: Store, n: int = 20, days: int = 14) -> list[dict[str, Any]]:
    """Unrated recent jobs, half kept and half set aside (newest first), interleaved."""
    since = (datetime.now() - timedelta(days=days)).isoformat(timespec="seconds")
    jobs = store.list_found(states=sorted(KEPT_STATES | ASIDE_STATES), since=since, limit=3000)
    jobs = [j for j in jobs if not j.rating and len((j.title or "").strip()) >= 3]
    jobs.sort(key=lambda j: j.seen, reverse=True)
    kept = [j for j in jobs if j.state in KEPT_STATES]
    aside = [j for j in jobs if j.state in ASIDE_STATES]
    take_k = min(len(kept), n // 2)
    take_a = min(len(aside), n - take_k)
    take_k = min(len(kept), n - take_a)          # top up from kept when few were set aside
    a, b = kept[:take_k], aside[:take_a]
    out: list[dict[str, Any]] = []
    for i in range(max(len(a), len(b))):
        if i < len(a):
            out.append(_item(a[i]))
        if i < len(b):
            out.append(_item(b[i]))
    return out


def _pct(x: int, total: int) -> int:
    return round(100 * x / total) if total else 0


def report(store: Store) -> dict[str, Any]:
    """How well today's rules agree with the person's ratings."""
    rated = [j for j in store.list_found(since="", limit=5000) if j.rating in ("yes", "no")]
    ev = store.load_evidence()
    d = discovery.load(store)
    yes_kept = yes_aside = no_kept = no_aside = 0
    missed: list[dict[str, str]] = []
    noise: list[dict[str, str]] = []
    by_rule: dict[str, int] = {}
    for job in rated:
        kept, why = judge(job, ev, d)
        if job.rating == "yes" and kept:
            yes_kept += 1
        elif job.rating == "yes":
            yes_aside += 1
            rule = why.split(",")[0].split("(")[0].strip()
            by_rule[rule] = by_rule.get(rule, 0) + 1
            if len(missed) < 15:
                missed.append({"id": job.id, "title": job.title, "company": job.company, "reason": why})
        elif kept:
            no_kept += 1
            if len(noise) < 15:
                noise.append({"id": job.id, "title": job.title, "company": job.company,
                              "grade": job.verdict.label if job.verdict else ""})
        else:
            no_aside += 1
    wanted, unwanted = yes_kept + yes_aside, no_kept + no_aside
    if not rated:
        summary = "Rate some jobs to measure the filter."
    else:
        parts = []
        if wanted:
            parts.append(f"Of {wanted} jobs you'd apply to, the filter kept {yes_kept} ({_pct(yes_kept, wanted)}%).")
        if unwanted:
            parts.append(f"Of {unwanted} you wouldn't, it let {no_kept} through.")
        summary = " ".join(parts)
    return {
        "rated": len(rated), "yes_kept": yes_kept, "yes_aside": yes_aside, "no_kept": no_kept, "no_aside": no_aside,
        "precision": round(yes_kept / (yes_kept + no_kept), 2) if yes_kept + no_kept else None,
        "recall": round(yes_kept / wanted, 2) if wanted else None,
        "missed": missed, "noise": noise, "missed_by_rule": by_rule, "summary": summary,
    }
