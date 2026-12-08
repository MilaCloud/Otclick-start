"""Зависимости приложения: путь к базе, сессии интервью и авторизация.

Раньше это были глобальные переменные app.py, которые создавались при импорте.
Теперь контекст создаётся явно и передаётся серверу, поэтому тесты могут
поднять приложение на временной базе без подмены глобальных переменных.
"""
from dataclasses import dataclass, field
from typing import Optional

from . import config, database
from .auth import AuthService, RateLimiter
from .interview import InterviewSessionManager


@dataclass
class AppContext:
    database_file: str
    interview_sessions: InterviewSessionManager
    auth: AuthService
    rate_limiter: RateLimiter = field(default_factory=lambda: RateLimiter(config.RATE_LIMITS))

    @classmethod
    def create(cls, database_file: Optional[str] = None,
               legacy_tracker_file: Optional[str] = None) -> "AppContext":
        database_file = database_file or config.DEFAULT_DATABASE_FILE
        database.initialize(database_file)
        if legacy_tracker_file:
            # Старый JSON-трекер переносится в SQLite однократно.
            database.import_legacy_tracker(legacy_tracker_file, database_file)
        sessions = InterviewSessionManager(
            storage=database.SQLiteStorage(database_file),
            max_sessions_per_user=config.MAX_INTERVIEW_SESSIONS_PER_USER,
        )
        auth = AuthService(database_file)
        return cls(database_file=database_file, interview_sessions=sessions, auth=auth)
