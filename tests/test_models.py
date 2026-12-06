from datetime import date

from groundwork.models import (EvidenceFile, format_range, format_ym, months_between, parse_ym, slugify)


def test_dates():
    assert parse_ym("2013-02") == (2013, 2)
    assert parse_ym("2013") == (2013, None)
    assert parse_ym("") is None and parse_ym("soon") is None
    assert format_ym("2013-02") == "Feb 2013"
    assert format_ym("") == "Present"
    assert format_range("2013-02", "2016-06") == "Feb 2013 – Jun 2016"
    assert months_between("2013-02", "2013-04") == 3
    assert months_between("2019", "2019") == 12
    assert months_between("2026-11", "", today=date(2026, 12, 3)) == 2
    assert slugify("Northwind Telecom — Team Manager!") == "northwind-telecom-team-manager"


def test_find_status_and_order(ev):
    assert ev.find("b-nw-02").text.startswith("Coached")
    assert ev.find("nope") is None
    assert [r.id for r in ev.confirmed_roles()] == ["role-northwind", "role-bluebay", "role-atlantic"]
    ids = [b.id for _, b in ev.confirmed_bullets()]
    assert "b-nw-04" not in ids and ids[0] == "b-nw-01"
    assert ev.set_status("b-nw-04", "confirmed") is True
    assert ev.set_status("missing", "confirmed") is False
    assert "b-nw-04" in [b.id for _, b in ev.confirmed_bullets()]


def test_confirming_bullet_confirms_role(ev):
    ev.roles[1].status = "needs-check"
    ev.set_status("b-bb-01", "confirmed")
    assert ev.roles[1].status == "confirmed"


def test_corpus_and_stats(ev):
    corpus = ev.corpus()
    assert "zendesk" in corpus and "northwind telecom" in corpus
    assert "python forecasting" not in corpus  # needs-check bullet
    assert "sql" not in corpus.split()  # needs-check skill
    s = ev.stats()
    assert s["total"] == s["confirmed"] + s["needs-check"] + s["retired"]
    assert s["needs-check"] == 2


def test_json_resume_export(ev):
    jr = ev.to_json_resume()
    assert jr["basics"]["name"] == "Jordan Rivera"
    assert jr["work"][0]["name"] == "Northwind Telecom"
    assert all("Python" not in h for w in jr["work"] for h in w["highlights"])


def test_roundtrip_json(ev):
    again = EvidenceFile.model_validate_json(ev.model_dump_json())
    assert again == ev
