from __future__ import annotations

import re
from pathlib import Path
from typing import List

from pypdf import PdfReader

from datetime import date

from groundwork.models import Application, CheckResult, EvidenceFile
from groundwork import verify


def pdf_text(path: Path) -> str:
    """Extract text from all pages of a PDF, joined with newlines."""
    reader = PdfReader(path)
    pages_text = [page.extract_text() or "" for page in reader.pages]
    return "\n".join(pages_text)


def pdf_pages(path: Path) -> int:
    """Return the number of pages in a PDF."""
    return len(PdfReader(path).pages)


def presend_checks(app: Application, ev: EvidenceFile, out_dir: Path) -> List[CheckResult]:
    """Run pre‑send checks on the generated resume and letter PDFs."""
    results: List[CheckResult] = []

    # Load texts
    resume_pdf_path = out_dir / app.files["resume_pdf"]
    resume_text_raw = pdf_text(resume_pdf_path)
    resume_text = re.sub(r"\s+", " ", resume_text_raw).strip()

    letter_name = app.files.get("letter_pdf", "")
    letter_pdf_path = out_dir / letter_name if letter_name else None
    letter_text_raw = pdf_text(letter_pdf_path) if letter_pdf_path and letter_pdf_path.is_file() else ""
    roles = app.resume.roles if app.resume else []
    letter_text = re.sub(r"\s+", " ", letter_text_raw).strip()

    # 1. Contact details readable
    missing = []
    email = ev.contact.email.lower()
    phone_digits = re.sub(r"\D", "", ev.contact.phone)
    name = ev.contact.name.lower()

    if email and email not in resume_text.lower():
        missing.append("email")
    if phone_digits and phone_digits not in re.sub(r"\D", "", resume_text_raw):
        missing.append("phone")
    if name and name not in resume_text.lower():
        missing.append("name")
    detail = "Missing: " + ", ".join(missing) if missing else ""
    results.append(CheckResult(name="Contact details readable", ok=not missing, detail=detail))

    # 2. Every date readable
    def norm_date(s: str) -> str:
        return re.sub(r"\s*[–—-]\s*", "-", s).lower()

    resume_dates_text = norm_date(resume_text)
    missing_dates = []
    for role in roles:
        date_str = norm_date(role.dates)
        if date_str not in resume_dates_text:
            missing_dates.append(role.dates)
    detail = "Missing dates: " + ", ".join(missing_dates) if missing_dates else ""
    results.append(
        CheckResult(name="Every date readable", ok=not missing_dates, detail=detail)
    )

    # 3. No font or ligature glitches
    has_ligatures = any(ch in resume_text_raw + letter_text_raw for ch in verify.LIGATURES)
    has_missing_char = "�" in resume_text_raw + letter_text_raw
    ok = not (has_ligatures or has_missing_char)
    detail = ""
    if has_ligatures:
        detail += "Ligature glitch" + ("; " if has_missing_char else "")
    if has_missing_char:
        detail += "Missing character"
    detail = detail.strip("; ")
    results.append(
        CheckResult(name="No font or ligature glitches", ok=ok, detail=detail)
    )

    # 4. Page count
    pages = pdf_pages(resume_pdf_path)
    max_pages = ev.preferences.max_pages
    ok = pages <= max_pages
    detail = f"{pages} page{'s' if pages != 1 else ''}"
    results.append(
        CheckResult(name="Page count", ok=ok, detail=detail)
    )

    # 5. No banned phrases
    banned = verify.find_banned(resume_text + " " + letter_text, ev.voice.banned_words)
    ok = not banned
    detail = ", ".join(banned) if banned else ""
    results.append(
        CheckResult(name="No banned phrases", ok=ok, detail=detail)
    )

    # 6. Must-haves covered
    v = app.verdict
    ok = bool(v) and ((v.basic_total == 0) or (v.basic_met == v.basic_total))
    detail = f"{v.basic_met} of {v.basic_total} must-haves have proof on the page" if v else "No fit check yet"
    ok = ok if v else True
    results.append(
        CheckResult(name="Must-haves covered", ok=ok, detail=detail)
    )

    # 7. Cover letter under 250 words
    if not app.letter:
        ok = True
        detail = "No letter"
    else:
        words = verify.count_words(app.letter)
        ok = words <= 250
        detail = f"{words} words"
    results.append(
        CheckResult(name="Cover letter under 250 words", ok=ok, detail=detail)
    )

    # 8. No invented numbers
    all_nums = verify.numbers_in(resume_text + " " + letter_text)
    ev_nums = verify.numbers_in(ev.corpus())
    contact = " ".join([ev.contact.phone, ev.contact.email, ev.contact.linkedin, ev.contact.location])
    contact_nums = verify.numbers_in(contact) | set(re.findall(r"\d+", contact))
    role_date_nums = set()
    for role in roles:
        role_date_nums.update(re.findall(r"\d+", role.dates))
    today = date.today()
    role_date_nums |= {str(today.day), str(today.year)}
    posting_nums = verify.numbers_in(app.posting_text or "")   # numbers about the job are not claims about you
    from groundwork.analysis import _career_facts   # lazy: analysis imports render, which imports this module's peers
    fact_nums = verify.numbers_in(_career_facts(ev))   # "12 years in total" is worked out from the role dates
    excluded = ev_nums | contact_nums | role_date_nums | posting_nums | fact_nums
    extras = all_nums - excluded
    ok = not extras
    detail = ", ".join(sorted(extras)) if extras else ""
    results.append(
        CheckResult(name="No invented numbers", ok=ok, detail=detail)
    )

    # 9. No setbacks or gaps on the page
    found = verify.find_setbacks(resume_text + " " + letter_text)
    results.append(CheckResult(name="No setbacks or gaps mentioned", ok=not found, detail=", ".join(found)))

    return results
