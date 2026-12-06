# Spec: src/groundwork/render.py — ATS-safe resume and letter files (DOCX + PDF)

Fonts: `FONT_DIR = Path(__file__).resolve().parents[2] / "assets" / "fonts"` containing
LiberationSans-Regular.ttf, LiberationSans-Bold.ttf, LiberationSans-Italic.ttf,
LiberationSans-BoldItalic.ttf. PDF uses fpdf2 (`from fpdf import FPDF`) with these TTFs added as
family "Body" (styles "", "B", "I", "BI") so fonts are embedded. Never use core fonts.
DOCX uses python-docx with font "Arial".

```python
def build_resume_doc(plan: TailorPlan, ev: EvidenceFile) -> ResumeDoc
```
- name = ev.contact.name; contact_line = " | ".join of non-empty [location, phone, email, linkedin].
- headline = plan.headline or ev.headline; summary = plan.summary; skills = plan.skills.
- roles: for each RolePlan in plan order, the Role from ev.find: ResumeRole(title, employer,
  location, dates=format_range(start, end), bullets=[choice.text for choice in rp.bullets]).
- earlier: confirmed roles with collapse=True (most recent first), joined as
  "Earlier roles: Title, Employer (YYYY–YYYY); ..." using years only and an en dash; "" if none.
- education: confirmed credentials -> `wording or ", ".join(x for x in [name, institution, year] if x)`.
- awards: confirmed awards -> ", ".join(x for x in [title, issuer, year] if x).

```python
def safe_filename(text: str) -> str   # letters, digits, spaces, ". _ -" only; collapse spaces; max 80
def write_resume_pdf(doc: ResumeDoc, path: Path, page: str = "Letter") -> int   # returns page count
def write_resume_docx(doc: ResumeDoc, path: Path) -> None
def write_letter_pdf(name: str, contact_line: str, date_line: str, recipient: str, body: str, path: Path) -> int
def write_letter_docx(name: str, contact_line: str, date_line: str, recipient: str, body: str, path: Path) -> None
def render_all(app: Application, ev: EvidenceFile, out_dir: Path) -> dict[str, str]
```
Resume layout (single column, all text black, nothing in headers/footers, no tables, no icons):
- Margins 0.7 in (PDF: 17.78 mm all sides; auto page break with 15 mm bottom margin).
- Name: bold 20 pt. Next line: contact_line 10 pt. Then headline bold 12 pt (if any).
- Section headings: bold 11 pt uppercase ("SUMMARY", "SKILLS", "EXPERIENCE", "EDUCATION",
  "AWARDS"), 8 pt space above, then a thin grey (160,160,160) 0.3 mm rule under the heading.
- Summary: 10.5 pt paragraph. Skills: one 10.5 pt paragraph, skills joined with " • ".
- Each role: line 1 bold 10.5 pt "Title" + ", Employer" (regular) and the dates right-aligned on the
  same line; line 2 italic 10 pt location (skip when empty); then bullets: "•" in a 4 mm hanging
  indent, 10.5 pt, line height 5 mm, wrapping with `multi_cell`. 3 pt space after each role.
  `earlier` as a 10 pt italic paragraph after the roles.
- Education and Awards: one 10.5 pt line each.
- PDF metadata: title "<name> - Resume", author name. Return `pdf.pages_count`.
DOCX: same order and sizes; styles: Normal Arial 10.5; bullets with style "List Bullet"; dates on the
role line after a tab with a right tab stop at the right margin; margins 0.7 in; no header/footer use.
Letter layout: name bold 16 pt, contact line 10 pt, blank line, date_line, blank line, recipient
("Hiring Team, <company>" or "Hiring Team"), blank line, "Dear Hiring Team,", body paragraphs
(10.5-11 pt, 6 pt after), "Thank you for your time,", blank line, name.

`render_all`: doc = app.resume or build_resume_doc(app.plan, ev); stem = safe_filename(f"{name} - {company or 'Application'}");
writes "<stem> - Resume.pdf", "<stem> - Resume.docx", and when app.letter is not empty
"<stem> - Cover Letter.pdf" and ".docx" into out_dir. date_line = today as "December 3, 2026" style
(`f"{d:%B} {d.day}, {d.year}"`). Returns {"resume_pdf": filename, "resume_docx": ..., "letter_pdf": ...,
"letter_docx": ...} (filenames only, not paths).
