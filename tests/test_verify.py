from groundwork.models import BulletChoice, RolePlan, TailorPlan
from groundwork.verify import (count_words, find_banned, has_term, normalize_number, numbers_in,
                               verify_letter, verify_plan)


def test_numbers():
    assert normalize_number("4,000+") == "4000"
    assert normalize_number("75 %") == "75%"
    assert normalize_number("$1,200") == "1200"
    assert numbers_in("Cut repeat calls 30% across 4,000+ agents in 2024") == {"30%", "4000"}
    assert numbers_in("weekly 1:1 sessions with 3 people") == set()
    assert numbers_in("compliance from 54% to 65%") == {"54%", "65%"}


def test_terms_and_banned():
    assert has_term("Bilingual English/French required", "french")
    assert not has_term("Frenchtown office", "French")
    assert find_banned("I spearheaded a dynamic team") == ["spearheaded", "dynamic"]
    assert find_banned("Plain words only", extra=["plain"]) == ["plain"]
    assert count_words("Cut calls 30% fast.") == 4


def test_verify_plan_reverts_and_drops(ev):
    plan = TailorPlan(
        headline="Support Team Lead", summary="Coached a team of 18 agents. Grew revenue 300%.",
        skills=["Zendesk", "Salesforce", "Kubernetes", "coaching", "Coaching"], lead_bullet_id="b-nw-04",
        roles=[
            RolePlan(role_id="role-northwind", bullets=[
                BulletChoice(bullet_id="b-nw-01", text="Cut repeat calls 45% by rewriting troubleshooting articles"),
                BulletChoice(bullet_id="b-nw-02", text="Coached 18 agents in weekly 1:1s and lifted QA scores 9 points"),
                BulletChoice(bullet_id="b-nw-03", text="Spearheaded a CRM rollout to 400+ agents across two sites"),
                BulletChoice(bullet_id="b-nw-04", text="Built a Python dashboard"),
                BulletChoice(bullet_id="b-nw-02", text="duplicate"),
            ]),
            RolePlan(role_id="role-fake", bullets=[]),
        ])
    fixed, notes = verify_plan(plan, ev)
    assert [r.role_id for r in fixed.roles] == ["role-northwind"]
    texts = {c.bullet_id: c.text for c in fixed.roles[0].bullets}
    assert list(texts) == ["b-nw-01", "b-nw-02", "b-nw-03"]
    assert texts["b-nw-01"] == ev.find("b-nw-01").text          # number changed -> original
    assert texts["b-nw-02"].startswith("Coached 18 agents")      # same numbers -> kept
    assert texts["b-nw-03"] == ev.find("b-nw-03").text          # banned word -> original
    assert "300%" not in fixed.summary and "18 agents" in fixed.summary
    assert [s.lower() for s in fixed.skills] == ["zendesk", "coaching"]
    assert fixed.lead_bullet_id == ""
    assert notes and plan.roles[0].bullets[0].text.startswith("Cut repeat calls 45%")  # input untouched


def test_verify_letter(ev):
    issues = verify_letter("I am passionate about this. I cut repeat calls 77% using Salesforce.", ev)
    joined = " ".join(issues).lower()
    assert "77%" in joined and "passionate" in joined and "salesforce" in joined
    assert verify_letter("At Northwind Telecom I cut repeat calls 30%.", ev) == []


def test_setbacks_are_caught_but_positive_results_are_not():
    from groundwork.verify import find_setbacks
    assert find_setbacks("kept 95%+ SLA for a quarter before dropping to ~85% as volume climbed") == ["before dropping to"]
    assert find_setbacks("Reduced churn by 6% and cut dispatches by 20%") == []
    assert find_setbacks("Coursework toward B.Sc., Biology (three years completed)") == []


def test_knockout_terms_match_loosely():
    from groundwork.verify import mentions
    assert mentions("Salesforce Certified Administrator certification (required)", "Salesforce Administrator certification")
    assert mentions("Rotating night shift work", "night shifts")
    assert mentions("Fluent French and English", "French")
    assert not mentions("Experience with Salesforce reports", "Salesforce Administrator certification")
    assert not mentions("Frenchtown office", "French")


def test_reworded_skill_maps_to_confirmed_skill(ev):
    from groundwork.models import Skill, TailorPlan
    from groundwork.verify import verify_plan
    ev.skills.append(Skill(id="sk-epic", name="Clinical Documentation (Epic EMR)", status="confirmed"))
    plan = TailorPlan(headline="", summary="", skills=["Epic EMR Documentation", "Underwater Welding"], hiring_problem="", roles=[])
    out, notes = verify_plan(plan, ev)
    assert out.skills == ["Clinical Documentation (Epic EMR)"]
    assert any("Underwater Welding" in n for n in notes)
