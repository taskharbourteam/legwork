<p align="center"><img src="assets/icon/icon-1024.png" alt="Legwork logo" width="120"></p>

# Legwork

An evidence-first job application helper. The AI runs on your Mac through [Ollama](https://ollama.com), and your evidence file and drafts stay on your Mac.

You keep one verified **evidence file** about your career. For each job posting, Legwork gives you a
fit check (Strong fit, Normal stretch, Long shot or Knockout), then drafts a tailored resume and a short
cover letter built only from evidence you have confirmed. It reads the generated PDF back to check it,
and keeps a simple tracker of where every application stands.

> **Status: early (v0.1).** It has been used on one Mac so far. It is written for macOS; the setup check has a
> Linux fallback, but nothing has been tested there. Windows is not supported yet.

## What you need

- A Mac with enough memory for a local model. The built-in setup check suggests `gpt-oss:20b` for 16 GB and up,
  `gemma3:12b` for 12 GB and `llama3.1:8b` for 8 GB. Smaller models make more mistakes.
- [Ollama](https://ollama.com) installed, with a model pulled (Settings shows the exact command).
- [uv](https://docs.astral.sh/uv/) to run the app (the installer adds it for you, and it installs Python 3.12).
- Google Chrome only if you want the optional job finder.

## Install on a Mac (double-click)

1. Download this repository as a zip and unzip it somewhere you will keep it (moving it later means running the installer again).
2. **Right-click `Install Legwork.command` and choose Open.** macOS warns that it is from an unidentified developer, because the file is not signed by Apple. Choose Open again to continue.
3. The installer checks your Mac, says what it is about to do, then installs [uv](https://docs.astral.sh/uv/) if it is missing,
   opens the Ollama download page if Ollama is missing, downloads a model that fits your memory (several GB), installs the
   app's packages, and adds a Legwork icon to Applications. It needs no administrator password, and it keeps a log in `~/Legwork/install.log`.
4. Open **Legwork** from Applications. It starts Ollama if needed and opens in your browser at <http://127.0.0.1:8787>.

The installer has been tried only in a test environment so far, not yet on a second Mac. If it stops, it says why and can be run again.
To see what it would do without changing anything, run it with `LEGWORK_DRY_RUN=1` from Terminal.

## Start it from a terminal (developers)

```
git clone <this repository>
cd legwork
make run
```

## How it works

1. **Evidence** – import a resume, notes or an evidence bank (Markdown, Word, PDF, text or JSON).
   Every imported item starts as *needs check*. Confirm what is true; only confirmed items are used.
2. **New application** – paste the whole job posting. The local model reads it and matches each requirement to
   your evidence. The fit grade is then calculated in code from those matches, not chosen by the model.
3. **Drafts** – the local model picks and rewords your strongest confirmed bullets. Code then checks every
   line for new numbers, items on your "never claim" list, stock phrases and skills you have not confirmed.
   A line that fails goes back to your own wording. These checks catch most invented details, not all:
   **read every draft before you send it.**
4. **Pre-send checks** – the PDF is read back the way a simple parser would read it: contact details,
   dates, fonts, page count, banned phrases, must-haves, letter length and invented numbers. Passing the
   checks does not guarantee that any particular applicant tracking system will read the file correctly.
5. **Tracker** – mark each application Applied, Screening, Interview, Offer, Rejected or Not pursuing.

Legwork drafts from the facts you give it. It cannot promise interviews, and you are responsible for
everything you submit. Legwork never sends an application or an email for you.

See also [PRIVACY.md](PRIVACY.md), [SECURITY.md](SECURITY.md) and the [illustrated quickstart](docs/guide/Legwork-Quickstart.pdf).

## Privacy: what stays on your computer and what does not

**Stays on your computer**
- Your evidence file, your applications and the generated files, in the data folder (see below).
- The AI work. Drafting and fit checks run through Ollama on `127.0.0.1`. If you change the Ollama address in
  Settings to another machine, your postings and evidence will be sent to that machine.
- The app itself only listens on `127.0.0.1` and rejects requests from other websites.

**Does leave your computer, only if you turn it on**
- **Gmail reply check (off by default).** If you connect it, Legwork logs in to Google over IMAP using a
  Gmail app password and reads replies about your applications. It opens your mailbox read-only and stores
  only the sender, subject, date and a short preview. The app password is kept in the macOS Keychain, or in a
  user-only file if there is no keychain.
- **Chrome job finder (off by default).** The extension opens your saved job-board searches in your own
  Chrome, at a person's pace, and hands new postings to Legwork on this computer. Those page visits go to
  the job sites themselves (for example Job Bank, LinkedIn and employer careers pages). Chrome will list many
  job-board sites when you load it, because it needs permission to read them. **Automated reading of LinkedIn
  may break LinkedIn's terms of use. Check them and decide for yourself before you enable that option.**

Downloading Ollama and its models also uses the network, outside of Legwork.

## Where things live

| What | Where |
|---|---|
| Your evidence file | `~/Legwork/data/evidence.json` (backup: `evidence.bak.json`) |
| Applications and files | `~/Legwork/data/applications/<id>/` |
| Settings, history, model log | `~/Legwork/data/legwork.db` |
| Server log | `~/Legwork/data/server.log` |

Set `LEGWORK_DATA` to use a different data folder. Back up the evidence file with `make backup` (copies go to a `backups` folder inside the data folder).

## Models

Default: `gpt-oss:20b` for reading postings and for writing. Change models in **Settings**. The build log
records models that looped, refused or invented details, so use a larger model if you can.

## For developers

- Python 3.12, FastAPI, Pydantic v2, SQLite, fpdf2, python-docx, pypdf. UI: plain HTML, CSS and ES modules (no build).
- `make test` runs the test suite; `make lint` runs ruff.
- Specs for every module are in `specs/`, model prompts in `prompts/`, project rules in `AGENTS.md`.
- `docs/BUILD_LOG.md` records which local model wrote each file and what the reviewer changed.

See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for font licences.

## License

MIT. See `LICENSE`.
