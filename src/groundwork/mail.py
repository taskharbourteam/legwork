"""Read-only Gmail check: find replies from employers and suggest tracker updates.

Groundwork signs in to Gmail over IMAP with an app password the person creates for it. It only reads:
mailboxes are opened read-only (EXAMINE) and messages fetched with BODY.PEEK, so nothing is marked read,
moved, labelled or sent. Only emails that look like replies to job applications are kept, and only their
sender, subject, date and a short snippet."""
from __future__ import annotations

import email
import email.header
import email.utils
import html
import imaplib
import re
import socket
import threading
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from email.message import Message

IMAP_HOST = "imap.gmail.com"
IMAP_PORT = 993
MAX_BODY_BYTES = 400_000      # skip big messages (attachments); the headers still count
MAX_MESSAGES = 400            # per check

# Applicant tracking systems and job sites that send application email on an employer's behalf.
ATS_DOMAINS = (
    "greenhouse.io", "greenhouse-mail.io", "lever.co", "hire.lever.co", "myworkday.com", "myworkdayjobs.com",
    "workday.com", "smartrecruiters.com", "icims.com", "ashbyhq.com", "bamboohr.com", "jobvite.com",
    "taleo.net", "successfactors.com", "successfactors.eu", "oraclecloud.com", "recruitee.com",
    "workable.com", "breezy.hr", "jazzhr.com", "applytojob.com", "paylocity.com", "ultipro.com",
    "dayforcehcm.com", "ceridian.com", "adp.com", "pinpointhq.com", "teamtailor.com", "rippling.com",
    "indeed.com", "indeedemail.com", "linkedin.com", "jobbank.gc.ca", "careerbeacon.com", "careerhound.io",
    "hirebridge.com", "njoyn.com", "clearcompany.com", "personio.de", "personio.com", "eightfold.ai",
    "phenompeople.com", "avature.net", "talentlyft.com", "zohorecruit.com", "manatal.com",
)

# Bulk job email that is not about an application the person made.
NOT_REPLIES = re.compile(
    r"\b(job alert|jobs? (for|matching) you|new jobs?|recommended jobs?|jobs you may|is hiring|are hiring|"
    r"people are looking at|top job picks|similar jobs|jobs near|apply now to|job recommendations|"
    r"your job search|weekly digest|newsletter|webinar|unsubscribe from (this|these) alert)",
    re.I)
NOT_REPLY_SENDERS = re.compile(
    r"^(jobalerts?-noreply|jobs-listings|alert|alerts|jobalert|noreply-jobalerts|"
    r"messages-noreply|invitations|notifications-noreply|newsletters?)@", re.I)

KINDS = ("offer", "rejected", "interview", "assessment", "viewed", "received")
PATTERNS: dict[str, re.Pattern] = {
    "offer": re.compile(r"\b(offer letter|pleased to (extend|offer)|extend (you )?an offer|employment offer|"
                        r"job offer|offer of employment)\b", re.I),
    "rejected": re.compile(
        r"(unfortunately|regret to inform|not (be )?moving forward|won['’]t be moving forward|"
        r"will not be (moving|proceeding)|not be proceeding|"
        r"(move|moving|proceed|proceeding|go|going) forward with (other|another|a different|different|someone else|"
        r"(the )?candidates? (whose|who))|"
        r"decided to (move|proceed|go) forward with (?!(your|you)\b)|smaller group of candidates|"
        r"pursue other candidates|other candidates whose|not been selected|were not selected|"
        r"position has (now )?been filled|no longer under consideration|not a match at this time|"
        r"decided not to (move|proceed)|closed this position|chosen another candidate)", re.I),
    "interview": re.compile(
        r"\b(interview|phone screen|screening call|schedule (a|some) time|book a time|your availability|"
        r"would like to (speak|chat|meet|talk)|set up a (call|time|chat)|invite you to|calendly\.com|"
        r"next round|meet the team)\b", re.I),
    "assessment": re.compile(r"\b(assessment|skills test|questionnaire|hackerrank|codility|testgorilla|"
                             r"take-home|video interview|one-way interview|hirevue|spark hire)\b", re.I),
    "viewed": re.compile(r"\b(your application was viewed|viewed your application)\b", re.I),
    "received": re.compile(
        r"(thank(s| you) for (applying|your application|your interest)|application (was |has been )?"
        r"(received|submitted|sent)|we['’]ve received your application|we have received your application|"
        r"received your application|your application to|your application for|applied to|application confirmation|"
        r"successfully applied|successfully submitted)", re.I),
}
SCHEDULING = re.compile(r"(calendly\.com|goodtime\.io|book a time|pick a time|choose a time|select a time|"
                        r"schedule (a|an|your|some) (call|interview|chat|time|meeting)|share your availability|"
                        r"let us know your availability|(would|we'd) (like|love) to (invite|schedule|set up|speak|chat)|"
                        r"invite you to (an?|the) (interview|call|conversation|chat))", re.I)
SCREEN_HINT = re.compile(r"\b(phone screen|screening call|recruiter call|quick call|initial call|"
                         r"introductory call|intro call|first call|15[- ]minute|30[- ]minute)\b", re.I)
JOBISH = re.compile(r"\b(applica|applying|applied|candidacy|candidate|position|role|interview|recruit|hiring|"
                    r"opportunit|offer|assessment|resume|résumé|career)", re.I)

# Where each kind of reply would move the tracker. Never backwards, never from a closed status.
ORDER = ["drafted", "applied", "screen", "interview", "offer"]
CLOSED = {"rejected", "not-pursuing", "offer"}


class MailError(Exception):
    """A problem the person can act on, already worded for them."""


@dataclass
class RawMessage:
    msgid: str                  # stable id (Gmail X-GM-MSGID when available, else Message-ID)
    received: str               # ISO date-time
    from_name: str
    from_addr: str
    subject: str
    body: str = ""              # plain text, possibly empty


@dataclass
class Classified:
    kind: str                   # one of KINDS
    screen: bool = False        # an interview that reads like a first screening call
    reasons: list[str] = field(default_factory=list)


# --------------------------------------------------------------------------------------------- IMAP


def friendly_login_error(err: Exception) -> MailError:
    text = str(err)
    if isinstance(err, (socket.timeout, TimeoutError)):
        return MailError("Gmail didn't answer in time. Check your internet connection and try again.")
    if isinstance(err, (socket.gaierror, ConnectionError, OSError)) and not isinstance(err, imaplib.IMAP4.error):
        return MailError("Groundwork couldn't reach Gmail. Check your internet connection and try again.")
    if "Application-specific password required" in text or "application-specific" in text.lower():
        return MailError("Gmail needs an app password here, not your normal Google password. "
                         "Create one at myaccount.google.com/apppasswords and paste that instead.")
    if "AUTHENTICATIONFAILED" in text or "Invalid credentials" in text:
        return MailError("Gmail didn't accept that address and app password. Check the address, and paste the "
                         "16-letter app password again. If you changed your Google password since you made it, "
                         "Google cancelled the app password: make a new one.")
    if "Web login required" in text or "WEBALERT" in text:
        return MailError("Google wants you to confirm this sign-in. Open Gmail in your browser, approve the "
                         "security alert, then try again.")
    return MailError(f"Gmail refused the sign-in: {text}")


class GmailClient:
    """A short-lived, read-only IMAP session. Use as a context manager."""

    def __init__(self, address: str, app_password: str, timeout: float = 30, deadline: float = 240):
        self.address = address.strip()
        self.password = re.sub(r"\s+", "", app_password or "")
        self.timeout = timeout
        self.deadline = deadline
        self.conn: imaplib.IMAP4_SSL | None = None
        self.aborted = False
        self._watchdog: threading.Timer | None = None

    def __enter__(self) -> "GmailClient":
        # A whole session never runs past `deadline`: a stalled connection is cut so the check can end and retry.
        self._watchdog = threading.Timer(self.deadline, self._abort)
        self._watchdog.daemon = True
        self._watchdog.start()
        try:
            self.conn = imaplib.IMAP4_SSL(IMAP_HOST, IMAP_PORT, timeout=self.timeout)
            self.conn.login(self.address, self.password)
        except Exception as e:
            self.close()
            if self.aborted:
                raise MailError("Gmail took too long to answer. Groundwork will try again later.") from None
            raise friendly_login_error(e) from None
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.close()
        if exc_type is not None and not issubclass(exc_type, MailError):
            if self.aborted:
                raise MailError("Gmail took too long to answer. Groundwork will try again later.") from None
            if issubclass(exc_type, (OSError, imaplib.IMAP4.error, EOFError)):
                raise MailError("The connection to Gmail dropped part way through. Groundwork will try again "
                                "later.") from None

    def _abort(self) -> None:
        self.aborted = True
        conn = self.conn
        if conn is not None:
            try:
                conn.shutdown()
            except Exception:
                pass

    def close(self) -> None:
        if self._watchdog is not None:
            self._watchdog.cancel()
            self._watchdog = None
        if self.conn is not None:
            try:
                self.conn.logout()
            except Exception:
                pass
            self.conn = None

    def _all_mail(self) -> str:
        """The mailbox that holds every message (Gmail's All Mail; its name depends on language)."""
        typ, rows = self.conn.list()
        if typ == "OK":
            for row in rows or []:
                line = row.decode("utf-8", "replace") if isinstance(row, bytes) else str(row)
                if "\\All" in line:
                    m = re.search(r'"([^"]+)"\s*$', line) or re.search(r"\s(\S+)\s*$", line)
                    if m:
                        return m.group(1)
        return "INBOX"

    def count(self) -> int:
        typ, data = self.conn.select('"INBOX"', readonly=True)
        if typ != "OK":
            raise MailError("Signed in, but Gmail wouldn't open your inbox.")
        return int(data[0] or 0)

    def fetch_since(self, since: date, limit: int = MAX_MESSAGES) -> list[RawMessage]:
        box = self._all_mail()
        typ, _ = self.conn.select(f'"{box}"', readonly=True)
        if typ != "OK":
            typ, _ = self.conn.select('"INBOX"', readonly=True)
            if typ != "OK":
                raise MailError("Signed in, but Gmail wouldn't open your mail.")
        since_s = since.strftime("%d-%b-%Y")
        caps = getattr(self.conn, "capabilities", ()) or ()
        if "X-GM-EXT-1" in caps:
            # Let Gmail do the first cut: replies about applications, not promotions or social updates.
            # Let Gmail do the first cut. Categories are not excluded: hiring systems often land in Updates or Social.
            query = ('-in:sent -in:chats -in:drafts (applying OR applied OR application OR candidacy OR interview '
                     'OR "next steps" OR position OR offer OR assessment OR unfortunately OR recruiter)')
            quoted = '"' + query.replace("\\", "\\\\").replace('"', '\\"') + '"'
            typ, data = self.conn.uid("SEARCH", "SINCE", since_s, "X-GM-RAW", quoted)
        else:
            typ, data = self.conn.uid("SEARCH", "SINCE", since_s)
        if typ != "OK":
            raise MailError("Gmail wouldn't search your mail just now. Try again in a minute.")
        uids = (data[0] or b"").split()[-limit:]
        if not uids:
            return []
        heads = self._fetch(uids, "(UID X-GM-MSGID RFC822.SIZE INTERNALDATE BODY.PEEK[HEADER.FIELDS "
                                   "(FROM SUBJECT DATE MESSAGE-ID LIST-UNSUBSCRIBE)])"
                            if "X-GM-EXT-1" in caps else
                            "(UID RFC822.SIZE INTERNALDATE BODY.PEEK[HEADER.FIELDS "
                            "(FROM SUBJECT DATE MESSAGE-ID LIST-UNSUBSCRIBE)])")
        out: list[RawMessage] = []
        want_body: list[bytes] = []
        by_uid: dict[bytes, RawMessage] = {}
        for meta, header_bytes in heads:
            msg = email.message_from_bytes(header_bytes)
            raw = _raw_from_headers(msg, meta)
            if raw is None or not looks_like_reply(raw):
                continue
            uid = _meta_value(meta, "UID")
            size = int(_meta_value(meta, "RFC822.SIZE") or 0)
            if uid and size <= MAX_BODY_BYTES:
                want_body.append(uid)
            by_uid[uid] = raw
            out.append(raw)
        for chunk in _chunks(want_body, 50):
            for meta, body_bytes in self._fetch(chunk, "(UID BODY.PEEK[])"):
                uid = _meta_value(meta, "UID")
                if uid in by_uid:
                    by_uid[uid].body = plain_text(email.message_from_bytes(body_bytes))
        return out

    def _fetch(self, uids: list[bytes], spec: str) -> list[tuple[bytes, bytes]]:
        result: list[tuple[bytes, bytes]] = []
        for chunk in _chunks(uids, 100):
            typ, data = self.conn.uid("FETCH", b",".join(chunk).decode(), spec)
            if typ != "OK":
                continue
            for item in data or []:
                if isinstance(item, tuple) and len(item) >= 2:
                    result.append((item[0], item[1]))
        return result


def _chunks(seq: list, n: int):
    for i in range(0, len(seq), n):
        yield seq[i:i + n]


def _meta_value(meta: bytes, key: str) -> bytes | None:
    m = re.search(rb"\b" + re.escape(key.encode()) + rb" (\d+)", meta)
    return m.group(1) if m else None


def _decode(value: str | None) -> str:
    if not value:
        return ""
    try:
        text = str(email.header.make_header(email.header.decode_header(value)))
    except Exception:
        text = value
    return re.sub(r"\s+", " ", text).strip()     # folded headers arrive with line breaks


def _raw_from_headers(msg: Message, meta: bytes) -> RawMessage | None:
    name, addr = email.utils.parseaddr(_decode(msg.get("From")))
    subject = _decode(msg.get("Subject"))
    msgid = (_meta_value(meta, "X-GM-MSGID") or b"").decode() or (msg.get("Message-ID") or "").strip()
    if not msgid or not addr:
        return None
    when = ""
    m = re.search(rb'INTERNALDATE "([^"]+)"', meta)
    try:
        if m:
            when = email.utils.parsedate_to_datetime(m.group(1).decode()).isoformat(timespec="seconds")
        elif msg.get("Date"):
            when = email.utils.parsedate_to_datetime(msg.get("Date")).isoformat(timespec="seconds")
    except Exception:
        when = ""
    return RawMessage(msgid=msgid, received=when, from_name=name or "", from_addr=addr.lower(), subject=subject)


def plain_text(msg: Message, limit: int = 6000) -> str:
    """The readable text of an email: the text/plain part, or the HTML part with tags removed."""
    plain, htm = "", ""
    for part in msg.walk() if msg.is_multipart() else [msg]:
        if part.get_content_maintype() == "multipart" or part.get_filename():
            continue
        ctype = part.get_content_type()
        if ctype not in ("text/plain", "text/html"):
            continue
        try:
            payload = part.get_payload(decode=True) or b""
            text = payload.decode(part.get_content_charset() or "utf-8", "replace")
        except Exception:
            continue
        if ctype == "text/plain" and not plain:
            plain = text
        elif ctype == "text/html" and not htm:
            htm = text
    text = plain or _strip_html(htm)
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r"\n\s*\n+", "\n\n", text)
    return text.strip()[:limit]


def _strip_html(s: str) -> str:
    s = re.sub(r"(?is)<(script|style|head)\b.*?</\1>", " ", s)
    s = re.sub(r"(?i)<br\s*/?>|</p>|</div>|</tr>|</li>", "\n", s)
    s = re.sub(r"<[^>]+>", " ", s)
    return html.unescape(s)


# ---------------------------------------------------------------------------------- classification


def domain_of(addr: str) -> str:
    return addr.rsplit("@", 1)[-1].lower() if "@" in addr else ""


def from_ats(addr: str) -> bool:
    d = domain_of(addr)
    return any(d == x or d.endswith("." + x) for x in ATS_DOMAINS)


def looks_like_reply(m: RawMessage) -> bool:
    """Cheap header-only test: could this be about an application the person made?"""
    head = f"{m.from_name} {m.subject}"
    if NOT_REPLY_SENDERS.search(m.from_addr) or NOT_REPLIES.search(m.subject):
        return False
    if any(p.search(m.subject) for p in PATTERNS.values()):
        return True
    return from_ats(m.from_addr) and bool(JOBISH.search(head))


def classify(m: RawMessage) -> Classified | None:
    """What kind of reply this is, or None when it isn't about an application."""
    if NOT_REPLY_SENDERS.search(m.from_addr) or NOT_REPLIES.search(m.subject):
        return None
    text = re.sub(r"\s+", " ", f"{m.subject}. {m.body[:4000]}")    # phrases often wrap across lines
    hits = [k for k in KINDS if PATTERNS[k].search(text)]
    if not hits:
        if from_ats(m.from_addr) and JOBISH.search(text):
            return Classified("received", reasons=["sent by a hiring system"])
        return None
    if "rejected" in hits and "offer" in hits:
        hits.remove("offer")     # "unfortunately we can't offer you..." is a no
    kind = hits[0]
    # A thank-you that mentions interviews in passing ("if selected for an interview, we'll be in touch") is a
    # receipt. It counts as an interview request only when the subject says so or the body asks to book a time.
    if kind == "interview" and "received" in hits and not PATTERNS["interview"].search(m.subject):
        if not SCHEDULING.search(text):
            kind = "received"
    if kind == "assessment" and "received" in hits and not PATTERNS["assessment"].search(m.subject):
        kind = "received"
    return Classified(kind, screen=bool(kind == "interview" and SCREEN_HINT.search(text)), reasons=hits)


# ----------------------------------------------------------------------------------------- matching

_SUFFIXES = {"inc", "incorporated", "ltd", "limited", "llc", "llp", "corp", "corporation", "co", "company",
             "group", "the", "canada", "ltée", "ltee", "plc", "gmbh", "sa", "ag", "holdings", "technologies"}


def company_key(name: str) -> str:
    words = re.findall(r"[a-z0-9]+", (name or "").lower().replace("&", " and "))
    while words and words[-1] in _SUFFIXES:
        words.pop()
    while words and words[0] == "the":
        words.pop(0)
    return " ".join(words)


def _norm(text: str) -> str:
    return " " + " ".join(re.findall(r"[a-z0-9]+", (text or "").lower())) + " "


def match_score(m: RawMessage, company: str, title: str = "") -> int:
    """How strongly this email points at an application for `company` (0 = not at all)."""
    key = company_key(company)
    if len(key) < 3:
        return 0
    needle = f" {key} "
    squashed = key.replace(" ", "")
    head = _norm(f"{m.from_name} {m.subject}")
    sender_domain = domain_of(m.from_addr).split(".")
    score = 0
    if needle in head:
        score += 3
    if not from_ats(m.from_addr) and squashed and any(squashed == part for part in sender_domain):
        score += 3
    if needle in _norm(m.body[:4000]):
        score += 1
    if score and title:
        tkey = _norm(title).strip()
        if len(tkey) >= 6 and f" {tkey} " in _norm(f"{m.subject} {m.body[:4000]}"):
            score += 1
    return score


def suggested_status(kind: str, screen: bool, current: str) -> str | None:
    """The tracker status this reply suggests, or None when it wouldn't change anything."""
    target = {"received": "applied", "viewed": None, "assessment": "screen", "interview": "interview",
              "offer": "offer", "rejected": "rejected"}.get(kind)
    if kind == "interview" and screen:
        target = "screen"
    if not target or current == target or current in CLOSED:
        return None
    if target == "rejected":
        return target
    if current in ORDER and ORDER.index(target) <= ORDER.index(current):
        return None
    return target


def since_date(last_check: str | None, first_days: int = 30) -> date:
    if last_check:
        try:
            return (datetime.fromisoformat(last_check) - timedelta(days=2)).date()
        except ValueError:
            pass
    return date.today() - timedelta(days=first_days)


def snippet(m: RawMessage, n: int = 280) -> str:
    text = re.sub(r"\s+", " ", m.body or "").strip()
    return text[:n] + ("…" if len(text) > n else "")
