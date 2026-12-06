# Groundwork

An evidence-first job application helper that runs entirely on your Mac.

You keep one verified **evidence file** about your career. For each job posting, Groundwork gives you an
honest fit check (Strong fit, Normal stretch, Long shot or Knockout), then drafts a tailored, ATS-safe
resume and a short cover letter built only from evidence you have confirmed. It checks the real PDF
before you send it, and keeps a simple tracker of where every application stands.

Nothing leaves your computer: the AI runs locally through [Ollama](https://ollama.com).

## Start it

Double-click **Groundwork** in your `~/Groundwork` folder. It wakes Ollama if needed, starts the app in the
background and opens it in your browser at <http://127.0.0.1:8787>. Double-click it again any time to
bring the page back.

(From a terminal: `cd ~/Groundwork/app && make run`.)

## How it works

1. **Evidence** – import a resume, notes or an evidence bank (Markdown, Word, PDF, text or JSON).
   Every imported item starts as *needs check*. Confirm what is true; only confirmed items are ever used.
2. **New application** – paste the whole job posting. Groundwork reads it, matches each requirement to your
   evidence and grades the fit in plain code (no AI guesswork in the grade).
3. **Drafts** – the local model picks and rewords your strongest confirmed bullets. Code then checks every
   line: no new numbers, nothing from your "never claim" list, no stock phrases, no invented skills.
   Anything that fails reverts to your own wording.
4. **Pre-send checks** – the PDF is read back the way an applicant tracking system reads it: contact details,
   dates, fonts, page count, banned phrases, must-haves, letter length and invented numbers.
5. **Tracker** – mark each application Applied, Screening, Interview, Offer, Rejected or Not pursuing.

## Where things live

| What | Where |
|---|---|
| Your evidence file | `~/Groundwork/data/evidence.json` (backup: `evidence.bak.json`) |
| Applications and files | `~/Groundwork/data/applications/<id>/` |
| Settings, history, model log | `~/Groundwork/data/groundwork.db` |
| Server log | `~/Groundwork/data/server.log` |

## Models

Default: `gpt-oss:20b` for reading postings and for writing. Change models in **Settings**.

## For developers

- Python 3.12, FastAPI, Pydantic v2, SQLite, fpdf2, python-docx, pypdf. UI: plain HTML, CSS and ES modules (no build).
- `make test` runs the test suite; `make lint` runs ruff.
- Specs for every module are in `specs/`, model prompts in `prompts/`, project rules in `AGENTS.md`.
- `docs/BUILD_LOG.md` records which local model wrote each file and what the reviewer changed.
