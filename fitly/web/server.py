"""Создание HTTP-сервера с контекстом приложения."""
import logging
import socket
import threading
import time
from http.server import ThreadingHTTPServer

from .. import config
from .handler import RequestHandler

logger = logging.getLogger(__name__)

BUSY_RESPONSE = (
    b"HTTP/1.1 503 Service Unavailable\r\nContent-Type: application/json; charset=utf-8\r\n"
    b"Retry-After: 5\r\nConnection: close\r\nContent-Length: 47\r\n\r\n"
    b'{"error": "Server is busy, try again shortly."}'
)
# Сколько ждём запрос отклонённого клиента, прежде чем закрыть соединение, и сколько байт читаем.
REJECT_LINGER_SECONDS = 2.0
REJECT_DRAIN_BYTES = 64 * 1024


class BoundedThreadingHTTPServer(ThreadingHTTPServer):
    """ThreadingHTTPServer с пределом одновременных соединений.

    Без предела каждое соединение получает свой поток, и тысяча медленных
    клиентов съедает память сервера. Сверх предела сразу отвечаем 503.
    """

    daemon_threads = True

    def __init__(self, *args, max_concurrent=config.MAX_CONCURRENT_REQUESTS, **kwargs):
        limit = max(1, int(max_concurrent))
        self._slots = threading.BoundedSemaphore(limit)
        # Отдельный, тоже ограниченный пул коротких потоков для ответов 503.
        self._reject_slots = threading.BoundedSemaphore(limit)
        super().__init__(*args, **kwargs)

    def process_request(self, request, client_address):
        if not self._slots.acquire(blocking=False):
            logger.warning("Сервер перегружен, соединение %s отклонено", client_address[0])
            self._reject(request)
            return
        try:
            super().process_request(request, client_address)
        except Exception:
            self._slots.release()
            raise

    def _reject(self, request):
        """Отвечает 503 так, чтобы клиент успел прочитать ответ.

        Если закрыть сокет, не прочитав уже присланный запрос, ОС отправляет RST,
        и клиент вместо 503 получает обрыв соединения (на Windows так бывает почти
        всегда). Поэтому запрос дочитывается в коротком фоновом потоке. Таких потоков
        не больше, чем слотов; сверх этого соединение просто закрывается.
        """
        if not self._reject_slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            threading.Thread(target=self._reject_thread, args=(request,), daemon=True).start()
        except Exception:
            self._reject_slots.release()
            self.shutdown_request(request)

    def _reject_thread(self, request):
        try:
            request.settimeout(REJECT_LINGER_SECONDS)
            request.sendall(BUSY_RESPONSE)
            request.shutdown(socket.SHUT_WR)
            deadline = time.monotonic() + REJECT_LINGER_SECONDS
            received = 0
            while received < REJECT_DRAIN_BYTES and time.monotonic() < deadline:
                chunk = request.recv(4096)
                if not chunk:
                    break
                received += len(chunk)
        except OSError:
            pass
        finally:
            try:
                request.close()
            except OSError:
                pass
            self._reject_slots.release()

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
