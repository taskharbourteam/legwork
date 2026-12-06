import re
from datetime import date
from pathlib import Path
from typing import List

from fpdf import FPDF
from docx import Document
from docx.enum.text import WD_TAB_ALIGNMENT
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Pt, Inches

from groundwork.models import (
    EvidenceFile,
    TailorPlan,
    ResumeDoc,
    ResumeRole,
    Application,
    Role,
)
from groundwork.models import format_range

# Fonts
FONT_DIR = Path(__file__).resolve().parents[2] / "assets" / "fonts"
FONT_REGULAR = FONT_DIR / "LiberationSans-Regular.ttf"
FONT_BOLD = FONT_DIR / "LiberationSans-Bold.ttf"
FONT_ITALIC = FONT_DIR / "LiberationSans-Italic.ttf"
FONT_BOLDITALIC = FONT_DIR / "LiberationSans-BoldItalic.ttf"

# ---------------------------------------------------------------------------

_SWAPS = [(r"\butiliz(?:e|ed|es|ing)\b", {"utilize": "use", "utilized": "used", "utilizes": "uses", "utilizing": "using"}),
          (r"\butilis(?:e|ed|es|ing)\b", {"utilise": "use", "utilised": "used", "utilises": "uses", "utilising": "using"})]


_TRAILING_DROP = re.compile(r",?\s*(?:before |then |later )?(?:dropp(?:ed|ing)|fell|falling|declin(?:ed|ing)|slipp(?:ed|ing))"
                            r" to [^,.;]*", re.I)


def _plain_words(text: str) -> str:
    """Swap a few stiff words for plain ones when the swap can't change the meaning, and drop a trailing
    "...before dropping to 85%" clause: the result stays, the setback goes (it belongs in conversation)."""
    text = _TRAILING_DROP.sub("", text)
    for pattern, table in _SWAPS:
        def sub(m):
            w = m.group(0)
            new = table[w.lower()]
            return new.capitalize() if w[0].isupper() else new
        text = re.sub(pattern, sub, text, flags=re.I)
    return text


def _education_heading(lines: List[str]) -> str:
    """Licences and certifications next to degrees (nursing, trades) need a heading that covers both."""
    if any(re.search(r"licen[cs]e|certif|life support", l, re.I) for l in lines):
        return "EDUCATION & CREDENTIALS"
    return "EDUCATION"


def build_resume_doc(plan: TailorPlan, ev: EvidenceFile) -> ResumeDoc:
    contact_line = " | ".join(
        part for part in [ev.contact.location, ev.contact.phone, ev.contact.email, ev.contact.linkedin]
        if part
    )
    headline = plan.headline or ev.headline
    summary = _plain_words(plan.summary)
    skills = plan.skills

    roles: List[ResumeRole] = []
    for rp in plan.roles:
        role_obj = ev.find(rp.role_id)
        if not isinstance(role_obj, Role):
            continue
        dates = format_range(role_obj.start, role_obj.end)
        bullets = [_plain_words(choice.text) for choice in rp.bullets]
        roles.append(
            ResumeRole(
                title=role_obj.title,
                employer=role_obj.employer,
                location=role_obj.location,
                dates=dates,
                bullets=bullets,
                sort_end=role_obj.end or "9999",
                sort_start=role_obj.start or "",
            )
        )

    # Reverse-chronological, current jobs first, volunteer work after paid work.
    roles.sort(key=lambda r: ("volunteer" not in f"{r.title} {r.employer}".lower(), r.sort_end, r.sort_start), reverse=True)

    earlier_roles = [
        r for r in ev.confirmed_roles() if getattr(r, "collapse", False)
    ]
    earlier_roles.sort(key=lambda r: r.start, reverse=True)
    earlier_parts = []
    for r in earlier_roles:
        start_year = r.start.split("-")[0]
        end_year = r.end.split("-")[0] if r.end else ""
        if end_year:
            earlier_parts.append(f"{r.title}, {r.employer} ({start_year}–{end_year})")
        else:
            earlier_parts.append(f"{r.title}, {r.employer} ({start_year}–Present)")
    earlier = (
        "Earlier roles: " + "; ".join(earlier_parts) if earlier_parts else ""
    )

    education = []
    for cred in [c for c in ev.credentials if c.status == "confirmed"]:
        if cred.wording or cred.state != "completed":
            line = cred.wording or cred.name
            # Whatever the wording says, an unfinished credential never reads as finished.
            if cred.state == "in-progress" and not re.search(r"in progress|expected|pursuing|candidate", line, re.I):
                line += " (in progress)"
            if cred.state == "coursework" and "coursework" not in line.lower():
                line = "Coursework toward " + line
            if cred.institution and cred.institution.lower() not in line.lower():
                line += f", {cred.institution}"
            # Dates only for finished credentials: a span on unfinished coursework invites the wrong question.
            if cred.year and cred.state == "completed" and cred.year not in line:
                line += f", {cred.year}"
            education.append(line)
        else:
            parts = [cred.name, cred.institution, cred.year]
            education.append(", ".join([p for p in parts if p]))

    awards = []
    for aw in [a for a in ev.awards if a.status == "confirmed"]:
        year = aw.year if aw.year and aw.year not in (aw.title or "") else ""
        parts = [aw.title, aw.issuer, year]
        awards.append(", ".join([p for p in parts if p]))

    return ResumeDoc(
        name=ev.contact.name,
        contact_line=contact_line,
        headline=headline,
        summary=summary,
        skills=skills,
        roles=roles,
        earlier=earlier,
        education=education,
        awards=awards,
    )

# ---------------------------------------------------------------------------

def safe_filename(text: str) -> str:
    cleaned = "".join(ch if (ch.isalnum() or ch in " ._-") else " " for ch in text)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned[:80]

# ---------------------------------------------------------------------------

def _setup_pdf(pdf: FPDF, page: str) -> None:
    pdf.set_margins(17.78, 17.78, 17.78)
    pdf.set_auto_page_break(True, 15)
    pdf.add_page()
    pdf.set_text_color(0, 0, 0)
    pdf.c_margin = 0  # no inner cell padding: keeps "Title, Employer" tight and aligns to the margins
    pdf.add_font("Body", "", str(FONT_REGULAR))
    pdf.add_font("Body", "B", str(FONT_BOLD))
    pdf.add_font("Body", "I", str(FONT_ITALIC))
    pdf.add_font("Body", "BI", str(FONT_BOLDITALIC))

def _heading(pdf: FPDF, title: str) -> None:
    pdf.ln(3.5)
    pdf.set_font("Body", "B", 11)
    pdf.cell(0, 6, title.upper(), align="L", new_x="LMARGIN", new_y="NEXT")
    pdf.set_line_width(0.3)
    pdf.set_draw_color(160, 160, 160)
    pdf.line(pdf.l_margin, pdf.get_y(), pdf.w - pdf.r_margin, pdf.get_y())
    pdf.ln(1.5)

def write_resume_pdf(doc: ResumeDoc, path: Path, page: str = "Letter") -> int:
    pdf = FPDF(unit="mm", format=page)
    _setup_pdf(pdf, page)

    pdf.set_font("Body", "B", 20)
    pdf.cell(0, 10, doc.name, align="L", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Body", "", 10)
    pdf.cell(0, 5, doc.contact_line, align="L", new_x="LMARGIN", new_y="NEXT")

    if doc.headline:
        pdf.set_font("Body", "B", 12)
        pdf.cell(0, 5, doc.headline, align="L", new_x="LMARGIN", new_y="NEXT")

    if doc.summary:
        _heading(pdf, "SUMMARY")
        pdf.set_font("Body", "", 10.5)
        pdf.multi_cell(0, 5, doc.summary, align="L", new_x="LMARGIN", new_y="NEXT")

    if doc.skills:
        _heading(pdf, "SKILLS")
        pdf.set_font("Body", "", 10.5)
        pdf.multi_cell(0, 5, " • ".join(doc.skills), align="L", new_x="LMARGIN", new_y="NEXT")

    if doc.roles:
        _heading(pdf, "EXPERIENCE")
        for role in doc.roles:

            pdf.set_font("Body", "", 10.5)
            date_w = pdf.get_string_width(role.dates) + 1
            employer = ", " + role.employer if role.employer else ""
            emp_w = pdf.get_string_width(employer)
            pdf.set_font("Body", "B", 10.5)
            title_w = pdf.get_string_width(role.title)
            if title_w + emp_w + date_w + 3 <= pdf.epw:
                pdf.cell(title_w, 5.5, role.title, align="L")
                pdf.set_font("Body", "", 10.5)
                pdf.cell(max(pdf.epw - date_w - title_w, 1), 5.5, employer, align="L")
                pdf.cell(date_w, 5.5, role.dates, align="R", new_x="LMARGIN", new_y="NEXT")
            else:
                # Long title or employer list: dates stay top right, the rest wraps beside them.
                y = pdf.get_y()
                pdf.set_font("Body", "", 10.5)
                pdf.set_xy(pdf.l_margin + pdf.epw - date_w, y)
                pdf.cell(date_w, 5.5, role.dates, align="R")
                pdf.set_xy(pdf.l_margin, y)
                pdf.multi_cell(pdf.epw - date_w - 4, 5.5, f"**{role.title}**{employer}", markdown=True,
                               align="L", new_x="LMARGIN", new_y="NEXT")
            if role.location:
                pdf.set_font("Body", "I", 10)
                pdf.cell(0, 4, role.location, align="L", new_x="LMARGIN", new_y="NEXT")
            pdf.set_font("Body", "", 10.5)
            for b in role.bullets:
                pdf.set_x(pdf.l_margin)
                pdf.cell(4, 5, "•")
                pdf.multi_cell(pdf.epw - 4, 5, b, align="L", new_x="LMARGIN", new_y="NEXT")
            pdf.ln(1.05)

    if doc.earlier:
        pdf.set_font("Body", "I", 10)
        pdf.multi_cell(0, 5, doc.earlier, align="L", new_x="LMARGIN", new_y="NEXT")

    if doc.education:
        _heading(pdf, _education_heading(doc.education))
        pdf.set_font("Body", "", 10.5)
        for e in doc.education:
            pdf.multi_cell(0, 5, e, align="L", new_x="LMARGIN", new_y="NEXT")

    if doc.awards:
        _heading(pdf, "AWARDS")
        pdf.set_font("Body", "", 10.5)
        for a in doc.awards:
            pdf.multi_cell(0, 5, a, align="L", new_x="LMARGIN", new_y="NEXT")

    pdf.set_title(f"{doc.name} - Resume")
    pdf.set_author(doc.name)

    pdf.output(str(path))
    return pdf.pages_count

# ---------------------------------------------------------------------------

def _heading_docx(docx: Document, text: str) -> None:
    p = docx.add_paragraph()
    run = p.add_run(text.upper())
    run.bold = True
    run.font.size = Pt(11)
    p.paragraph_format.space_before = Pt(8)
    p.paragraph_format.space_after = Pt(2)
    # bottom border
    tbl = OxmlElement('w:pBdr')
    bottom = OxmlElement('w:bottom')
    bottom.set(qn('w:val'), 'single')
    bottom.set(qn('w:sz'), '4')
    bottom.set(qn('w:space'), '0')
    bottom.set(qn('w:color'), 'A0A0A0')
    tbl.append(bottom)
    p._p.append(tbl)

def write_resume_docx(doc: ResumeDoc, path: Path) -> None:
    docx = Document()
    section = docx.sections[0]
    section.top_margin = section.bottom_margin = section.left_margin = section.right_margin = Inches(0.7)

    style = docx.styles["Normal"]
    style.font.name = "Arial"
    style.font.size = Pt(10.5)
    style.element.rPr.rFonts.set(qn("w:eastAsia"), "Arial")

    # Name
    p = docx.add_paragraph()
    run = p.add_run(doc.name)
    run.bold = True
    run.font.size = Pt(20)

    # Contact
    p = docx.add_paragraph(doc.contact_line)

    if doc.headline:
        p = docx.add_paragraph(doc.headline)
        p.runs[0].bold = True
        p.runs[0].font.size = Pt(12)

    if doc.summary:
        _heading_docx(docx, "SUMMARY")
        p = docx.add_paragraph(doc.summary)

    if doc.skills:
        _heading_docx(docx, "SKILLS")
        p = docx.add_paragraph(" • ".join(doc.skills))

    if doc.roles:
        _heading_docx(docx, "EXPERIENCE")
        for role in doc.roles:
            p = docx.add_paragraph()
            run = p.add_run(role.title)
            run.bold = True
            run.font.size = Pt(10.5)
            run = p.add_run(", " + role.employer)
            run.font.size = Pt(10.5)
            # TAB and dates
            p.paragraph_format.tab_stops.add_tab_stop(section.page_width - section.left_margin - section.right_margin,
                                                      WD_TAB_ALIGNMENT.RIGHT)
            p.add_run("\t")
            run = p.add_run(role.dates)
            run.font.size = Pt(10.5)
            if role.location:
                p = docx.add_paragraph(role.location)
                p.style = "Normal"
                p.runs[0].italic = True
                p.runs[0].font.size = Pt(10)
            for b in role.bullets:
                docx.add_paragraph(b, style="List Bullet")

    if doc.earlier:
        p = docx.add_paragraph(doc.earlier)

    if doc.education:
        _heading_docx(docx, _education_heading(doc.education))
        for e in doc.education:
            docx.add_paragraph(e)

    if doc.awards:
        _heading_docx(docx, "AWARDS")
        for a in doc.awards:
            docx.add_paragraph(a)

    docx.save(str(path))

# ---------------------------------------------------------------------------

def write_letter_pdf(
    name: str,
    contact_line: str,
    date_line: str,
    recipient: str,
    body: str,
    path: Path,
) -> int:
    pdf = FPDF(unit="mm", format="Letter")
    _setup_pdf(pdf, "Letter")

    pdf.set_font("Body", "B", 16)
    pdf.cell(0, 10, name, align="L", new_x="LMARGIN", new_y="NEXT")

    pdf.set_font("Body", "", 10)
    pdf.cell(0, 5, contact_line, align="L", new_x="LMARGIN", new_y="NEXT")

    pdf.ln(5)

    pdf.set_font("Body", "", 10.5)
    pdf.cell(0, 5, date_line, align="L", new_x="LMARGIN", new_y="NEXT")

    pdf.ln(5)

    pdf.set_font("Body", "", 10.5)
    pdf.cell(0, 5, recipient, align="L", new_x="LMARGIN", new_y="NEXT")

    pdf.ln(5)

    pdf.set_font("Body", "", 10.5)
    pdf.cell(0, 5, "Dear Hiring Team,", align="L", new_x="LMARGIN", new_y="NEXT")

    pdf.ln(5)

    pdf.set_font("Body", "", 10.5)
    for para in [p.strip() for p in body.split("\n\n") if p.strip()]:
        pdf.multi_cell(0, 5.4, para, align="L", new_x="LMARGIN", new_y="NEXT")
        pdf.ln(3.2)

    pdf.cell(0, 5, "Thank you for your time,", align="L", new_x="LMARGIN", new_y="NEXT")

    pdf.ln(5)

    pdf.cell(0, 5, name, align="L", new_x="LMARGIN", new_y="NEXT")

    pdf.output(str(path))
    return pdf.pages_count

# ---------------------------------------------------------------------------

def write_letter_docx(
    name: str,
    contact_line: str,
    date_line: str,
    recipient: str,
    body: str,
    path: Path,
) -> None:
    docx = Document()
    section = docx.sections[0]
    section.top_margin = section.bottom_margin = section.left_margin = section.right_margin = Inches(0.7)

    style = docx.styles["Normal"]
    style.font.name = "Arial"
    style.font.size = Pt(10.5)
    style.element.rPr.rFonts.set(qn("w:eastAsia"), "Arial")

    p = docx.add_paragraph()
    run = p.add_run(name)
    run.bold = True
    run.font.size = Pt(16)

    p = docx.add_paragraph(contact_line)

    docx.add_paragraph()

    p = docx.add_paragraph(date_line)

    docx.add_paragraph()

    p = docx.add_paragraph(recipient)
    p.runs[0].bold = False

    docx.add_paragraph()

    p = docx.add_paragraph("Dear Hiring Team,")
    p.runs[0].bold = False

    docx.add_paragraph()

    for para in [p.strip() for p in body.split("\n\n") if p.strip()]:
        p = docx.add_paragraph(para)
        p.paragraph_format.space_after = Pt(6)

    p = docx.add_paragraph("Thank you for your time,")

    docx.add_paragraph()

    p = docx.add_paragraph(name)
    p.runs[0].bold = False

    docx.save(str(path))

# ---------------------------------------------------------------------------

def render_all(app: Application, ev: EvidenceFile, out_dir: Path) -> dict[str, str]:
    out_dir.mkdir(parents=True, exist_ok=True)
    doc = app.resume or build_resume_doc(app.plan, ev)
    name = ev.contact.name
    company = app.posting.company if app.posting and app.posting.company else "Application"
    stem = safe_filename(f"{name} - {company}")

    resume_pdf_path = out_dir / f"{stem} - Resume.pdf"
    resume_docx_path = out_dir / f"{stem} - Resume.docx"
    write_resume_pdf(doc, resume_pdf_path)
    write_resume_docx(doc, resume_docx_path)

    result: dict[str, str] = {
        "resume_pdf": resume_pdf_path.name,
        "resume_docx": resume_docx_path.name,
    }

    if app.letter and app.letter.strip():
        d = date.today()
        date_line = f"{d:%B} {d.day}, {d.year}"
        recipient = f"Hiring Team, {app.posting.company}" if app.posting and app.posting.company else "Hiring Team"
        letter_pdf_path = out_dir / f"{stem} - Cover Letter.pdf"
        letter_docx_path = out_dir / f"{stem} - Cover Letter.docx"
        write_letter_pdf(
            ev.contact.name,
            doc.contact_line,
            date_line,
            recipient,
            app.letter,
            letter_pdf_path,
        )
        write_letter_docx(
            ev.contact.name,
            doc.contact_line,
            date_line,
            recipient,
            app.letter,
            letter_docx_path,
        )
        result["letter_pdf"] = letter_pdf_path.name
        result["letter_docx"] = letter_docx_path.name

    return result
