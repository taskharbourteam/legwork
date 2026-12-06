# Spec: src/groundwork/api.py — local FastAPI backend (served on 127.0.0.1 only)

```python
UI_DIR = Path(__file__).resolve().parents[2] / "ui"
LLMFactory = Callable[[Settings, str], LLM]   # (settings, "parser" | "writer") -> LLM

def create_app(store: Store | None = None, llm_factory: LLMFactory | None = None) -> FastAPI
```
- store defaults to `Store()`. Default llm_factory: `LLM(base_url=s.ollama_url, model=s.parser_model if
  role == "parser" else s.writer_model, logger=store.log_model_call)`.
- Mount `StaticFiles(directory=UI_DIR)` at "/ui". `GET /` returns FileResponse(UI_DIR/"index.html").
- Background work runs in `threading.Thread(daemon=True)`. Keep `app.state.jobs: dict[str, dict]`
  guarded by a `threading.Lock`.
- Errors: unknown ids -> HTTP 404 {"detail": "Not found"}. Bad input -> 400 with plain-English detail.

## Helpers
- `summary(app: Application) -> dict`: id, created, updated, title (posting.title or "Untitled
  posting"), company (posting.company or ""), grade and label (from verdict or None), in_lane, lane,
  status, pipeline, stage, applied_on, source.
- `_set(app_id, **fields)`: load application, set fields, save. Used by threads for stage updates.

## Endpoints
- `GET /api/health` -> {"ollama": parser_llm.health(), "settings": settings, "data_dir": str(store.data_dir)}
- `GET /api/settings` -> Settings; `PUT /api/settings` (Settings body) -> saved Settings.
- `GET /api/evidence` -> {"evidence": ev, "stats": ev.stats()}
- `PUT /api/evidence` (EvidenceFile body) -> save, then same as GET.
- `POST /api/evidence/status` body {"ids": list[str], "status": Status} -> set_status on each id,
  save, return same as GET evidence. 404 if no id was found.
- `POST /api/evidence/import` multipart: `file: UploadFile | None = File(None)`, `text: str = Form("")`,
  `mode: str = Form("merge")`. Source text = extract_text(file) or text; 400 if both empty.
  If the file name ends in .json and `from_json` returns an evidence file: save it (replace when
  mode == "replace" or current evidence has no roles) and return {"job": None, "evidence": ..., "stats": ...}.
  Otherwise create job id (secrets.token_hex(4)), state "running", progress "Starting", and start a
  thread: `import_evidence(text, parser_llm, existing=None if mode == "replace" else store.load_evidence(),
  progress=<updates job progress>)`, then save evidence, state "done". On exception state "error" and
  error = str(e). Return {"job": job_id}.
- `GET /api/jobs/{job_id}` -> the job dict {"state", "progress", "error"}.
- `GET /api/evidence/export?format=groundwork|jsonresume` -> JSONResponse with header
  Content-Disposition attachment; filename "evidence.json" or "evidence.jsonresume.json".
- `GET /api/applications` -> [summary(a) for a in store.list_applications()]
- `GET /api/stats` -> {"total": n, "by_status": {TrackStatus: count for every TrackStatus value},
  "by_grade": {grade: count}, "applied_or_later": count of status in applied/screen/interview/offer/rejected,
  "callbacks": count of status in screen/interview/offer}.
- `POST /api/applications` body {"posting_text": str, "source": str = "cold"} -> 400 if posting_text has
  fewer than 200 characters ("Paste the whole posting, including the requirements."). Creates
  Application(id=store.new_id(), created=updated=now, posting_text, source, pipeline="analyzing",
  stage="Reading the posting"), saves, starts thread: `analysis.analyze(text, store.load_evidence(),
  parser_llm, progress=lambda s: _set(id, stage=s))` then sets posting, matches, verdict,
  pipeline="analyzed", stage="". On exception pipeline="error", error=str(e). Returns the application.
- `GET /api/applications/{id}` -> Application.
- `POST /api/applications/{id}/draft` body {"why_note": str = ""} -> 409 if pipeline is analyzing or
  drafting, 400 if no verdict yet. Sets why_note, pipeline="drafting" and starts a thread:
  stage "Choosing your strongest evidence" -> `analysis.tailor(...)` with writer llm -> plan, issues;
  stage "Building your resume" -> resume = render.build_resume_doc(plan, ev);
  stage "Writing your cover letter" -> `analysis.write_letter(posting, plan, ev, writer_llm, why_note)`;
  stage "Making the PDF and Word files" -> files = render.render_all(app, ev, store.app_dir(id));
  stage "Running pre-send checks" -> checks = checks.presend_checks(app, ev, store.app_dir(id));
  then pipeline="ready", stage="", issues = plan issues + letter issues. Errors -> pipeline="error".
  Returns the application immediately.
- `PUT /api/applications/{id}/documents` body {"resume": ResumeDoc | None, "letter": str | None} ->
  apply the provided edits, re-run render_all and presend_checks synchronously, save, return application.
- `PATCH /api/applications/{id}` body {"status"?, "notes"?, "source"?, "applied_on"?} -> when status
  changes append StatusChange(status, now) to history; when the new status is "applied" and
  applied_on is empty set applied_on to today (YYYY-MM-DD). Return application.
- `DELETE /api/applications/{id}` -> {"ok": true}
- `GET /api/applications/{id}/files/{kind}` (kind in resume_pdf, resume_docx, letter_pdf, letter_docx)
  -> FileResponse(path, filename=<the file name>) ; 404 when missing.

Imports: fastapi (FastAPI, HTTPException, UploadFile, File, Form), fastapi.responses (FileResponse,
JSONResponse), fastapi.staticfiles.StaticFiles, pydantic BaseModel for request bodies, and
`from groundwork import analysis, checks, render` plus llm, models, store, importer.
