"""Finding jobs on boards: search URLs, the plain-rule screen, de-duplication, fit checks and the API."""
import time
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from groundwork import discovery
from groundwork.api import create_app
from groundwork.models import DiscoverySettings, FoundJob, SavedSearch
from groundwork.store import Store

from conftest import POSTING_TEXT, FakeLLM, make_evidence

NOW = datetime(2026, 12, 3, 15, 0)
EXT = {"origin": f"chrome-extension://{discovery.EXTENSION_ID}"}
LONG_TEXT = POSTING_TEXT * 3


def test_normalize_search_switches_on_fresh_filters():
    b, u = discovery.normalize_search("https://www.linkedin.com/jobs/search-results/?currentJobId=4491158679"
                                      "&keywords=Fredericton&origin=JOBS_HOME_KEYWORD_HISTORY&geoId=100000001")
    assert b == "linkedin" and "currentJobId" not in u and "origin=" not in u
    assert "f_TPR=r86400" in u and "sortBy=DD" in u and "geoId=100000001" in u
    b, u = discovery.normalize_search("https://www.linkedin.com/jobs/search-results/?keywords=x&f_TPR=r3600")
    assert "f_TPR=r3600" in u          # a stricter filter the person chose is kept
    b, u = discovery.normalize_search("https://www.careerbeacon.com/en/search/jobs-in-fredericton_new-brunswick")
    assert b == "careerbeacon" and "orderby=date" in u and "filter-date=Past+24+hours" in u
    b, u = discovery.normalize_search("https://www.jobbank.gc.ca/jobsearch/jobsearch?locationstring=Fredericton&page=3")
    assert b == "jobbank" and "sort=D" in u and "fage=2" in u and "page=" not in u
    b, u = discovery.normalize_search("https://www.careerhound.io/search?location=city%3A101735369")
    assert b == "careerhound" and "date-posted=1-day-ago" in u
    for bad in ("https://www.indeed.com/jobs?q=x", "https://www.jobbank.gc.ca/home", "not a url"):
        with pytest.raises(ValueError):
            discovery.normalize_search(bad)
    assert discovery.default_name("careerbeacon", u.replace("careerhound.io/search", "x")) == "CareerBeacon"
    assert discovery.default_name("linkedin", "https://www.linkedin.com/jobs/search/?keywords=canada%20remote"
                                  "&f_SAL=f_SA_id_225001") == "LinkedIn: canada remote (with salary filter)"


@pytest.mark.parametrize("text,expected", [
    ("Posted 3 hours ago", "2026-12-03T12:00:00"),
    ("Reposted 45 minutes ago", "2026-12-03T14:15:00"),
    ("1 day ago", "2026-12-02T15:00:00"),
    ("30+ days ago", "2026-11-03T15:00:00"),
    ("5h", "2026-12-03T10:00:00"),
    ("5 hr. ago", "2026-12-03T10:00:00"),
    ("2 mo. ago", "2026-10-04T15:00:00"),
    ("Posted on December 2, 2026", "2026-12-02"),
    ("2026-12-01T09:30:00-04:00", "2026-12-01T09:30:00"),
    ("Today", "2026-12-03"),
    ("Just now", "2026-12-03T15:00:00"),
    ("Dec 31", "2025-12-31"),
    ("", ""),
])
def test_posted_from_text(text, expected):
    assert discovery.posted_from_text(text, NOW) == expected


def test_pay_parsing():
    assert discovery.annual_pay("$25.00 hourly") == (52000, 52000)
    assert discovery.annual_pay("$60K/yr - $75K/yr") == (60000, 75000)
    assert discovery.annual_pay("$55,723.20 annually")[0] == pytest.approx(55723.2)
    assert discovery.annual_pay("no pay listed") is None
    assert discovery.pay_from_text("We offer $22.50 to $25 per hour plus benefits") == "$22.50 to $25 per hour"
    assert discovery.pay_from_text("Grew sales by $5 million in a year") == ""
    assert discovery.pay_from_text("Team Lead (Remote) $70,000–$85,000") == "$70,000–$85,000"


def _job(**kw):
    base = dict(id="jobbank:1", board="jobbank", title="Contact Centre Team Lead", company="Acme",
                location="Fredericton (NB)", posted="2026-12-03T10:00:00")
    base.update(kw)
    return FoundJob(**base)


def test_screen_rules():
    ev = make_evidence()                     # lives in Halifax, NS; never claims French; floor set below
    ev.preferences.salary_floor = "$60,000"
    d = DiscoverySettings(places=["Fredericton", "Oromocto"])
    assert discovery.screen(_job(), ev, d, {}, NOW) == ""
    assert discovery.screen(_job(posted="2026-12-01T08:00:00"), ev, d, {}, NOW).startswith("Posted 2 days ago")
    assert "never-claim" in discovery.screen(_job(title="French Customer Service Agent"), ev, d, {}, NOW)
    assert "Bilingual" in discovery.screen(_job(title="Bilingual Agent"), ev, d, {}, NOW) or \
        "bilingual" in discovery.screen(_job(title="Bilingual Agent"), ev, d, {}, NOW)
    assert "dealbreakers" in discovery.screen(_job(title="Team Lead (Relocation required)"), ev, d, {}, NOW)
    assert discovery.screen(_job(location="Toronto, ON (Hybrid)"), ev, d, {}, NOW).startswith("Outside your area")
    assert discovery.screen(_job(location="Canada (Remote)"), ev, d, {}, NOW) == ""
    assert "outside Canada" in discovery.screen(_job(location="United States (Remote)"), ev, d, {}, NOW)
    assert "below your $60,000 floor" in discovery.screen(_job(pay="$18.00 hourly"), ev, d, {}, NOW)
    tracked = {discovery.norm_key("Contact Centre Team Lead", "Acme Inc."): "app1"}
    assert discovery.screen(_job(), ev, d, tracked, NOW) == "Already in your tracker"
    # With no places set, the evidence file's own location is used.
    assert discovery.places_for(DiscoverySettings(), ev) == ["Halifax", "NS"]


def _store(tmp_path, lanes=True):
    store = Store(tmp_path)
    ev = make_evidence()
    if not lanes:
        ev.preferences.lanes = []
    ev.contact.location = "Fredericton, New Brunswick, Canada"
    store.save_evidence(ev)
    return store


def _card(jid, title="Support Team Lead", company="Acme Cloud", location="Fredericton, NB", posted="2 hours ago", **kw):
    return {"job_id": jid, "url": f"https://example.test/{jid}", "title": title, "company": company,
            "location": location, "posted_text": posted, "card": f"{title}\n{company}\n{location}", **kw}


def test_take_cards_sorts_out_what_to_open(tmp_path):
    store = _store(tmp_path)
    cards = [_card("1"), _card("2", title="Line Cook"), _card("3", company="Beta", posted="3 days ago"),
             _card("4", title="Contact Centre Manager", posted="20 minutes ago"),
             _card("5", company="Gamma", location="Calgary, AB")]
    r = discovery.take_cards(store, "jobbank", "Job Bank: Fredericton", cards)
    assert [o["id"] for o in r["open"]] == ["jobbank:4", "jobbank:1"]      # best lane match first
    assert r["new"] == 5 and r["set_aside"] == 3
    assert store.get_found("jobbank:2").skip == "Outside your target lanes"
    assert store.get_found("jobbank:3").state == "skipped"
    assert store.get_found("jobbank:5").skip.startswith("Outside your area")
    # Seen again: nothing is opened twice.
    r = discovery.take_cards(store, "jobbank", "Job Bank: Fredericton", cards)
    assert r["open"] == [] and r["known"] == 5
    # The same job on another board is a duplicate, credited to the first board.
    r = discovery.take_cards(store, "linkedin", "LinkedIn", [_card("99", title="Support Team Lead",
                                                                    company="Acme Cloud Inc.")])
    assert r["open"] == [] and r["duplicates"] == 1
    assert store.get_found("jobbank:1").also_on == ["linkedin"]


def test_without_lanes_everything_in_area_is_opened(tmp_path):
    store = _store(tmp_path, lanes=False)
    r = discovery.take_cards(store, "careerbeacon", "CB", [_card("a", title="Line Cook"), _card("b")])
    assert len(r["open"]) == 2


def test_posting_then_fit_check(tmp_path):
    store = _store(tmp_path)
    discovery.take_cards(store, "jobbank", "JB", [_card("1")])
    job = discovery.take_posting(store, "jobbank:1", {"text": "too short"})
    assert job.state == "unchecked" and "short summary" in job.skip
    woke = []
    job = discovery.take_posting(store, "jobbank:1", {"text": LONG_TEXT}, lambda: woke.append(1))
    assert job.state == "queued" and woke and job.pay.startswith("$70,000")
    worker = discovery.FitWorker(store, lambda s, role: FakeLLM(), busy=lambda: False)
    assert worker.run_once() is True
    job = store.get_found("jobbank:1")
    assert job.state == "ready" and job.verdict and job.verdict.grade
    assert worker.run_once() is False            # nothing left
    assert worker.checks_today() == 1


def test_fit_checks_wait_for_the_person_and_respect_the_daily_limit(tmp_path):
    store = _store(tmp_path)
    discovery.take_cards(store, "jobbank", "JB", [_card("1"), _card("2", title="Support Manager")])
    for i in ("1", "2"):
        discovery.take_posting(store, f"jobbank:{i}", {"text": LONG_TEXT})
    busy = discovery.FitWorker(store, lambda s, role: FakeLLM(), busy=lambda: True)
    assert busy.run_once() is False
    discovery.update(store, lambda d: setattr(d, "daily_checks", 1))
    worker = discovery.FitWorker(store, lambda s, role: FakeLLM(), busy=lambda: False)
    assert worker.run_once() is True
    assert worker.run_once() is False            # limit reached
    discovery.request_check(store, "jobbank:2")  # the person asks: limit doesn't apply
    assert worker.run_once() is True
    assert store.get_found("jobbank:2").state == "ready"


def test_due_follows_the_schedule():
    d = DiscoverySettings(searches=[SavedSearch(id="s", board="jobbank", name="JB", url="https://x")],
                          times=["07:00", "12:00", "17:00"])
    assert discovery.due(d, NOW) is True                   # never looked
    d.last_run = "2026-12-03T12:05:00"
    assert discovery.due(d, NOW) is False                  # 15:00, last looked after noon
    assert discovery.due(d, NOW.replace(hour=17, minute=1)) is True
    d.last_run = "2026-12-02T17:30:00"
    assert discovery.due(d, NOW.replace(hour=6)) is False  # nothing scheduled since
    assert discovery.due(d, NOW.replace(hour=7)) is True
    d.running_since = (NOW - timedelta(minutes=5)).isoformat()
    assert discovery.due(d, NOW.replace(hour=7, minute=30)) is False
    d.running_since, d.run_requested = "", "2026-12-03T06:59:00"
    assert discovery.due(d, NOW.replace(hour=6)) is True
    d.searches[0].board = "linkedin"
    assert discovery.due(d, NOW.replace(hour=6)) is False  # LinkedIn is off until turned on
    d.linkedin = True
    assert discovery.due(d, NOW.replace(hour=6)) is True


def _wait(fn, until, timeout=10):
    t0 = time.time()
    while time.time() - t0 < timeout:
        r = fn()
        if until(r):
            return r
        time.sleep(0.05)
    raise AssertionError(f"timed out: {r}")


def test_api_flow(tmp_path):
    store = _store(tmp_path)
    client = TestClient(create_app(store, llm_factory=lambda s, role: FakeLLM()))
    st = client.get("/api/discovery").json()
    assert st["extension"]["connected"] is False and st["places_used"][:2] == ["Fredericton", "New Brunswick"]
    assert client.post("/api/discovery/run").status_code == 400
    r = client.post("/api/discovery/searches", json={"url": "https://www.indeed.com/q-jobs"})
    assert r.status_code == 400
    st = client.post("/api/discovery/searches", json={
        "url": "https://www.linkedin.com/jobs/search-results/?keywords=Fredericton&geoId=100000001"}).json()
    sid = st["searches"][0]["id"]
    assert client.post("/api/discovery/searches", json={"url": st["searches"][0]["url"]}).status_code == 400
    assert client.patch("/api/discovery", json={"times": ["7:00", "25:00"]}).status_code == 400
    st = client.patch("/api/discovery", json={"times": ["17:00", "7:00"], "places": ["Fredericton", " "]}).json()
    assert st["times"] == ["07:00", "17:00"] and st["places"] == ["Fredericton"]

    # The extension: only LinkedIn is saved and LinkedIn is off, so there is nothing to do yet.
    cfg = client.get("/api/ext/config?v=0.1.0").json()
    assert cfg["searches"] == [] and cfg["due"] is False
    assert client.get("/api/discovery").json()["extension"]["connected"] is True
    client.patch("/api/discovery", json={"linkedin": True})
    cfg = client.get("/api/ext/config").json()
    assert cfg["due"] is True and cfg["searches"][0]["id"] == sid

    # Only the extension may post to /api/ext/, and it may post nowhere else.
    assert client.post("/api/ext/run", json={"event": "start"},
                       headers={"origin": "chrome-extension://someotherextensionid"}).status_code == 403
    assert client.post("/api/discovery/run", headers=EXT).status_code == 403
    assert client.post("/api/ext/run", json={"event": "start", "version": "0.1.0"}, headers=EXT).status_code == 200
    assert client.get("/api/ext/config").json()["due"] is False          # a run is under way
    r = client.post("/api/ext/cards", headers=EXT, json={"board": "linkedin", "search": "LinkedIn: Fredericton",
                                                          "cards": [_card("111"), _card("222", title="Cook")]}).json()
    assert [o["id"] for o in r["open"]] == ["linkedin:111"]
    r = client.post("/api/ext/posting", headers=EXT, json={"id": "linkedin:111", "text": LONG_TEXT}).json()
    assert r["state"] == "queued"
    assert client.post("/api/ext/posting", headers=EXT, json={"id": "nope", "text": "x"}).status_code == 404
    client.post("/api/ext/run", headers=EXT, json={"event": "finish", "status": "Found 2 new jobs",
                                                    "summary": {"new": 2}})
    st = client.get("/api/discovery").json()
    assert st["running"] is False and st["last_summary"]["new"] == 2 and st["last_run"]

    # A run Chrome cut off part-way (no "finish") is closed when the extension next says it is idle.
    client.post("/api/ext/run", headers=EXT, json={"event": "start", "version": "0.2.0"})
    assert client.get("/api/ext/config?busy=1").json()["due"] is False
    last = st["last_run"]
    cfg = client.get("/api/ext/config?v=0.2.0&busy=0").json()
    st = client.get("/api/discovery").json()
    assert st["running"] is False and "Trying again" in st["last_summary"]["status"] and st["last_run"] == last
    assert cfg["latest"]                                    # the version on disk, so the extension can reload
    client.post("/api/discovery/run")
    assert client.get("/api/ext/config?v=0.0.1&busy=0").json()["due"] is False   # reload to the new version first
    assert client.get(f"/api/ext/config?v={cfg['latest']}&busy=0").json()["due"] is True
    for _ in range(2):                                      # cut off twice more: wait for the next scheduled time
        client.post("/api/ext/run", headers=EXT, json={"event": "start"})
        client.get("/api/ext/config?busy=0")
    st = client.get("/api/discovery").json()
    assert st["last_summary"]["cutoffs"] == 3 and "next time" in st["last_summary"]["status"]
    assert client.post("/api/ext/log", headers=EXT, json={"lines": ["boot 0.2.1"]}).status_code == 200
    assert client.get("/api/ext/log").json()["lines"][-1].endswith("boot 0.2.1")

    # The fit check runs in the background worker; here we drive it directly.
    client.app.state.fit_worker.run_once()
    jobs = {j["id"]: j for j in client.get("/api/found").json()["jobs"]}
    assert jobs["linkedin:111"]["state"] == "ready" and jobs["linkedin:111"]["grade"]
    assert jobs["linkedin:222"]["state"] == "unchecked"

    # Asking to check a job Groundwork never opened puts it on the extension's fetch list.
    client.post("/api/found/linkedin:222/check")
    assert client.get("/api/ext/config").json()["fetch"][0]["id"] == "linkedin:222"
    client.post("/api/ext/posting", headers=EXT, json={"id": "linkedin:222", "text": LONG_TEXT})
    assert store.get_found("linkedin:222").state == "queued"

    # Start an application from a found job: the finished fit check carries over.
    app = client.post("/api/found/linkedin:111/start").json()
    assert app["pipeline"] == "analyzed" and app["verdict"] and app["found_on"] == "LinkedIn"
    assert store.get_found("linkedin:111").state == "started"
    assert client.post("/api/found/linkedin:111/start").json()["id"] == app["id"]
    # Started before its fit check finished: the application analyses it itself.
    app2 = client.post("/api/found/linkedin:222/start").json()
    assert app2["pipeline"] == "analyzing"
    _wait(lambda: client.get(f"/api/applications/{app2['id']}").json(), lambda a: a["pipeline"] == "analyzed")

    d = client.post("/api/found/linkedin:111/dismiss", json={"why": "Not interested"}).json()
    assert d["state"] == "dismissed" and d["dismissed_why"] == "Not interested"
    assert client.delete(f"/api/discovery/searches/{sid}").json()["searches"] == []


def test_unread_jobs_are_retried(tmp_path):
    store = _store(tmp_path)
    r = discovery.take_cards(store, "linkedin", "LinkedIn: Fredericton", [_card("111"), _card("333", title="Team Lead")])
    assert {o["id"] for o in r["open"]} == {"linkedin:111", "linkedin:333"}
    discovery.take_posting(store, "linkedin:111", {"error": "The page stopped responding"})
    assert store.get_found("linkedin:111").state == "unchecked"
    # Seen again in the same look: nothing is opened twice.
    assert discovery.take_cards(store, "linkedin", "LinkedIn: Fredericton", [_card("111"), _card("333")])["open"] == []

    def later():
        for fid in ("linkedin:111", "linkedin:333"):
            j = store.get_found(fid)
            j.opened = (datetime.now() - timedelta(hours=5)).isoformat(timespec="seconds")
            store.save_found(j)

    # linkedin:333 was never read (the run was cut off); 111 failed to open. Both come back next time, at most 3 tries.
    for _ in range(2):
        later()
        r = discovery.take_cards(store, "linkedin", "LinkedIn: Fredericton", [_card("111"), _card("333", title="Team Lead")])
        assert {o["id"] for o in r["open"]} == {"linkedin:111", "linkedin:333"} and r["new"] == 0
        discovery.take_posting(store, "linkedin:111", {"error": "The page stopped responding"})
    later()
    r = discovery.take_cards(store, "linkedin", "LinkedIn: Fredericton", [_card("111"), _card("333", title="Team Lead")])
    assert r["open"] == [] and store.get_found("linkedin:333").tries == 3


def test_title_also_in_french_is_set_aside(tmp_path):
    ev = _store(tmp_path).load_evidence()
    ev.never_claim = ["French"]
    assert "also in French" in discovery.title_knockout(
        "Manager, Channels & Integration / Gestionnaire des canaux et de l'intégration", ev)
    assert discovery.title_knockout("Store Manager", ev) == ""


def test_lane_needs_the_title():
    ev = make_evidence()
    assert discovery.lane_score("Line Cook", "team lead support manager contact centre", ev) == (0, "")
    assert discovery.lane_score("Contact Centre Team Lead", "", ev) == (8, "Support leadership")
    assert discovery.lane_score("Team Lead", "contact centre and operations manager", ev) == (6, "Support leadership")


def test_off_field_and_level_ceiling():
    ev = make_evidence()
    d = DiscoverySettings(places=["Fredericton", "Oromocto"])
    ev.preferences.off_field_titles = ["engineer", "finance"]
    ev.preferences.level_ceiling = ["vice president", "staff"]
    assert discovery.screen(_job(title="Support Engineer"), ev, d, {}, NOW).endswith("outside your field")
    assert discovery.screen(_job(title="Director of Finance"), ev, d, {}, NOW) == "Title mentions finance, outside your field"
    assert discovery.screen(_job(title="Vice President, Support"), ev, d, {}, NOW).endswith("above the level you're aiming for")
    assert discovery.screen(_job(title="Staff Support Manager"), ev, d, {}, NOW).startswith("Title says staff")
    assert discovery.screen(_job(title="Staffing Team Lead"), ev, d, {}, NOW) == ""
    assert discovery.screen(_job(), ev, d, {}, NOW) == ""


def test_part_time_jobs():
    ev = make_evidence()
    d = DiscoverySettings(places=["Fredericton", "Oromocto"])
    assert discovery.screen(_job(title="Team Lead (Part-time)"), ev, d, {}, NOW) == ""
    ev.preferences.part_time_ok = False
    assert discovery.screen(_job(title="Team Lead (Part-time)"), ev, d, {}, NOW) == "Part-time or casual"
    assert discovery.screen(_job(card="Casual position, weekends"), ev, d, {}, NOW) == "Part-time or casual"
    assert discovery.screen(_job(), ev, d, {}, NOW) == ""
