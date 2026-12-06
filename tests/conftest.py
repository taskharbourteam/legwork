"""Shared fixtures: a made-up person and a fake model, so tests never touch real data or Ollama."""
import re
from datetime import date

import pytest

from groundwork.models import (Award, Bullet, Contact, Credential, EvidenceFile, Lane, Posting,
                               Preferences, Requirement, Role, Skill)

TODAY = date(2026, 12, 3)

SOURCE_NOTES = """# Jordan Rivera — career notes
Halifax, NS | 902-555-0142 | jordan.rivera@example.com | linkedin.com/in/jordanrivera
Contact Centre Operations Leader.

## Operations Manager, Northwind Telecom (Mar 2019 – present), Halifax NS
- Cut repeat calls 30% by rewriting 12 troubleshooting articles with the product team.
- Coached a team of 18 agents through weekly 1:1s; QA scores rose 9 points.
- Ran the vendor rollout of a new CRM to 400+ agents across two sites.

## Team Lead, Bluebay Insurance (Jun 2014 – Feb 2019), Fredericton NB
- Handled claims escalations for a team of 11 agents at 95% SLA.
- Trained 25 new hires on claims systems.

Education: Bachelor of Arts, Psychology, Dalhousie University, 2004.
Award: President's Award, Northwind Telecom, 2022.
Tools: Zendesk, Excel. I do not speak French. No Salesforce experience.
"""


def make_evidence() -> EvidenceFile:
    c = "confirmed"
    return EvidenceFile(
        contact=Contact(name="Jordan Rivera", location="Halifax, NS", phone="902-555-0142",
                        email="jordan.rivera@example.com", linkedin="linkedin.com/in/jordanrivera"),
        headline="Contact Centre Operations Leader",
        roles=[
            Role(id="role-northwind", employer="Northwind Telecom", title="Operations Manager",
                 location="Halifax, NS", start="2019-03", end="", status=c, bullets=[
                     Bullet(id="b-nw-01", text="Cut repeat calls 30% by rewriting 12 troubleshooting articles with the product team",
                            metrics=["30%", "12"], tags=["process improvement"], status=c),
                     Bullet(id="b-nw-02", text="Coached a team of 18 agents through weekly 1:1s, lifting QA scores 9 points",
                            metrics=["18"], tags=["coaching"], status=c),
                     Bullet(id="b-nw-03", text="Ran the vendor rollout of a new CRM to 400+ agents across two sites",
                            metrics=["400"], tags=["vendor management"], status=c),
                     Bullet(id="b-nw-04", text="Built a Python forecasting dashboard used by 7 directors",
                            metrics=[], tags=["python"], status="needs-check"),
                 ]),
            Role(id="role-bluebay", employer="Bluebay Insurance", title="Team Lead", location="Fredericton, NB",
                 start="2014-06", end="2019-02", status=c, bullets=[
                     Bullet(id="b-bb-01", text="Handled claims escalations for a team of 11 agents at 95% SLA",
                            metrics=["11", "95%"], tags=["escalations", "claims"], status=c),
                     Bullet(id="b-bb-02", text="Trained 25 new hires on claims systems", metrics=["25"],
                            tags=["training"], status=c),
                 ]),
            Role(id="role-atlantic", employer="Atlantic Call Co", title="Call Centre Agent", start="2005-01",
                 end="2008-12", status=c, collapse=True, bullets=[
                     Bullet(id="b-ac-01", text="Answered 80 calls a day", metrics=["80"], status=c)]),
        ],
        credentials=[Credential(id="cred-ba", name="Bachelor of Arts, Psychology", institution="Dalhousie University",
                                year="2004", state="completed",
                                wording="Bachelor of Arts, Psychology, Dalhousie University, 2004", status=c)],
        awards=[Award(id="award-pres", title="President's Award", issuer="Northwind Telecom", year="2022", status=c)],
        skills=[Skill(id="skill-zendesk", name="Zendesk", status=c), Skill(id="skill-coaching", name="Coaching", status=c),
                Skill(id="skill-wfm", name="Workforce management", status=c), Skill(id="skill-excel", name="Excel", status=c),
                Skill(id="skill-sql", name="SQL", status="needs-check")],
        never_claim=["French", "Salesforce"],
        preferences=Preferences(lanes=[Lane(name="Support leadership",
                                            keywords=["team lead", "support manager", "operations manager", "contact centre"])],
                                dealbreakers=["relocation"], max_pages=2),
    )


POSTING_TEXT = """Support Team Lead — Acme Cloud (Remote, Canada) $70,000–$85,000
Acme Cloud is hiring a Support Team Lead to lead a team of 10 agents and raise quality.
We use AI tools to help screen applications.
Requirements:
- 5+ years leading customer support teams
- Hands-on experience with Zendesk
- Strong coaching skills
Nice to have:
- Salesforce experience
- Workforce management experience
"""


def make_posting() -> Posting:
    return Posting(title="Support Team Lead", company="Acme Cloud", location="Canada", remote="remote",
                   pay_range="$70,000–$85,000", ai_screening_disclosed=True,
                   requirements=[
                       Requirement(id="r1", text="5+ years leading customer support teams", kind="basic",
                                   category="experience", years=5),
                       Requirement(id="r2", text="Hands-on experience with Zendesk", kind="basic", category="tool"),
                       Requirement(id="r3", text="Strong coaching skills", kind="basic", category="skill"),
                       Requirement(id="r4", text="Salesforce experience", kind="preferred", category="tool"),
                       Requirement(id="r5", text="Workforce management experience", kind="preferred", category="experience"),
                   ], key_terms=["Zendesk", "coaching", "quality"], summary="Lead a support team of 10 agents.")


class FakeLLM:
    """Stands in for groundwork.llm.LLM. Answers by prompt name with deterministic data."""

    def __init__(self):
        self.calls: list[tuple[str, dict]] = []

    def health(self):
        return {"ok": True, "models": ["fake:1b"]}

    def chat_text(self, prompt_name, variables, *, temperature=0.4):
        self.calls.append((prompt_name, variables))
        return "text"

    def chat_json(self, prompt_name, variables, schema, *, temperature=0.1):
        self.calls.append((prompt_name, dict(variables)))
        return schema.model_validate(getattr(self, "_" + prompt_name)(variables))

    def _import_skeleton(self, v):
        return {"contact": {"name": "Jordan Rivera", "location": "Halifax, NS", "phone": "902-555-0142",
                            "email": "jordan.rivera@example.com", "linkedin": "linkedin.com/in/jordanrivera"},
                "headline": "Contact Centre Operations Leader",
                "roles": [{"employer": "Northwind Telecom", "title": "Operations Manager", "location": "Halifax NS",
                           "start": "2019-03", "end": ""},
                          {"employer": "Bluebay Insurance", "title": "Team Lead", "location": "Fredericton NB",
                           "start": "2014-06", "end": "2019-02"}],
                "credentials": [{"name": "Bachelor of Arts, Psychology", "institution": "Dalhousie University",
                                 "year": "2004", "state": "completed", "wording": ""}],
                "awards": [{"title": "President's Award", "issuer": "Northwind Telecom", "year": "2022"}],
                "skills": ["Zendesk", "Excel", "zendesk", "Salesforce"],
                "never_claim": ["French", "Salesforce"]}

    def _import_bullets(self, v):
        if "Northwind" in v["role"]:
            return {"bullets": [
                {"text": "Cut repeat calls 30% by rewriting 12 troubleshooting articles", "tags": ["process improvement"]},
                {"text": "Coached a team of 18 agents through weekly 1:1s", "tags": ["coaching"]},
                {"text": "Coached a team of 18 agents through weekly 1:1s", "tags": ["coaching"]},
                {"text": "Saved $50,000 a year on vendor costs", "tags": ["vendors"]},
            ]}
        return {"bullets": [{"text": "Trained 25 new hires on claims systems", "tags": ["training"]}]}

    def _parse_posting(self, v):
        p = make_posting().model_dump()
        for r in p["requirements"]:
            r.pop("id")
        p["requirements"].append({"text": "Strong coaching skills", "kind": "basic", "category": "skill"})
        p["ai_screening_disclosed"] = False
        return p

    def _match(self, v):
        ev_lines = [ln.split(" | ", 1) for ln in v["evidence"].splitlines() if " | " in ln]
        out = []
        for ln in v["requirements"].splitlines():
            rid, _, text = ln.split(" | ", 2)
            words = {w for w in re.findall(r"[a-z]{5,}", text.lower())}
            ids = [i for i, t in ev_lines if words & set(re.findall(r"[a-z]{5,}", t.lower()))]
            out.append({"requirement_id": rid, "evidence_ids": ids[:3] + ["made-up-id"], "note": "fake"})
        return {"matches": out}

    def _tailor(self, v):
        roles, cur = [], None
        for ln in v["evidence"].splitlines():
            if ln.startswith("ROLE "):
                cur = {"role_id": ln.split()[1].rstrip(":"), "bullets": []}
                roles.append(cur)
            elif " | " in ln and cur is not None:
                bid, text = ln.strip().split(" | ", 1)
                cur["bullets"].append({"bullet_id": bid, "text": text})
        if roles and roles[0]["bullets"]:
            roles[0]["bullets"][0]["text"] = roles[0]["bullets"][0]["text"].replace("30%", "45%")
        return {"headline": "Support Team Lead", "summary": "Coached a team of 18 agents. Grew revenue 300%.",
                "skills": ["Zendesk", "Coaching", "Salesforce", "Kubernetes"], "hiring_problem": "Raise quality fast.",
                "lead_bullet_id": roles[0]["bullets"][1]["bullet_id"] if roles else "", "roles": roles[:1]}

    def _letter_check(self, v):
        flags = ["passionate about support", "a phrase the letter does not contain"]
        return {"unsupported": [f for f in flags if f in v["letter"] or "does not contain" in f]}

    def _letter(self, v):
        if v.get("feedback"):
            return {"paragraphs": ["Your team needs steadier quality. At Northwind Telecom I cut repeat calls 30% by "
                                   "rewriting 12 troubleshooting articles with the product team.",
                                   "I coached 18 agents through weekly one-on-ones.", "I'd like to talk."]}
        return {"paragraphs": ["I am passionate about support. I cut repeat calls 77%.", "More.", "End."]}


@pytest.fixture
def ev():
    return make_evidence()


@pytest.fixture
def posting():
    return make_posting()


@pytest.fixture
def fake_llm():
    return FakeLLM()
