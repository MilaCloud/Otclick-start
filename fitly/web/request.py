"""Разбор тела запроса и типизированные HTTP-ошибки."""
import json


class HttpError(Exception):
    """Ошибка, которую нужно вернуть клиенту как JSON {"error": ...}."""

    def __init__(self, status, message, **extra):
        super().__init__(message)
        self.status = status
        self.message = message
        self.extra = extra

    def payload(self):
        return {"error": self.message, **self.extra}


def decode_json_request(raw_body):
    """Декодирует JSON-запросы UTF-8 и поддерживает старые Windows-1251 клиенты."""
    try:
        text = raw_body.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = raw_body.decode("cp1251")
        except UnicodeDecodeError as exc:
            raise ValueError("Текст запроса имеет неподдерживаемую кодировку. Используйте UTF-8.") from exc
    try:
        return json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError("Некорректный JSON в запросе.") from exc
