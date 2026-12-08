"""Создание HTTP-сервера с контекстом приложения."""
import logging
import threading
from http.server import ThreadingHTTPServer

from .. import config
from .handler import RequestHandler

logger = logging.getLogger(__name__)

BUSY_RESPONSE = (
    b"HTTP/1.1 503 Service Unavailable\r\nContent-Type: application/json; charset=utf-8\r\n"
    b"Retry-After: 5\r\nConnection: close\r\nContent-Length: 47\r\n\r\n"
    b'{"error": "Server is busy, try again shortly."}'
)


class BoundedThreadingHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer с пределом одновременных соединений.

    Без предела каждое соединение получает свой поток, и тысяча медленных
    клиентов съедает память сервера. Сверх предела сразу отвечаем 503.
    """

    daemon_threads = True

    def __init__(self, *args, max_concurrent=config.MAX_CONCURRENT_REQUESTS, **kwargs):
        self._slots = threading.BoundedSemaphore(max(1, int(max_concurrent)))
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        if not self._slots.acquire(blocking=False):
            logger.warning("Сервер перегружен, соединение %s отклонено", client_address[0])
            try:
                request.sendall(BUSY_RESPONSE)
            except OSError:
                pass
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._slots.release()
            raise

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._slots.release()


def create_server(context, host="127.0.0.1", port=8000, max_concurrent=None):
    """Сервер хранит AppContext; обработчики берут его через self.server.context."""
    if max_concurrent is None:
        max_concurrent = config.MAX_CONCURRENT_REQUESTS
    server = BoundedThreadingHTTPServer((host, port), RequestHandler, max_concurrent=max_concurrent)
    server.context = context
    return server
