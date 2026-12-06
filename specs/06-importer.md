# Spec: src/groundwork/importer.py — build a draft evidence file from what the user already has

```python
def extract_text(filename: str, data: bytes) -> str
```
By extension (lowercase): .md .txt .markdown -> utf-8 decode (errors="replace"); .docx -> python-docx:
paragraph texts plus table cell texts (row cells joined with " | "), one per line; .pdf -> pypdf
PdfReader page.extract_text() joined with blank lines; anything else -> utf-8 decode. Never raises
on bad content: return "" and log a warning instead.

```python
def from_json(data: str) -> EvidenceFile | None
```
If the JSON has "schema_version" -> EvidenceFile.model_validate. If it has "basics" (JSON Resume) ->
convert: basics.name/email/phone/url(location.city) -> contact; basics.label -> headline;
basics.summary -> summary; work[] -> roles (employer=name, title=position, start=startDate[:7],
end=endDate[:7], bullets from highlights); education[] -> credentials (name = studyType + " " + area,
institution, year=endDate[:4]); awards[] -> awards; skills[].name -> skills. Everything gets status
"needs-check" and generated ids (see ids below). Otherwise / invalid -> None.

Model draft schemas (module-level Pydantic models used as `schema=` for LLM.chat_json):
- `RoleDraft`: employer, title, location, start, end (all str = "").
- `CredDraft`: name, institution="", year="", state: Literal["completed","in-progress","coursework"]="completed", wording="".
- `AwardDraft`: title, issuer="", year="".
- `SkeletonDraft`: contact: Contact; headline: str=""; summary: str=""; roles: list[RoleDraft];
  credentials: list[CredDraft]; awards: list[AwardDraft]; skills: list[str]; never_claim: list[str].
- `BulletDraft`: text: str; tags: list[str]; story: str = "".
- `BulletsDraft`: bullets: list[BulletDraft].

```python
def import_evidence(text: str, llm: LLM, existing: EvidenceFile | None = None,
                    progress: Callable[[str], None] | None = None, today: date | None = None) -> EvidenceFile
```
1. If text is longer than 60000 characters, keep the first 60000.
2. progress("Reading your roles and dates") then
   `skel = llm.chat_json("import_skeleton", {"source": text}, SkeletonDraft)`.
3. For each role draft i (progress(f"Finding results for {title} at {employer} ({i+1} of {n})")):
   `llm.chat_json("import_bullets", {"source": text, "role": f"{title} at {employer} ({start} to {end or 'present'})"}, BulletsDraft)`.
   If that call raises LLMError, log it, add a flag to the role summary and continue with no bullets.
4. Build the EvidenceFile with ids:
   - role id: "role-" + slugify(f"{employer} {title}", 32), made unique with "-2", "-3"...
   - bullet id: f"{role_id[5:]}-b{n:02d}" prefixed "b-" -> e.g. "b-northwind-team-manager-b01"
   - credential "cred-<slug>", award "award-<slug>", skill "skill-<slug>" (unique).
   - every item status "needs-check"; bullet.source = "imported"; bullet.metrics = sorted
     `verify.numbers_in(text)` (normalized strings).
   - anti-invention flag: for each number in a bullet whose normalized form is not in
     `verify.numbers_in(text_of_whole_source)`, add flag "Number <n> not found in your source - check it".
   - Duplicate bullets inside one role (same lowercase text) are dropped.
   - role.collapse = True when the role's end year (or start year if end missing) is more than 15
     years before today's year.
   - skills and never_claim: strip, drop empties and case-insensitive duplicates. A skill that
     matches a never_claim term is dropped.
   - If the source names a never-claim item that is also in skills, never_claim wins.
5. Merge with `existing` when it has any roles: keep everything in existing; add imported roles whose
   (employer, title) lowercase pair is new; for matching roles, append imported bullets whose
   lowercase text is not already present (re-id them to continue the role's numbering). Contact
   fields, headline and summary are only filled where existing ones are empty. Credentials, awards,
   skills, never_claim are unioned by lowercase name/title.
6. progress("Done") and return the result.

Imports: `from groundwork.llm import LLM, LLMError`, models, `from groundwork.verify import numbers_in`.
