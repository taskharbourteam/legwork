from pypdf import PdfReader

from groundwork.checks import pdf_text, presend_checks
from groundwork.models import Application, BulletChoice, RolePlan, TailorPlan, Verdict
from groundwork.render import build_resume_doc, render_all, safe_filename

from conftest import make_posting


def _plan():
    return TailorPlan(headline="Support Team Lead", summary="Coached a team of 18 agents through weekly 1:1s.",
                      skills=["Zendesk", "Coaching", "Excel"], hiring_problem="Raise quality.",
                      roles=[RolePlan(role_id="role-northwind", bullets=[
                          BulletChoice(bullet_id="b-nw-01", text="Cut repeat calls 30% by rewriting 12 troubleshooting articles with the product team"),
                          BulletChoice(bullet_id="b-nw-02", text="Coached a team of 18 agents through weekly 1:1s, lifting QA scores 9 points")]),
                             RolePlan(role_id="role-bluebay", bullets=[
                          BulletChoice(bullet_id="b-bb-01", text="Handled claims escalations for a team of 11 agents at 95% SLA")])])


def test_resume_doc(ev):
    doc = build_resume_doc(_plan(), ev)
    assert doc.contact_line == "Halifax, NS | 902-555-0142 | jordan.rivera@example.com | linkedin.com/in/jordanrivera"
    assert doc.roles[0].dates == "Mar 2019 – Present"
    assert doc.earlier.startswith("Earlier roles: Call Centre Agent, Atlantic Call Co (2005–2008)")
    assert doc.education == ["Bachelor of Arts, Psychology, Dalhousie University, 2004"]
    assert safe_filename("Jordan / Rivera: Acme & Co?") == "Jordan Rivera Acme Co"


def test_render_and_checks(ev, tmp_path):
    plan = _plan()
    app = Application(id="t1", created="2026-12-03T10:00:00", updated="2026-12-03T10:00:00",
                      posting_text="x", posting=make_posting(), plan=plan, resume=build_resume_doc(plan, ev),
                      letter="At Northwind Telecom I cut repeat calls 30%.\n\nI coached 18 agents.",
                      verdict=Verdict(grade="strong", label="Strong fit", basic_met=3, basic_total=3,
                                      preferred_met=1, preferred_total=2))
    files = render_all(app, ev, tmp_path)
    assert set(files) == {"resume_pdf", "resume_docx", "letter_pdf", "letter_docx"}
    assert files["resume_pdf"] == "Jordan Rivera - Acme Cloud - Resume.pdf"
    for name in files.values():
        assert (tmp_path / name).stat().st_size > 1000
    reader = PdfReader(tmp_path / files["resume_pdf"])
    fonts = str([f.get_object().get("/BaseFont") for f in reader.pages[0]["/Resources"]["/Font"].values()])
    assert "Helvetica" not in fonts and "Liberation" in fonts
    text = pdf_text(tmp_path / files["resume_pdf"])
    assert "Jordan Rivera" in text and "jordan.rivera@example.com" in text
    app.files = files
    results = presend_checks(app, ev, tmp_path)
    names = [r.name for r in results]
    assert names == ["Contact details readable", "Every date readable", "No font or ligature glitches", "Page count",
                     "No banned phrases", "Must-haves covered", "Cover letter under 250 words", "No invented numbers", "No setbacks or gaps mentioned"]
    assert all(r.ok for r in results), [(r.name, r.detail) for r in results if not r.ok]
    app.letter += " I am passionate and grew sales 99%."
    files = render_all(app, ev, tmp_path)
    bad = {r.name for r in presend_checks(app, ev, tmp_path) if not r.ok}
    assert {"No banned phrases", "No invented numbers"} <= bad



def test_unfinished_credentials_never_read_as_finished(ev):
    from groundwork.models import Credential
    ev.credentials = [Credential(id="c1", name="BSN", institution="GVSU", year="2026", state="in-progress",
                                 wording="Bachelor of Science in Nursing", status="confirmed"),
                      Credential(id="c2", name="B.Sc., Biology", year="2015", state="coursework",
                                 wording="B.Sc., Biology", status="confirmed")]
    assert build_resume_doc(_plan(), ev).education == ["Bachelor of Science in Nursing (in progress), GVSU",
                                                        "Coursework toward B.Sc., Biology"]


def test_volunteer_work_after_paid_work_and_credentials_heading(ev):
    from groundwork.models import Credential, Role
    from groundwork.render import _education_heading
    ev.roles.append(Role(id="role-vol", employer="Red Cross", title="Volunteer Health Educator", start="2023-01",
                         end="", status="confirmed"))
    plan = _plan()
    plan.roles.insert(0, RolePlan(role_id="role-vol", bullets=[BulletChoice(bullet_id="x", text="Ran health screenings")]))
    doc = build_resume_doc(plan, ev)
    assert [r.employer for r in doc.roles][-1] == "Red Cross"
    assert "sort_end" not in doc.model_dump()["roles"][0]
    assert _education_heading(["Bachelor of Arts, Psychology"]) == "EDUCATION"
    assert _education_heading(["Associate Degree in Nursing", "Registered Nurse (RN) license"]) == "EDUCATION & CREDENTIALS"
