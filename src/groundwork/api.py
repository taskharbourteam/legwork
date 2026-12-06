from pathlib import Path
from datetime import datetime, date, timedelta
import json
import logging
import re
import os
import secrets
import signal
import threading
from typing import Callable, Dict, List, Literal, get_args

from fastapi import FastAPI, HTTPException, Request, UploadFile, File, Form
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from groundwork import (analysis, checks, discovery, drafts, filtercheck, gaps, importer, inbox, insights, mail, prep,
                        render, setupcheck)
from groundwork.models import (
    Application,
    EvidenceFile,
    Settings,
    TrackStatus,
    Grade,
    Status,
    ResumeDoc,
    StatusChange,
    Board,
)
from groundwork.store import Store
from groundwork.llm import LLM
from groundwork.vault import Vault

logger = logging.getLogger(__name__)

UI_DIR = Path(__file__).resolve().parents[2] / "ui"
LLMFactory = Callable[[Settings, str], LLM]  # (settings, "parser" | "writer") -> LLM


class StatusBody(BaseModel):
    ids: List[str]
    status: Status


class NewApplicationBody(BaseModel):
    posting_text: str
    source: Literal["cold", "referral", "recruiter", "alert"] = "cold"


class DraftBody(BaseModel):
    why_note: str = ""


class DocumentsBody(BaseModel):
    resume: ResumeDoc | None = None
    letter: str | None = None


class GmailBody(BaseModel):
    address: str
    app_password: str = ""
    auto_check: bool = True
    every_minutes: int = 60


class GmailPrefsBody(BaseModel):
    auto_check: bool | None = None
    every_minutes: int | None = None


class MailActionBody(BaseModel):
    app_id: str | None = None
    status: TrackStatus | None = None


LOCAL_HOSTS = {"127.0.0.1", "localhost", "[::1]", "::1", "testserver"}
EXTENSION_ORIGINS = {f"chrome-extension://{x.strip()}"
                     for x in [discovery.EXTENSION_ID] + os.environ.get("GROUNDWORK_EXTENSION_IDS", "").split(",")
                     if x.strip()}


def _host_only(value: str) -> str:
    value = (value or "").strip().lower()
    if value.startswith("["):
        return value.split("]")[0] + "]"
    return value.rsplit(":", 1)[0] if value.count(":") == 1 else value


class DiscoveryPrefsBody(BaseModel):
    enabled: bool | None = None
    linkedin: bool | None = None
    times: List[str] | None = None
    places: List[str] | None = None
    remote_canada: bool | None = None
    max_age_hours: int | None = None
    daily_checks: int | None = None
    auto_drafts: int | None = None
    auto_grades: List[str] | None = None


class RateBody(BaseModel):
    rating: Literal["", "yes", "no"] = ""


class TermBody(BaseModel):
    term: str


class SearchBody(BaseModel):
    url: str = ""
    name: str | None = None
    enabled: bool | None = None


class DismissBody(BaseModel):
    why: str = ""


class ExtRunBody(BaseModel):
    event: Literal["start", "progress", "finish"]
    status: str = ""
    summary: Dict[str, object] | None = None
    version: str = ""


class ExtLogBody(BaseModel):
    lines: List[str] = Field(default_factory=list, max_length=50)


class ExtCardsBody(BaseModel):
    board: Board
    search: str = ""
    cards: List[Dict[str, object]]
    max_open: int = 40


class ExtPostingBody(BaseModel):
    id: str
    text: str = ""
    url: str = ""
    title: str = ""
    company: str = ""
    location: str = ""
    pay: str = ""
    posted: str = ""
    error: str = ""


class PatchBody(BaseModel):
    status: TrackStatus | None = None
    notes: str | None = None
    source: Literal["cold", "referral", "recruiter", "alert"] | None = None
    applied_on: str | None = None


def create_app(store: Store | None = None, llm_factory: LLMFactory | None = None, vault: Vault | None = None,
               mail_factory: inbox.ClientFactory | None = None, background: bool = False) -> FastAPI:
    if store is None:
        store = Store()
    if vault is None:
        vault = Vault(store.data_dir)
    mail_factory = mail_factory or mail.GmailClient
    if llm_factory is None:

        def default_factory(s: Settings, role: str) -> LLM:
            return LLM(
                base_url=s.ollama_url,
                model=s.parser_model if role == "parser" else s.writer_model,
                num_ctx=12288 if role == "parser" else 24576,  # parser uses smaller window to save memory
                logger=store.log_model_call,
            )

        llm_factory = default_factory

    api = FastAPI(title="Groundwork")

    # Work that was running when Groundwork last stopped can't resume: say so instead of spinning forever.
    try:
        for stale in store.list_applications():
            if stale.pipeline in ("idle", "analyzing", "drafting"):
                stale.pipeline = "error"
                stale.stage = ""
                stale.error = "Groundwork was closed while this was running. Press Try again."
                store.save_application(stale)
    except Exception as e:   # never block startup on this
        logger.warning("Could not tidy unfinished applications: %s", e)

    @api.middleware("http")
    async def local_only(request: Request, call_next):
        # Groundwork holds a Gmail app password and your evidence, so only this computer's own pages may use it.
        # The Host check stops DNS-rebinding pages; the Origin check stops other sites posting forms to it.
        if _host_only(request.headers.get("host", "")) not in LOCAL_HOSTS:
            return JSONResponse({"detail": "Groundwork only answers on this computer."}, status_code=403)
        origin = request.headers.get("origin")
        if origin in EXTENSION_ORIGINS and request.url.path.startswith("/api/ext/"):
            return await call_next(request)     # the Groundwork Chrome extension, feeding in jobs it found
        if request.method not in ("GET", "HEAD", "OPTIONS") and origin and origin != "null":
            o_host = _host_only(origin.split("://", 1)[-1])
            if o_host not in LOCAL_HOSTS:
                return JSONResponse({"detail": "Requests from other websites are blocked."}, status_code=403)
        elif request.method not in ("GET", "HEAD", "OPTIONS") and origin == "null":
            return JSONResponse({"detail": "Requests from other websites are blocked."}, status_code=403)
        return await call_next(request)

    @api.middleware("http")
    async def no_cache_ui(request, call_next):
        # The UI is served from this Mac; always revalidate so an updated app is picked up at once.
        response = await call_next(request)
        if request.url.path == "/" or request.url.path.startswith("/ui/"):
            response.headers["Cache-Control"] = "no-cache"
        return response

    api.mount("/ui", StaticFiles(directory=UI_DIR), name="ui")

    @api.get("/")
    def read_root():
        return FileResponse(UI_DIR / "index.html")

    api.state.jobs: Dict[str, dict] = {}
    api.state.jobs_lock = threading.Lock()

    def _set(app_id: str, **fields) -> None:
        app_obj = store.get_application(app_id)
        if not app_obj:
            return
        for k, v in fields.items():
            setattr(app_obj, k, v)
        store.save_application(app_obj)

    def _set_job(job_id: str, **fields) -> None:
        with api.state.jobs_lock:
            job = api.state.jobs.get(job_id, {})
            job.update(fields)
            api.state.jobs[job_id] = job

    def summary(app_obj: Application) -> dict:
        posting = app_obj.posting
        return {
            "id": app_obj.id,
            "created": app_obj.created,
            "updated": app_obj.updated,
            "title": posting.title if posting else "Untitled posting",
            "company": posting.company if posting else "",
            "posting_url": app_obj.posting_url,
            "grade": app_obj.verdict.grade if app_obj.verdict else None,
            "label": app_obj.verdict.label if app_obj.verdict else None,
            "in_lane": app_obj.verdict.in_lane if app_obj.verdict else False,
            "lane": app_obj.verdict.lane if app_obj.verdict else None,
            "status": app_obj.status,
            "pipeline": app_obj.pipeline,
            "auto": app_obj.auto,
            "stage": app_obj.stage,
            "applied_on": app_obj.applied_on,
            "source": app_obj.source,
            "found_on": app_obj.found_on,
        }

    @api.post("/api/shutdown")
    def shutdown():
        # Lets the person stop the background server from Settings (the Mac app has no window of its own).
        threading.Timer(0.5, lambda: os.kill(os.getpid(), signal.SIGINT)).start()
        return {"ok": True}

    @api.get("/api/health")
    def health():
        try:
            parser_llm = llm_factory(store.get_settings(), "parser")
            ollama = parser_llm.health()
        except Exception:
            ollama = {"ok": False}
        return {
            "ollama": ollama,
            "settings": store.get_settings(),
            "data_dir": str(store.data_dir),
        }

    @api.get("/api/settings")
    def get_settings():
        return store.get_settings()

    @api.put("/api/settings")
    def put_settings(body: Settings):
        store.save_settings(body)
        return body

    @api.get("/api/evidence")
    def get_evidence():
        ev = store.load_evidence()
        return {"evidence": ev.model_dump(), "stats": ev.stats()}

    @api.put("/api/evidence")
    def put_evidence(ev: EvidenceFile):
        store.save_evidence(ev)
        return {"evidence": ev.model_dump(), "stats": ev.stats()}

    @api.post("/api/evidence/status")
    def post_status(body: StatusBody):
        ids = body.ids
        status = body.status
        ev = store.load_evidence()
        found = False
        for i in ids:
            if ev.set_status(i, status):
                found = True
        if not found:
            raise HTTPException(status_code=404, detail="Not found")
        store.save_evidence(ev)
        return {"evidence": ev.model_dump(), "stats": ev.stats()}

    @api.post("/api/evidence/import")
    def import_evidence(
        file: UploadFile | None = File(None),
        text: str = Form(""),
        mode: str = Form("merge"),
    ):
        if file:
            content = file.file.read()
            src_text = importer.extract_text(file.filename, content)
        else:
            src_text = text
        src_text = src_text.strip()
        if not src_text:
            raise HTTPException(status_code=400, detail="Choose a file or paste some text first.")
        ext = file.filename.split(".")[-1] if file else ""
        if ext.lower() == "json":
            ev_from_json = importer.from_json(src_text)
            if ev_from_json:
                existing = store.load_evidence()
                if mode == "replace" or not existing.roles:
                    ev = ev_from_json
                else:
                    # merge roles with unique (employer,title)
                    existing_set = {(r.employer, r.title) for r in existing.roles}
                    for r in ev_from_json.roles:
                        if (r.employer, r.title) not in existing_set:
                            existing.roles.append(r)
                    ev = existing
                store.save_evidence(ev)
                return {"job": None, "evidence": ev.model_dump(), "stats": ev.stats()}
        job_id = secrets.token_hex(4)
        _set_job(job_id, state="running", progress="Starting", error=None)
        parser_llm = llm_factory(store.get_settings(), "parser")
        existing_ev = store.load_evidence()
        def progress(msg: str):
            _set_job(job_id, progress=msg)
        def thread_func():
            try:
                ev = importer.import_evidence(src_text, parser_llm, existing_ev if mode != "replace" else None,
                                              progress=progress)
                store.save_evidence(ev)
                _set_job(job_id, state="done", progress="Completed", error=None)
            except Exception as e:
                _set_job(job_id, state="error", progress="Failed", error=str(e))
        threading.Thread(target=thread_func, daemon=True).start()
        return {"job": job_id}

    @api.get("/api/jobs/{job_id}")
    def get_job(job_id: str):
        with api.state.jobs_lock:
            job = api.state.jobs.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="Not found")
        return job

    @api.get("/api/evidence/export")
    def export_evidence(format: str = "groundwork"):
        ev = store.load_evidence()
        if format == "jsonresume":
            data = ev.to_json_resume()
            filename = "evidence.jsonresume.json"
        else:
            data = ev.model_dump()
            filename = "evidence.json"
        headers = {"Content-Disposition": f'attachment; filename="{filename}"'}
        return JSONResponse(content=data, headers=headers)

    @api.post("/api/applications")
    def create_application(body: NewApplicationBody):
        posting_text = body.posting_text.strip()
        if len(posting_text) < 200:
            raise HTTPException(status_code=400,
                                detail="Paste the whole posting, including the requirements.")
        app_id = store.new_id()
        now = datetime.now().isoformat(timespec="seconds")
        app = Application(
            id=app_id,
            created=now,
            updated=now,
            posting_text=posting_text,
            source=body.source,
            pipeline="analyzing",
            stage="Reading the posting",
        )
        store.save_application(app)
        analyze_in_background(app_id, posting_text)
        return app

    def analyze_in_background(app_id: str, posting_text: str) -> None:
        parser_llm = llm_factory(store.get_settings(), "parser")

        def thread_func():
            try:
                posting, matches, verdict = analysis.analyze(
                    posting_text,
                    store.load_evidence(),
                    parser_llm,
                    progress=lambda s: _set(app_id, stage=s),
                )
                _set(
                    app_id,
                    posting=posting,
                    matches=matches,
                    verdict=verdict,
                    pipeline="analyzed",
                    stage="",
                    error="",
                )
            except Exception as e:
                _set(app_id, pipeline="error", error=str(e), stage="")
        threading.Thread(target=thread_func, daemon=True).start()

    @api.get("/api/applications")
    def list_applications():
        apps = store.list_applications()
        return [summary(a) for a in apps]

    @api.get("/api/applications/{app_id}")
    def get_application(app_id: str):
        app = store.get_application(app_id)
        if not app:
            raise HTTPException(status_code=404, detail="Not found")
        return app

    @api.get("/api/stats")
    def get_stats():
        apps = store.list_applications()
        by_status: Dict[TrackStatus, int] = {s: 0 for s in get_args(TrackStatus)}
        by_grade: Dict[Grade, int] = {g: 0 for g in get_args(Grade)}
        applied_or_later = 0
        callbacks = 0
        for a in apps:
            by_status[a.status] = by_status.get(a.status, 0) + 1
            if a.verdict:
                by_grade[a.verdict.grade] = by_grade.get(a.verdict.grade, 0) + 1
            if a.status in {"applied", "screen", "interview", "offer", "rejected"}:
                applied_or_later += 1
            if a.status in {"screen", "interview", "offer"}:
                callbacks += 1
        return {
            "total": len(apps),
            "by_status": by_status,
            "by_grade": by_grade,
            "applied_or_later": applied_or_later,
            "callbacks": callbacks,
        }

    @api.post("/api/applications/{app_id}/draft")
    def draft_application(app_id: str, body: DraftBody):
        why_note = body.why_note
        app = store.get_application(app_id)
        if not app:
            raise HTTPException(status_code=404, detail="Not found")
        if app.pipeline in {"analyzing", "drafting"}:
            raise HTTPException(status_code=409, detail="Already processing")
        if not app.verdict:
            raise HTTPException(status_code=400, detail="No verdict")
        _set(app_id, why_note=why_note, pipeline="drafting", error="", stage="Choosing your strongest evidence")
        writer_llm = llm_factory(store.get_settings(), "writer")

        def thread_func():
            try:
                drafts.draft_documents(store, app_id, writer_llm, why_note)
            except Exception as e:   # already recorded on the application
                logger.info("Drafting %s failed: %s", app_id, e)
        fresh = store.get_application(app_id)   # the screen switches to "drafting" from this reply
        threading.Thread(target=thread_func, daemon=True).start()
        return fresh

    @api.put("/api/applications/{app_id}/documents")
    def update_documents(app_id: str, body: DocumentsBody):
        app = store.get_application(app_id)
        if not app:
            raise HTTPException(status_code=404, detail="Not found")
        if body.resume is not None:
            app.resume = body.resume
        if body.letter is not None:
            app.letter = body.letter
        store.save_application(app)
        ev = store.load_evidence()
        files = render.render_all(app, ev, store.app_dir(app_id))
        checks_results = checks.presend_checks(app, ev, store.app_dir(app_id))
        _set(app_id, files=files, checks=checks_results)
        return store.get_application(app_id)

    @api.patch("/api/applications/{app_id}")
    def patch_application(app_id: str, body: PatchBody):
        app = store.get_application(app_id)
        if not app:
            raise HTTPException(status_code=404, detail="Not found")
        changed = False
        now = datetime.now().isoformat(timespec="seconds")
        if body.status is not None and body.status != app.status:
            app.history.append(StatusChange(status=body.status, at=now))
            app.status = body.status
            changed = True
        if body.notes is not None:
            app.notes = body.notes
            changed = True
        if body.source is not None:
            app.source = body.source
            changed = True
        if body.applied_on is not None:
            app.applied_on = body.applied_on
            changed = True
        if body.status == "applied" and not app.applied_on:
            app.applied_on = date.today().isoformat()
            changed = True
        if changed:
            app.updated = now
            store.save_application(app)
        return app

    @api.delete("/api/applications/{app_id}")
    def delete_application(app_id: str):
        if not store.delete_application(app_id):
            raise HTTPException(status_code=404, detail="Not found")
        return {"ok": True}

    # ---- Gmail -------------------------------------------------------------------------------------

    api.state.app_lock = threading.Lock()
    scheduler = inbox.Scheduler(store, vault, mail_factory)
    api.state.scheduler = scheduler
    if background:
        scheduler.start()

    def gmail_state() -> dict:
        conn = inbox.load_connection(store)
        connected = bool(conn.address) and bool(vault.get(inbox.secret_key(conn.address)))
        return {**conn.model_dump(), "connected": connected, "stored_in": vault.where,
                "waiting": len(store.list_mail(state="new")) if connected else 0}

    @api.get("/api/gmail")
    def get_gmail():
        return gmail_state()

    @api.put("/api/gmail")
    def put_gmail(body: GmailBody):
        address = body.address.strip().lower()
        if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", address):
            raise HTTPException(status_code=400, detail="Enter your full Gmail address, like name@gmail.com.")
        password = re.sub(r"\s+", "", body.app_password)
        old = inbox.load_connection(store)
        if not password and old.address == address:
            password = vault.get(inbox.secret_key(address)) or ""
        if not re.fullmatch(r"[A-Za-z]{16}", password):
            raise HTTPException(status_code=400, detail="An app password is 16 letters (Google shows it in four "
                                                        "groups of four). Copy it again from Google and paste it.")
        try:
            with mail_factory(address, password) as client:
                count = client.count()
        except mail.MailError as e:
            raise HTTPException(status_code=400, detail=str(e)) from None
        if old.address and old.address != address:
            vault.delete(inbox.secret_key(old.address))
            store.forget_mail(old.address)
            old = type(old)()
        vault.set(inbox.secret_key(address), password)
        conn = old.model_copy(update={"address": address, "auto_check": body.auto_check,
                                      "every_minutes": max(15, body.every_minutes), "last_error": ""})
        inbox.save_connection(store, conn)
        return {**gmail_state(), "inbox_count": count}

    @api.patch("/api/gmail")
    def patch_gmail(body: GmailPrefsBody):
        conn = inbox.load_connection(store)
        if body.auto_check is not None:
            conn.auto_check = body.auto_check
        if body.every_minutes is not None:
            conn.every_minutes = max(15, body.every_minutes)
        inbox.save_connection(store, conn)
        return gmail_state()

    @api.delete("/api/gmail")
    def delete_gmail():
        conn = inbox.load_connection(store)
        if conn.address:
            vault.delete(inbox.secret_key(conn.address))
            store.forget_mail(conn.address)
        store.delete_json(inbox.GMAIL_KEY)
        return gmail_state()

    @api.post("/api/gmail/check")
    def check_gmail():
        job_id = secrets.token_hex(4)
        _set_job(job_id, state="running", progress="Checking Gmail", error=None)

        def run():
            try:
                result = inbox.check(store, vault, mail_factory)
                _set_job(job_id, state="done", progress="Done", result=result)
            except mail.MailError as e:
                _set_job(job_id, state="error", progress="Failed", error=str(e))
            except Exception as e:
                logger.exception("Gmail check failed")
                _set_job(job_id, state="error", progress="Failed", error=f"Something went wrong: {e}")
        threading.Thread(target=run, daemon=True).start()
        return {"job": job_id}

    def mail_view(item) -> dict:
        d = item.model_dump()
        if item.app_id:
            a = store.get_application(item.app_id)
            if a:
                d["app"] = summary(a)
        return d

    @api.get("/api/mail")
    def list_mail(state: str | None = None, app_id: str | None = None):
        return [mail_view(m) for m in store.list_mail(state=state, app_id=app_id)]

    @api.post("/api/mail/{mail_id}/accept")
    def accept_mail(mail_id: str, body: MailActionBody):
        item = store.get_mail(mail_id)
        if not item:
            raise HTTPException(status_code=404, detail="Not found")
        app_id = body.app_id or item.app_id
        if not app_id:
            raise HTTPException(status_code=400, detail="Choose which application this email is about.")
        status = body.status
        if status is None and body.app_id is None:
            status = item.suggested
        try:
            item = inbox.apply_suggestion(store, item, status, app_id, api.state.app_lock)
        except KeyError:
            raise HTTPException(status_code=404, detail="That application no longer exists.") from None
        return mail_view(item)

    @api.post("/api/mail/{mail_id}/link")
    def link_mail(mail_id: str, body: MailActionBody):
        """Say which application an unmatched email is about. Groundwork then works out what it suggests."""
        item = store.get_mail(mail_id)
        if not item:
            raise HTTPException(status_code=404, detail="Not found")
        a = store.get_application(body.app_id or "")
        if not a:
            raise HTTPException(status_code=400, detail="Choose which application this email is about.")
        item.app_id, item.company = a.id, (a.posting.company if a.posting else "")
        item.suggested = mail.suggested_status(item.kind, item.screen, a.status)
        now = datetime.now().isoformat(timespec="seconds")
        item.state, item.resolved = ("new", "") if item.suggested else ("done", now)
        store.save_mail(item)
        return mail_view(item)

    @api.post("/api/mail/dismiss-unmatched")
    def dismiss_unmatched():
        now = datetime.now().isoformat(timespec="seconds")
        n = 0
        for item in store.list_mail(state="new", limit=1000):
            if not item.app_id:
                item.state, item.resolved = "dismissed", now
                store.save_mail(item)
                n += 1
        return {"dismissed": n}

    @api.post("/api/mail/{mail_id}/dismiss")
    def dismiss_mail(mail_id: str):
        item = store.get_mail(mail_id)
        if not item:
            raise HTTPException(status_code=404, detail="Not found")
        item.state, item.resolved = "dismissed", datetime.now().isoformat(timespec="seconds")
        store.save_mail(item)
        return mail_view(item)

    # ---- finding jobs on job boards ----------------------------------------------------------------

    def pipeline_busy() -> bool:
        return any(a.pipeline in ("analyzing", "drafting") for a in store.list_applications())

    fit_worker = discovery.FitWorker(store, llm_factory, pipeline_busy)
    api.state.fit_worker = fit_worker
    try:
        discovery.recover(store)
    except Exception as e:
        logger.warning("Could not tidy unfinished job checks: %s", e)
    drafter = drafts.AutoDrafter(store, llm_factory, lambda: pipeline_busy() or bool(fit_worker.current))
    api.state.drafter = drafter
    if background:
        fit_worker.start()
        drafter.start()

    def discovery_state() -> dict:
        d = discovery.load(store)
        now = datetime.now()
        seen = discovery._parse(d.ext_seen)
        running = discovery._parse(d.running_since)
        ev = store.load_evidence()
        return {
            **d.model_dump(),
            "places_used": discovery.places_for(d, ev),
            "lanes": [ln.name for ln in ev.preferences.lanes],
            "salary_floor": ev.preferences.salary_floor,
            "extension": {"connected": bool(seen and now - seen < discovery.EXT_CONNECTED), "seen": d.ext_seen,
                          "version": d.ext_version, "id": discovery.EXTENSION_ID},
            "running": bool(running and now - running < discovery.RUN_STALE),
            "checking": fit_worker.current,
            "checks_today": fit_worker.checks_today(),
            "drafting": drafter.current,
            "drafted_today": drafts.drafted_today(store),
            "boards": discovery.BOARD_LABEL,
            "extension_dir": str(UI_DIR.parent / "extension"),
        }

    @api.get("/api/discovery")
    def get_discovery():
        return discovery_state()

    @api.patch("/api/discovery")
    def patch_discovery(body: DiscoveryPrefsBody):
        bad = [t for t in (body.times or []) if not re.fullmatch(r"([01]?\d|2[0-3]):[0-5]\d", t.strip())]
        if bad:
            raise HTTPException(status_code=400, detail=f"Use 24-hour times like 07:00 or 17:30 ({bad[0]}).")

        def change(d):
            for k, v in body.model_dump(exclude_none=True).items():
                if k == "times":
                    v = sorted({t.strip().zfill(5) for t in v})
                if k == "places":
                    v = [p.strip() for p in v if p.strip()]
                if k == "max_age_hours":
                    v = min(max(v, 6), 24 * 7)
                if k == "daily_checks":
                    v = min(max(v, 0), 200)
                if k == "auto_drafts":
                    v = min(max(v, 0), 10)
                if k == "auto_grades":
                    v = [g for g in v if g in ("strong", "stretch", "long-shot")]
                setattr(d, k, v)
        discovery.update(store, change)
        fit_worker.wake()
        drafter.wake()
        return discovery_state()

    @api.post("/api/discovery/searches")
    def add_search(body: SearchBody):
        try:
            discovery.add_search(store, body.url, body.name or "")
        except ValueError as e:
            raise HTTPException(status_code=400, detail=str(e)) from None
        return discovery_state()

    @api.patch("/api/discovery/searches/{sid}")
    def patch_search(sid: str, body: SearchBody):
        def change(d):
            for x in d.searches:
                if x.id == sid:
                    if body.name is not None and body.name.strip():
                        x.name = body.name.strip()
                    if body.enabled is not None:
                        x.enabled = body.enabled
                    return
            raise KeyError(sid)
        try:
            discovery.update(store, change)
        except KeyError:
            raise HTTPException(status_code=404, detail="Not found") from None
        return discovery_state()

    @api.delete("/api/discovery/searches/{sid}")
    def delete_search(sid: str):
        def change(d):
            d.searches = [x for x in d.searches if x.id != sid]
        discovery.update(store, change)
        return discovery_state()

    @api.post("/api/discovery/run")
    def request_run():
        d = discovery.load(store)
        if not discovery.active_searches(d):
            raise HTTPException(status_code=400, detail="Add a job board search first.")

        def change(x):
            x.run_requested = discovery.now_iso()
        discovery.update(store, change)
        return discovery_state()

    @api.get("/api/found")
    def list_found(hours: int = 48):
        since = (datetime.now() - timedelta(hours=max(1, min(hours, 24 * 30)))).isoformat(timespec="seconds")
        jobs = [j for j in store.list_found(since=since, limit=1000) if j.state != "duplicate"]
        return {"jobs": [discovery.view(j) for j in jobs], "state": discovery_state()}

    @api.get("/api/found/{fid}")
    def get_found(fid: str):
        job = store.get_found(fid)
        if not job:
            raise HTTPException(status_code=404, detail="Not found")
        return job

    @api.post("/api/found/{fid}/check")
    def check_found(fid: str):
        job = discovery.request_check(store, fid, fit_worker.wake)
        if not job:
            raise HTTPException(status_code=404, detail="Not found")
        return discovery.view(job)

    @api.post("/api/found/{fid}/dismiss")
    def dismiss_found(fid: str, body: DismissBody):
        job = store.get_found(fid)
        if not job:
            raise HTTPException(status_code=404, detail="Not found")
        job.state, job.dismissed_why = "dismissed", body.why.strip()[:80]
        store.save_found(job)
        return discovery.view(job)

    @api.post("/api/found/{fid}/start")
    def start_found(fid: str):
        job = store.get_found(fid)
        if not job:
            raise HTTPException(status_code=404, detail="Not found")
        if job.app_id and store.get_application(job.app_id):
            return store.get_application(job.app_id)
        text = job.text if len(job.text or "") >= discovery.MIN_TEXT else ""
        if not text:
            raise HTTPException(status_code=400, detail="Groundwork only has a short summary of this job. Open the "
                                                        "posting, copy all of it, and paste it into a new application.")
        if job.verdict and job.posting:
            return drafts.start_from_found(store, job)
        now = datetime.now().isoformat(timespec="seconds")
        posting_text = drafts.posting_text_for(job)
        app_obj = Application(id=store.new_id(), created=now, updated=now, posting_text=posting_text, source="cold",
                              posting_url=job.url, found_on=discovery.BOARD_LABEL.get(job.board, job.board))
        app_obj.pipeline, app_obj.stage = "analyzing", "Reading the posting"
        store.save_application(app_obj)
        analyze_in_background(app_obj.id, posting_text)
        job.state, job.app_id = "started", app_obj.id
        store.save_found(job)
        return store.get_application(app_obj.id)

    @api.post("/api/found/{fid}/rate")
    def rate_found(fid: str, body: RateBody):
        job = filtercheck.rate(store, fid, body.rating)
        if not job:
            raise HTTPException(status_code=404, detail="Not found")
        return {"id": job.id, "rating": job.rating}

    # ---- insights: what employers ask for, what works, and whether the filter chooses well ----------

    @api.get("/api/gaps")
    def get_gaps():
        return gaps.evidence_gaps(store)

    @api.get("/api/insights")
    def get_insights():
        ev = store.load_evidence()
        return {"outcomes": insights.outcomes(store), "suggestions": insights.dismissal_suggestions(store, ev),
                "reasons": insights.dismissed_reasons(store)}

    @api.get("/api/filter/sample")
    def filter_sample(n: int = 20):
        return filtercheck.sample(store, min(max(n, 4), 60))

    @api.get("/api/filter/report")
    def filter_report():
        return filtercheck.report(store)

    @api.post("/api/preferences/off-field")
    def add_off_field(body: TermBody):
        term = body.term.strip()
        if not term or len(term) > 60:
            raise HTTPException(status_code=400, detail="Give one word or short phrase.")
        ev = store.load_evidence()
        if term.lower() not in [t.lower() for t in ev.preferences.off_field_titles]:
            ev.preferences.off_field_titles.append(term)
            store.save_evidence(ev)
        return {"off_field_titles": ev.preferences.off_field_titles}

    # ---- after applying: interview prep and follow-ups -------------------------------------------------

    @api.post("/api/applications/{app_id}/prep")
    def make_prep(app_id: str):
        app = store.get_application(app_id)
        if not app:
            raise HTTPException(status_code=404, detail="Not found")
        if not app.posting:
            raise HTTPException(status_code=400, detail="Groundwork hasn't read this posting yet.")
        if app.prep_state == "working":
            return app
        ev = store.load_evidence()
        app.prep = prep.story_map(app, ev)
        app.prep_state = "working"
        store.save_application(app)
        writer_llm = llm_factory(store.get_settings(), "writer")

        def work():
            try:
                with discovery.stay_awake():
                    items = prep.talking_points(app, ev, writer_llm)
                a = store.get_application(app_id)
                a.prep, a.prep_state = items, "ready"
                store.save_application(a)
            except Exception as e:
                logger.warning("Interview prep for %s failed: %s", app_id, e)
                a = store.get_application(app_id)
                a.prep_state = "error"   # the story map is still there, just without talking points
                store.save_application(a)
        threading.Thread(target=work, daemon=True).start()
        return store.get_application(app_id)

    @api.get("/api/followups")
    def get_followups():
        return prep.followups(store)

    @api.post("/api/applications/{app_id}/followups/{key}/done")
    def followup_done(app_id: str, key: str):
        app = prep.mark_done(store, app_id, key)
        if not app:
            raise HTTPException(status_code=404, detail="Not found")
        return {"ok": True}

    @api.get("/api/setup")
    def get_setup():
        return setupcheck.check(store.get_settings())

    # What the Groundwork Chrome extension calls. It only ever sends jobs in; nothing here reaches your evidence.

    def extension_latest() -> str:
        try:
            return json.loads((UI_DIR.parent / "extension" / "manifest.json").read_text())["version"]
        except Exception:
            return ""

    @api.get("/api/ext/config")
    def ext_config(v: str = "", busy: str = ""):
        def seen(d):
            d.ext_seen = discovery.now_iso()
            d.ext_version = v[:20]
            if busy == "0" and d.running_since:
                # The extension isn't looking any more, but never said it finished: Chrome stopped it part-way
                # (Chrome closed, the extension reloaded). Close the run and try again, twice at most; after that,
                # wait for the next scheduled time.
                cutoffs = int((d.last_summary or {}).get("cutoffs") or 0) + 1
                d.running_since = ""
                if cutoffs > 2:
                    d.last_run = discovery.now_iso()
                    status = "Stopped part-way through. Groundwork will look again at the next time."
                else:
                    status = "Stopped part-way through. Trying again."
                d.last_summary = {**(d.last_summary or {}), "status": status, "cutoffs": cutoffs}
        d = discovery.update(store, seen)
        latest = extension_latest()
        return {
            "latest": latest,
            # An older copy of the extension waits to reload before it looks.
            "due": discovery.due(d) and not (v and latest and v != latest),
            "enabled": d.enabled,
            "searches": [x.model_dump() for x in discovery.active_searches(d)],
            "fetch": discovery.to_fetch(store),
            "pace_ms": [3000, 7000],
            "page_pause_ms": [5000, 9000],
            "max_pages": 4,
            "max_open": 40,
        }

    @api.post("/api/ext/run")
    def ext_run(body: ExtRunBody):
        def change(d):
            if body.event == "start":
                d.running_since, d.run_requested = discovery.now_iso(), ""
                d.last_summary = {"status": body.status or "Starting",
                                  "cutoffs": int((d.last_summary or {}).get("cutoffs") or 0)}
            elif body.event == "progress":
                d.last_summary = {**(d.last_summary or {}), "status": body.status[:200]}
            else:
                d.running_since, d.last_run = "", discovery.now_iso()
                d.last_summary = {**(body.summary or {}), "status": body.status[:200] or "Done"}
            if body.version:
                d.ext_version = body.version[:20]
            d.ext_seen = discovery.now_iso()
        discovery.update(store, change)
        return {"ok": True}

    ext_log: List[str] = []

    @api.post("/api/ext/log")
    def ext_log_post(body: ExtLogBody):
        # What the extension did, for troubleshooting: kept in memory and written to the server log.
        for line in body.lines:
            line = f"{discovery.now_iso()} {line[:300]}"
            ext_log.append(line)
            logger.info("extension: %s", line)
        del ext_log[:-200]
        return {"ok": True}

    @api.get("/api/ext/log")
    def ext_log_get():
        return {"lines": ext_log[-200:]}

    @api.post("/api/ext/cards")
    def ext_cards(body: ExtCardsBody):
        return discovery.take_cards(store, body.board, body.search[:120], body.cards[:300],
                                    max_open=max(0, min(body.max_open, 60)))

    @api.post("/api/ext/posting")
    def ext_posting(body: ExtPostingBody):
        job = discovery.take_posting(store, body.id, body.model_dump(), fit_worker.wake)
        if not job:
            raise HTTPException(status_code=404, detail="Not found")
        return {"state": job.state, "skip": job.skip}

    @api.get("/api/applications/{app_id}/files/{kind}")
    def get_file(app_id: str, kind: str):
        allowed = {"resume_pdf", "resume_docx", "letter_pdf", "letter_docx"}
        if kind not in allowed:
            raise HTTPException(status_code=404, detail="Not found")
        app = store.get_application(app_id)
        if not app or not app.files or kind not in app.files:
            raise HTTPException(status_code=404, detail="Not found")
        path = store.app_dir(app_id) / app.files[kind]
        if not path.exists():
            raise HTTPException(status_code=404, detail="Not found")
        return FileResponse(path, filename=app.files[kind])

    return api
