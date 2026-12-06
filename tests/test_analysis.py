from groundwork.analysis import analyze, evidence_catalog, parse_posting, tailor, write_letter

from conftest import POSTING_TEXT


def test_parse_posting_ids_and_ai_flag(fake_llm):
    p = parse_posting(POSTING_TEXT, fake_llm)
    assert [r.id for r in p.requirements] == ["r1", "r2", "r3", "r4", "r5"]  # duplicate dropped
    assert p.ai_screening_disclosed is True  # caught by the regex even though the model said False


def test_catalog_confirmed_only(ev):
    ids = [i for i, _ in evidence_catalog(ev)]
    assert ids[0] == "role-northwind" and "b-nw-04" not in ids and "skill-sql" not in ids
    assert "skill-zendesk" in ids and "cred-ba" in ids and "award-pres" in ids


def test_analyze_and_tailor_and_letter(ev, fake_llm):
    posting, matches, verdict = analyze(POSTING_TEXT, ev, fake_llm)
    assert len(matches) == len(posting.requirements)
    assert all("made-up-id" not in m.evidence_ids for m in matches)
    assert verdict.grade in {"strong", "stretch", "long-shot", "knockout"}

    plan, issues = tailor(posting, verdict, matches, ev, fake_llm)
    assert [r.role_id for r in plan.roles] == ["role-northwind", "role-bluebay"]  # collapsed role left out, skipped one filled
    assert plan.roles[0].bullets[0].text == ev.find("b-nw-01").text  # 45% reverted
    assert all(c.bullet_id != "b-nw-04" for r in plan.roles for c in r.bullets)
    assert "Salesforce" not in plan.skills and "Kubernetes" not in plan.skills
    assert issues
    tailor_vars = [v for n, v in fake_llm.calls if n == "tailor"][0]
    assert "b-nw-04" not in tailor_vars["evidence"] and "role-atlantic" not in tailor_vars["evidence"]

    letter, letter_issues = write_letter(posting, plan, ev, fake_llm, why_note="I like fixing broken queues.")
    assert "30%" in letter and "77%" not in letter and letter_issues == []
    first_call = [v for n, v in fake_llm.calls if n == "letter"][0]
    assert first_call["why"] == "I like fixing broken queues."


def test_confirmed_skill_named_in_a_requirement_counts(ev, fake_llm):
    from groundwork.analysis import match_requirements
    from groundwork.models import Posting, Requirement, Skill
    ev.skills.append(Skill(id="skill-excel-test", name="Excel", status="confirmed"))
    ev.skills.append(Skill(id="skill-tableau-test", name="Tableau", status="needs-check"))
    posting = Posting(title="T", company="C", requirements=[
        Requirement(id="req-x1", kind="basic", category="skill", text="Comfortable with Microsoft Office (Excel, Outlook)"),
        Requirement(id="req-x2", kind="basic", category="skill", text="Tableau dashboards")])
    fake_llm._match = lambda v: {"matches": []}
    ms = {m.requirement_id: m for m in match_requirements(posting, ev, fake_llm)}
    assert "skill-excel-test" in ms["req-x1"].evidence_ids
    assert "skill-tableau-test" not in ms["req-x2"].evidence_ids   # unconfirmed skills never count


def test_letter_claims_are_fact_checked_and_redrafted(ev, fake_llm):
    from groundwork.analysis import analyze, tailor, write_letter
    from conftest import POSTING_TEXT
    posting, matches, verdict = analyze(POSTING_TEXT, ev, fake_llm)
    plan, _ = tailor(posting, verdict, matches, ev, fake_llm)
    assert [n for n, _ in fake_llm.calls].count("letter_check") == 1   # the summary is fact-checked too
    start = len(fake_llm.calls)
    letter, issues = write_letter(posting, plan, ev, fake_llm)
    checks = [v for n, v in fake_llm.calls[start:] if n == "letter_check"]
    assert len(checks) == 2                       # first draft checked, redraft checked again
    assert "passionate about support" in checks[0]["letter"]
    redraft = [v for n, v in fake_llm.calls if n == "letter"][1]
    assert "passionate about support" in redraft["feedback"]
    assert "passionate" not in letter
    assert not any("does not contain" in i for i in issues)   # quotes not found in the letter are ignored


def test_headline_only_uses_titles_held(ev):
    from groundwork.analysis import _truthful_headline
    assert _truthful_headline("Operations Manager and Team Lead", ev) == "Operations Manager and Team Lead"
    assert _truthful_headline("Director of Customer Experience", ev) == "Operations Manager"


def test_letter_lines_stay_with_their_employer():
    from groundwork.analysis import wrong_employers
    evidence = [("Managed complex patient needs in both individual and group settings", "Pine Rest Christian Mental Health Services"),
                ("Provided direct patient care, maintaining a 1:4 nurse-to-patient ratio in a high-acuity setting",
                 "Corewell Health – Butterworth Hospital"),
                ("Precepted new nurses and nursing students", "Corewell Health – Butterworth Hospital")]
    bad = ("At Corewell Health, I managed complex patient needs in both individual and group settings while maintaining "
           "a 1:4 nurse-to-patient ratio.")
    found = wrong_employers(bad, evidence)
    assert len(found) == 1 and "Pine Rest" in found[0]
    good = ("At Corewell Health, I precepted new nurses and nursing students. At Pine Rest, I managed complex patient "
            "needs in both individual and group settings.")
    assert wrong_employers(good, evidence) == []
    carried = "At Corewell Health, I precepted new nurses and nursing students. There I also managed complex patient needs in both individual and group settings."
    assert len(wrong_employers(carried, evidence)) == 1


def test_employer_named_once_per_paragraph():
    from groundwork.analysis import _name_employers_once
    t = ("At Corewell Health, I precepted new nurses. At Corewell Health, I used Epic. At Corewell Health, I led falls work.\n\n"
         "At Pine Rest, I managed complex patient needs.")
    assert _name_employers_once(t, set()) == ("At Corewell Health, I precepted new nurses. I also used Epic. I led falls work.\n\n"
                                               "At Pine Rest, I managed complex patient needs.")


def test_summary_sentence_the_checker_rejects_is_dropped(ev):
    from groundwork.analysis import _check_summary

    class Checker:
        def chat_json(self, name, v, schema, **kw):
            return schema.model_validate({"unsupported": ["12 years of experience in adult medical-surgical care"]})
    summary, notes = _check_summary("Nurse with 12 years of experience in adult medical-surgical care. Trained 25 new hires on claims systems.", ev, Checker())
    assert summary == "Trained 25 new hires on claims systems." and len(notes) == 1


def test_letter_gets_a_closing_line(ev, fake_llm):
    from groundwork.analysis import analyze, tailor, write_letter
    from conftest import POSTING_TEXT
    posting, matches, verdict = analyze(POSTING_TEXT, ev, fake_llm)
    plan, _ = tailor(posting, verdict, matches, ev, fake_llm)
    letter, _ = write_letter(posting, plan, ev, fake_llm)
    last = letter.split("\n\n")[-1].lower()
    assert any(c in last for c in ("like to", "welcome", "role", "acme"))


def test_years_in_one_field_count_only_that_fields_roles(ev):
    from groundwork.analysis import _field_years_overstated, _career_facts
    # Fixture: Operations Manager 2019-now at Northwind, Team Lead 2014-2019 at Bluebay, agent 2005-2008.
    assert _field_years_overstated("Leader with 20 years of experience in operations management.", ev)
    assert not _field_years_overstated("Leader with 5 years of experience in operations management.", ev)
    assert not _field_years_overstated("Leader with 20 years of experience in underwater basket weaving.", ev)
    assert "years in each role" in _career_facts(ev)


def test_left_out_skill_is_judged_against_evidence(ev):
    from groundwork.analysis import judge_left_out_skills
    from groundwork.models import TailorPlan

    class Judge:
        def chat_json(self, name, v, schema, **kw):
            if v["skill"] == "claims handling":
                return schema.model_validate({"verdict": "direct", "bullet_id": "b-bb-01", "quote": "Handled claims escalations"})
            if v["skill"] == "account management":
                return schema.model_validate({"verdict": "partial", "bullet_id": "b-bb-02", "quote": "Trained 25 new hires"})
            return schema.model_validate({"verdict": "direct", "bullet_id": "b-bb-01", "quote": "not in the line"})
    plan = TailorPlan(skills=["Zendesk"])
    notes = ["Left out skill 'claims handling': not in your evidence", "Left out skill 'account management': not in your evidence",
             "Left out skill 'astrophysics': not in your evidence"]
    out = judge_left_out_skills(plan, notes, ev, Judge())
    assert "claims handling" in plan.skills and "account management" not in plan.skills
    assert any(n.startswith("Possible skill to confirm: 'account management'") for n in out)
    assert any("Left out skill 'astrophysics'" in n for n in out)      # a made-up quote never counts
