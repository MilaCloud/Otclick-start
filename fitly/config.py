"""Пути и лимиты приложения. Все настройки окружения читаются только здесь."""
import os

from . import env as _env  # noqa: F401  сначала .env, потом настройки

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STATIC_DIR = os.path.join(PROJECT_ROOT, "static")

DEFAULT_DATABASE_FILE = os.environ.get(
    "FITLY_DB_PATH", os.path.join(PROJECT_ROOT, "instance", "fitly.sqlite3")
)
LEGACY_TRACKER_FILE = os.path.join(PROJECT_ROOT, "data", "tracker_jobs.json")

HOST = os.environ.get("FITLY_HOST", "127.0.0.1")
PORT = int(os.environ.get("FITLY_PORT", "8000"))

# Логирование: DEBUG, INFO, WARNING, ERROR. Запросы к серверу пишутся на уровне INFO.
LOG_LEVEL = os.environ.get("FITLY_LOG_LEVEL", "INFO").strip().upper() or "INFO"

# Лимиты входных данных.
MAX_PDF_SIZE = 10 * 1024 * 1024
MAX_MULTIPART_SIZE = 2 * MAX_PDF_SIZE + 128 * 1024
MAX_PDF_PAGES = 80
MAX_JSON_BODY = 1_000_000
MAX_PATCH_BODY = 10_000
MIN_TEXT_LENGTH = 80        # минимальная длина резюме и вакансии
MIN_ANSWER_LENGTH = 30      # минимальная длина ответа в тренажёре


def _env_flag(name, default):
    value = os.environ.get(name)
    if value is None:
        return default
    return value.strip().lower() in {"1", "true", "yes", "on"}


# Авторизация.
SESSION_COOKIE = "fitly_session"
SESSION_TTL_DAYS = int(os.environ.get("FITLY_SESSION_TTL_DAYS", "30"))
# Включите на сервере с HTTPS: cookie не будет уходить по незащищённому HTTP.
COOKIE_SECURE = _env_flag("FITLY_COOKIE_SECURE", False)
# Закройте регистрацию, если сервис только для своих.
ALLOW_REGISTRATION = _env_flag("FITLY_ALLOW_REGISTRATION", True)
MAX_AUTH_BODY = 10_000
