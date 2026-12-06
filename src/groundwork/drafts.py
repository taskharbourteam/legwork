"""Groundwork drafts applications overnight for found jobs that graded well."""

from __future__ import annotations

import logging
import re
import threading
from datetime import datetime, date, timedelta
from typing import Callable

from groundwork import analysis, checks, discovery, render
from groundwork.models import Application, FoundJob, Settings
from groundwork.store import Store

logger = logging.getLogger(__name__)

GRADE_ORDER = {"strong": 0, "stretch": 1, "long-shot": 2, "knockout": 3}


def posting_text_for(job: FoundJob) -> str:
    """Return the posting text with header if needed."""
    header = "\n".join(x for x in (job.title, job.company, job.location, job.pay) if x)
    text = job.text if len(job.text or "") >= discovery.MIN_TEXT else ""
    return text if job.title and job.title[:40] in text else f"{header}\n\n{text}"


def start_from_found(store: Store, job: FoundJob) -> Application:
    """Start an application from a found job that already has a fit check."""
    if not job.verdict or not job.posting:
        raise ValueError("No fit check yet")
    if len(job.text or "") < discovery.MIN_TEXT:
        raise ValueError("Groundwork only has a short summary of this job. Open the "
                         "posting, copy all of it, and paste it into a new application.")
    if job.app_id and store.get_application(job.app_id):
        return store.get_application(job.app_id)
    now = datetime.now().isoformat(timespec="seconds")
    posting_text = posting_text_for(job)
    app_obj = Application(
        id=store.new_id(),
        created=now,
        updated=now,
        posting_text=posting_text,
        source="cold",
        posting_url=job.url,
        found_on=discovery.BOARD_LABEL.get(job.board, job.board),
        posting=job.posting,
        matches=job.matches,
        verdict=job.verdict,
        pipeline="analyzed",
    )
    job.state = "started"
    job.app_id = app_obj.id
    store.save_application(app_obj)
    store.save_found(job)
    return app_obj


def _set(store: Store, app_id: str, **fields) -> None:
    """Update an application with the given fields."""
    app = store.get_application(app_id)
    for key, value in fields.items():
        setattr(app, key, value)
    store.save_application(app)


def draft_documents(
    store: Store,
    app_id: str,
    llm,
    why_note: str = "",
) -> Application:
    """Draft the resume and cover letter for an application."""
    _set(store, app_id, stage="Choosing your strongest evidence")
    ev = store.load_evidence()
    try:
        plan, plan_issues = analysis.tailor(
            store.get_application(app_id).posting,
            store.get_application(app_id).verdict,
            store.get_application(app_id).matches,
            ev,
            llm,
        )
        _set(store, app_id, stage="Reading it like a recruiter")
        cur = store.get_application(app_id)
        review = analysis.review_plan(cur.posting, plan, ev, llm)
        review_notes: list = []
        if (not review.skim_ok or review.weak_bullets) and review.fix_notes:
            plan, plan_issues2 = analysis.tailor(cur.posting, cur.verdict, cur.matches, ev, llm,
                                                 feedback=review.fix_notes)
            plan_issues += plan_issues2
            review = analysis.review_plan(cur.posting, plan, ev, llm)
        if review.pass_reason:
            review_notes.append("Recruiter read, strongest reason to pass: " + review.pass_reason)
        if review.interview_reason:
            review_notes.append("Recruiter read, strongest reason to interview: " + review.interview_reason)
        _set(store, app_id, stage="Building your resume")
        a = store.get_application(app_id)
        a.plan = plan
        a.resume = render.build_resume_doc(plan, ev)
        store.save_application(a)

        _set(store, app_id, stage="Writing your cover letter")
        letter, letter_issues = analysis.write_letter(
            a.posting, plan, ev, llm, why_note
        )
        a = store.get_application(app_id)
        a.letter = letter
        a.stage = "Making the PDF and Word files"
        store.save_application(a)

        a = store.get_application(app_id)
        a.files = render.render_all(a, ev, store.app_dir(app_id))
        a.stage = "Running pre-send checks"
        store.save_application(a)

        a = store.get_application(app_id)
        a.checks = checks.presend_checks(a, ev, store.app_dir(app_id))
        internal = ("Dropped ", "Kept original wording")
        for note in plan_issues:
            if note.startswith(internal):
                logger.info("verify: %s", note)
        left_out = [m.group(1) for n in plan_issues for m in [re.match(r"Left out skill '(.+?)'", n)] if m]
        notes = [n for n in plan_issues + letter_issues
                 if not n.startswith(internal) and not n.startswith("Left out skill")]
        if left_out:
            notes.append("Skills left off because they aren't confirmed evidence yet: " + ", ".join(left_out)
                         + ". If they're true, add them on the Evidence screen and write fresh drafts.")
        a.issues = notes + review_notes
        a.pipeline = "ready"
        a.stage = ""
        a.error = ""
        store.save_application(a)
        return a
    except Exception as e:
        _set(store, app_id, pipeline="error", stage="", error=str(e))
        logger.exception("Drafting failed for %s", app_id)
        raise


def candidates(store: Store, now: datetime | None = None) -> list[FoundJob]:
    """Return found jobs ready for auto-drafting."""
    # Only fresh jobs: postings fill quickly, and a draft for a job that closed is wasted work.
    since = ((now or datetime.now()) - timedelta(days=3)).isoformat(timespec="seconds")
    d = discovery.load(store)
    jobs = store.list_found(states=["ready"], since=since)
    jobs = [j for j in jobs if j.verdict and j.posting and j.verdict.grade in d.auto_grades and not j.app_id
            and len(j.text or "") >= discovery.MIN_TEXT]
    # Best grade first, then the better lane fit, then the newest.
    jobs.sort(key=lambda j: j.seen, reverse=True)
    jobs.sort(key=lambda j: (GRADE_ORDER.get(j.verdict.grade, 9), -j.score))
    return jobs


def drafted_today(store: Store, today: date | None = None) -> int:
    """Return the number of auto-drafted applications created today."""
    today_str = (today or date.today()).isoformat()
    apps = store.list_applications()
    return sum(1 for a in apps if a.auto and a.created.startswith(today_str))


class AutoDrafter:
    """Background worker that drafts applications overnight."""

    def __init__(
        self,
        store: Store,
        llm_factory: Callable[[Settings, str], object],
        busy: Callable[[], bool],
        tick: float = 60.0,
    ):
        self.store = store
        self.llm_factory = llm_factory
        self.busy = busy
        self.tick = tick
        self.event = threading.Event()
        self.stop = threading.Event()
        self.current: str = ""

    def wake(self) -> None:
        """Wake the drafter if it is sleeping."""
        self.event.set()

    def start(self) -> None:
        """Start the drafter thread."""
        thread = threading.Thread(target=self._loop, daemon=True, name="auto-drafts")
        thread.start()

    def run_once(self) -> bool:
        """Draft one application if possible. Return True if one was drafted."""
        if self.busy():
            return False
        d = discovery.load(self.store)
        if d.auto_drafts <= 0 or drafted_today(self.store) >= d.auto_drafts:
            return False
        found = candidates(self.store)
        if not found:
            return False
        job = found[0]
        try:
            with discovery.stay_awake():
                app = start_from_found(self.store, job)
                app.auto = True
                app.pipeline = "drafting"
                self.store.save_application(app)
                self.current = app.id
                logger.info("Auto-drafting %s at %s", job.title, job.company)
                draft_documents(self.store, app.id, self.llm_factory(self.store.get_settings(), "writer"))
        except Exception as e:
            # draft_documents records its own errors on the application; this catches the rest.
            logger.warning("Auto-draft stopped: %s", e)
        finally:
            self.current = ""
        return True

    def _loop(self) -> None:
        """Main loop: sleep 20s, then run once every tick seconds."""
        self.stop.clear()
        self.event.clear()
        self.stop.wait(20.0)  # let the server finish starting
        while not self.stop.is_set():
            try:
                drafted = self.run_once()
            except Exception:
                logger.exception("Auto-drafting loop error")
                drafted = False
            if not drafted:
                self.event.wait(self.tick)
                self.event.clear()
