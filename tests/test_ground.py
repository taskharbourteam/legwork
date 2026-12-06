from groundwork.ground import is_grounded, drop_ungrounded

EV = ["Presented churn findings to four directors and ran a huddle program that lowered move-attributed churn 6%.",
      "Grew a 24/7 technical support team from 15 to 22 agents and moved it onto care calls at nearly 3x the handle time of tech support calls."]


def test_grounded_and_ungrounded():
    assert is_grounded("I grew a technical support team from 15 to 22 agents.", EV)
    assert is_grounded("A huddle program lowered move-attributed churn 6%.", EV)
    assert not is_grounded("Move-attributed churn ran 6% lower in 2026 than 2025.", EV)       # invented comparison + year
    assert not is_grounded("I grew the team from 15 to 40 agents.", EV)                        # wrong number
    assert not is_grounded("Reduced costs and drove higher retention for enterprise customers worldwide.", EV)


def test_drop_keeps_structure():
    t = "I grew a team from 15 to 22 agents. Revenue doubled across every enterprise account.\n\nI lowered churn 6%."
    out, gone = drop_ungrounded(t, EV)
    assert out == "I grew a team from 15 to 22 agents.\n\nI lowered churn 6%." and len(gone) == 1
