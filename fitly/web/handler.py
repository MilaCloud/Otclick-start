"""Базовый HTTP-обработчик: статика, маршрутизация API и ответы в JSON."""
import json
import logging
import os
from http.cookies import CookieError, SimpleCookie
from http.server import SimpleHTTPRequestHandler
from urllib.parse import quote, unquote, urlparse

from .. import config
from .request import HttpError, decode_json_request
from .routes import PROTECTED_PAGES, is_public, resolve

logger = logging.getLogger(__name__)

_ANONYMOUS = object()
UNSAFE_METHODS = {"POST", "PATCH", "PUT", "DELETE"}

GENERIC_ERROR = "Не удалось выполнить запрос. Проверьте входные данные и повторите попытку."

PRIVATE_EXTENSIONS = (
    ".sqlite", ".sqlite3", ".db", ".py", ".pyc", ".json", ".yaml", ".yml",
    ".toml", ".ini", ".env", ".pem", ".key", ".crt", ".log", ".bak",
)
PRIVATE_NAMES = {"config", "secrets", "credentials", "settings"}
PRIVATE_DIRS = {"__pycache__", "instance", "data"}


class RequestHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        # Раздаём только папку static/, а не весь проект.
        super().__init__(*args, directory=config.STATIC_DIR, **kwargs)

    # ---------- общие помощники ----------

    @property
    def context(self):
        return self.server.context

    @property
    def route(self):
        return unquote(urlparse(self.path).path)

    # ---------- авторизация ----------

    @property
    def session_token(self):
        raw = self.headers.get("Cookie")
        if not raw:
            return None
        try:
            morsel = SimpleCookie(raw).get(config.SESSION_COOKIE)
        except CookieError:
            return None
        return morsel.value if morsel else None

    @property
    def current_user(self):
        """Пользователь текущего запроса или None. Считывается один раз на запрос."""
        cached = getattr(self, "_current_user", _ANONYMOUS)
        if cached is _ANONYMOUS:
            cached = self.context.auth.user_for_token(self.session_token)
            self._current_user = cached
        return cached

    @property
    def user_id(self):
        user = self.current_user
        return user["id"] if user else None

    def _cookie_header(self, value, max_age):
        parts = [
            "%s=%s" % (config.SESSION_COOKIE, value),
            "Path=/",
            "Max-Age=%d" % max_age,
            "HttpOnly",
            "SameSite=Lax",
        ]
        if config.COOKIE_SECURE:
            parts.append("Secure")
        return "; ".join(parts)

    def set_session_cookie(self, token):
        self._pending_headers.append(("Set-Cookie", self._cookie_header(token, self.context.auth.session_max_age)))

    def clear_session_cookie(self):
        self._pending_headers.append(("Set-Cookie", self._cookie_header("", 0)))

    def _is_cross_site(self):
        """Защита от CSRF в дополнение к SameSite: чужой Origin не может менять данные."""
        origin = self.headers.get("Origin")
        if not origin or origin == "null":
            return origin == "null"
        return urlparse(origin).netloc.lower() != (self.headers.get("Host") or "").lower()

    @staticmethod
    def _is_private_resource(route):
        """Вторая линия защиты: секреты и служебные файлы не раздаются как статика."""
        parts = [part for part in route.split("/") if part]
        if any(part.startswith(".") or part in PRIVATE_DIRS for part in parts):
            return True
        for part in parts:
            lower = part.lower()
            stem_name, _extension = os.path.splitext(lower)
            if lower.endswith(PRIVATE_EXTENSIONS) or stem_name in PRIVATE_NAMES:
                return True
        return False

    def send_json(self, payload, status=200):
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        for name, value in getattr(self, "_pending_headers", []):
            self.send_header(name, value)
        self._pending_headers = []
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def read_body(self, max_bytes, size_error, size_status=400):
        length = int(self.headers.get("Content-Length", "0"))
        if length <= 0 or length > max_bytes:
            raise HttpError(size_status, size_error)
        self._body_read = True
        return self.rfile.read(length)

    def _discard_unread_body(self):
        """Дочитывает непрочитанное тело запроса перед ответом об ошибке.

        Если сервер закрывает соединение с непрочитанными данными, ОС (особенно
        Windows) сбрасывает его, и клиент получает обрыв (WinError 10053)
        вместо понятного 401/403.
        """
        if getattr(self, "_body_read", True):
            return
        self._body_read = True
        try:
            remaining = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            remaining = 0
        if remaining > config.MAX_MULTIPART_SIZE:
            self.close_connection = True
            return
        while remaining > 0:
            chunk = self.rfile.read(min(remaining, 64 * 1024))
            if not chunk:
                break
            remaining -= len(chunk)

    def read_json_object(self, max_bytes=config.MAX_JSON_BODY,
                         size_error="Размер запроса пуст или превышает 1 МБ."):
        data = decode_json_request(self.read_body(max_bytes, size_error))
        if not isinstance(data, dict):
            raise HttpError(400, "Ожидался JSON-объект.")
        return data

    # ---------- маршрутизация ----------

    def _dispatch(self, method):
        """Вызывает обработчик API. Возвращает False, если маршрут не найден."""
        found = resolve(method, self.route)
        if found is None:
            return False
        endpoint, args = found
        self._pending_headers = []
        self._body_read = False
        try:
            if method in UNSAFE_METHODS and self._is_cross_site():
                raise HttpError(403, "Запрос с чужого сайта отклонён.")
            if not is_public(endpoint) and self.current_user is None:
                raise HttpError(401, "Войдите в аккаунт, чтобы продолжить.")
            endpoint(self, *args)
        except HttpError as exc:
            self._discard_unread_body()
            self.send_json(exc.payload(), exc.status)
        except (ValueError, UnicodeDecodeError) as exc:
            self._discard_unread_body()
            message = str(exc) if isinstance(exc, ValueError) else ""
            self.send_json({"error": message or "Некорректный JSON в запросе."}, 400)
        except Exception:
            # Не отдаём пользователю stack trace или внутренние сведения сервера,
            # но сохраняем их в лог для разбора.
            logger.exception("Необработанная ошибка: %s %s", method, self.route)
            self._discard_unread_body()
            self.send_json({"error": GENERIC_ERROR}, 500)
        return True

    def _redirect_to_login(self):
        """Страницы продукта без входа ведут на форму входа с возвратом обратно."""
        if self.route in PROTECTED_PAGES and self.current_user is None:
            self.send_response(302)
            self.send_header("Location", "/login.html?next=" + quote(self.route))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", "0")
            self.end_headers()
            return True
        return False

    def do_HEAD(self):
        if self._is_private_resource(self.route):
            self.send_error(404)
            return
        if self._redirect_to_login():
            return
        super().do_HEAD()

    def do_GET(self):
        if self._is_private_resource(self.route):
            self.send_error(404)
            return
        if self._dispatch("GET") or self._redirect_to_login():
            return
        super().do_GET()

    def do_POST(self):
        if not self._dispatch("POST"):
            self.send_error(404)

    def do_PATCH(self):
        if not self._dispatch("PATCH"):
            self.send_error(404)

    def do_DELETE(self):
        if not self._dispatch("DELETE"):
            self.send_error(404)

    def log_message(self, format, *args):
        logger.info("%s - %s", self.address_string(), format % args)

    def log_error(self, format, *args):
        logger.warning("%s - %s", self.address_string(), format % args)
