from groundwork.models import Requirement, RequirementMatch
from groundwork.verdict import check_lane, find_knockouts, grade, years_for_roles

from conftest import TODAY


def test_years_overlap(ev):
    assert years_for_roles(ev, today=TODAY) == 16.6
    assert years_for_roles(ev, {"role-bluebay"}, today=TODAY) == 4.8
    ev.roles[1].end = "2019-06"  # overlap with Northwind from Mar 2019 counts once
    assert years_for_roles(ev, {"role-northwind", "role-bluebay"}, today=TODAY) == 12.6


def test_lane(ev, posting):
    assert check_lane(posting, ev.preferences) == (True, "Support leadership")
    posting.title = "Forklift Operator"
    posting.summary = ""
    posting.key_terms = []
    posting.requirements = []
    assert check_lane(posting, ev.preferences) == (False, None)


def test_stretch_with_preferred_gap(ev, posting):
    matches = [RequirementMatch(requirement_id="r1", evidence_ids=["role-northwind", "role-bluebay"]),
               RequirementMatch(requirement_id="r2", evidence_ids=["skill-zendesk", "made-up"]),
               RequirementMatch(requirement_id="r3", evidence_ids=["b-nw-02"]),
               RequirementMatch(requirement_id="r5", evidence_ids=["b-nw-04"])]  # needs-check: not evidence
    v, cleaned = grade(posting, matches, ev, today=TODAY)
    assert (v.basic_met, v.basic_total, v.preferred_met, v.preferred_total) == (3, 3, 0, 2)
    assert v.grade == "stretch" and v.label == "Normal stretch"
    assert [m.requirement_id for m in cleaned] == ["r1", "r2", "r3", "r4", "r5"]
    assert cleaned[1].evidence_ids == ["skill-zendesk"]
    assert cleaned[4].met is False
    assert v.in_lane and v.lane == "Support leadership"
    assert any("AI" in r for r in v.reasons)
    assert "(preferred) Salesforce experience" in v.gaps


def test_strong_and_years_short(ev, posting):
    posting.requirements = posting.requirements[:3]
    m = [RequirementMatch(requirement_id="r1", evidence_ids=["role-bluebay"]),
         RequirementMatch(requirement_id="r2", evidence_ids=["skill-zendesk"]),
         RequirementMatch(requirement_id="r3", evidence_ids=["b-nw-02"])]
    v, cleaned = grade(posting, m, ev, today=TODAY)
    assert cleaned[0].met is False and "4.8" in cleaned[0].note  # Bluebay alone is under 5 years
    m[0].evidence_ids = ["role-bluebay", "b-nw-01"]
    v, _ = grade(posting, m, ev, today=TODAY)
    assert v.grade == "strong"


def test_knockout_and_long_shot(ev, posting):
    posting.requirements.append(Requirement(id="r6", text="Bilingual in English and French", kind="basic",
                                            category="language"))
    assert find_knockouts(posting, ev) == ["Bilingual in English and French (on your never-claim list: French)"]
    v, _ = grade(posting, [], ev, today=TODAY)
    assert v.grade == "knockout"
    posting.requirements = [Requirement(id="r1", text="Bachelor's degree in Computer Science", kind="basic",
                                        category="education"),
                            Requirement(id="r2", text="Zendesk", kind="basic", category="tool")]
    v, _ = grade(posting, [RequirementMatch(requirement_id="r2", evidence_ids=["skill-zendesk"])], ev, today=TODAY)
    assert v.grade == "long-shot"


def test_no_requirements_is_not_a_strong_fit(ev, posting):
    # A short summary with nothing to check against used to grade as "Strong fit, meets 0 of 0".
    posting.requirements = []
    v, _ = grade(posting, [], ev, today=TODAY)
    assert v.grade == "stretch" and v.label == "Not enough detail"
    assert v.reasons[0] == "The posting doesn't list clear requirements"
