#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
Local storage for Legwork.
"""

import json
import os
import shutil
import secrets
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from legwork.models import Application, EvidenceFile, FoundJob, MailItem, Settings

def _default_data() -> Path:
    """LEGWORK_DATA if set, else ~/Legwork/data. Earlier test versions kept data in ~/Groundwork/data, and
    that folder is still used when it exists and the new one does not."""
    env = os.environ.get("LEGWORK_DATA")
    if env:
        return Path(env)
    new, old = Path.home() / "Legwork" / "data", Path.home() / "Groundwork" / "data"
    return old if old.exists() and not new.exists() else new


DEFAULT_DATA = _default_data()


class Store:
    def __init__(self, data_dir: Path | None = None):
        self.data_dir: Path = Path(data_dir) if data_dir else DEFAULT_DATA
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.applications_dir: Path = self.data_dir / "applications"
        self.applications_dir.mkdir(parents=True, exist_ok=True)
        self.db_path: Path = self.data_dir / "legwork.db"
        older = self.data_dir / "groundwork.db"  # name used by earlier test versions
        if older.exists() and not self.db_path.exists():
            older.rename(self.db_path)
        self._lock = threading.Lock()
        self._ensure_tables()

    @property
    def evidence_path(self) -> Path:
        return self.data_dir / "evidence.json"

    def load_evidence(self) -> EvidenceFile:
        if not self.evidence_path.exists():
            return EvidenceFile()
        with self.evidence_path.open("r", encoding="utf-8") as f:
            data = json.load(f)
        return EvidenceFile(**data)

    def save_evidence(self, ev: EvidenceFile) -> None:
        if self.evidence_path.exists():
            backup = self.evidence_path.with_name("evidence.bak.json")
            shutil.copy2(self.evidence_path, backup)
        tmp = NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=str(self.evidence_path.parent),
            delete=False,
            suffix=".tmp",
        )
        try:
            json.dump(
                ev.model_dump(),
                tmp,
                indent=2,
                ensure_ascii=False,
            )
            tmp.flush()
            os.fsync(tmp.fileno())
        finally:
            tmp.close()
        os.replace(tmp.name, self.evidence_path)

    def new_id(self) -> str:
        return datetime.now().strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(2)

    def list_applications(self) -> list[Application]:
        with self._db_cursor() as cur:
            cur.execute(
                "SELECT json FROM applications ORDER BY created DESC"
            )
            rows = cur.fetchall()
        return [Application(**json.loads(row[0])) for row in rows]

    def get_application(self, app_id: str) -> Application | None:
        with self._db_cursor() as cur:
            cur.execute(
                "SELECT json FROM applications WHERE id = ?", (app_id,)
            )
            row = cur.fetchone()
        if row is None:
            return None
        return Application(**json.loads(row[0]))

    def save_application(self, app: Application) -> Application:
        now = datetime.now().isoformat(timespec="seconds")
        app.updated = now
        json_data = app.model_dump_json()
        with self._db_cursor() as cur:
            cur.execute(
                """
                INSERT OR REPLACE INTO applications (id, created, updated, json)
                VALUES (
                    :id,
                    COALESCE((SELECT created FROM applications WHERE id = :id), :created),
                    :updated,
                    :json
                )
                """,
                {
                    "id": app.id,
                    "created": app.created or now,
                    "updated": now,
                    "json": json_data,
                },
            )
        return app

    def delete_application(self, app_id: str) -> bool:
        with self._db_cursor() as cur:
            cur.execute(
                "DELETE FROM applications WHERE id = ?", (app_id,)
            )
            return cur.rowcount > 0

    def app_dir(self, app_id: str) -> Path:
        path = self.applications_dir / app_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def log_model_call(self, record: dict) -> None:
        keys = [
            "id",
            "ts",
            "prompt",
            "prompt_version",
            "model",
            "input_sha1",
            "seconds",
            "ok",
            "output",
        ]
        values = {k: record.get(k) for k in keys}
        with self._db_cursor() as cur:
            cur.execute(
                """
                INSERT INTO model_calls (
                    ts, prompt, prompt_version, model,
                    input_sha1, seconds, ok, output
                ) VALUES (
                    :ts, :prompt, :prompt_version, :model,
                    :input_sha1, :seconds, :ok, :output
                )
                """,
                values,
            )

    def get_settings(self) -> Settings:
        with self._db_cursor() as cur:
            cur.execute(
                "SELECT value FROM settings WHERE key = 'settings'"
            )
            row = cur.fetchone()
        if row is None:
            return Settings()
        return Settings(**json.loads(row[0]))

    def save_settings(self, s: Settings) -> None:
        data = json.dumps(s.model_dump())
        with self._db_cursor() as cur:
            cur.execute(
                """
                INSERT OR REPLACE INTO settings (key, value)
                VALUES ('settings', ?)
                """,
                (data,),
            )

    def get_json(self, key: str, default=None):
        """Small named settings blobs other than the main Settings (for example the Gmail connection)."""
        with self._db_cursor() as cur:
            cur.execute("SELECT value FROM settings WHERE key = ?", (key,))
            row = cur.fetchone()
        return json.loads(row[0]) if row else default

    def set_json(self, key: str, value) -> None:
        with self._db_cursor() as cur:
            cur.execute("INSERT OR REPLACE INTO settings (key, value) VALUES (?, ?)", (key, json.dumps(value)))

    def delete_json(self, key: str) -> None:
        with self._db_cursor() as cur:
            cur.execute("DELETE FROM settings WHERE key = ?", (key,))

    # ---- emails found in Gmail -----------------------------------------------

    def add_mail(self, item: MailItem) -> bool:
        """Store a newly found email. Returns False (and changes nothing) if it was already stored."""
        with self._db_cursor() as cur:
            cur.execute(
                "INSERT OR IGNORE INTO mail (id, account, received, app_id, state, json) VALUES (?, ?, ?, ?, ?, ?)",
                (item.id, item.account, item.received, item.app_id, item.state, item.model_dump_json()),
            )
            return cur.rowcount > 0

    def save_mail(self, item: MailItem) -> None:
        with self._db_cursor() as cur:
            cur.execute(
                "INSERT OR REPLACE INTO mail (id, account, received, app_id, state, json) VALUES (?, ?, ?, ?, ?, ?)",
                (item.id, item.account, item.received, item.app_id, item.state, item.model_dump_json()),
            )

    def get_mail(self, mail_id: str) -> MailItem | None:
        with self._db_cursor() as cur:
            cur.execute("SELECT json FROM mail WHERE id = ?", (mail_id,))
            row = cur.fetchone()
        return MailItem(**json.loads(row[0])) if row else None

    def list_mail(self, state: str | None = None, app_id: str | None = None, limit: int = 200) -> list[MailItem]:
        sql, args = "SELECT json FROM mail WHERE 1=1", []
        if state:
            sql += " AND state = ?"
            args.append(state)
        if app_id:
            sql += " AND app_id = ?"
            args.append(app_id)
        sql += " ORDER BY received DESC LIMIT ?"
        args.append(limit)
        with self._db_cursor() as cur:
            cur.execute(sql, args)
            rows = cur.fetchall()
        return [MailItem(**json.loads(r[0])) for r in rows]

    def forget_mail(self, account: str | None = None) -> int:
        with self._db_cursor() as cur:
            if account:
                cur.execute("DELETE FROM mail WHERE account = ?", (account,))
            else:
                cur.execute("DELETE FROM mail")
            return cur.rowcount

    # ---- jobs found on job boards --------------------------------------------

    def get_found(self, job_id: str) -> FoundJob | None:
        with self._db_cursor() as cur:
            cur.execute("SELECT json FROM found WHERE id = ?", (job_id,))
            row = cur.fetchone()
        return FoundJob(**json.loads(row[0])) if row else None

    def save_found(self, job: FoundJob) -> None:
        with self._db_cursor() as cur:
            cur.execute(
                "INSERT OR REPLACE INTO found (id, seen, state, key, json) VALUES (?, ?, ?, ?, ?)",
                (job.id, job.seen, job.state, job.key, job.model_dump_json()),
            )

    def known_found(self, ids: list[str]) -> set[str]:
        """Which of these job ids Legwork has already seen."""
        if not ids:
            return set()
        with self._db_cursor() as cur:
            marks = ",".join("?" * len(ids))
            cur.execute(f"SELECT id FROM found WHERE id IN ({marks})", ids)
            return {r[0] for r in cur.fetchall()}

    def found_by_key(self, key: str, since: str) -> FoundJob | None:
        """The first job seen since `since` with this title + company, other than duplicates."""
        if not key:
            return None
        with self._db_cursor() as cur:
            cur.execute("SELECT json FROM found WHERE key = ? AND seen >= ? AND state != 'duplicate' "
                        "ORDER BY seen LIMIT 1", (key, since))
            row = cur.fetchone()
        return FoundJob(**json.loads(row[0])) if row else None

    def list_found(self, states: list[str] | None = None, since: str = "", limit: int = 500) -> list[FoundJob]:
        sql, args = "SELECT json FROM found WHERE seen >= ?", [since]
        if states:
            sql += f" AND state IN ({','.join('?' * len(states))})"
            args += states
        sql += " ORDER BY seen DESC LIMIT ?"
        args.append(limit)
        with self._db_cursor() as cur:
            cur.execute(sql, args)
            rows = cur.fetchall()
        return [FoundJob(**json.loads(r[0])) for r in rows]

    def prune_found(self, before: str) -> int:
        """Forget jobs first seen before `before`, except ones that became applications."""
        with self._db_cursor() as cur:
            cur.execute("DELETE FROM found WHERE seen < ? AND state != 'started'", (before,))
            return cur.rowcount

    # -------------------------------------------------------------------------

    def _ensure_tables(self) -> None:
        with self._db_cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS applications (
                    id TEXT PRIMARY KEY,
                    created TEXT,
                    updated TEXT,
                    json TEXT
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS model_calls (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts TEXT,
                    prompt TEXT,
                    prompt_version TEXT,
                    model TEXT,
                    input_sha1 TEXT,
                    seconds REAL,
                    ok INTEGER,
                    output TEXT
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS mail (
                    id TEXT PRIMARY KEY,
                    account TEXT,
                    received TEXT,
                    app_id TEXT,
                    state TEXT,
                    json TEXT
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS found (
                    id TEXT PRIMARY KEY,
                    seen TEXT,
                    state TEXT,
                    key TEXT,
                    json TEXT
                )
                """
            )
            cur.execute("CREATE INDEX IF NOT EXISTS found_key ON found (key)")
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT
                )
                """
            )

    @contextmanager
    def _db_cursor(self):
        with self._lock:
            conn = sqlite3.connect(self.db_path)
            try:
                cur = conn.cursor()
                yield cur
                conn.commit()
            finally:
                conn.close()
