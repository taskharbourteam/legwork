"""Checks Gmail for replies to applications and turns them into suggestions the person accepts or dismisses.

Nothing here changes an application on its own: a reply only *suggests* a tracker status."""
from __future__ import annotations

import logging
import threading
from datetime import date, datetime
from typing import Callable

from groundwork import mail
from groundwork.models import Application, GmailConnection, MailItem, StatusChange
from groundwork.store import Store
from groundwork.vault import Vault

logger = logging.getLogger(__name__)

GMAIL_KEY = "gmail"
ClientFactory = Callable[[str, str], "mail.GmailClient"]
_check_lock = threading.Lock()


def secret_key(address: str) -> str:
    return f"gmail:{address.strip().lower()}"


def load_connection(store: Store) -> GmailConnection:
    return GmailConnection(**(store.get_json(GMAIL_KEY) or {}))


def save_connection(store: Store, conn: GmailConnection) -> None:
    store.set_json(GMAIL_KEY, conn.model_dump())


def best_match(m: mail.RawMessage, apps: list[Application]) -> tuple[Application | None, int]:
    best, best_score = None, 0
    for a in apps:
        if not a.posting or not a.posting.company:
            continue
        score = mail.match_score(m, a.posting.company, a.posting.title)
        # On a tie, prefer the application that was sent most recently.
        if score > best_score or (score and score == best_score and best and (a.applied_on or a.created) >
                                  (best.applied_on or best.created)):
            best, best_score = a, score
    return best, best_score


def make_item(m: mail.RawMessage, c: mail.Classified, account: str, app: Application | None) -> MailItem:
    now = datetime.now().isoformat(timespec="seconds")
    suggested = mail.suggested_status(c.kind, c.screen, app.status) if app else None
    # A matched reply that changes nothing (a receipt for something already marked Applied) is just a record.
    if app is None:
        state = "done" if c.kind == "viewed" else "new"     # unmatched: the person links it or dismisses it
    else:
        state = "new" if suggested else "done"
    return MailItem(id=m.msgid, account=account, received=m.received, from_name=m.from_name, from_addr=m.from_addr,
                    subject=m.subject, snippet=mail.snippet(m), kind=c.kind, screen=c.screen,
                    app_id=app.id if app else None, company=(app.posting.company if app and app.posting else ""),
                    suggested=suggested, state=state, found=now, resolved="" if state == "new" else now)


def check(store: Store, vault: Vault, client_factory: ClientFactory | None = None) -> dict:
    """One Gmail check. Returns {"new": n, "needs_you": n}. Raises mail.MailError with a readable message."""
    client_factory = client_factory or mail.GmailClient
    if not _check_lock.acquire(blocking=False):
        raise mail.MailError("Groundwork is already checking Gmail. Give it a minute.")
    try:
        conn = load_connection(store)
        if not conn.address:
            raise mail.MailError("Connect Gmail in Settings first.")
        password = vault.get(secret_key(conn.address))
        if not password:
            raise mail.MailError("The Gmail app password is missing. Connect Gmail again in Settings.")
        started = datetime.now().isoformat(timespec="seconds")
        logger.info("Gmail check started")
        try:
            with client_factory(conn.address, password) as client:
                messages = client.fetch_since(mail.since_date(conn.last_check or None, conn.first_days))
        except mail.MailError as e:
            conn = load_connection(store)
            conn.last_error = str(e)
            save_connection(store, conn)
            raise
        apps = store.list_applications()
        new = needs_you = 0
        for m in messages:
            c = mail.classify(m)
            if c is None:
                continue
            app, _ = best_match(m, apps)
            item = make_item(m, c, conn.address, app)
            if store.add_mail(item):
                new += 1
                needs_you += item.state == "new"
        conn = load_connection(store)          # the person may have changed settings meanwhile
        conn.last_check, conn.last_error, conn.last_found = started, "", new
        save_connection(store, conn)
        logger.info("Gmail check: %d messages looked at, %d new replies", len(messages), new)
        return {"new": new, "needs_you": needs_you, "looked_at": len(messages)}
    finally:
        _check_lock.release()


def apply_suggestion(store: Store, item: MailItem, status: str | None, app_id: str | None,
                     lock: threading.Lock) -> MailItem:
    """The person accepted a reply: link it and (optionally) move the application to `status`."""
    now = datetime.now().isoformat(timespec="seconds")
    with lock:
        if app_id:
            app = store.get_application(app_id)
            if app is None:
                raise KeyError(app_id)
            item.app_id = app.id
            item.company = app.posting.company if app.posting else item.company
            if status and status != app.status:
                app.history.append(StatusChange(status=status, at=now))
                app.status = status
                if status == "applied" and not app.applied_on:
                    app.applied_on = (item.received or now)[:10] or date.today().isoformat()
                note = f"{now[:10]}: {status} — from email “{item.subject}”"
                app.notes = (app.notes + "\n" if app.notes else "") + note
                store.save_application(app)
        item.state, item.resolved = "done", now
        store.save_mail(item)
    return item


class Scheduler:
    """Checks Gmail in the background every `every_minutes`, while Groundwork is open."""

    def __init__(self, store: Store, vault: Vault, client_factory: ClientFactory | None = None, tick: float = 300):
        self.store, self.vault, self.client_factory, self.tick = store, vault, client_factory, tick
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="gmail-scheduler", daemon=True)
            self._thread.start()

    def stop(self) -> None:
        self._stop.set()

    def due(self) -> bool:
        conn = load_connection(self.store)
        if not conn.address or not conn.auto_check:
            return False
        if not conn.last_check:
            return True
        try:
            age = (datetime.now() - datetime.fromisoformat(conn.last_check)).total_seconds()
        except ValueError:
            return True
        return age >= max(15, conn.every_minutes) * 60

    def _run(self) -> None:
        self._stop.wait(20)                      # let the app finish starting
        while not self._stop.is_set():
            try:
                if self.due():
                    check(self.store, self.vault, self.client_factory)
            except mail.MailError as e:
                logger.info("Background Gmail check skipped: %s", e)
            except Exception:
                logger.exception("Background Gmail check failed")
            self._stop.wait(self.tick)
