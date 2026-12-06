import io
import json

from docx import Document

from groundwork.importer import extract_text, from_json, import_evidence

from conftest import SOURCE_NOTES, TODAY


def test_extract_text_md_and_docx():
    assert extract_text("notes.md", "Hello **there**".encode()) == "Hello **there**"
    d = Document()
    d.add_paragraph("Team Lead at Bluebay")
    t = d.add_table(rows=1, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text = "Year", "2014"
    buf = io.BytesIO()
    d.save(buf)
    out = extract_text("resume.docx", buf.getvalue())
    assert "Team Lead at Bluebay" in out and "Year | 2014" in out
    assert extract_text("broken.pdf", b"not a pdf") == ""


def test_import_builds_draft_with_ids_and_flags(fake_llm):
    ev = import_evidence(SOURCE_NOTES, fake_llm, today=TODAY)
    assert ev.contact.email == "jordan.rivera@example.com"
    assert [r.title for r in ev.roles] == ["Operations Manager", "Team Lead"]
    nw = ev.roles[0]
    assert nw.id.startswith("role-") and nw.status == "needs-check"
    texts = [b.text for b in nw.bullets]
    assert len(texts) == 3  # duplicate dropped
    assert all(b.id.startswith("b-") for b in nw.bullets)
    assert len({b.id for r in ev.roles for b in r.bullets}) == 4
    first = nw.bullets[0]
    assert set(first.metrics) == {"30%", "12"} and first.status == "needs-check"
    saved = [b for b in nw.bullets if "50,000" in b.text][0]
    assert any("50000" in f for f in saved.flags)  # number not in source -> flagged
    assert not first.flags
    assert [s.name for s in ev.skills] == ["Zendesk", "Excel"]  # dupes + never-claim removed
    assert {x.lower() for x in ev.never_claim} == {"french", "salesforce"}
    assert ev.credentials[0].id.startswith("cred-") and ev.awards[0].id.startswith("award-")


def test_import_merges_into_existing(fake_llm, ev):
    before = len(ev.roles)
    merged = import_evidence(SOURCE_NOTES, fake_llm, existing=ev, today=TODAY)
    assert merged.contact.name == "Jordan Rivera"
    assert len(merged.roles) == before  # same employer+title pairs merged
    nw = merged.find("role-northwind")
    assert any("50,000" in b.text for b in nw.bullets)
    assert len({b.id for r in merged.roles for b in r.bullets}) == sum(len(r.bullets) for r in merged.roles)
    assert merged.find("b-nw-01").status == "confirmed"  # existing statuses kept


def test_from_json(ev):
    assert from_json(ev.model_dump_json()) == ev
    jr = from_json(json.dumps(ev.to_json_resume()))
    assert jr.contact.name == "Jordan Rivera" and jr.roles[0].bullets
    assert all(r.status == "needs-check" for r in jr.roles)
    assert from_json("not json") is None


def test_end_date_safety_net_reads_the_source():
    from groundwork.importer import _end_from_source
    src = ("| Mar 2024 – Jul 2024 | Team Manager — Process Improvement | Northwind |\n"
           "| Oct 2017 – Mar 2024 | Team Manager | Northwind |\n"
           "### Analyst (Jan 2020 – Present)\n")
    assert _end_from_source(src, "Team Manager — Process Improvement", "2024-03") == "2024-07"
    assert _end_from_source(src, "Team Manager", "2017-10") == "2024-03"
    assert _end_from_source(src, "Analyst", "2020-01") == ""          # really current
    assert _end_from_source(src, "Unknown title", "2020") == ""


def test_unfinished_degree_never_overstates_or_reads_as_a_gap():
    from groundwork.importer import CredDraft, _credential, _Ids
    c = _credential(CredDraft(name="Bachelor of Science, Biology (incomplete, 3 years completed)",
                              institution="Lakeshore University", state="completed",
                              wording="Completed three years; did not complete the degree."), _Ids())
    assert c.state == "coursework"
    assert c.name == "Bachelor of Science, Biology"
    assert c.wording == "Coursework toward Bachelor of Science, Biology (3 years completed)"
    done = _credential(CredDraft(name="Diploma, Business", institution="Harbour Community College", state="completed"), _Ids())
    assert done.state == "completed" and done.wording == ""


def test_llm_output_is_made_plain():
    from groundwork.llm import _PLAIN, _require_all
    assert "real‑time data".translate(_PLAIN) == "real-time data"
    schema = _require_all({"type": "object", "properties": {"a": {"type": "string"},
                           "b": {"type": "object", "properties": {"c": {"type": "string"}}}}})
    assert schema["required"] == ["a", "b"] and schema["properties"]["b"]["required"] == ["c"]


def test_lines_from_another_roles_section_are_dropped():
    from groundwork.importer import RoleDraft, _section_owner
    drafts = [RoleDraft(title="Shift Team Lead", employer="Maple Retail", start="2014-06"),
              RoleDraft(title="Work Organizer, Post Sales Support Group", employer="Northwind", start="2016-05"),
              RoleDraft(title="Team Manager", employer="Harbor Support", start="2011-02"),
              RoleDraft(title="Team Manager", employer="Northwind Telecom", start="2017-10"),
              RoleDraft(title="Team Manager — Process Improvement, Tier 1 East", employer="Northwind", start="2024-03")]
    assert _section_owner("Work Organizer, Post Sales Support Group (May 2016 – Oct 2017)", drafts) == 1
    assert _section_owner("Team Manager — Harbor Support (Feb 2011 – Jun 2014)", drafts) == 2
    assert _section_owner("Team Manager (Oct 2017 – Mar 2024)", drafts) == 3
    assert _section_owner("Team Manager — Process Improvement, Tier 1 East (Mar–Jul 2024)", drafts) == 4
    assert _section_owner("RouteSaver Process Improvement", drafts) is None
    assert _section_owner("", drafts) is None


def test_lines_are_traced_to_their_section_in_the_source():
    from groundwork.importer import RoleDraft, _line_owners, _source_owner
    drafts = [RoleDraft(title="Shift Team Lead", employer="Maple Retail", start="2014-06"),
              RoleDraft(title="Work Organizer", employer="Northwind", start="2016-05")]
    src = ("| Jun 2014 - Feb 2018 | Shift Team Lead | Maple Retail |\n"
           "### Work Organizer (May 2016 - Oct 2017)\n"
           "- Coordinated 50-100 agents at any given time across 50+ work types\n"
           "## Projects\n"
           "- Built a VBA-automated hourly report for workforce metrics\n")
    lines, owners = _line_owners(src, drafts)
    assert _source_owner("Coordinated 50-100 agents across 50+ work types", lines, owners) == 1
    assert _source_owner("Built VBA-automated hourly report for workforce metrics", lines, owners) is None
    assert _source_owner("Something not in the source at all", lines, owners) is None


def test_expected_degree_is_in_progress_never_completed():
    from groundwork.importer import _credential, CredDraft, _Ids
    c = _credential(CredDraft(name="Bachelor of Science in Nursing (BSN)", institution="Grand Valley State University",
                              year="2026", state="completed",
                              wording="Bachelor of Science in Nursing (BSN), Expected Graduation: April 2026"), _Ids())
    assert c.state == "in-progress"
    assert c.wording == "Bachelor of Science in Nursing (BSN) (in progress)"
    future = _credential(CredDraft(name="MBA", state="in-progress", wording="MBA, expected May 2099"), _Ids())
    assert future.wording == "MBA, expected May 2099"
    done = _credential(CredDraft(name="Associate Degree in Nursing", institution="Grand Rapids Community College",
                                 year="2014", state="completed", wording="Associate Degree in Nursing"), _Ids())
    assert done.state == "completed"
