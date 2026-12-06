"""Tests for groundwork.insights: outcome tracking, dismissal suggestions, and filter-checking."""
import pytest
from datetime import datetime, timedelta

from groundwork import insights, filtercheck
from groundwork.models import (Application, FoundJob, Verdict)
from groundwork.store import Store

from conftest import make_evidence, make_posting, TODAY

RECENT = (datetime.now() - timedelta(hours=2)).isoformat(timespec="seconds")

@pytest.fixture
def store(tmp_path):
    return Store(tmp_path)

def test_outcome_of_drafted(store):
    app = Application(id="app1", created="2026-12-01T00:00:00", updated="2026-12-01T00:00:00",
                      posting_text="", status="drafted", applied_on="", history=[],
                      posting=make_posting(), verdict=Verdict(grade="strong", label="Strong fit", gaps=[], lane="Support leadership"),
                      found_on="Job Bank")
    store.save_application(app)
    assert insights.outcome_of(app, TODAY) == "not-applied"

def test_outcome_of_applied_recent(store):
    app = Application(id="app2", created="2026-11-25T00:00:00", updated="2026-11-25T00:00:00",
                      posting_text="", status="applied", applied_on="2026-11-25", history=[],
                      posting=make_posting(), verdict=Verdict(grade="strong", label="Strong fit", gaps=[], lane="Support leadership"),
                      found_on="Job Bank")
    store.save_application(app)
    assert insights.outcome_of(app, TODAY) == "waiting"

def test_outcome_of_applied_old(store):
    app = Application(id="app3", created="2026-10-01T00:00:00", updated="2026-10-01T00:00:00",
                      posting_text="", status="applied", applied_on="2026-10-01", history=[],
                      posting=make_posting(), verdict=Verdict(grade="strong", label="Strong fit", gaps=[], lane="Support leadership"),
                      found_on="Job Bank")
    store.save_application(app)
    assert insights.outcome_of(app, TODAY) == "silent"

def test_outcome_of_screen(store):
    app = Application(id="app4", created="2026-11-01T00:00:00", updated="2026-11-01T00:00:00",
                      posting_text="", status="screen", applied_on="2026-11-01", history=[],
                      posting=make_posting(), verdict=Verdict(grade="strong", label="Strong fit", gaps=[], lane="Support leadership"),
                      found_on="Job Bank")
    store.save_application(app)
    assert insights.outcome_of(app, TODAY) == "positive"

def test_outcome_of_rejected(store):
    app = Application(id="app5", created="2026-11-01T00:00:00", updated="2026-11-01T00:00:00",
                      posting_text="", status="rejected", applied_on="2026-11-01", history=[],
                      posting=make_posting(), verdict=Verdict(grade="strong", label="Strong fit", gaps=[], lane="Support leadership"),
                      found_on="Job Bank")
    store.save_application(app)
    assert insights.outcome_of(app, TODAY) == "rejected"

def test_outcomes_with_applications(store):
    ev = make_evidence()
    store.save_evidence(ev)
    app1 = Application(id="app1", created="2026-11-01T00:00:00", updated="2026-11-01T00:00:00",
                       posting_text="", status="applied", applied_on="2026-11-01", history=[],
                       posting=make_posting(), verdict=Verdict(grade="strong", label="Strong fit", gaps=[], lane="Support leadership"),
                       found_on="Job Bank")
    app2 = Application(id="app2", created="2026-11-01T00:00:00", updated="2026-11-01T00:00:00",
                       posting_text="", status="screen", applied_on="2026-11-01", history=[],
                       posting=make_posting(), verdict=Verdict(grade="strong", label="Strong fit", gaps=[], lane="Support leadership"),
                       found_on="Job Bank")
    app3 = Application(id="app3", created="2026-11-01T00:00:00", updated="2026-11-01T00:00:00",
                       posting_text="", status="rejected", applied_on="2026-11-01", history=[],
                       posting=make_posting(), verdict=Verdict(grade="strong", label="Strong fit", gaps=[], lane="Support leadership"),
                       found_on="Job Bank")
    store.save_application(app1)
    store.save_application(app2)
    store.save_application(app3)
    result = insights.outcomes(store, TODAY)
    assert result["by_grade"]["strong"]["applied"] == 3     # silent, positive and rejected all count as applied
    assert result["by_grade"]["strong"]["positive"] == 1
    assert result["by_grade"]["strong"]["rejected"] == 1
    assert result["by_grade"]["strong"]["silent"] == 1      # applied 32 days before TODAY, no answer
    assert result["by_grade"]["strong"]["waiting"] == 0
    assert result["by_grade"]["strong"]["decided"] == 3
    assert result["by_grade"]["strong"]["rate"] == 0.33
    assert result["decided_total"] == 3
    assert result["enough_data"] is False
    assert result["notes"]

def test_outcomes_with_not_enough_data(store):
    ev = make_evidence()
    store.save_evidence(ev)
    result = insights.outcomes(store, TODAY)
    assert result["enough_data"] is False

def test_dismissal_suggestions(store):
    ev = make_evidence()
    store.save_evidence(ev)
    job1 = FoundJob(id="job1", board="jobbank", title="Pharmacy Assistant", company="Drugstore", text="", seen="2026-11-01T00:00:00", state="dismissed", skip="", rating="", verdict=None, posting=None, dismissed_why="Too far")
    job2 = FoundJob(id="job2", board="jobbank", title="Pharmacy Clerk", company="Drugstore", text="", seen="2026-11-01T00:00:00", state="dismissed", skip="", rating="", verdict=None, posting=None, dismissed_why="Too far")
    job3 = FoundJob(id="job3", board="jobbank", title="Pharmacy Technician", company="Drugstore", text="", seen="2026-11-01T00:00:00", state="dismissed", skip="", rating="", verdict=None, posting=None, dismissed_why="Too far")
    store.save_found(job1)
    store.save_found(job2)
    store.save_found(job3)
    result = insights.dismissal_suggestions(store, ev, min_count=3)
    assert len(result) == 1
    assert "pharmacy" in result[0]["word"].lower()
    assert result[0]["count"] == 3

def test_dismissed_reasons(store):
    job1 = FoundJob(id="job1", board="jobbank", title="", company="", text="", seen="2026-11-01T00:00:00", state="dismissed", skip="", rating="", verdict=None, posting=None, dismissed_why="Too far")
    job2 = FoundJob(id="job2", board="jobbank", title="", company="", text="", seen="2026-11-01T00:00:00", state="dismissed", skip="", rating="", verdict=None, posting=None, dismissed_why="too far")
    store.save_found(job1)
    store.save_found(job2)
    result = insights.dismissed_reasons(store)
    assert len(result) == 1
    assert result[0]["why"] == "Too far"
    assert result[0]["count"] == 2

def test_filtercheck_rate_rejects_invalid_rating(store):
    job = FoundJob(id="job1", board="jobbank", title="", company="", text="", seen="2026-11-01T00:00:00", state="ready", skip="", rating="", verdict=None, posting=None, dismissed_why="")
    store.save_found(job)
    with pytest.raises(ValueError):
        filtercheck.rate(store, "job1", "maybe")

def test_filtercheck_rate_records_yes(store):
    job = FoundJob(id="job1", board="jobbank", title="", company="", text="", seen="2026-11-01T00:00:00", state="ready", skip="", rating="", verdict=None, posting=None, dismissed_why="")
    store.save_found(job)
    result = filtercheck.rate(store, "job1", "yes")
    assert result.rating == "yes"

def test_filtercheck_sample_interleaves_kept_and_aside(store):
    job1 = FoundJob(id="job1", board="jobbank", title="Job 1", company="", text="", seen=RECENT, state="ready", skip="", rating="", verdict=None, posting=None, dismissed_why="")
    job2 = FoundJob(id="job2", board="jobbank", title="Job 2", company="", text="", seen=RECENT, state="skipped", skip="", rating="", verdict=None, posting=None, dismissed_why="")
    job3 = FoundJob(id="job3", board="jobbank", title="Job 3", company="", text="", seen=RECENT, state="ready", skip="", rating="", verdict=None, posting=None, dismissed_why="")
    store.save_found(job1)
    store.save_found(job2)
    store.save_found(job3)
    result = filtercheck.sample(store, n=2)
    assert len(result) == 2
    assert result[0]["kept"] is True
    assert result[1]["kept"] is False

def test_filtercheck_report_no_ratings(store):
    result = filtercheck.report(store)
    assert result["summary"] == "Rate some jobs to measure the filter."

def test_filtercheck_report_missed_job(store):
    ev = make_evidence()
    store.save_evidence(ev)
    ev.preferences.off_field_titles = ["nurse"]
    store.save_evidence(ev)
    job = FoundJob(id="job1", board="jobbank", title="Registered Nurse", company="", text="", seen="2026-11-01T00:00:00", state="skipped", skip="", rating="yes", verdict=None, posting=None, dismissed_why="")
    store.save_found(job)
    result = filtercheck.report(store)
    assert result["yes_aside"] == 1
    assert result["recall"] == 0.0
    assert len(result["missed"]) == 1
    assert "nurse" in result["missed"][0]["reason"].lower()
