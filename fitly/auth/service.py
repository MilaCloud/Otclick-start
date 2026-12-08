"""Бизнес-логика авторизации. Не знает про HTTP: только данные и правила."""
import logging
import re
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional, Tuple

from .. import config
from . import storage
from .passwords import DUMMY_HASH, hash_password, verify_password
from .throttle import LoginThrottle

EMAIL_PATTERN = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
MIN_PASSWORD_LENGTH = 8
MAX_PASSWORD_LENGTH = 128
MAX_NAME_LENGTH = 80

logger = logging.getLogger(__name__)

INVALID_CREDENTIALS = "Неверный email или пароль."


class AuthError(Exception):
    """Ошибка авторизации с HTTP-статусом для веб-слоя."""

    def __init__(self, status: int, message: str, retry_after: int = 0):
        super().__init__(message)
        self.status = status
        self.message = message
        self.retry_after = retry_after


def _public(user: Dict[str, Any]) -> Dict[str, Any]:
    return {key: user[key] for key in ("id", "email", "name", "created_at")}


def normalize_email(email: Any) -> str:
    return str(email or "").strip().lower()


def validate_password(password: Any) -> str:
    password = str(password or "")
    if len(password) < MIN_PASSWORD_LENGTH:
        raise AuthError(400, "Пароль должен содержать не менее %d символов." % MIN_PASSWORD_LENGTH)
    if len(password) > MAX_PASSWORD_LENGTH:
        raise AuthError(400, "Пароль слишком длинный (максимум %d символов)." % MAX_PASSWORD_LENGTH)
    if password.isdigit() or password.isalpha():
        raise AuthError(400, "Пароль должен содержать и буквы, и цифры или другие символы.")
    return password


class AuthService:
    def __init__(self, database_file: str, throttle: Optional[LoginThrottle] = None,
                 session_ttl: timedelta = timedelta(days=config.SESSION_TTL_DAYS),
                 allow_registration: bool = config.ALLOW_REGISTRATION):
        self.database_file = database_file
        self.throttle = throttle or LoginThrottle()
        self.session_ttl = session_ttl
        self.allow_registration = allow_registration
        storage.initialize(database_file)

    # ---------- регистрация и вход ----------

    def register(self, email: Any, password: Any, name: Any = "",
                 user_agent: str = "") -> Tuple[Dict[str, Any], str, bool]:
        """Возвращает (пользователь, токен сессии, достались ли старые данные)."""
        if not self.allow_registration:
            raise AuthError(403, "Регистрация закрыта.")
        email = normalize_email(email)
        if len(email) > 254 or not EMAIL_PATTERN.match(email):
            raise AuthError(400, "Укажите корректный email.")
        password = validate_password(password)
        name = re.sub(r"\s+", " ", str(name or "")).strip()[:MAX_NAME_LENGTH]

        if storage.find_user_by_email(self.database_file, email):
            raise AuthError(409, "Пользователь с таким email уже зарегистрирован.")
        user = {
            "id": uuid.uuid4().hex,
            "email": email,
            "name": name,
            "password_hash": hash_password(password),
            "created_at": storage.now_iso(),
        }
        try:
            claimed = storage.insert_user(self.database_file, user)
        except Exception as exc:
            # Гонка двух одинаковых регистраций: UNIQUE(email) сработал в базе.
            if "UNIQUE" in str(exc):
                raise AuthError(409, "Пользователь с таким email уже зарегистрирован.") from exc
            raise
        token = self._start_session(user["id"], user_agent)
        return _public(user), token, claimed

    def login(self, email: Any, password: Any, ip: str = "",
              user_agent: str = "") -> Tuple[Dict[str, Any], str]:
        email = normalize_email(email)
        keys = ("ip:" + ip, "email:" + email)
        wait = self.throttle.retry_after(*keys)
        if wait:
            logger.warning("Вход заблокирован после серии ошибок: email=%s ip=%s", email[:254], ip)
            raise AuthError(429, "Слишком много попыток входа. Повторите через %d мин." % max(1, wait // 60),
                            retry_after=wait)

        user = storage.find_user_by_email(self.database_file, email) if email else None
        # Хеш считаем всегда, чтобы по времени ответа нельзя было узнать, есть ли такой email.
        valid = verify_password(str(password or ""), user["password_hash"] if user else DUMMY_HASH)
        if not user or not valid:
            self.throttle.record_failure(*keys)
            logger.warning("Неудачный вход: email=%s ip=%s", email[:254], ip)
            raise AuthError(401, INVALID_CREDENTIALS)

        self.throttle.reset(*keys)
        return _public(user), self._start_session(user["id"], user_agent)

    def logout(self, token: Optional[str]) -> None:
        if token:
            storage.delete_session(self.database_file, token)

    def user_for_token(self, token: Optional[str]) -> Optional[Dict[str, Any]]:
        if not token or len(token) > 200:
            return None
        return storage.find_session_user(self.database_file, token)

    def change_password(self, user_id: str, current_password: Any, new_password: Any,
                        current_token: Optional[str]) -> None:
        """Меняет пароль и завершает все остальные сессии пользователя."""
        user = storage.get_user(self.database_file, user_id)
        if not user or not verify_password(str(current_password or ""), user["password_hash"]):
            raise AuthError(400, "Текущий пароль указан неверно.")
        new_password = validate_password(new_password)
        if new_password == current_password:
            raise AuthError(400, "Новый пароль совпадает с текущим.")
        storage.update_password(self.database_file, user_id, hash_password(new_password))
        storage.delete_other_sessions(self.database_file, user_id, current_token)

    def delete_account(self, user_id: str, password: Any) -> None:
        """Удаляет аккаунт и все его данные. Требует текущий пароль."""
        user = storage.get_user(self.database_file, user_id)
        if not user or not verify_password(str(password or ""), user["password_hash"]):
            raise AuthError(400, "Пароль указан неверно.")
        storage.delete_user(self.database_file, user_id)
        logger.info("Аккаунт %s удалён по запросу пользователя", user_id)

    # ---------- сессии ----------

    def _start_session(self, user_id: str, user_agent: str) -> str:
        token = secrets.token_urlsafe(32)
        expires_at = (datetime.now(timezone.utc) + self.session_ttl).isoformat()
        storage.insert_session(self.database_file, token, user_id, expires_at, user_agent)
        return token

    @property
    def session_max_age(self) -> int:
        return int(self.session_ttl.total_seconds())
