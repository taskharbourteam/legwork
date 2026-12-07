# Security

## How Groundwork is meant to be safe

- **Local only.** The server binds to `127.0.0.1:8787` and checks the `Host` and `Origin` of every request, so other websites in your browser cannot talk to it.
- **Extension access.** The Chrome extension reaches only `/api/ext/*`, and only from the extension's own origin.
- **Gmail is read-only.** The mailbox is opened with IMAP `readonly`. Groundwork has no code path that sends, deletes or moves messages.
- **Secrets.** The Gmail app password goes in the macOS Keychain, or in a file with permissions `0600` if there is no Keychain. It is not stored in the database or the evidence file.
- **No secrets in this repository.** The repository holds no keys, tokens, databases or personal data. Test data uses made-up people.
- **Installer.** `Install Groundwork.command` is a readable shell script. It never asks for an administrator password, and it only writes inside the app folder, `~/Groundwork`, and `Applications`.

## What it does not protect against

- Someone who can already use your Mac account can read your data folder. Use macOS FileVault and a login password.
- If you set the Ollama address to another machine, your data goes there.
- AI drafts can be wrong. Read every draft before you send it.

## Reporting a problem

Please use GitHub's **Report a vulnerability** option on this repository's Security tab (private reporting). If that is not available, open an issue that says you have a security concern, without details, and a maintainer will follow up. Please do not include real résumés or personal data.

This is an early version maintained by one person. Expect a reply in days, not hours.
