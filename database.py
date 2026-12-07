#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""SQLite-хранилище для вакансий, анализа резюме и тренировочных интервью."""
from __future__ import annotations

import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

ROOT = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DATABASE_FILE = os.environ.get(
    "FITLY_DB_PATH", os.path.join(ROOT, "instance", "fitly.sqlite3")
)
TRACKER_STATUSES = {"planned", "sent", "interview", "result"}


def _database_file(database_file: Optional[str] = None) -> str:
    return os.path.abspath(database_file or DEFAULT_DATABASE_FILE)


def _connect(database_file: Optional[str] = None) -> sqlite3.Connection:
    path = _database_file(database_file)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    connection = sqlite3.connect(path, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA busy_timeout = 15000")
    return connection


@contextmanager
def _database(database_file: Optional[str] = None):
    connection = _connect(database_file)
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def initialize(database_file: Optional[str] = None) -> None:
    """Создаёт каталог, таблицы и индексы. Можно вызывать повторно."""
    with _database(database_file) as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS app_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS tracker_jobs (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                company TEXT NOT NULL,
                status TEXT NOT NULL CHECK (status IN ('planned', 'sent', 'interview', 'result')),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_tracker_jobs_status_created
                ON tracker_jobs(status, created_at DESC);

            CREATE TABLE IF NOT EXISTS analyses (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                resume_text TEXT NOT NULL,
                vacancy_text TEXT NOT NULL,
                result_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_analyses_created
                ON analyses(created_at DESC);

            CREATE TABLE IF NOT EXISTS interview_sessions (
                id TEXT PRIMARY KEY,
                created_at REAL NOT NULL,
                updated_at REAL NOT NULL,
                finished INTEGER NOT NULL DEFAULT 0,
                payload_json TEXT NOT NULL
            );
            CREATE INDEX IF NOT EXISTS idx_interview_sessions_created
                ON interview_sessions(created_at DESC);
            """
        )


def import_legacy_tracker(json_file: str, database_file: Optional[str] = None) -> int:
    """Однократно переносит существующий JSON-трекер в SQL, не удаляя оригинал."""
    if not os.path.isfile(json_file):
        return 0

    try:
        with open(json_file, "r", encoding="utf-8") as source:
            jobs = json.load(source)
    except (OSError, json.JSONDecodeError) as exc:
        raise RuntimeError("Не удалось импортировать старые вакансии из JSON.") from exc

    if not isinstance(jobs, list):
        raise RuntimeError("Файл старых вакансий должен содержать список записей.")

    imported = 0
    with _database(database_file) as connection:
        marker = connection.execute(
            "SELECT value FROM app_meta WHERE key = 'tracker_json_imported'"
        ).fetchone()
        if marker:
            return 0

        for job in jobs:
            if not isinstance(job, dict):
                continue
            status = str(job.get("status", "planned"))
            if status not in TRACKER_STATUSES:
                status = "planned"
            job_id = str(job.get("id") or uuid.uuid4().hex)
            title = str(job.get("title", "")).strip()[:160]
            company = str(job.get("company", "")).strip()[:160]
            if not title or not company:
                continue
            now = datetime.now(timezone.utc).isoformat()
            created_at = str(job.get("created_at") or now)
            updated_at = str(job.get("updated_at") or created_at)
            cursor = connection.execute(
                """INSERT OR IGNORE INTO tracker_jobs
                   (id, title, company, status, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (job_id, title, company, status, created_at, updated_at),
            )
            imported += cursor.rowcount

        connection.execute(
            "INSERT INTO app_meta(key, value) VALUES('tracker_json_imported', ?)",
            (datetime.now(timezone.utc).isoformat(),),
        )
    return imported


def list_jobs(database_file: Optional[str] = None) -> List[Dict[str, Any]]:
    with _database(database_file) as connection:
        rows = connection.execute(
            """SELECT id, title, company, status, created_at, updated_at
               FROM tracker_jobs ORDER BY created_at DESC, rowid DESC"""
        ).fetchall()
    return [dict(row) for row in rows]


def add_job(title: str, company: str, status: str, database_file: Optional[str] = None) -> Dict[str, Any]:
    title = str(title).strip()
    company = str(company).strip()
    if not title or not company:
        raise ValueError("Укажите должность и компанию.")
    if status not in TRACKER_STATUSES:
        raise ValueError("Выбрана неизвестная категория вакансии.")

    now = datetime.now(timezone.utc).isoformat()
    job = {
        "id": uuid.uuid4().hex,
        "title": title[:160],
        "company": company[:160],
        "status": status,
        "created_at": now,
        "updated_at": now,
    }
    with _database(database_file) as connection:
        connection.execute(
            """INSERT INTO tracker_jobs
               (id, title, company, status, created_at, updated_at)
               VALUES (:id, :title, :company, :status, :created_at, :updated_at)""",
            job,
        )
    return job


def move_job(job_id: str, status: str, database_file: Optional[str] = None) -> Optional[Dict[str, Any]]:
    if status not in TRACKER_STATUSES:
        raise ValueError("Выбрана неизвестная категория вакансии.")
    updated_at = datetime.now(timezone.utc).isoformat()
    with _database(database_file) as connection:
        cursor = connection.execute(
            "UPDATE tracker_jobs SET status = ?, updated_at = ? WHERE id = ?",
            (status, updated_at, job_id),
        )
        if cursor.rowcount == 0:
            return None
        row = connection.execute(
            """SELECT id, title, company, status, created_at, updated_at
               FROM tracker_jobs WHERE id = ?""",
            (job_id,),
        ).fetchone()
    return dict(row) if row else None


def save_analysis(resume: str, vacancy: str, result: Dict[str, Any],
                  database_file: Optional[str] = None) -> Dict[str, str]:
    analysis_id = uuid.uuid4().hex
    created_at = datetime.now(timezone.utc).isoformat()
    result_json = json.dumps(result, ensure_ascii=False, separators=(",", ":"))
    with _database(database_file) as connection:
        connection.execute(
            """INSERT INTO analyses
               (id, created_at, resume_text, vacancy_text, result_json)
               VALUES (?, ?, ?, ?, ?)""",
            (analysis_id, created_at, str(resume), str(vacancy), result_json),
        )
    return {"id": analysis_id, "created_at": created_at}


def save_interview_session(session_id: str, session: Dict[str, Any],
                           database_file: Optional[str] = None) -> None:
    created_at = float(session.get("created_at", 0))
    updated_at = datetime.now(timezone.utc).timestamp()
    payload = json.dumps(session, ensure_ascii=False, separators=(",", ":"))
    with _database(database_file) as connection:
        connection.execute(
            """INSERT INTO interview_sessions
               (id, created_at, updated_at, finished, payload_json)
               VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(id) DO UPDATE SET
                 updated_at = excluded.updated_at,
                 finished = excluded.finished,
                 payload_json = excluded.payload_json""",
            (session_id, created_at, updated_at, int(bool(session.get("finished"))), payload),
        )


def load_interview_sessions(cutoff_timestamp: float,
                            database_file: Optional[str] = None) -> List[Tuple[str, Dict[str, Any]]]:
    with _database(database_file) as connection:
        rows = connection.execute(
            """SELECT id, payload_json FROM interview_sessions
               WHERE created_at >= ? ORDER BY created_at DESC""",
            (float(cutoff_timestamp),),
        ).fetchall()
    sessions: List[Tuple[str, Dict[str, Any]]] = []
    for row in rows:
        try:
            payload = json.loads(row["payload_json"])
        except (TypeError, json.JSONDecodeError):
            continue
        if isinstance(payload, dict):
            sessions.append((str(row["id"]), payload))
    return sessions


def list_history(limit: int = 25, database_file: Optional[str] = None) -> Dict[str, List[Dict[str, Any]]]:
    limit = max(1, min(int(limit), 100))
    with _database(database_file) as connection:
        analysis_rows = connection.execute(
            """SELECT id, created_at, result_json FROM analyses
               ORDER BY created_at DESC LIMIT ?""",
            (limit,),
        ).fetchall()
        interview_rows = connection.execute(
            """SELECT id, created_at, finished, payload_json FROM interview_sessions
               ORDER BY created_at DESC LIMIT ?""",
            (limit,),
        ).fetchall()

    analyses: List[Dict[str, Any]] = []
    for row in analysis_rows:
        try:
            result = json.loads(row["result_json"])
        except (TypeError, json.JSONDecodeError):
            result = {}
        analyses.append({
            "id": row["id"],
            "created_at": row["created_at"],
            "score": result.get("score"),
            "summary": result.get("summary", {}),
        })

    interviews: List[Dict[str, Any]] = []
    for row in interview_rows:
        try:
            payload = json.loads(row["payload_json"])
        except (TypeError, json.JSONDecodeError):
            payload = {}
        interviews.append({
            "id": row["id"],
            "created_at": datetime.fromtimestamp(float(row["created_at"]), timezone.utc).isoformat(),
            "finished": bool(row["finished"]),
            "result": payload.get("result"),
            "answered_questions": len(payload.get("answers", [])) if isinstance(payload.get("answers"), list) else 0,
        })
    return {"analyses": analyses, "interviews": interviews}


class SQLiteStorage:
    """Адаптер SQLite для InterviewSessionManager."""

    def __init__(self, database_file: Optional[str] = None):
        self.database_file = _database_file(database_file)

    def save_interview_session(self, session_id: str, session: Dict[str, Any]) -> None:
        save_interview_session(session_id, session, self.database_file)

    def load_interview_sessions(self, cutoff_timestamp: float) -> List[Tuple[str, Dict[str, Any]]]:
        return load_interview_sessions(cutoff_timestamp, self.database_file)
