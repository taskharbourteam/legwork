# Spec: src/groundwork/analysis.py — posting parse, evidence matching, tailoring and the letter

All model calls go through the `llm: LLM` parameter (from groundwork.llm). Prompt names refer to
files in prompts/. Imports from groundwork.models, groundwork.verify, groundwork.verdict.

## Draft schemas (module level, used as schema= in chat_json)
- `RequirementDraft`: text: str; kind: Literal["basic","preferred"] = "basic"; category: same Literal
  as models.Requirement.category = "other"; years: int | None = None.
- `PostingDraft`: title="", company="", location="", remote="", pay_range="", level="",
  ai_screening_disclosed: bool=False, requirements: list[RequirementDraft], key_terms: list[str], summary="".
- `MatchItem`: requirement_id: str; evidence_ids: list[str]; note: str = "".
- `MatchDraft`: matches: list[MatchItem].
- `LetterDraft`: paragraphs: list[str].

## Functions
```python
AI_SCREEN_RE = re.compile(r"\b(AI|artificial intelligence|automated)\b[^.]{0,80}\b(screen|assess|evaluat|select|review)", re.I)

def parse_posting(text: str, llm: LLM) -> Posting
```
`llm.chat_json("parse_posting", {"posting": text[:30000]}, PostingDraft)`, then build a Posting with
requirement ids "r1", "r2", ... (in order, skipping requirements with empty text and exact duplicates),
key_terms deduplicated (max 12), and `ai_screening_disclosed = draft.ai_screening_disclosed or
bool(AI_SCREEN_RE.search(text))`.

```python
def evidence_catalog(ev: EvidenceFile) -> list[tuple[str, str]]
```
(id, line) pairs for confirmed items only, in this order: for each of ev.confirmed_roles():
(role.id, f"{role.title} at {role.employer} ({format_range(role.start, role.end)})") then each
confirmed bullet in it (bullet.id, bullet.text); then confirmed credentials (id, wording or name),
confirmed skills (id, "Skill: " + name), confirmed awards (id, "Award: " + title).

```python
def match_requirements(posting: Posting, ev: EvidenceFile, llm: LLM) -> list[RequirementMatch]
```
If the posting has no requirements return []. Variables: title, company, requirements (one line
per requirement "r1 | basic | text"), evidence (one line per catalog entry "id | line"). Call
`llm.chat_json("match", ..., MatchDraft)`. Return one RequirementMatch per posting requirement (in
posting order) using the draft's item for that id (or empty), keeping at most 4 evidence ids that
are in the catalog. `met` is left False here (verdict.grade decides it).

```python
def analyze(posting_text: str, ev: EvidenceFile, llm: LLM, progress: Callable[[str], None] | None = None) -> tuple[Posting, list[RequirementMatch], Verdict]
```
progress("Reading the posting") -> parse_posting; progress("Checking your evidence against each
requirement") -> match_requirements; progress("Grading the fit") -> verdict.grade. Returns
(posting, cleaned_matches, verdict).

```python
def tailor(posting: Posting, verdict: Verdict, matches: list[RequirementMatch], ev: EvidenceFile, llm: LLM) -> tuple[TailorPlan, list[str]]
```
1. Roles to use: ev.confirmed_roles() that are not `collapse` and whose end year (or start year) is
   >= ev.preferences.earliest_year when that is set. Call them `roles`.
2. evidence text: for each role a header line `ROLE {role.id}: {title} at {employer}, {dates}` then
   lines `  {bullet.id} | {bullet.text}` for its confirmed bullets.
3. requirements text: one line per requirement "- (must) text" or "- (nice) text".
4. voice: if ev.voice.samples: "HOW THE PERSON WRITES:\n" + first 2 samples (each cut to 600 chars).
   else "".
5. max_first = 6 and max_other = 4 when ev.preferences.max_pages >= 2, else 4 and 3.
6. `draft = llm.chat_json("tailor", {title, company, requirements, key_terms (comma joined), evidence,
   skills (comma-joined confirmed skill names), voice, banned (comma-joined verify.BANNED_PHRASES),
   max_first, max_other}, TailorPlan, temperature=0.3)`.
7. Fill in roles the model skipped: every role in `roles` must appear in plan.roles in the same order
   as `roles`; a missing or empty role gets its first 3 confirmed bullets (original text). Roles
   not in `roles` are removed. Cap bullets at max_first for the first role, max_other for the rest.
8. `return verify.verify_plan(plan, ev)`.

```python
def write_letter(posting: Posting, plan: TailorPlan, ev: EvidenceFile, llm: LLM, why_note: str = "") -> tuple[str, list[str]]
```
1. evidence: the lead bullet first (if any), then the first bullet of each plan role, then other
   plan bullets, up to 8 lines, each "- text" using the ORIGINAL confirmed bullet text, followed by
   the role it came from in brackets: "- text [title at employer]".
2. voice: first 2 ev.voice.samples (600 chars each) or "".
3. Call `llm.chat_json("letter", {title, company, hiring_problem: plan.hiring_problem, evidence, why: why_note,
   voice, banned, feedback: ""}, LetterDraft, temperature=0.5)`; text = "\n\n".join(paragraphs stripped, non-empty).
4. issues = verify.verify_letter(text, ev). If issues: call once more with feedback =
   "\nFIX THESE PROBLEMS FROM YOUR LAST DRAFT:\n- " + "\n- ".join(issues) and use the new text and
   its issues.
5. Return (text, issues).
