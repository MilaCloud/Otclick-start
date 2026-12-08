"""Таблицы users и auth_sessions и запросы к ним."""
import hashlib
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from .. import database

OWNED_TABLES = ("tracker_jobs", "analyses", "interview_sessions")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    email TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL DEFAULT '',
    password_hash TEXT NOT NULL,
    created_at TEXT NOT NULL,
    password_changed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS auth_sessions (
    token_hash TEXT PRIMARY KEY,
    user_id TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    user_agent TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_auth_sessions_user ON auth_sessions(user_id);
CREATE INDEX IF NOT EXISTS idx_auth_sessions_expires ON auth_sessions(expires_at);
"""

PUBLIC_USER_FIELDS = "id, email, name, created_at"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def token_hash(token: str) -> str:
    """В базе лежит только хеш токена: утечка базы не даёт войти чужими сессиями."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def initialize(database_file: str) -> None:
    with database.transaction(database_file) as connection:
        connection.executescript(SCHEMA)


def find_user_by_email(database_file: str, email: str) -> Optional[Dict[str, Any]]:
    with database.transaction(database_file) as connection:
        row = connection.execute(
            "SELECT %s, password_hash FROM users WHERE email = ?" % PUBLIC_USER_FIELDS, (email,)
        ).fetchone()
    return dict(row) if row else None


def get_user(database_file: str, user_id: str) -> Optional[Dict[str, Any]]:
    with database.transaction(database_file) as connection:
        row = connection.execute(
            "SELECT %s, password_hash FROM users WHERE id = ?" % PUBLIC_USER_FIELDS, (user_id,)
        ).fetchone()
    return dict(row) if row else None


def insert_user(database_file: str, user: Dict[str, Any]) -> bool:
    """Создаёт пользователя. Первый пользователь забирает данные без владельца.

    Возвращает True, если пользователю достались старые данные. Проверка
    «первый ли он» и вставка идут под одной блокировкой записи.
    """
    with database.transaction(database_file) as connection:
        connection.execute("BEGIN IMMEDIATE")
        is_first = connection.execute("SELECT COUNT(*) FROM users").fetchone()[0] == 0
        connection.execute(
            """INSERT INTO users (id, email, name, password_hash, created_at, password_changed_at)
               VALUES (:id, :email, :name, :password_hash, :created_at, :created_at)""",
            user,
        )
        claimed = 0
        if is_first:
            for table in OWNED_TABLES:
                claimed += connection.execute(
                    "UPDATE %s SET user_id = ? WHERE user_id IS NULL" % table, (user["id"],)
                ).rowcount
    return claimed > 0


def update_password(database_file: str, user_id: str, password_hash: str) -> None:
    with database.transaction(database_file) as connection:
        connection.execute(
            "UPDATE users SET password_hash = ?, password_changed_at = ? WHERE id = ?",
            (password_hash, now_iso(), user_id),
        )


def insert_session(database_file: str, token: str, user_id: str,
                   expires_at: str, user_agent: str = "") -> None:
    with database.transaction(database_file) as connection:
        # Попутно чистим истёкшие сессии, чтобы таблица не росла бесконечно.
        connection.execute("DELETE FROM auth_sessions WHERE expires_at < ?", (now_iso(),))
        connection.execute(
            """INSERT INTO auth_sessions (token_hash, user_id, created_at, expires_at, user_agent)
               VALUES (?, ?, ?, ?, ?)""",
            (token_hash(token), user_id, now_iso(), expires_at, user_agent[:300]),
        )


def find_session_user(database_file: str, token: str) -> Optional[Dict[str, Any]]:
    with database.transaction(database_file) as connection:
        row = connection.execute(
            """SELECT u.id, u.email, u.name, u.created_at
               FROM auth_sessions s JOIN users u ON u.id = s.user_id
               WHERE s.token_hash = ? AND s.expires_at > ?""",
            (token_hash(token), now_iso()),
        ).fetchone()
    return dict(row) if row else None


def delete_session(database_file: str, token: str) -> None:
    with database.transaction(database_file) as connection:
        connection.execute("DELETE FROM auth_sessions WHERE token_hash = ?", (token_hash(token),))


def delete_other_sessions(database_file: str, user_id: str, keep_token: Optional[str]) -> None:
    keep = token_hash(keep_token) if keep_token else ""
    with database.transaction(database_file) as connection:
        connection.execute(
            "DELETE FROM auth_sessions WHERE user_id = ? AND token_hash != ?", (user_id, keep)
        )


def delete_user(database_file: str, user_id: str) -> None:
    """Удаляет пользователя, его сессии и все записи. PDF карточек уходят каскадом."""
    with database.transaction(database_file) as connection:
        connection.execute("DELETE FROM auth_sessions WHERE user_id = ?", (user_id,))
        for table in OWNED_TABLES:
            connection.execute("DELETE FROM %s WHERE user_id = ?" % table, (user_id,))
        connection.execute("DELETE FROM users WHERE id = ?", (user_id,))
