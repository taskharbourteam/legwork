# Privacy

Groundwork is built so that your career information stays on your own computer. This page says exactly what that means, including the cases where something does leave.

## What stays on your computer

- Your evidence file, your applications, and the résumés and cover letters Groundwork writes. They are stored in `~/Groundwork/data` (or the folder in `GROUNDWORK_DATA`).
- The AI work. Reading postings, checking fit and writing drafts all run through [Ollama](https://ollama.com) on your computer. Your evidence and drafts are not sent to any AI service.
- The app itself only listens on `127.0.0.1` (your own computer), and it rejects requests that come from other websites.
- There are no accounts, no analytics and no tracking in Groundwork.

## What can leave your computer

Only in these cases, and only if you choose them:

1. **Ollama address.** If you change the Ollama address in Settings to a different machine, your postings and evidence are sent to that machine. Leave it at the default to keep everything local.
2. **Gmail reply check (off by default).** If you connect it, Groundwork logs in to Google over IMAP with a Gmail app password you create, and opens your mailbox read-only to find replies about your applications. It stores only the sender, subject, date and a short preview of up to 280 characters. It never sends, deletes or moves email. The app password is stored in the macOS Keychain, or in a file only your user account can read if no Keychain is available.
3. **Chrome job finder (off by default).** The extension opens your saved job-board searches in your own Chrome and passes new postings to Groundwork on your computer. Those page visits go to the job sites themselves. LinkedIn's terms forbid bots and add-ons that copy its pages, so automated reading of LinkedIn may break them. That option is separate and off by default.

## Things outside Groundwork's control

- Downloading the installer tools, Ollama and an AI model uses the internet. Those downloads come from their own websites (for example astral.sh and ollama.com), not from Groundwork.
- If you post logs or screenshots in a public issue, they are public. The logs (`~/Groundwork/install.log` and `~/Groundwork/data/server.log`) are plain text. Check them first, and do not post your résumé or evidence file.

## Deleting your data

Quit Groundwork and delete `~/Groundwork`. That removes your evidence, applications and settings. If you used Gmail, also revoke the app password at Google's App passwords page. If you used the Chrome job finder, remove it from `chrome://extensions`.

This is an early version (v0.1) and has been tested by its author only. If something here does not match what you see, please open an issue.
