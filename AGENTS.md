# AGENTS.md — rules every coding session reads first

Groundwork is a local, evidence-first job application app. One verified evidence
file about a person's career goes in; an honest fit verdict, an ATS resume, a cover
letter and a tracker come out. Everything runs on the user's own computer.

## Non-negotiable product rules
1. Evidence first. Every date, title, employer, number and credential in a document
   comes from the evidence file, and only from items with status "confirmed".
   Model output only selects and rewords. Code (verify.py) checks every model result.
2. Honest but selling. Documents never claim what the user doesn't have and never
   mention gaps. Gaps appear only in the private fit report.
3. Stretch applications are allowed. Warn, never block.
4. A person submits. The app never sends applications or email.
5. Local first. The only network call is to Ollama on 127.0.0.1.

## Code conventions
- Python 3.12, full type hints, Pydantic v2 models from `groundwork.models`.
- Absolute imports: `from groundwork.models import EvidenceFile`.
- All model access goes through `groundwork.llm.LLM` (passed in as a parameter so
  tests can pass a fake). Never call Ollama directly from other modules.
- Prompt text lives in `prompts/<name>.md`, never inline in code.
- Pure functions where possible; no module-level mutable state.
- Short docstrings. No print(); use `logging.getLogger(__name__)`.
- Real user data lives in `~/Groundwork/data` (env `GROUNDWORK_DATA`). Code reads it
  only through `groundwork.store.Store`. Tests use temp dirs and made-up people.
- Dependencies allowed: fastapi, uvicorn, pydantic, python-multipart, python-docx,
  fpdf2, pypdf, httpx, and the standard library. Nothing else without approval.

## Output format for generated files
Return exactly one fenced code block containing the complete file. No commentary.
