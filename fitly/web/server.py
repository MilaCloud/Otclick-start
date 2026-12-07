"""Создание HTTP-сервера с контекстом приложения."""
from http.server import ThreadingHTTPServer

from .handler import RequestHandler


def create_server(context, host="127.0.0.1", port=8000):
    """Сервер хранит AppContext; обработчики берут его через self.server.context."""
    server = ThreadingHTTPServer((host, port), RequestHandler)
    server.context = context
    return server
