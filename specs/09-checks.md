# Spec: src/groundwork/checks.py — pre-send checks, run on the real PDF the way a parser reads it

```python
def pdf_text(path: Path) -> str          # pypdf: join page.extract_text() with "\n"
def pdf_pages(path: Path) -> int
def presend_checks(app: Application, ev: EvidenceFile, out_dir: Path) -> list[CheckResult]
```
Run on out_dir / app.files["resume_pdf"] (and the letter PDF when present). Each check returns a
CheckResult(name, ok, detail). Normalize extracted text for comparison: collapse all whitespace to
single spaces. Checks, in this order and with these exact names:
1. "Contact details readable": the email and the phone digits (digits only, compared against the
   digits-only text) and the person's name are all found. detail lists any that are missing.
2. "Every date readable": every role's dates string from app.resume.roles is found (compare after
   replacing en dashes and hyphens with "-" on both sides). detail lists missing ones.
3. "No font or ligature glitches": no character from verify.LIGATURES and no "�" in resume or letter text.
4. "Page count": pages <= ev.preferences.max_pages (detail "1 page" / "2 pages").
5. "No banned phrases": verify.find_banned on resume text + letter text (plus ev.voice.banned_words) is empty.
6. "Must-haves covered": app.verdict basic_met / basic_total; ok when all are covered or
   basic_total == 0; detail "6 of 7 must-haves have proof on the page".
7. "Cover letter under 250 words": verify.count_words(app.letter) <= 250 (ok when no letter, detail "No letter").
8. "No invented numbers": verify.numbers_in(resume text + letter text) minus numbers in
   ev.corpus() minus numbers in contact fields and role dates is empty; detail lists extras.
   (Ignore numbers that are part of the phone number, email, linkedin or dates.)
