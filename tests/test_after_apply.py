"""After applying and beyond: interview prep, follow-ups, careers-site URLs, auto-drafts and the new endpoints."""
from datetime import date, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from conftest import FakeLLM, POSTING_TEXT, make_evidence, make_posting
from groundwork import discovery, drafts, employers, prep, setupcheck
from groundwork.api import create_app
from groundwork.models import (Application, FoundJob, RequirementMatch, Settings, StatusChange, Verdict)
from groundwork.store import Store

TODAY = date(2026, 12, 3)


@pytest.fixture
def store(tmp_path):
    s = Store(tmp_path)
    s.save_evidence(make_evidence())
    return s


def make_app(store, **kw) -> Application:
    now = kw.pop("created", "2026-12-01T09:00:00")
    app = Application(id=store.new_id(), created=now, updated=now, posting_text=POSTING_TEXT, posting=make_posting(),
                      matches=[RequirementMatch(requirement_id="r2", evidence_ids=["skill-zendesk"], met=True),
                               RequirementMatch(requirement_id="r3", evidence_ids=["b-nw-02"], met=True)], **kw)
    store.save_application(app)
    return app


class PrepLLM(FakeLLM):
    def __init__(self, points):
        super().__init__()
        self.points = points

    def _prep(self, v):
        return {"points": self.points}


def test_story_map_puts_must_haves_first_with_evidence(store):
    items = prep.story_map(make_app(store), make_evidence())
    assert [i.kind for i in items] == ["basic"] * 3 + ["preferred"] * 2
    zendesk = next(i for i in items if "Zendesk" in i.requirement)
    assert zendesk.question.startswith("How have you used this in your work: hands-on experience with Zendesk")
    assert zendesk.evidence and not items[0].evidence   # nothing matched the years requirement


def test_talking_points_drop_invented_numbers(store):
    app = make_app(store)
    llm = PrepLLM([{"id": "P1", "text": "At Northwind I used Zendesk daily to run the queue."},
                   {"id": "P2", "text": "I coached 18 agents and QA rose 45 points."}])
    items = prep.talking_points(app, make_evidence(), llm)
    by_req = {i.requirement: i.talking_point for i in items}
    assert by_req["Hands-on experience with Zendesk"].startswith("At Northwind")
    assert by_req["Strong coaching skills"] == ""      # 45 isn't in the evidence


def test_followups_rules_and_done(store):
    a = make_app(store, status="applied", applied_on="2026-11-24")
    make_app(store, status="interview", history=[StatusChange(status="interview", at="2026-12-02T10:00:00")])
    make_app(store, status="rejected", history=[StatusChange(status="rejected", at="2026-10-01T10:00:00")])  # too old
    make_app(store, status="drafted", auto=True, pipeline="ready", created="2026-11-30T08:00:00")
    items = prep.followups(store, TODAY)
    assert sorted(i["key"] for i in items) == ["follow-up", "review", "thank-you"]
    follow = next(i for i in items if i["key"] == "follow-up")
    assert follow["due"] == "2026-12-01" and "Jordan Rivera" in follow["text"] and "Support Team Lead" in follow["text"]
    prep.mark_done(store, a.id, "follow-up")
    assert "follow-up" not in [i["key"] for i in prep.followups(store, TODAY)]


@pytest.mark.parametrize("url,board,canonical,company", [
    ("https://boards.greenhouse.io/gitlab/jobs/123", "greenhouse", "https://job-boards.greenhouse.io/gitlab", "Gitlab"),
    ("jobs.lever.co/acme-co", "lever", "https://jobs.lever.co/acme-co", "Acme Co"),
    ("https://jobs.ashbyhq.com/Haystack%20Team", "ashby", "https://jobs.ashbyhq.com/Haystack%20Team", "Haystack Team"),
    ("https://medavie.wd3.myworkdayjobs.com/en-US/External/job/x", "workday",
     "https://medavie.wd3.myworkdayjobs.com/External", "Medavie"),
])
def test_employer_urls(url, board, canonical, company):
    assert employers.normalize_employer(url) == (board, canonical, company)
    assert employers.feed_url(board, canonical).startswith("https://")
    b, clean = discovery.normalize_search(url)
    assert (b, clean) == (board, canonical)
    assert discovery.default_name(b, clean) == f"{company} careers"


def test_careers_sites_get_a_longer_age_limit():
    ev = make_evidence()
    d = discovery.load.__globals__["DiscoverySettings"]()
    now = datetime(2026, 12, 3, 12)
    old = (now - timedelta(days=10)).isoformat()
    job = FoundJob(id="greenhouse:1", board="greenhouse", title="Support Team Lead", company="Acme",
                   text=POSTING_TEXT, seen=now.isoformat(), posted=old)
    assert discovery.screen(job, ev, d, {}, now) == ""
    job.board = "jobbank"
    assert discovery.screen(job, ev, d, {}, now).startswith("Posted")


def _ready_job(store, jid, grade, seen):
    v = Verdict(grade=grade, label=grade)
    job = FoundJob(id=jid, board="jobbank", title="Support Team Lead", company=jid, text=POSTING_TEXT * 3, seen=seen,
                   state="ready", score=5, posting=make_posting(), verdict=v)
    store.save_found(job)
    return job


def test_auto_draft_candidates_and_daily_cap(store):
    now = datetime.now()
    _ready_job(store, "jobbank:1", "stretch", now.isoformat(timespec="seconds"))
    _ready_job(store, "jobbank:2", "strong", now.isoformat(timespec="seconds"))
    _ready_job(store, "jobbank:3", "long-shot", now.isoformat(timespec="seconds"))
    _ready_job(store, "jobbank:4", "strong", (now - timedelta(days=5)).isoformat(timespec="seconds"))  # too old
    assert [j.id for j in drafts.candidates(store)] == ["jobbank:2", "jobbank:1"]
    drafter = drafts.AutoDrafter(store, lambda s, role: FakeLLM(), busy=lambda: False)
    discovery.update(store, lambda d: setattr(d, "auto_drafts", 1))
    assert drafter.run_once() is True
    apps = store.list_applications()
    assert len(apps) == 1 and apps[0].auto and apps[0].pipeline == "ready"
    assert store.get_found("jobbank:2").state == "started"
    assert drafter.run_once() is False            # one a day
    assert drafts.drafted_today(store) == 1


def test_auto_drafter_waits_while_busy(store):
    _ready_job(store, "jobbank:1", "strong", datetime.now().isoformat(timespec="seconds"))
    drafter = drafts.AutoDrafter(store, lambda s, role: FakeLLM(), busy=lambda: True)
    assert drafter.run_once() is False and not store.list_applications()


def test_setup_check_messages():
    s = Settings()
    r = setupcheck.check(s, ram_gb=24.0, reachable_models=(True, [{"name": s.parser_model, "size_gb": 12.8},
                                                                    {"name": s.writer_model, "size_gb": 12.8}]))
    assert r["ready"] and r["messages"][0]["level"] == "ok"
    r = setupcheck.check(s, ram_gb=8.0, reachable_models=(False, []))
    assert not r["ready"] and r["messages"][0]["level"] == "bad"
    assert [x["name"] for x in r["recommended"]] == ["llama3.1:8b"]


def test_new_endpoints(store):
    client = TestClient(create_app(store, llm_factory=lambda s, role: PrepLLM([])))
    for path in ("/api/gaps", "/api/insights", "/api/filter/report", "/api/filter/sample", "/api/followups"):
        assert client.get(path).status_code == 200, path
    job = _ready_job(store, "jobbank:9", "strong", datetime.now().isoformat(timespec="seconds"))
    assert client.post(f"/api/found/{job.id}/rate", json={"rating": "yes"}).json()["rating"] == "yes"
    assert client.post(f"/api/found/{job.id}/rate", json={"rating": "maybe"}).status_code == 422
    r = client.post("/api/preferences/off-field", json={"term": "Pharmacy"})
    assert "Pharmacy" in r.json()["off_field_titles"]
    app = make_app(store, status="applied", applied_on="2026-11-24")
    assert client.post(f"/api/applications/{app.id}/prep").json()["prep_state"] in ("working", "ready")
    assert client.post(f"/api/applications/{app.id}/followups/follow-up/done").json() == {"ok": True}
    assert "follow-up" in store.get_application(app.id).followups_done


def test_gap_counts_one_job_with_gaps_in_two_families(store):
    v = Verdict(grade="stretch", label="Stretch", gaps=["Advanced Excel", "Fluent French", "(preferred) Power BI"])
    store.save_found(FoundJob(id="jobbank:7", board="jobbank", title="Analyst", company="Acme", verdict=v,
                              seen=datetime.now().isoformat(timespec="seconds"), state="ready"))
    from groundwork import gaps
    fams = {f["name"]: f for f in gaps.evidence_gaps(store)["families"]}
    assert all(f["must"] <= f["count"] for f in fams.values())
    assert fams["Excel"]["count"] == fams["French / bilingual"]["count"] == fams["Power BI / Tableau"]["count"] == 1
    assert fams["Power BI / Tableau"]["must"] == 0
