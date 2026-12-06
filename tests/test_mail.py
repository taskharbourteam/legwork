"""Gmail: reading replies, matching them to applications, the Settings flow, and the local-only guard."""
import os
import stat
import time

from fastapi.testclient import TestClient

from groundwork import inbox, mail
from groundwork.api import create_app
from groundwork.models import Application, GmailConnection, Posting
from groundwork.store import Store
from groundwork.vault import Vault

from conftest import FakeLLM

PW = "abcdefghijklmnop"


def raw(subject, body="", name="Acme Cloud Hiring Team", addr="no-reply@greenhouse.io", msgid="m1",
        received="2026-12-02T10:00:00-04:00"):
    return mail.RawMessage(msgid=msgid, received=received, from_name=name, from_addr=addr, subject=subject, body=body)


# ------------------------------------------------------------------------------------------ classify

def test_classify_receipt_rejection_interview_offer():
    assert mail.classify(raw("Thank you for applying to Acme Cloud")).kind == "received"
    assert mail.classify(raw("Your application to Support Team Lead", "Unfortunately, we have decided to move "
                             "forward with other candidates.")).kind == "rejected"
    c = mail.classify(raw("Next steps with Acme Cloud", "We'd like to set up a quick call - a 30-minute phone "
                          "screen with our recruiter. Please share your availability."))
    assert c.kind == "interview" and c.screen
    c = mail.classify(raw("Interview invitation: Support Team Lead", "Please book a time with the hiring panel."))
    assert c.kind == "interview" and not c.screen
    assert mail.classify(raw("Your offer from Acme Cloud", "We are pleased to extend an offer.")).kind == "offer"
    # "unfortunately ... offer" is a no, not an offer
    assert mail.classify(raw("Update", "Unfortunately we are not able to offer you the role.")).kind == "rejected"


def test_thank_you_that_mentions_interviews_is_a_receipt_unless_it_books_a_time():
    body = ("Thanks for applying! Our team reviews every application. Shortlisted candidates move on to a "
            "first interview with the hiring manager.")
    assert mail.classify(raw("Thanks for applying to Wealthsimple", body)).kind == "received"
    booked = "Thanks for applying! We'd like to invite you to an interview. Please book a time at calendly.com/x."
    assert mail.classify(raw("Thanks for applying to Wealthsimple", booked)).kind == "interview"


def test_folded_subject_is_one_line():
    import email
    msg = email.message_from_string("From: a@b.com\nSubject: Thank you for applying to Claims Representative I\n"
                                    " at Co-operators\n\nbody")
    raw_msg = mail._raw_from_headers(msg, b'1 (UID 5 X-GM-MSGID 99 RFC822.SIZE 10)')
    assert raw_msg.subject == "Thank you for applying to Claims Representative I at Co-operators"


def test_rejection_after_an_interview():
    body = ("Thanks for taking the time to meet with me about the Support Operations role. After careful "
            "consideration we have decided to move\nforward with\n  another candidate.")
    assert mail.classify(raw("Thanks for your interest in Shopify!", body)).kind == "rejected"
    smaller = "After careful consideration we have decided to move forward with a smaller group candidates."
    assert mail.classify(raw("Thanks for your interest", smaller)).kind == "rejected"
    keep_going = "We've decided to move forward with your application and invite you to an interview."
    assert mail.classify(raw("Next steps", keep_going)).kind == "interview"


def test_receipt_that_mentions_interview_later_is_still_a_receipt():
    c = mail.classify(raw("Application received", "Thanks for applying. If you are selected for an interview, "
                          "a recruiter will contact you."))
    assert c.kind == "received"


def test_linkedin_receipt_kept_but_alerts_and_newsletters_ignored():
    li = raw("Jordan, your application was sent to Acme Cloud", name="LinkedIn", addr="jobs-noreply@linkedin.com")
    assert mail.looks_like_reply(li) and mail.classify(li).kind == "received"
    alert = raw("30+ new jobs for you in Fredericton", name="LinkedIn Job Alerts", addr="jobalerts-noreply@linkedin.com")
    assert not mail.looks_like_reply(alert) and mail.classify(alert) is None
    promo = raw("Big sale this weekend", name="Store", addr="deals@store.com")
    assert not mail.looks_like_reply(promo) and mail.classify(promo) is None


def test_plain_text_from_html_email():
    import email
    msg = email.message_from_string(
        "Content-Type: text/html; charset=utf-8\n\n<html><style>p{}</style><p>Thank you&nbsp;for applying</p>"
        "<br>Acme</html>")
    assert mail.plain_text(msg).startswith("Thank you\xa0for applying")


# ------------------------------------------------------------------------------------------ matching

def test_match_by_subject_sender_domain_and_body():
    assert mail.match_score(raw("Thank you for applying to Acme Cloud Inc."), "Acme Cloud") >= 3
    direct = raw("Your application", addr="talent@acmecloud.com", name="Talent Team")
    assert mail.match_score(direct, "Acme Cloud") >= 3
    assert mail.match_score(raw("Your application", "Thanks for your interest in Acme Cloud.",
                                name="Hiring"), "Acme Cloud Ltd") == 1
    assert mail.match_score(raw("Thank you for applying to Northwind", name="Hiring Team"), "Acme Cloud") == 0
    assert mail.match_score(raw("Thank you"), "Co") == 0         # too short to trust


def test_suggested_status_never_moves_backwards():
    s = mail.suggested_status
    assert s("received", False, "drafted") == "applied"
    assert s("received", False, "interview") is None
    assert s("interview", True, "applied") == "screen"
    assert s("interview", False, "screen") == "interview"
    assert s("rejected", False, "interview") == "rejected"
    assert s("rejected", False, "rejected") is None
    assert s("interview", False, "offer") is None
    assert s("viewed", False, "applied") is None


# ------------------------------------------------------------------------------------------ vault

def test_vault_file_fallback_is_private(tmp_path):
    v = Vault(tmp_path, use_system=False)
    assert v.get("gmail:a@b.com") is None
    v.set("gmail:a@b.com", PW)
    assert v.get("gmail:a@b.com") == PW
    assert stat.S_IMODE(os.stat(tmp_path / "secrets.json").st_mode) == 0o600
    v.delete("gmail:a@b.com")
    assert v.get("gmail:a@b.com") is None


# ------------------------------------------------------------------------------------------ API

class FakeGmail:
    """Stands in for GmailClient. Messages are what Gmail would return."""
    messages: list = []
    passwords = {PW}

    def __init__(self, address, password):
        self.address, self.password = address, password

    def __enter__(self):
        if self.password not in self.passwords:
            raise mail.MailError("Gmail didn't accept that address and app password.")
        return self

    def __exit__(self, *exc):
        pass

    def count(self):
        return 42

    def fetch_since(self, since):
        return list(self.messages)


def _client(tmp_path):
    store = Store(tmp_path)
    vault = Vault(tmp_path, use_system=False)
    client = TestClient(create_app(store, llm_factory=lambda s, r: FakeLLM(), vault=vault, mail_factory=FakeGmail))
    return store, vault, client


def _add_app(store, company="Acme Cloud", title="Support Team Lead", status="drafted"):
    a = Application(id=store.new_id(), created="2026-12-01T09:00:00", updated="2026-12-01T09:00:00",
                    posting_text="x" * 300, posting=Posting(title=title, company=company), status=status,
                    pipeline="ready")
    store.save_application(a)
    return a


def _wait_job(client, job):
    for _ in range(200):
        j = client.get(f"/api/jobs/{job}").json()
        if j["state"] != "running":
            return j
        time.sleep(0.02)
    raise AssertionError("job never finished")


def test_connect_check_accept_dismiss_disconnect(tmp_path):
    store, vault, client = _client(tmp_path)
    assert client.get("/api/gmail").json()["connected"] is False

    r = client.put("/api/gmail", json={"address": "jordan.test@gmail.com", "app_password": "wrong password here"})
    assert r.status_code == 400 and "16 letters" in r.json()["detail"]
    r = client.put("/api/gmail", json={"address": "jordan.test@gmail.com", "app_password": "zzzz zzzz zzzz zzzz"})
    assert r.status_code == 400 and "didn't accept" in r.json()["detail"]
    r = client.put("/api/gmail", json={"address": "Jordan.Test@Gmail.com", "app_password": "abcd efgh ijkl mnop"})
    assert r.status_code == 200, r.text
    state = r.json()
    assert state["connected"] and state["address"] == "jordan.test@gmail.com" and state["inbox_count"] == 42
    # the password is in the vault, never in the database or settings
    assert vault.get("gmail:jordan.test@gmail.com") == PW
    assert PW not in (tmp_path / "groundwork.db").read_bytes().decode("latin-1")
    assert "app_password" not in state

    acme = _add_app(store)
    _add_app(store, company="Northwind Telecom", title="Operations Manager", status="applied")
    FakeGmail.messages = [
        raw("Thank you for applying to Acme Cloud", msgid="m1"),
        raw("Update on your Northwind Telecom application", "Unfortunately we will not be moving forward.",
            name="Northwind Telecom", addr="careers@northwindtelecom.com", msgid="m2"),
        raw("Your application was sent to Bluebay Insurance", name="LinkedIn", addr="jobs-noreply@linkedin.com",
            msgid="m3"),
        raw("New jobs for you", name="LinkedIn", addr="jobalerts-noreply@linkedin.com", msgid="m4"),
    ]
    job = _wait_job(client, client.post("/api/gmail/check").json()["job"])
    assert job["state"] == "done", job
    assert job["result"]["new"] == 3 and job["result"]["needs_you"] == 3

    waiting = {m["id"]: m for m in client.get("/api/mail?state=new").json()}
    assert waiting["m1"]["app_id"] == acme.id and waiting["m1"]["suggested"] == "applied"
    assert waiting["m2"]["suggested"] == "rejected"
    assert waiting["m3"]["app_id"] is None
    assert client.get("/api/gmail").json()["waiting"] == 3

    # a second check doesn't duplicate anything
    job = _wait_job(client, client.post("/api/gmail/check").json()["job"])
    assert job["result"]["new"] == 0

    # accept the suggestion: the application moves to Applied with the email's date
    r = client.post("/api/mail/m1/accept", json={})
    assert r.status_code == 200 and r.json()["state"] == "done"
    a = client.get(f"/api/applications/{acme.id}").json()
    assert a["status"] == "applied" and a["applied_on"] == "2026-12-02" and "from email" in a["notes"]

    # an unmatched email needs an application chosen first
    assert client.post("/api/mail/m3/accept", json={}).status_code == 400
    assert client.post("/api/mail/m3/dismiss").json()["state"] == "dismissed"
    assert client.get(f"/api/mail?app_id={acme.id}").json()[0]["id"] == "m1"

    # disconnect forgets the password and the emails
    state = client.delete("/api/gmail").json()
    assert state["connected"] is False and vault.get("gmail:jordan.test@gmail.com") is None
    assert client.get("/api/mail").json() == []


def test_check_reports_bad_password(tmp_path):
    store, vault, client = _client(tmp_path)
    inbox.save_connection(store, GmailConnection(address="jordan.test@gmail.com"))
    vault.set("gmail:jordan.test@gmail.com", "revokedrevokedxx")
    job = _wait_job(client, client.post("/api/gmail/check").json()["job"])
    assert job["state"] == "error" and "didn't accept" in job["error"]
    assert "didn't accept" in client.get("/api/gmail").json()["last_error"]


def test_scheduler_due(tmp_path):
    store = Store(tmp_path)
    s = inbox.Scheduler(store, Vault(tmp_path, use_system=False))
    assert not s.due()
    inbox.save_connection(store, GmailConnection(address="jordan.test@gmail.com"))
    assert s.due()
    inbox.save_connection(store, GmailConnection(address="jordan.test@gmail.com", last_check="2999-01-01T00:00:00"))
    assert not s.due()


def test_only_this_computer_can_use_the_api(tmp_path):
    _, _, client = _client(tmp_path)
    assert client.get("/api/gmail", headers={"host": "evil.example.com"}).status_code == 403
    assert client.get("/api/gmail", headers={"host": "127.0.0.1:8787"}).status_code == 200
    r = client.post("/api/evidence/import", data={"text": "x"}, headers={"origin": "https://evil.example.com"})
    assert r.status_code == 403
    assert client.post("/api/gmail/check", headers={"origin": "null"}).status_code == 403
    r = client.post("/api/mail/nope/dismiss", headers={"origin": "http://127.0.0.1:8787"})
    assert r.status_code == 404      # allowed through the guard, then simply not found


def test_stalled_gmail_session_is_cut_off(monkeypatch):
    """A connection that stops answering must not hang the check (and the lock) forever."""
    import threading as th

    class Stalls:
        capabilities = ()

        def __init__(self, *a, **k):
            self.stop = th.Event()

        def login(self, *a):
            return "OK", [b""]

        def list(self):
            self.stop.wait(5)          # a read that never returns until the socket is shut
            raise OSError("socket closed")

        def shutdown(self):
            self.stop.set()

        def logout(self):
            pass

    monkeypatch.setattr(mail.imaplib, "IMAP4_SSL", Stalls)
    t0 = time.time()
    try:
        with mail.GmailClient("a@gmail.com", PW, deadline=0.3) as c:
            c.fetch_since(mail.since_date(None))
        raise AssertionError("should have raised")
    except mail.MailError as e:
        assert "too long" in str(e)
    assert time.time() - t0 < 3


def test_dismiss_unmatched(tmp_path):
    store, vault, client = _client(tmp_path)
    client.put("/api/gmail", json={"address": "jordan.test@gmail.com", "app_password": PW})
    acme = _add_app(store)
    FakeGmail.messages = [raw("Thank you for applying to Acme Cloud", msgid="a"),
                          raw("Thank you for applying to Initech", name="Initech", addr="jobs@initech.com", msgid="b"),
                          raw("Thank you for applying to Globex", name="Globex", addr="jobs@globex.com", msgid="c")]
    _wait_job(client, client.post("/api/gmail/check").json()["job"])
    assert client.post("/api/mail/dismiss-unmatched").json()["dismissed"] == 2
    left = client.get("/api/mail?state=new").json()
    assert [m["id"] for m in left] == ["a"] and left[0]["app_id"] == acme.id
