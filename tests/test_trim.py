def test_trim():
    from groundwork.trim import trim_unsupported as t
    assert t("I led the team, enabling hires to reach targets.", []) == "I led the team."
    assert t("At Northwind I cut cases 75% by writing the guide; showing my ability under pressure.", []) == "At Northwind I cut cases 75% by writing the guide."
    assert t("I cut cases 75%, and improved morale across all teams.", ["improved morale across all teams"]) == "I cut cases 75%."
    assert t("I grew the team from 15 to 22; it was the best in the region. I trained 60 hires.", ["it was the best in the region"]) == "I grew the team from 15 to 22. I trained 60 hires."
    assert t("I am great. I trained 60 new hires in India.", ["I am great"]) == "I trained 60 new hires in India."
    assert t("A one.\n\nB sentence has five words here.", []) == "B sentence has five words here."
    assert t("First paragraph is long enough.\n\nSecond paragraph is long enough.", ["nope"]) == "First paragraph is long enough.\n\nSecond paragraph is long enough."
    
